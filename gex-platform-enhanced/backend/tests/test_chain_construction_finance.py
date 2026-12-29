"""The chain route that calculates IDC and fees for a financing case and saves them (21 Dec 2026).

No database and no running engine: the route's helpers are replaced, and the engine call runs the real
`construction_finance` in process. What is checked is what the route decides: who may call it, what it
refuses to assume, that it saves a new DRAFT of the same case with CALCULATED uses, and that it never
touches a stated use."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1 import routes_calculation_chain as rc
from app.api.v1 import routes_finance_model as rfm
from app.core import construction_inputs as ci

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "gex_pf_engine" / "backend"))
from pf_engine.core.construction_finance import construction_finance      # noqa: E402

PLAN = {"sources": [
    {"source_id": "S1", "name": "ING", "type": "SENIOR_DEBT", "amount_eur": 300.0, "rate": 0.08, "in_plan": True},
    {"source_id": "S2", "name": "KfW", "type": "DFI_LOAN", "amount_eur": 100.0, "rate": 0.04, "in_plan": True},
    {"source_id": "S3", "name": "EU", "type": "GRANT", "amount_eur": 20.0, "in_plan": True},
    {"source_id": "S4", "name": "Pipeline bank", "type": "SENIOR_DEBT", "amount_eur": 999.0, "rate": 0.5, "in_plan": False}],
    "uses": [{"use_id": "u1", "kind": "DEVELOPMENT", "amount_eur": 60.0, "standing": "STATED"},
             {"use_id": "u2", "kind": "RESERVES", "amount_eur": 15.0, "standing": "STATED", "reason": "6 months"},
             {"use_id": "u3", "kind": "WORKING_CAPITAL", "amount_eur": 5.0, "standing": "STATED"}]}
BASE = {"claim_id": "CLM-1", "capex_eur": 600.0, "cost_basis_hash": "h", "state": "verified",
        "tea_inputs": {"currency": "EUR"}}
TIMELINE = dict(start_year=2027, quarters=12, fid_quarter=4, cod_quarter=10, equity_first_ratio=0.35)
FEES = {"ING": {"upfront_fee": 0.02, "commitment_fee": 0.01}, "KfW": {"upfront_fee": 0.01, "commitment_fee": 0.005}}


def test_the_assembler_takes_construction_development_reserves_debt_and_grants_from_the_case():
    r = ci.assemble(plan=PLAN, base_case=BASE, currency="EUR", timeline=TIMELINE, fees=FEES)
    names = {u["name"]: u for u in r["uses"]}
    assert names["Construction (TEA fixed capital)"]["amount"] == 600.0
    assert (names["Construction (TEA fixed capital)"]["start_quarter"], names["Construction (TEA fixed capital)"]["duration_quarters"]) == (4, 6)
    dev = next(u for u in r["uses"] if u["name"].startswith("DEVELOPMENT"))
    assert (dev["start_quarter"], dev["duration_quarters"], dev["amount"]) == (1, 3, 60.0)
    assert r["dsra"] == 15.0 and r["working_capital"] == 5.0 and r["grant_total"] == 20.0
    assert [t["name"] for t in r["tranches"]] == ["ING", "KfW"], "a pipeline source is outside the case"


@pytest.mark.parametrize("change,code", [
    ({"timeline": {k: v for k, v in TIMELINE.items() if k != "fid_quarter"}}, "TIMELINE_MISSING"),
    ({"base_case": None}, "NO_TEA_RUN"),
    ({"fees": {"ING": {"upfront_fee": 0.02, "commitment_fee": 0.01}}}, "FEES_MISSING"),
    ({"fees": {"ING": {"upfront_fee": 0.02}, "KfW": FEES["KfW"]}}, "FEES_MISSING"),
    ({"timeline": {**TIMELINE, "currency": "USD"}}, "CURRENCY_MISMATCH"),
    ({"timeline": {**TIMELINE, "fid_quarter": 1}}, "NO_PRE_FID_QUARTERS"),
])
def test_the_assembler_refuses_what_it_would_have_to_assume(change, code):
    kw = dict(plan=PLAN, base_case=BASE, currency="EUR", timeline=TIMELINE, fees=FEES) | change
    with pytest.raises(ci.InputsError) as e:
        ci.assemble(**kw)
    assert e.value.code == code


def test_a_missing_rate_a_use_with_no_timing_and_no_debt_are_refused():
    no_rate = {**PLAN, "sources": [{**PLAN["sources"][0], "rate": None}]}
    other = {**PLAN, "uses": PLAN["uses"] + [{"use_id": "x", "kind": "OTHER", "amount_eur": 1.0}]}
    none = {**PLAN, "sources": [PLAN["sources"][2]]}
    for plan, code in ((no_rate, "RATE_MISSING"), (other, "USE_NOT_TIMED"), (none, "NO_DEBT")):
        with pytest.raises(ci.InputsError) as e:
            ci.assemble(plan=plan, base_case=BASE, currency="EUR", timeline=TIMELINE, fees=FEES)
        assert e.value.code == code


def test_merging_replaces_calculated_uses_and_never_touches_stated_ones():
    old = [{"use_id": "CALC-IDC", "kind": "FINANCING_COSTS", "component": "IDC", "amount_eur": 1, "standing": "CALCULATED"}]
    new = [{"use_id": "CALC-IDC", "kind": "FINANCING_COSTS", "component": "IDC", "amount_eur": 9, "standing": "CALCULATED"}]
    m = ci.merged_plan({"sources": PLAN["sources"], "uses": PLAN["uses"] + old}, new)
    assert [u["amount_eur"] for u in m["uses"] if u["standing"] == "CALCULATED"] == [9]
    assert [u for u in m["uses"] if u["standing"] != "CALCULATED"] == PLAN["uses"]


# ── the route ──
def _version(**kw):
    return {"version_id": "v1", "case_id": "c1", "version_number": 1, "status": "ELIGIBLE", "tea_claim_id": "CLM-1",
            "currency": "EUR", "funding_plan": PLAN, "terms": {
                "debt_eur": {"value": 400.0, "source": "term sheet", "verification_status": "ASSUMPTION"},
                "interest_rate": {"value": 0.07, "source": "term sheet", "verification_status": "ASSUMPTION"},
                "debt_tenor_years": {"value": 12, "source": "term sheet", "verification_status": "ASSUMPTION"}}, **kw}


@pytest.fixture
def wired(monkeypatch):
    saved, events, calls = [], [], []
    access = SimpleNamespace(project_id="p1", owner_tenant="t1", user_id="u1", basis="owner")
    monkeypatch.setattr(rc, "_owner", lambda request, project_id, functions, **k: calls.append(functions) or (access, {}))
    monkeypatch.setattr(rc, "_read", lambda table, project, tenant: [_version()])
    monkeypatch.setattr(rc, "_base_case", lambda db, claim, project: BASE)
    monkeypatch.setattr(rc, "_gearing_policy", lambda: None)
    monkeypatch.setattr(rc, "_test_world", lambda t: False)
    monkeypatch.setattr(rc, "_insert", lambda table, tenant, record: saved.append(record) or record)
    monkeypatch.setattr(rc, "_event", lambda *a, **k: events.append(a))

    async def engine(path, method="GET", json_data=None, request=None):
        assert path == "/construction/finance" and method == "POST"
        return construction_finance(**json_data)
    monkeypatch.setattr(rfm, "_call_model", engine)
    return saved, events, calls


def call(**kw):
    body = rc.ConstructionFinanceBody(**{**TIMELINE, "fees": FEES, **kw})
    return asyncio.run(rc.financing_construction_finance("p1", "v1", body, SimpleNamespace(), SimpleNamespace(headers={}), None))


def test_it_saves_a_new_draft_of_the_same_case_with_three_calculated_uses(wired):
    saved, events, _ = wired
    out = call()
    rec = saved[0]
    assert out["saved"] and rec["status"] == "DRAFT" and rec["case_id"] == "c1" and rec["supersedes_version_id"] == "v1"
    calc = [u for u in rec["funding_plan"]["uses"] if u.get("standing") == "CALCULATED"]
    assert [u["component"] for u in calc] == ["IDC", "UPFRONT_FEES", "COMMITMENT_FEES"]
    assert all("inputs " + out["inputs_sha256"] in u["source"] for u in calc)
    assert [u for u in rec["funding_plan"]["uses"] if u.get("standing") != "CALCULATED"] == PLAN["uses"]
    assert rec["funding_plan"]["sources"] == PLAN["sources"]
    assert events and events[0][0] == "financing_case.construction_finance"


def test_a_saved_version_counts_the_calculated_costs_in_its_uses(wired):
    saved, _, _ = wired
    out = call()
    assert saved[0]["uses_total_eur"] == pytest.approx(600 + 60 + 15 + 5 + out["totals"]["financing_costs"], abs=0.02)


def test_only_the_owners_finance_function_may_call_it(wired):
    _, _, calls = wired
    call()
    assert calls[0] == rc.fp.FINANCIAL_PLAN_FUNCTIONS


def test_save_false_writes_nothing(wired):
    saved, events, _ = wired
    out = call(save=False)
    assert out["saved"] is False and out["totals"]["idc"] > 0 and not saved and not events


def test_an_assumed_fee_is_refused_and_nothing_is_saved(wired):
    saved, _, _ = wired
    with pytest.raises(HTTPException) as e:
        call(fees={"ING": {"upfront_fee": 0.02, "commitment_fee": 0.01}})
    assert e.value.status_code == 422 and e.value.detail["code"] == "FEES_MISSING" and not saved


def test_a_version_that_is_not_the_latest_of_its_case_is_refused(wired, monkeypatch):
    monkeypatch.setattr(rc, "_read", lambda *a: [_version(), _version(version_id="v2", version_number=2)])
    with pytest.raises(HTTPException) as e:
        call()
    assert e.value.detail["code"] == "NOT_THE_LATEST"


def test_running_it_twice_replaces_rather_than_doubles(wired, monkeypatch):
    saved, _, _ = wired
    call()
    monkeypatch.setattr(rc, "_read", lambda *a: [_version(funding_plan=saved[0]["funding_plan"])])
    call()
    uses = saved[1]["funding_plan"]["uses"]
    assert sum(1 for u in uses if u.get("standing") == "CALCULATED") == 3
    assert not [l for l in saved[1]["limitations"] if l["code"] == "FINANCING_COSTS_TWICE"]


def test_every_missing_timeline_figure_is_named_in_one_refusal(wired):
    """A blank form must come back in words (the screen showed a bare '422' when FastAPI refused first)."""
    body = rc.ConstructionFinanceBody()                                   # nothing stated at all
    with pytest.raises(HTTPException) as e:
        asyncio.run(rc.financing_construction_finance("p1", "v1", body, SimpleNamespace(), SimpleNamespace(headers={}), None))
    d = e.value.detail
    assert e.value.status_code == 422 and d["code"] == "TIMELINE_MISSING"
    for k in ("start_year", "quarters", "fid_quarter", "cod_quarter", "equity_first_ratio"):
        assert k in d["message"]


def test_an_unmodified_download_reads_as_no_change_and_cannot_delete_the_calculated_costs():
    """The template drops CALCULATED rows on upload, so the saved plan must be compared without them: otherwise
    re-uploading a file nobody edited would be a committable change that removes the IDC and fees."""
    calc = [{"use_id": "CALC-IDC", "kind": "FINANCING_COSTS", "component": "IDC", "amount_eur": 9, "standing": "CALCULATED"}]
    saved = {"sources": PLAN["sources"], "uses": PLAN["uses"] + calc}
    from_workbook = {"sources": PLAN["sources"], "uses": PLAN["uses"]}                # what the parser returns
    assert rc._plan_key(saved) == from_workbook
    edited = {"sources": PLAN["sources"], "uses": PLAN["uses"][:-1]}
    assert rc._plan_key(saved) != edited                                            # a real edit still differs
