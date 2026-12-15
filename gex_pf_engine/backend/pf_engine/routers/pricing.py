"""Pricing endpoints for Gabillon curves and offtake contracts."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

# The one horizon cap, imported rather than repeated: it is this model's constant and both
# forward endpoints are bounded by it (JML, 8 Dec 2026).
from pf_engine.pricing.cost_index_lbw import MAX_HORIZON_YEARS
from pf_engine.pricing.gabillon.schemas import (
    CalibrationResponse,
    ForecastConeResponse,
    GabillonConfig,
    PricingCurveRequest,
    PricingCurveResponse,
)
from pf_engine.pricing.gabillon.service import GabillonService
from pf_engine.pricing.offtake.schemas import (
    OfftakeConfig,
    OfftakeValueResponse,
    PortfolioRollupResponse,
    RollupRequest,
)
from pf_engine.pricing.offtake.service import OfftakeService

router = APIRouter(prefix="/pf", tags=["Gabillon — Project Calibration & Offtake (per project)"])


class IndexPoint(BaseModel):
    year: int
    value: float = Field(gt=0)


class ParameterBound(BaseModel):
    model_config = {"extra": "forbid"}
    parameter: str = Field(min_length=1)
    low: float
    high: float


class IndexForwardRequest(BaseModel):
    model_config = {"extra": "forbid"}
    index_name: str = Field(min_length=1)
    source: str = Field(min_length=1)
    series: list[IndexPoint] = Field(min_length=10)
    # JML, 8 Dec 2026: one cap across the engine, the reference model and the v0.2 package,
    # which allowed 1-100 while this allowed 1-15 and the specification proposed 30. Three
    # caps is none. 100 is a RESEARCH range: the band at a long horizon is wider than the
    # level (at 80 years the reduced model gives expected 14,218 and p95 30,680), and a
    # forward prices capital only as an APPROVED reference row, one year at a time.
    horizon_years: int = Field(default=5, ge=1, le=MAX_HORIZON_YEARS)
    # Opt-in: ~45 extra calibrations. A forward being proposed for approval asks for it; a window
    # preview with a person waiting on the screen does not.
    parameter_envelope: bool = False
    # The admissible region for the fit. A LIST of records, not an object: the caller states the
    # whole set or none of it, and a list makes a missing parameter a refusal rather than a key
    # the engine quietly fills in from its own defaults. Omitted, the engine's own bounds apply
    # and the answer says so (`calibration.bounds_supplied_by_caller`).
    bounds: list[ParameterBound] | None = None


@router.post("/index/forward", summary="P-measure forward of a published index (Gabillon, calibrated to its history)")
def index_forward(payload: IndexForwardRequest) -> dict[str, Any]:
    """Calibrate the Gabillon two-factor model to an index's history (Kalman maximum likelihood)
    and return E_P[index] and a 90% band for each year after the last published one. Built for
    CEPCI (JML, 20 Nov 2026): a quote dated after the last published year needs its year's index.

    That band is CONDITIONAL on the fitted parameters. Send `parameter_envelope: true` for the
    band widened over the parameter vectors the data admits -- about 10 percentage points wider on
    each side on the CEPCI record. Costs ~45 extra calibrations, so it is opt-in.

    `bounds` sets the admissible region for the fit, whole set or nothing. The width of the band
    depends on it -- on the CEPCI record both edges of the parameter envelope sit on bounds -- so
    a caller whose figure is governed (GEX prices capital at the top of the band) sends the set a
    named person approved and records that it did. Omitted, the engine's own defaults apply."""
    from pf_engine.pricing.gabillon.history import history_forward
    try:
        return history_forward([p.model_dump() for p in payload.series], payload.horizon_years,
                               payload.index_name, payload.source,
                               with_parameter_envelope=payload.parameter_envelope,
                               bounds=({b.parameter: (b.low, b.high) for b in payload.bounds}
                                       if payload.bounds is not None else None))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


class YearWeight(BaseModel):
    model_config = {"extra": "forbid"}
    year: int
    weight: float = Field(ge=0)


class IndexForwardLbwRequest(BaseModel):
    model_config = {"extra": "forbid"}
    index_name: str = Field(min_length=1)
    source: str = Field(min_length=1)
    # Six levels, not ten: this model needs four weighted transitions, and a transition needs
    # three levels. A technical floor, not a sufficient sample.
    series: list[IndexPoint] = Field(min_length=6)
    # JML, 8 Dec 2026: one cap across the engine, the reference model and the v0.2 package,
    # which allowed 1-100 while this allowed 1-15 and the specification proposed 30. Three
    # caps is none. 100 is a RESEARCH range: the band at a long horizon is wider than the
    # level (at 80 years the reduced model gives expected 14,218 and p95 30,680), and a
    # forward prices capital only as an APPROVED reference row, one year at a time.
    horizon_years: int = Field(default=5, ge=1, le=MAX_HORIZON_YEARS)
    # An array of records, not an object: JSON object keys are strings and a year read as
    # "2021" against 2021 is exactly the ambiguity the specification asks to canonicalise away.
    weights: list[YearWeight] | None = None
    default_weight: float = Field(default=1.0, ge=0)


@router.post("/index/forward-lbw",
             summary="P-measure forward of a cost index (reduced LBW on annual log growth, "
                     "optional year weights)")
def index_forward_lbw(payload: IndexForwardLbwRequest) -> dict[str, Any]:
    """Calibrate the reduced LBW model to a cost index's history and return E_P[index] with a
    p05/p95 band for each year after the last observation. A SECOND model beside
    /index/forward's Gabillon two-factor fit, not a replacement: on the CEPCI's 63 points it
    estimates all three of its parameters where the two-factor fit estimates three of five, but
    a 45-date rolling-origin backtest separates the two models by less than its own standard
    error. Weighting individual years is a judgement that belongs in the reference registry
    before it reaches a run; this route computes and refuses, it approves nothing."""
    from pf_engine.pricing.cost_index_lbw import LbwError, lbw_forward
    try:
        return lbw_forward([p.model_dump() for p in payload.series], payload.horizon_years,
                           payload.index_name, payload.source,
                           weights=[w.model_dump() for w in payload.weights or []],
                           default_weight=payload.default_weight)
    except (LbwError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=str(exc)) from exc

curve_service = GabillonService()
offtake_service = OfftakeService(curve_service)


@router.post(
    "/curve/calibrate",
    response_model=CalibrationResponse,
    summary="Calibrate a project-scoped Gabillon curve",
)
def calibrate_curve(payload: GabillonConfig) -> dict[str, Any]:
    """
    Fit Gabillon parameters for ONE project against its fundamental anchor
    (LCOF from the financial model), not against a molecule market.

    The result is stored in the project's calibration memory and stamped
    with provenance (`free_params`, `target_source`, `warm_started`, `seed`,
    `provenance_note`) so every later curve can be traced to the calibration
    run that produced it. Re-calibrating appends to the audit history —
    see `GET /pf/curve/{project_id}/memory`.
    """
    return curve_service.calibrate(payload.engine_config())


@router.post(
    "/curve/pricing",
    response_model=PricingCurveResponse,
    summary="Q-measure pricing curve (forwards at requested tenors)",
)
def pricing_curve(payload: PricingCurveRequest) -> dict[str, Any]:
    """
    Generate the risk-neutral (Q-measure) forward curve for a calibrated
    project at the requested tenors `taus` (in YEARS, default
    0.25–10y). Use this curve to price contracts.

    Returns 409 if the project has not been calibrated yet — call
    `POST /pf/curve/calibrate` first.
    """
    try:
        return curve_service.pricing_curve(payload.engine_config(), payload.taus)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/curve/forecast",
    response_model=ForecastConeResponse,
    summary="P-measure forecast cone (real-world quantiles)",
)
def forecast_cone(payload: GabillonConfig) -> dict[str, Any]:
    """
    Generate the real-world (P-measure) price forecast cone: mean path plus
    quantile bands (`quantile_levels` × `cone`) per tenor. Use for risk and
    scenario views — NOT for pricing (use `/pf/curve/pricing` for that).

    Returns 409 if the project has not been calibrated yet.
    """
    try:
        return curve_service.forecast_cone(payload.engine_config())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/curve/{project_id}/memory",
    summary="Calibration audit history for a project",
)
def calibration_memory(project_id: str) -> dict[str, Any]:
    """
    Full calibration history for the project — one entry per calibration run
    with parameters, fit quality, and provenance. This is the audit trail
    that answers "which calibration produced the curve this deal was
    priced on?".
    """
    return {"project_id": project_id, "history": curve_service.history(project_id)}


@router.post(
    "/offtake/value",
    response_model=OfftakeValueResponse,
    summary="Value an offtake contract against the project curve",
)
def value_offtake(payload: OfftakeConfig) -> dict[str, Any]:
    """
    Mark an offtake contract (volumes, fixed/indexed price terms) against the
    project's calibrated Q-curve. Returns contract value and per-period
    detail. 409 if the underlying curve is not calibrated.
    """
    try:
        return offtake_service.value_contract(payload.engine_config(), payload.curve_config)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/offtake/portfolio-rollup",
    response_model=PortfolioRollupResponse,
    summary="Portfolio rollup of offtake contracts",
)
@router.post(
    "/offtake/rollup",
    response_model=PortfolioRollupResponse,
    summary="Deprecated alias of /pf/offtake/portfolio-rollup (kept for one release)",
    deprecated=True,
)
def portfolio_rollup(payload: RollupRequest) -> dict[str, Any]:
    """
    Aggregate multiple offtake contracts into a portfolio view:
    template terms applied across `contracts`, valued on the same project
    curve, with portfolio-level totals. 409 if the curve is not calibrated.
    """
    try:
        return offtake_service.portfolio_rollup(
            payload.template_config(),
            payload.contracts,
            payload.curve_config,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
