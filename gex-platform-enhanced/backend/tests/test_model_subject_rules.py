"""One CEPCI dataset, and one model per subject (JML, 9 December 2026).

Two standing rules:

  1. The Gabillon two-factor model is for the CEPCI forward curve calibration and nothing else.
  2. The reduced LBW log-growth model is for each renewable fuel curve and nothing else.

and one data rule: GEX keeps ONE CEPCI historical dataset, the one with published provenance.

NO DATABASE. That is deliberate and it is an assertion in itself: every refusal here reads the
key, the index code or the response, and a refusal that needs a connection is one that gets
skipped wherever there isn't one -- which is exactly how the terms rule came to be enforced in a
single script and unknown to the registry (8 Dec). Each enforcement point below is called with
`conn=None` to prove it never reaches a database to refuse.
"""
from __future__ import annotations

import ast
import pathlib

import pytest

from app.core import index_calibration as ical
from app.core import index_weighting as iw
from app.core import index_window as iwin
from app.core import reference_catalog as rc
from app.core import reference_registry as reg

APP = pathlib.Path(__file__).resolve().parents[1] / "app"
REPO = pathlib.Path(__file__).resolve().parents[2]


# ── the declaration ─────────────────────────────────────────────────────────

def test_there_are_exactly_two_subject_kinds_and_one_model_each():
    assert rc.MODEL_FOR_SUBJECT == {"COST_INDEX": "GABILLON2F", "FUEL_CURVE": "LBW"}
    assert rc.CEPCI_CODE == "CEPCI"
    # Every model the catalogue knows is the model for exactly one subject: a model with no
    # subject could be applied anywhere by default, which is the state the rules ended.
    assert set(rc.MODEL_FOR_SUBJECT.values()) == set(rc.CALIBRATION_MODELS)


@pytest.mark.parametrize("model,kind,code,allowed", [
    ("GABILLON2F", "COST_INDEX", "CEPCI", True),            # rule 1, the one permitted pairing
    ("GABILLON2F", "COST_INDEX", "US_GDPDEF", False),       # a deflator is not a subject
    ("GABILLON2F", "COST_INDEX", "EU_PPI_C28", False),      # a component is not a subject
    ("GABILLON2F", "FUEL_CURVE", "eMeOH", False),           # rule 1: never a fuel
    ("LBW", "FUEL_CURVE", "eMeOH", True),                   # rule 2, the one permitted pairing
    ("LBW", "COST_INDEX", "CEPCI", False),                  # rule 2: never a cost index
    ("GABILLON2F", "COST_INDEX", "cepci", True),            # case is not a decision
])
def test_the_truth_table(model, kind, code, allowed):
    assert rc.model_may_be_applied(model, kind, code) is allowed


def test_an_unknown_model_or_subject_is_refused_not_allowed_by_default():
    assert rc.model_may_be_applied("ARIMA", "COST_INDEX", "CEPCI") is False
    assert rc.model_may_be_applied("GABILLON2F", "WEATHER", "CEPCI") is False
    assert rc.model_for_subject("WEATHER") is None


def test_every_refusal_names_the_rule_and_what_to_use_instead():
    on_deflator = rc.why_model_cannot_be_applied("GABILLON2F", "COST_INDEX", "US_GDPDEF")
    assert "CEPCI" in on_deflator and "US_GDPDEF" in on_deflator
    assert "deflator" in on_deflator          # says what the series IS kept for
    on_index = rc.why_model_cannot_be_applied("LBW", "COST_INDEX", "CEPCI")
    assert "GABILLON2F" in on_index           # names the model that may be applied
    on_fuel = rc.why_model_cannot_be_applied("GABILLON2F", "FUEL_CURVE", "H2")
    assert "LBW" in on_fuel


# ── one declaration, never restated ─────────────────────────────────────────

def _assigns(path: pathlib.Path, name: str) -> bool:
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target] if isinstance(node, ast.AnnAssign) else [])
        if any(isinstance(t, ast.Name) and t.id == name for t in targets):
            return True
    return False


def test_the_rule_is_assigned_in_exactly_one_file():
    """A second assignment is a second rule, and the two diverge the day one is edited."""
    owners = [p for p in APP.rglob("*.py") if _assigns(p, "MODEL_FOR_SUBJECT")]
    assert [p.name for p in owners] == ["reference_catalog.py"]


@pytest.mark.parametrize("module,func", [
    ("backend/app/core/index_window.py", "_refusals"),
    ("backend/app/core/index_calibration.py", "record"),
    ("backend/app/core/reference_registry.py", "_check_index_forward"),
    ("backend/app/core/reference_registry.py", "_check_index_window"),
])
def test_each_enforcement_point_asks_the_declaration(module, func):
    """Matched on the AST, not the text: these modules DISCUSS the rule in their comments, and a
    text search for the predicate's name matches the prose that explains it. The same trap this
    repository's notes warn about, and which a guard of mine fell into on 8 December.
    """
    tree = ast.parse((REPO / module).read_text())
    body = next((n for n in ast.walk(tree)
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == func),
                None)
    assert body is not None, f"{func} not found in {module}"
    called = {n.func.attr if isinstance(n.func, ast.Attribute) else
              n.func.id if isinstance(n.func, ast.Name) else ""
              for n in ast.walk(body) if isinstance(n, ast.Call)}
    assert "model_may_be_applied" in called, (
        f"{module}:{func} does not ask the declaration whether the model applies; a literal "
        f"comparison here is how the rule gets restated and then diverges")


# ── rule 1 enforced: the subject of a Gabillon fit must be the CEPCI ────────

@pytest.mark.parametrize("code", ["US_GDPDEF", "EU_PPI_C28", "DE_CCI_RES", "US_PIDEF_EQUIP"])
def test_a_window_on_an_index_that_is_not_the_cepci_is_refused_with_no_connection(code):
    out = iwin._refusals(None, code, 1990, None)
    assert len(out) == 1 and "CEPCI" in out[0]


def test_the_window_refusal_comes_before_every_other_check():
    """Returned ALONE. Everything below it is about how good a fit of this index would be, and
    that question does not arise for an index this model is not applied to."""
    out = iwin._refusals(None, "US_GDPDEF", 1800, None)      # a year no record holds, too
    assert len(out) == 1 and "CEPCI" in out[0]


@pytest.mark.parametrize("key", ["index_forward_US_GDPDEF_2030", "index_forward_EU_PPI_C28_2030"])
def test_a_forward_row_for_another_index_is_refused_with_no_connection(key):
    with pytest.raises(reg.RegistryError) as e:
        reg._check_index_forward(None, key)
    assert "CEPCI" in str(e.value)


def test_a_window_row_for_another_index_is_refused_with_no_connection():
    with pytest.raises(reg.RegistryError) as e:
        reg._check_index_window(None, {"parameter_key": "index_window_US_GDPDEF"})
    assert "CEPCI" in str(e.value)


def test_the_cepci_keys_are_not_refused_by_this_rule():
    """The guard must not break the family it governs. A CEPCI key falls THROUGH to the checks
    below it, which do need a connection -- so whatever happens next, it is not this refusal.
    Asserted on the refusal's own words, because "it raised" is not the question here.
    """
    for call in (lambda: reg._check_index_forward(None, "index_forward_CEPCI_2030"),
                 lambda: reg._check_index_window(None, {"parameter_key": "index_window_CEPCI"})):
        try:
            call()
        except Exception as exc:                      # a later check, needing the connection
            assert "is not the CEPCI" not in str(exc)


# ── rule 1 enforced: no Gabillon curve on a fuel ────────────────────────────

@pytest.mark.anyio
async def test_a_tea_run_gets_no_gabillon_fuel_curve_and_the_engine_is_never_asked():
    from app.core import tea_market_reference as tmr
    called: list = []

    async def _boom(*a, **k):                                    # pragma: no cover - must not run
        called.append(a)
        raise AssertionError("the PF engine was asked for a Gabillon fuel curve")

    import app.api.v1.routes_pricing_proxy as proxy
    before = proxy._call_pricing
    proxy._call_pricing = _boom
    try:
        out = await tmr.fetch("eMeOH", {"years": [], "currency": "EUR"}, 0.75)
    finally:
        proxy._call_pricing = before
    assert called == []
    assert out["applies"] is False and out["model"] is None
    assert "LBW" in out["reason"] and "no price history" in out["reason"]
    assert out["n_observations"] == 0


def test_the_fuel_reason_says_what_would_give_the_run_a_reference():
    from app.core import tea_market_reference as tmr
    why = tmr._no_curve("eMeOH")
    assert "Record a price series" in why                 # the action, not just the refusal
    assert "n_observations = 0" in why                    # why the old figure was never evidence


# ── rule 2 enforced: no LBW on a cost index ─────────────────────────────────

def test_the_weighting_workbench_is_withdrawn_and_says_why_with_no_connection():
    with pytest.raises(iw.WeightingError) as e:
        iw.preview(None, "CEPCI", method="UNIFORM")
    msg = str(e.value)
    assert "GABILLON2F" in msg                            # names the model for this subject
    assert "no per-year weighting" in msg                 # and why there is no substitute
    assert "recorded and proposed nothing" in msg         # and that nothing on record moved


def test_the_withdrawn_workbench_body_is_kept_not_deleted():
    """Deleting it would make widening the one declaration silently drop a tested
    implementation -- the reason the registry's real-terms checks were kept on 8 December."""
    assert hasattr(iw, "_preview_unreachable_by_rule_2")
    from app.core import tea_market_reference as tmr
    assert hasattr(tmr, "_fetch_gabillon_unreachable_by_rule_1")


def _response(model_code: str) -> dict:
    return {"model_code": model_code, "calibration": {
        "observations": 20, "loglik": 1.0, "params": {}, "standard_errors": {},
        "parameters_on_a_bound": [], "bounds": {}, "fixed": {},
        "series_sha256": "0" * 64, "method": "x"}}


def test_an_lbw_fit_of_a_cost_index_is_not_recorded():
    with pytest.raises(ical.CalibrationError) as e:
        ical.record(None, index_code="CEPCI", response=_response("LBW"),
                    window_first="1963", window_last="2025", produced_keys=["k"],
                    horizon_years=5, last_observed=800.0, actor="t")
    assert "GABILLON2F" in str(e.value)


def test_a_gabillon_fit_of_another_index_is_not_recorded():
    with pytest.raises(ical.CalibrationError) as e:
        ical.record(None, index_code="US_GDPDEF", response=_response("GABILLON2F"),
                    window_first="1963", window_last="2025", produced_keys=["k"],
                    horizon_years=5, last_observed=100.0, actor="t")
    assert "not the CEPCI" in str(e.value)


GABILLON_PARAMS = {"kappa": 1.9, "sigma_S": 0.002, "sigma_L": 0.06, "rho": -0.1, "mu_L": 0.035}
LBW_PARAMS = {"alpha": 1.2, "H1": 0.07, "H2": 0.04}


def test_a_response_that_names_no_model_is_identified_from_its_own_parameters():
    """A rolling deploy still records: a build predating `model_code` is recognised from the
    parameters it reports. That is NOT the same as assuming the subject's declared model, which
    was the first draft and was unsafe -- it could not tell an old Gabillon build from an LBW
    fit that failed to name itself, and would have recorded the second as the first.
    """
    assert rc.model_from_parameters(GABILLON_PARAMS) == "GABILLON2F"
    assert rc.model_from_parameters(LBW_PARAMS) == "LBW"
    # Exact match: a superset or a subset is not a fit of a model this platform declares.
    assert rc.model_from_parameters({"alpha": 1.0, "H1": 0.1}) is None
    assert rc.model_from_parameters(dict(LBW_PARAMS, extra=1)) is None


def test_an_unnamed_lbw_fit_of_a_cost_index_is_still_refused():
    """The gap break 11 found: with `model_code` gone, nothing must fall back to "well, a cost
    index is Gabillon's" and record an LBW fit as a Gabillon one."""
    r = _response("LBW")
    r.pop("model_code")
    r["calibration"]["params"] = dict(LBW_PARAMS)
    with pytest.raises(ical.CalibrationError) as e:
        ical.record(None, index_code="CEPCI", response=r, window_first="1963",
                    window_last="2025", produced_keys=["k"], horizon_years=5,
                    last_observed=800.0, actor="t")
    assert "GABILLON2F" in str(e.value)


def test_an_unnamed_fit_reporting_nothing_recognisable_keeps_the_subjects_model():
    """The other half of the asymmetry. A partial or stub response identifies no model, so it
    asserts nothing to catch, and refusing it would refuse a shape this platform has always
    accepted (`test_calibration_bounds_pg` sends `params = {"kappa": 1.0}`). It is taken to be
    the subject's declared model, as before -- what is NOT allowed is a response whose own
    parameters say it came from the other one."""
    r = _response("GABILLON2F")
    r.pop("model_code")
    r["calibration"]["params"] = {"kappa": 1.0}
    assert rc.model_from_parameters({"kappa": 1.0}) is None
    # Reaches the connection, i.e. it was not refused by the rule.
    with pytest.raises(Exception) as e:
        ical.record(None, index_code="CEPCI", response=r, window_first="1963",
                    window_last="2025", produced_keys=["k"], horizon_years=5,
                    last_observed=800.0, actor="t")
    assert "GABILLON2F" not in str(e.value) and "not the CEPCI" not in str(e.value)


def test_an_unnamed_gabillon_fit_of_another_index_is_refused_on_the_code():
    r = _response("GABILLON2F")
    r.pop("model_code")
    r["calibration"]["params"] = dict(GABILLON_PARAMS)
    with pytest.raises(ical.CalibrationError) as e:
        ical.record(None, index_code="EU_PPI_C28", response=r, window_first="2000",
                    window_last="2026", produced_keys=["k"], horizon_years=5,
                    last_observed=1.0, actor="t")
    assert "not the CEPCI" in str(e.value)


# ── one CEPCI dataset ───────────────────────────────────────────────────────

def test_the_engine_supplies_no_cepci_value_of_its_own():
    """`GEX_SUPPLIED_CEPCI` held 1987 = 324.0 from a republisher while the record holds 323.8
    from Vatavuk 2002: a second dataset, a different provenance, a different number, able to
    price a run that carried no record. A year added back here is a second dataset again."""
    import sys
    sys.path.insert(0, str(REPO))
    from tea_engine.cepci_extension import GEX_SUPPLIED_CEPCI
    assert GEX_SUPPLIED_CEPCI == {}


@pytest.mark.parametrize("gone", [
    "docs/reference/CEPCI_pre_restatement_series.csv",
    "backend/scripts/propose_cepci_forward_20261120.py",
])
def test_the_retired_cepci_datasets_are_gone(gone):
    assert not (REPO / gone).exists()


def test_the_one_dataset_is_the_file_with_published_provenance():
    rows = [l for l in (REPO / "backend/data/reference/cepci_annual.csv").read_text().splitlines()
            if l and not l.startswith("#") and not l.startswith("year")]
    assert len(rows) == 63
    kinds = {l.split(",")[2] for l in rows}
    assert kinds == {"PUBLISHED", "DERIVED"}              # every row states which it is


# ── the shipped rival series cannot price a governed run ────────────────────

def test_a_chain_run_priced_on_the_engines_own_series_is_refused():
    from fastapi import HTTPException

    from app.api.v1 import routes_tea
    with pytest.raises(HTTPException) as e:
        routes_tea._require_the_index_record(
            {"breakdown": {"escalation": {"history": {"basis": "ENGINE_SERIES"}}}})
    assert e.value.status_code == 409
    assert e.value.detail["code"] == "COST_INDEX_RECORD_REQUIRED"
    assert "openpytea" in e.value.detail["reason"]
    assert "DATABASE_URL" in e.value.detail["likely_cause"]


def test_a_chain_run_that_states_no_basis_at_all_is_refused_too():
    """"No record was used" and "which series was used is not established" are different
    claims. Neither is the record, so neither passes, and the refusal says which it met."""
    from fastapi import HTTPException

    from app.api.v1 import routes_tea
    with pytest.raises(HTTPException) as e:
        routes_tea._require_the_index_record({"breakdown": {}})
    assert e.value.detail["basis"] is None
    assert "not established" in e.value.detail["reason"]


def test_a_chain_run_priced_on_the_record_passes():
    from app.api.v1 import routes_tea
    routes_tea._require_the_index_record(
        {"breakdown": {"escalation": {"history": {"basis": "RECORD"}}}})
    assert routes_tea.index_record_basis(
        {"escalation": {"history": {"basis": "RECORD"}}}) == "RECORD"


def test_only_a_chain_run_is_gated():
    """Quote mode, the engine's own tests and an unlinked compute still price with whatever
    series reaches them and still say which. Gating those would refuse runs nothing relies on."""
    src = (REPO / "backend/app/api/v1/routes_tea.py").read_text()
    tree = ast.parse(src)
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "run_compute")
    guard = next((n for n in ast.walk(fn) if isinstance(n, ast.If)
                  and isinstance(n.test, ast.Name) and n.test.id == "link"
                  and any(isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)
                          and getattr(s.value.func, "id", "") == "_require_the_index_record"
                          for s in n.body)), None)
    assert guard is not None, "the gate must sit under `if link:` -- the governed path only"
