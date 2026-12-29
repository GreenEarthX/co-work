"""
GEX Platform — Pricing Proxy Routes
====================================
Proxies molecule pricing requests from the platform frontend to gex_pf_engine (port 8001).

Frontend pricingAPI calls /api/v1/pricing/* → this proxy → Engine /api/v1/pricing/*

Mount in main.py:
    from app.api.v1.routes_pricing_proxy import router as pricing_proxy_router
    app.include_router(pricing_proxy_router, prefix="/api/v1/pricing", tags=["Pricing Proxy"])
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from app.services.engine_auth import engine_auth_headers
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api.v1.routes_entitlements import require_finance_entitlement

router = APIRouter()

ENGINE_URL = os.getenv("PF_ENGINE_URL", os.getenv("GEX_ENGINE_URL", "http://localhost:8001"))
ENGINE_TIMEOUT = 30.0


async def _call_engine(path: str, method: str = "GET", json_data=None):
    url = f"{ENGINE_URL}{path}"
    # The engine verifies platform JWTs (ADR 2026-07-06). Every outbound call
    # must carry an identity or it is refused — an unauthenticated proxy call
    # surfaces to the user as "engine unavailable", which is indistinguishable
    # from the engine being down and sends you looking in the wrong place.
    headers = engine_auth_headers()
    try:
        async with httpx.AsyncClient(timeout=ENGINE_TIMEOUT) as client:
            if method == "POST":
                resp = await client.post(url, json=json_data, headers=headers)
            else:
                resp = await client.get(url, headers=headers)
            if resp.status_code != 200:
                raise HTTPException(status_code=resp.status_code, detail=f"Pricing engine error: {resp.text}")
            return resp.json()
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Pricing engine unavailable (port 8001)")
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Pricing engine timeout")


async def _call_pricing(path: str, method: str = "GET", json_data=None):
    return await _call_engine(f"/api/v1/pricing{path}", method=method, json_data=json_data)


async def _call_pf(path: str, json_data=None):
    result = await _call_engine(f"/pf{path}", method="POST", json_data=json_data)
    return _with_verification(result)


def _with_verification(result: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(result, dict):
        return result
    provenance = result.get("provenance")
    if isinstance(provenance, dict):
        result["verification"] = {
            key: _verification_for_status(key, value)
            for key, value in provenance.items()
            if not key.startswith("_")
        }
    if "fit" in result:
        result["curve_input_contradiction"] = _curve_inputs_inconsistent(result["fit"])
    return result


def _verification_for_status(key: str, status: str) -> dict[str, str]:
    if status == "calibrated":
        return {
            "state": "CONFIRMED",
            "banner": "LCOF-anchored, not market",
        }
    if status == "contract_terms":
        return {
            "state": "SUBMITTED",
            "banner": "Contract term submitted; confirm against uploaded term sheet",
        }
    if status in {"assumed", "input"}:
        return {
            "state": "UNVERIFIED" if status == "assumed" else "SUBMITTED",
            "banner": f"{key} is {status}",
        }
    return {"state": "SUBMITTED", "banner": f"{key} provenance: {status}"}


def _curve_inputs_inconsistent(fit: dict[str, Any]) -> bool:
    return (
        fit.get("r2_vs_fundamental", 0) < 0
        or bool(fit.get("params_on_bound"))
    )


async def _emit_calibration_event(request: Request, project_id: str, result: dict[str, Any]) -> None:
    bus = getattr(request.app.state, "event_bus", None)
    if not bus:
        return
    try:
        await bus.publish(
            event_type="pricing.calibration_completed",
            project_id=project_id,
            payload={
                "fit": result.get("fit", {}),
                "curve_input_contradiction": result.get("curve_input_contradiction", False),
                "progress": "completed",
            },
        )
    except Exception:
        return


# ─────────────────────────────────────────────────────────────────────────────────────────
# RULE 1 (JML, 9 December 2026): the Gabillon two-factor model calibrates the CEPCI forward
# curve and NOTHING ELSE. A renewable fuel's price curve is LBW's subject (rule 2).
#
# The engine routes behind /molecules, /spot/{m}, /term-curve/{m} and both /decomposition
# paths run on the engine's SEED_PARAMS -- six molecules of hardcoded expert priors, every one
# with n_observations = 0 -- so each is a Gabillon curve fitted to a fuel. The ENGINE refuses
# them too (pf_engine/api/routes_pricing.py). The platform refuses FIRST, for one reason: the
# rule is the platform's, so the answer must not depend on the engine being up. With the engine
# down, a proxied refusal would arrive as 503 "engine unavailable", which reads as "come back
# later" -- the opposite of what is true.
#
# On the two /decomposition routes the permission check runs FIRST: a caller with no right to
# the project is told 403, and only a permitted one is told the model does not apply.
#
# NOT refused here, and the distinction matters:
#   . /curve/calibrate, /curve/pricing, /curve/forecast, /curve/{id}/memory and /offtake/* are
#     a PROJECT-scoped curve, fitted to that project's own LCOF from its financial model and
#     explicitly "not against a molecule market" (the engine's own words). That is a third
#     subject: not the CEPCI forward, and not a fuel's market price curve. The two rules as
#     given do not assign it, so it is left alone rather than retired on an assumption.
#     OPEN FOR JML -- see docs/CLAUDE_HANDOFF.md item 126.
PER_FUEL_REFUSAL_CODE = "GABILLON_NOT_THE_MODEL_FOR_A_FUEL"

#: The proxy paths that serve a per-fuel Gabillon curve. Listed beside the rule, so the
#: guardrail test checks the live router against this rather than against its own copy.
PER_FUEL_PROXY_PATHS = (
    "/molecules", "/spot/{molecule}", "/term-curve/{molecule}",
    "/decomposition", "/decomposition/multi-tenor",
)


def _refuse_per_fuel_gabillon(molecule: str | None = None) -> None:
    """Refuse a per-fuel Gabillon curve by name, without asking the engine."""
    raise HTTPException(
        status_code=409,
        detail={
            "code": PER_FUEL_REFUSAL_CODE,
            "subject": molecule,
            "reason": (
                "the Gabillon two-factor model calibrates the CEPCI forward curve and nothing "
                f"else, so it is not the model for {molecule or 'a renewable fuel'}'s price "
                "curve. LBW is (rule 2, JML, 9 December 2026)."),
            "why_no_lbw_curve": (
                "No LBW curve is served in its place: LBW needs at least ten annual "
                "observations and this platform records no price history for any fuel -- there "
                "is no price-series table. The figures these routes returned came from the "
                "engine's SEED_PARAMS, expert priors with n_observations = 0, and were never "
                "market observations."),
            "action": (
                "Record a price series for the fuel. Until one exists, a fuel price is a "
                "stated assumption or an approved reference value (see "
                "app/core/market_spot_reference.py), not a model output."),
        },
    )


#: Put this in a route's `dependencies=[...]` to refuse it by rule 1.
REFUSED_BY_RULE_1 = Depends(_refuse_per_fuel_gabillon)


@router.get("/molecules", dependencies=[REFUSED_BY_RULE_1])  # rule 1
async def list_molecules():
    """Available molecules for pricing."""
    return await _call_pricing("/molecules")


@router.get("/spot/{molecule}", dependencies=[REFUSED_BY_RULE_1])  # rule 1
async def spot_price(molecule: str):
    """Current spot price for a molecule."""
    return await _call_pricing(f"/spot/{molecule}")


@router.get("/term-curve/{molecule}", dependencies=[REFUSED_BY_RULE_1])  # rule 1
async def term_curve(molecule: str):
    """Gabillon term structure curve for a molecule."""
    return await _call_pricing(f"/term-curve/{molecule}")


@router.post(
    "/decomposition",
    dependencies=[Depends(require_finance_entitlement("price_decomposition")),
                  REFUSED_BY_RULE_1],  # rule 1, after the permission check
)
async def price_decomposition(body: dict, project_id: str | None = Query(default=None)):
    """
    Decompose a delivered price into cost components (capex, opex, financing,
    insurance, certification, margin) for a single tenor.

    RESTRICTED (Ticket 1a): the full Gabillon decomposition exposes model
    internals (risk premium, volatility, basis, margin). Requires a finance
    role or project-scoped FINANCE_REVIEW; `project_id` is mandatory for the
    project-scoped check. Unauthorized callers receive 403.
    """
    return await _call_pricing("/decomposition", method="POST", json_data=body)


@router.post(
    "/decomposition/multi-tenor",
    dependencies=[Depends(require_finance_entitlement("price_decomposition_multi_tenor")),
                  REFUSED_BY_RULE_1],  # rule 1, after the permission check
)
async def price_decomposition_multi_tenor(body: dict, project_id: str | None = Query(default=None)):
    """
    Multi-tenor price decomposition (6M, 1Y, 3Y, 5Y, 10Y, 15Y). RESTRICTED — see
    /decomposition. Requires finance role or project-scoped FINANCE_REVIEW.
    """
    return await _call_pricing("/decomposition/multi-tenor", method="POST", json_data=body)


@router.post("/curve/calibrate")
@router.post("/pf/curve/calibrate")
async def calibrate_curve(body: dict, request: Request):
    """Proxy Gabillon calibration to PF engine and emit pricing progress."""
    result = await _call_pf("/curve/calibrate", json_data=body)
    await _emit_calibration_event(request, body.get("project_id", ""), result)
    return result


@router.post("/curve/pricing")
@router.post("/pf/curve/pricing")
async def pricing_curve(body: dict):
    """Proxy Q pricing curve generation to PF engine."""
    return await _call_pf("/curve/pricing", json_data=body)


@router.post("/curve/forecast")
@router.post("/pf/curve/forecast")
async def forecast_cone(body: dict):
    """Proxy P forecast cone generation to PF engine."""
    return await _call_pf("/curve/forecast", json_data=body)


@router.get("/curve/{project_id}/memory")
@router.get("/pf/curve/{project_id}/memory")
async def calibration_memory(project_id: str):
    """Proxy project-scoped calibration audit history."""
    return await _call_engine(f"/pf/curve/{project_id}/memory")


@router.post("/offtake/value")
@router.post("/pf/offtake/value")
async def offtake_value(body: dict):
    """Proxy offtake valuation to PF engine."""
    return await _call_pf("/offtake/value", json_data=body)


@router.post("/offtake/portfolio-rollup")
@router.post("/pf/offtake/portfolio-rollup")
@router.post("/offtake/rollup", deprecated=True)       # old name, kept for one release
@router.post("/pf/offtake/rollup", deprecated=True)
async def portfolio_rollup(body: dict):
    """Proxy the offtake portfolio rollup to the PF engine."""
    return await _call_pf("/offtake/portfolio-rollup", json_data=body)
