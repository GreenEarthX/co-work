"""Calculated financing costs in Sources and Uses (21 Dec 2026). Pure: no database, no engine."""
import sys
from pathlib import Path

import pytest

from app.core import funding as fd

ENGINE = Path(__file__).resolve().parents[3] / "gex_pf_engine" / "backend"
sys.path.insert(0, str(ENGINE))
from pf_engine.core.construction_finance import construction_finance      # noqa: E402

RUN = construction_finance(
    quarters=12, fid_quarter=4, cod_quarter=10, currency="EUR",
    uses=[{"name": "plant", "amount": 600.0, "start_quarter": 4, "duration_quarters": 6}],
    tranches=[{"name": "senior", "commitment": 300.0, "rate": 0.08, "upfront_fee": 0.02, "commitment_fee": 0.01}],
    grant_total=0.0, equity_first_ratio=0.35)
BASE = {"claim_id": "CLM-1", "capex_eur": 600.0, "tea_inputs": {"currency": "EUR"}}
STATED = [{"use_id": "u1", "kind": "DEVELOPMENT", "amount_eur": 10, "standing": "STATED"},
          {"use_id": "u2", "kind": "RESERVES", "amount_eur": 5, "standing": "STATED", "reason": "6 months"},
          {"use_id": "u3", "kind": "WORKING_CAPITAL", "amount_eur": 3, "standing": "STATED"}]


def plan(*extra):
    return {"sources": [], "uses": [*STATED, *extra]}


def rec(p):
    return fd.reconcile(p, base_case=BASE, terms={})


def test_the_engine_result_becomes_three_calculated_uses():
    uses = fd.financing_uses_from_engine(RUN, as_of="2026-12-21", source="engine run X")
    assert [u["component"] for u in uses] == ["IDC", "UPFRONT_FEES", "COMMITMENT_FEES"]
    assert all(u["standing"] == "CALCULATED" and u["kind"] == "FINANCING_COSTS" for u in uses)
    assert sum(u["amount_eur"] for u in uses) == pytest.approx(RUN["totals"]["financing_costs"], abs=0.01)


def test_they_count_in_total_uses_and_are_labelled_calculated_without_a_reason():
    uses = fd.financing_uses_from_engine(RUN, as_of="2026-12-21", source="run X")
    r = rec(plan(*uses))
    fin = [u for u in r["uses"] if u["kind"] == "FINANCING_COSTS"]
    assert {u["origin"] for u in fin} == {"CALCULATED"}
    assert r["total_uses_eur"] == pytest.approx(600 + 10 + 5 + 3 + RUN["totals"]["financing_costs"], abs=0.01)
    assert "FINANCING_COSTS_UNEXPLAINED" not in {l["code"] for l in r["limitations"]}
    assert "FINANCING_COSTS" not in r["unknown_uses"]


def test_a_stated_figure_without_a_reason_is_still_flagged():
    r = rec(plan({"use_id": "s", "kind": "FINANCING_COSTS", "component": "IDC", "amount_eur": 20, "standing": "STATED"}))
    assert "FINANCING_COSTS_UNEXPLAINED" in {l["code"] for l in r["limitations"]}


def test_stating_what_the_engine_calculates_counts_twice_and_is_refused():
    uses = fd.financing_uses_from_engine(RUN, as_of="2026-12-21", source="run X")
    r = rec(plan(*uses, {"use_id": "s", "kind": "FINANCING_COSTS", "component": "IDC", "amount_eur": 20,
                         "standing": "STATED", "reason": "estimate"}))
    assert "FINANCING_COSTS_TWICE" in {l["code"] for l in r["limitations"]}


def test_a_stated_hedging_cost_beside_calculated_ones_is_fine():
    uses = fd.financing_uses_from_engine(RUN, as_of="2026-12-21", source="run X")
    r = rec(plan(*uses, {"use_id": "h", "kind": "FINANCING_COSTS", "component": "HEDGING", "amount_eur": 4,
                         "standing": "STATED", "reason": "swap quote"}))
    assert "FINANCING_COSTS_TWICE" not in {l["code"] for l in r["limitations"]}


def test_a_result_in_another_currency_is_flagged_not_converted():
    usd = {**RUN, "currency": "USD"}
    r = rec(plan(*fd.financing_uses_from_engine(usd, as_of="2026-12-21", source="run X")))
    assert "FINANCING_CURRENCY_MISMATCH" in {l["code"] for l in r["limitations"]}


def test_an_unbalanced_engine_result_is_not_a_plan_input():
    with pytest.raises(ValueError):
        fd.financing_uses_from_engine({**RUN, "check": 3.0}, as_of="x", source="y")


# ── the workbook round trip ──
def _use_row(**kw):
    return {"use_id": "", "kind": "DEVELOPMENT", "component": "", "amount_eur": 10, "standing": "MANAGEMENT_ASSUMPTION",
            "reason": "", "source": "board paper", "as_of": "", **kw}


def test_a_calculated_row_in_a_downloaded_template_is_dropped_not_blocking_on_upload():
    """The template is pre-filled from the saved plan, which holds CALCULATED uses; uploading it back must not
    be blocked by a standing a workbook is not allowed to state."""
    from app.core import cost_workbook as cw
    from app.core import finance_workbook as fw
    calc = fd.financing_uses_from_engine(RUN, as_of="2026-12-21", source="run X")[0]
    rep = cw._Report()
    out = fw._read_uses([(5, _use_row()), (6, {**_use_row(), **{k: calc[k] for k in ("use_id", "kind", "component", "amount_eur", "standing", "source")}})], rep)
    assert [u["kind"] for u in out] == ["DEVELOPMENT"]
    assert not [r for r in rep.rows if r["blocking"]]
    assert any(r["status"] == "CONVERTED" and "Calculate interest during construction" in r["detail"] for r in rep.rows)


def test_a_person_cannot_state_a_standing_the_workbook_does_not_allow():
    from app.core import cost_workbook as cw
    from app.core import finance_workbook as fw
    rep = cw._Report()
    assert fw._read_uses([(5, _use_row(standing="MADE_UP"))], rep) == []
    assert any(r["blocking"] for r in rep.rows)


# ── the inputs are stored; the two IDC views are stated side by side ──
def test_the_inputs_are_stored_on_each_calculated_use_so_the_figure_can_be_reproduced():
    inputs = {"quarters": 12, "fid_quarter": 4, "tranches": [{"name": "senior", "rate": 0.08}]}
    uses = fd.financing_uses_from_engine(RUN, as_of="2026-12-21", source="run X", inputs=inputs)
    assert all(u["calculation"]["inputs"] == inputs for u in uses)
    assert uses[0]["calculation"]["balances_at_cod"] == RUN["balances_at_cod"]
    assert "calculation" not in fd.financing_uses_from_engine(RUN, as_of="x", source="y")[0]      # none stated, none invented


def test_the_idc_reference_is_the_plans_idc_calculated_or_typed():
    from app.core import calculation_chain as cc
    calc = fd.financing_uses_from_engine(RUN, as_of="d", source="s")[0]
    assert cc.idc_reference({"funding_plan": {"uses": [calc]}}) == {"amount": calc["amount_eur"], "standing": "CALCULATED", "source": "s"}
    typed = {"kind": "FINANCING_COSTS", "component": "IDC", "amount_eur": 14.0, "source": "lender model"}
    assert cc.idc_reference({"funding_plan": {"uses": [typed]}})["standing"] == "STATED"
    assert cc.idc_reference({"funding_plan": {"uses": [{"kind": "RESERVES", "amount_eur": 1}]}}) is None
    assert cc.idc_reference({}) is None


def test_the_idc_check_states_both_figures_and_the_authority_and_never_passes_or_fails():
    from app.core import calculation_chain as cc
    chk = cc.idc_check({"amount": 10.0, "standing": "CALCULATED", "source": "s"}, {"idc_eur": 12.0}, "USD")
    assert chk["result"] == "REPORTED" and chk["difference"] == 2.0 and chk["unit"] == "USD" and chk["difference_pct"] == 0.2
    assert "capitalised" in chk["detail"] and "paid by equity" in chk["detail"] and "authority for what must be funded" in chk["detail"]
    none = cc.idc_check({"amount": 10.0, "standing": "STATED", "source": None}, {"idc_eur": None}, "USD")
    assert "difference" not in none and "screening case" in none["detail"]


def test_publishing_adds_the_idc_check_to_the_stored_chain(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app.api.v1 import routes_returns_cases as rcs
    from app.api.v1 import routes_finance_model as rfm
    seen = {}

    async def engine(path, method="GET", json_data=None, request=None):
        return {"returns": {"idc_eur": 12.0, "npv_unlevered_eur": 1.0}}

    async def current(project_id):
        return None, None, {"state": "ok"}
    monkeypatch.setattr(rfm, "_call_model", engine)
    import app.core.readiness as readiness
    monkeypatch.setattr(readiness, "current", current)
    monkeypatch.setattr(rcs, "_versions", lambda *a: [])
    monkeypatch.setattr(rcs, "_insert", lambda tenant, record: seen.setdefault("record", record) or record)
    monkeypatch.setattr(rcs.rc, "new_version", lambda **kw: seen.setdefault("input_versions", kw["input_versions"]) and {"version_id": "v", "case_id": "c", "version_number": 1, "content_sha256": "h"})
    monkeypatch.setattr(rcs.rc, "disclose", lambda r, full=False: {"version_id": r["version_id"]})

    async def review(stored, tenant):
        return {}
    monkeypatch.setattr(rcs, "_review", review)
    access = SimpleNamespace(project_id="p", owner_tenant="t", user_id="u")
    body = rcs.PublishRequest(case_name="Base", scenario="BASE", inputs={"fci_eur": 1.0}, tea_case={}, assumptions=[])
    chain = {"checks": [], "currency": "USD", "idc_reference": {"amount": 10.0, "standing": "CALCULATED", "source": "s"}}
    asyncio.run(rcs.publish_version(access, {}, SimpleNamespace(headers={}), body, chain=chain))
    checks = seen["input_versions"]["chain"]["checks"]
    assert [c["check"] for c in checks] == ["Interest during construction: Sources and Uses vs returns engine"]
    assert checks[0]["difference"] == 2.0
