"""The TEA results screen's one object (core/tea_results.py; India demo v4 Phase 2, JML 29 Nov 2026). Offline.

It assembles stored records and computes no figure. D3: the result is stated against the owner's rate as facts,
never a verdict. D1: a version in another currency than the run is not shown.
"""
from __future__ import annotations

import pytest

from app.core import tea_results as tr
from currency_guard import amounts_without_currency

RUN = {"claim_id": "CLM-1", "lcop": 15.1157, "capex_eur": 21.8e6, "run_by": "eng", "review_conditions": ["check X"],
       "tea_inputs": {"analysis": {"cost_basis": {"currency": "USD"},
                                   "breakdown": {"project_lifetime": 20, "per_kg": {"levelized_cost": 15.1157}}},
                      "feedstock_balance": [{"status": "UNKNOWN_MOLECULE"}],
                      "defaults_used": [{"name": "openpytea.working_capital", "value": 0.15}]}}
CB = {"version_number": 1, "molecule": "H2", "configuration": {
    "currency": "USD", "target_market_price_eur_t": 5947.0,
    "own_lines": [{"line_ref": "H2-03", "kind": "AGGREGATE", "estimate_class": 5, "installed_cost_eur": 5.5e6,
                   "source": "pack: SCREENING_ALLOWANCE_NOT_QUOTATION; USD 5,500,000"},
                  {"line_ref": "Q-1", "kind": "QUOTE", "installed_cost_eur": 1e6, "source": "vendor"}]}}


def _version(**res):
    return {"identity": {"case_name": "Base case", "version_number": 1}, "currency": "USD",
            "results": {"npv_unlevered_eur": -27.1e6, "unlevered_irr": None,
                        "evaluation_rate": {"rate": 0.10, "basis": "STATED"},
                        "cash_profile": {"payback_discounted_years": None, "periods": [0]}, **res}}


def _assemble(version=None, contracts=(), cb=CB, note=None):
    return tr.assemble(project={"project_id": "p", "project_name": "P"}, access="OWNER", run=RUN, cost_basis=cb,
                       version=version, version_note=note, basis=None, segments=[], transfer=None,
                       contracts=list(contracts) if contracts is not None else None, people={})


def test_the_statement_is_facts_against_the_owners_rate_never_a_verdict():
    out = _assemble(_version(), contracts=[{"kind": "offtake", "contract_ref": "C-1", "verification_state": "UNVERIFIED"}])
    s = out["statement"]
    assert "15.12 USD/kg" in s and "contract price of 5.95" in s
    assert "owner's stated rate of 10.0 %" in s and "-27.10 M USD" in s
    assert "IRR is not defined" in s and "not recovered within the 20-year life" in s
    for verdict in ("meets", "does not meet", "hurdle test", "fails", "passes"):
        assert verdict not in s.lower()
    assert out["rate"] == {"value": 0.10, "basis": "STATED"} and out["currency"] == "USD"


def test_a_version_published_before_the_cash_profile_says_recovery_is_not_computed():
    s = _assemble(_version(cash_profile=None))["statement"]
    assert "not computed for this version" in s and "not recovered" not in s


def test_a_version_in_another_currency_is_not_shown():
    v = {**_version(), "currency": "EUR"}
    out = _assemble(v)
    assert out["version"] is None and "GEX converts nothing" in out["version_note"]
    assert "not computed for it" in out["statement"]


def test_each_cost_line_says_how_firm_it_is_from_its_own_record():
    lines = {l["line_ref"]: l["status_label"] for l in _assemble()["cost_basis"]["lines"]}
    assert lines == {"H2-03": "Screening allowance, not a quotation", "Q-1": "Vendor quotation"}


@pytest.mark.parametrize("contracts, status", [
    ([], "UNCONTRACTED"),
    ([{"kind": "offtake", "contract_ref": "C-1", "verification_state": "UNVERIFIED"}], "CONTRACTED_ILLUSTRATIVE"),
    ([{"kind": "trade", "trade_status": "confirmed", "contract_ref": "T-1"}], "CONTRACTED"),
    (None, "WITHHELD"),
])
def test_the_revenue_standing_comes_from_the_contract_record(contracts, status):
    out = _assemble(contracts=contracts)
    assert out["revenue_standing"]["status"] == status
    if status == "UNCONTRACTED":
        assert out["reference_price"]["kind"] == "target price"


def test_what_no_engine_computes_is_listed_and_open_items_come_from_the_records():
    out = _assemble(_version())
    assert set(out["not_computed"]) == {"shared_infrastructure_allocation", "contracted_revenue_split",
                                        "consolidated_levelised_cost", "one_way_curves",
                                        # R7, 7 Dec 2026: the levered return at the top of the cost-index
                                        # band is not computed, and the screen says so rather than leaving
                                        # a reader to assume the published equity figures hold there.
                                        "levered_return_at_the_index_band"}
    kinds = [o["kind"] for o in out["open_items"]]
    assert kinds == ["TEA", "REVIEW", "DEFAULTS"]


def test_the_object_names_the_currency_of_every_amount():
    assert amounts_without_currency(_assemble(_version())) == []
