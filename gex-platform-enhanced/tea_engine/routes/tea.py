"""TEA compute routes (port 8002). Upstream of the PF engine (port 8001).

The PF engine reserves /deals/{id}/sensitivity for Sprint 3 — its cost axis
should fan out to POST /tea/sensitivity here rather than re-implementing
tornado/Monte-Carlo.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status

# TEA is an internal compute service: it is called BOTH by a signed-in user
# (via the platform's /api/v1/tea proxy, which forwards their bearer) AND by
# the platform itself machine-to-machine with a service token. Using the
# user-only dependency here refused every backend call with
# "service token not accepted on user endpoint" — which surfaced to the user
# as "TEA engine unavailable".
from tea_engine.auth.gex_jwt import (
    AuthenticatedUser,
    get_current_user_or_service as get_current_user,
)
from tea_engine.compute import run_index_band, run_monte_carlo, run_sensitivity, run_tea
from tea_engine.models import (
    TEAComputeRequest,
    TEAMonteCarloRequest,
    TEAMonteCarloResult,
    TEAResult,
    TEASensitivityResult,
)
import tea_engine.regimes as regimes
from tea_engine.lca import LCAInput, LCAResult, compute_lca

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tea", tags=["TEA Engine"])


@router.post("/compute", response_model=TEAResult)
def compute(
    request: TEAComputeRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> TEAResult:
    """Run techno-economics for a pathway's engineering layer.

    Returns a PROVISIONAL cost basis (model_claim_state='submitted') plus the
    evidence entry the backend should append to the ledger. It does NOT promote
    the result to a verified model_base_case.
    """
    logger.info("tea/compute project=%s pathway=%s user=%s",
                request.project_id, request.pathway_id, user.user_id)
    try:
        return run_tea(request)
    except ValueError as e:        # undefined / scaffold-only process function
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    except KeyError as e:
        # OpenPyTEA raises bare KeyError for inputs it cannot resolve (an
        # unknown category/type pair, a cost_year outside the CEPCI series).
        # These are BAD INPUT, not server faults — they were surfacing as
        # opaque 500s. _validate_equipment catches the common cases first; this
        # is the backstop so no input can produce a 500.
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"OpenPyTEA could not resolve the equipment specification: {e}",
        ) from e
    except NotImplementedError as e:
        raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from e


@router.get("/regime/{fuel_id}")
def regime_for(fuel_id: str, user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    """The regulatory-regime fork for a molecule: certification gate (required vs
    waived claims), GHG method, and subsidy — keyed on the fuel's pathway_class.
    Consumed by the certification-gate evaluator, the GHG engine, and the capital
    layer so all three fork on one source of truth."""
    try:
        return {"regime": regimes.as_dict(regimes.regime_for_fuel(fuel_id)),
                "certification_gate": regimes.certification_gate(fuel_id)}
    except ValueError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e


@router.get("/cepci")
def cepci_series() -> dict:
    """The CEPCI series this engine escalates with (JML, 20 Nov 2026): the history the Gabillon
    forward is calibrated on. Published values plus the years GEX supplied from the same source."""
    from tea_engine.compute.quote_plant import published_cepci
    from tea_engine import cepci_extension as ce
    from tea_engine import escalation
    series = published_cepci()
    return {"index": "CEPCI", "series": [{"year": y, "value": v} for y, v in sorted(series.items())],
            "last_year": max(series), "target_year": escalation.target_year(),
            "gex_supplied_years": list(ce.GEX_SUPPLIED_CEPCI_YEARS),
            "source": "openpytea data/cepci_values.csv (Manchester GCED CEPCI table) + GEX-supplied years",
            "authority": ("This is the series held in THIS process, outside any run -- openpytea's "
                          "shipped table. It is not the authority: GEX's governed history is the "
                          "platform's cost_index_observation (migration 136), which the bridge sends "
                          "with each run as cost_index_history. A run states which it priced with in "
                          "escalation.history.basis (RECORD or ENGINE_SERIES).")}


@router.get("/correlations")
def correlations(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    """The published cost correlations this engine prices with, and their fingerprint."""
    from tea_engine.correlation_set import listing
    return listing()


@router.get("/regimes")
def list_regimes(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
    """All regulatory regimes GEX recognises (RFNBO / advanced biofuel / crop / RCF / low-carbon)."""
    return {pc: regimes.as_dict(r) for pc, r in regimes.REGIMES.items()}


@router.post("/lca/compute", response_model=LCAResult)
def lca_compute(inp: LCAInput, user: AuthenticatedUser = Depends(get_current_user)) -> LCAResult:
    """Compute regime-correct GHG (gCO2e/MJ + saving vs fossil) for a molecule.
    If ghg_method is omitted it is auto-selected from the fuel's pathway_class
    (RFNBO→Annex VI, biofuel→Annex V). Produces the g_co2e_per_mj and ghg_saving
    claims the certification gate checks — regime → LCA method → GHG claim → gate."""
    if not inp.ghg_method:
        inp.ghg_method = regimes.ghg_method_key(regimes.regime_for_fuel(inp.fuel_id).pathway_class)
    try:
        return compute_lca(inp)
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e


@router.post("/certification-gate/{fuel_id}")
def certification_gate_eval(
    fuel_id: str,
    claim_states: dict[str, str],
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    """ENFORCE the regime fork: given the project's {claim_type: state}, decide
    whether the certification gate (G2/G6) is open for this fuel's pathway_class.
    RFNBO checks additionality/temporal/geo/rfnbo_issued; a biofuel checks
    feedstock_sustainability/annex_ix/land_criteria/ghg_saving — each waiving the
    other's claims. Body: {"additionality_passed":"verified", ...}."""
    try:
        return regimes.evaluate_certification_gate(fuel_id, claim_states)
    except ValueError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e


@router.post("/monte-carlo", response_model=TEAMonteCarloResult)
def monte_carlo_route(
    request: TEAMonteCarloRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> TEAMonteCarloResult:
    """LCOP distribution (P5–P95, histogram, P(LCOP ≤ target)) over the SAME inputs as
    /tea/compute. Seeded and reproducible; every varied input carries its provenance.
    Answers attack L — a single LCOP is precise arithmetic, not precise knowledge."""
    logger.info("tea/monte-carlo project=%s n=%s seed=%s user=%s",
                request.project_id, request.num_samples, request.seed, user.user_id)
    try:
        return run_monte_carlo(request)
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    except KeyError as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"OpenPyTEA could not resolve the equipment specification: {e}",
        ) from e
    except NotImplementedError as e:
        raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from e


@router.post("/sensitivity", response_model=TEASensitivityResult)
def sensitivity(
    request: TEAComputeRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> TEASensitivityResult:
    """One-way tornado over the load-bearing economic drivers."""
    logger.info("tea/sensitivity project=%s user=%s", request.project_id, user.user_id)
    try:
        return run_sensitivity(request)
    except ValueError as e:        # undefined / scaffold-only process function
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    except KeyError as e:          # same bad-input class as /compute
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"OpenPyTEA could not resolve the equipment specification: {e}",
        ) from e
    except NotImplementedError as e:
        raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from e


@router.post("/index-band")
def index_band(
    request: TEAComputeRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    """The run's cost-index band from the approved Gabillon CEPCI forward rows (p05 / p95)."""
    logger.info("tea/index-band project=%s user=%s", request.project_id, user.user_id)
    try:
        return run_index_band(request)
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from e
