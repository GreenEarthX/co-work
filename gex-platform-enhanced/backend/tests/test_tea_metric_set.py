"""TEA results brief B6 (17 Dec 2026): the metric set is assembled, never computed.

No database, no engine. Every row is a stored field with its source, or a stated gap.
"""
import ast
import inspect

import pytest

from app.core import tea_metric_set as ms
from app.core import tea_results

RUN = {"claim_id": "CLM-MBC-x", "lcop": 1.9396, "tea_inputs": {"analysis": {
    "breakdown": {"capital_costs": {"fixed_capital": 5.5e6, "working_capital": 8.25e5},
                  "per_kg": {"capital": 1.2386, "levelized_cost": 1.9396}},
    "sensitivity": {"tornado": [{"parameter": "a"}, {"parameter": "b"}]}}}}
VERSION = {"version_number": 3,
           "inputs": {"tax_rate": 0.25, "debt_tenor_years": 12, "interest_rate": 0.095, "cost_of_equity": 0.1},
           "results": {"npv_unlevered_eur": -2.8e6, "unlevered_irr": 0.0195, "npv_levered_eur": -2.6e6,
                       "levered_irr": -0.0277, "roi_avg_annual": 0.012, "roi_cumulative": 0.24,
                       "roe_avg_annual": -0.041, "equity_payback_years": None, "debt_eur": 4.1e6, "idc_eur": 23275.0,
                       "fci_eur": 5.5e6, "devex_eur": 2e5, "equity_invested_eur": 1.6e6, "grant_eur": 0.0,
                       "total_investment_eur": 5.7e6,
                       "cash_profile": {"payback_discounted_years": 17.4, "payback_undiscounted_years": 14.0,
                                        "peak_requirement": -3.1e6},
                       "debt_metrics": {"dscr_min": 0.21, "dscr_avg": 0.6, "llcr": 0.58, "basis": "Deterministic"},
                       "hurdle": {"cost_of_equity": 0.1}}}


def rows(run=RUN, version=VERSION, note=None):
    return {r["key"]: r for r in ms.build(run, version, note, "USD")["rows"]}


def test_every_group_is_present_and_every_row_is_shown_or_a_stated_gap():
    out = ms.build(RUN, VERSION, None, "USD")
    assert {r["group"] for r in out["rows"]} == set(ms.GROUPS)
    for r in out["rows"]:
        assert r["status"] in (ms.SHOWN, ms.NOT_COMPUTED) and r["source"] is not None
        if r["status"] == ms.NOT_COMPUTED:
            assert r["value"] is None and r["reason"], r["key"]
        else:
            assert r["value"] is not None and r["reason"] is None, r["key"]


def test_values_are_the_stored_fields_unchanged():
    r = rows()
    assert r["lcop"]["value"] == 1.9396 and r["npv_unlevered"]["value"] == -2.8e6
    assert r["roi_avg"]["value"] == 0.012 and r["roe_avg"]["value"] == -0.041
    assert r["dscr_min"]["value"] == 0.21 and r["llcr"]["value"] == 0.58
    assert r["tax_rate"]["value"] == 0.25 and r["peak_requirement"]["value"] == -3.1e6
    assert r["price_npv_zero"]["value"] == r["lcop"]["value"]


def test_sources_name_the_engine_and_the_field():
    r = rows()
    assert "TEA run CLM-MBC-x" == r["lcop"]["source"]
    assert r["npv_unlevered"]["source"] == "Returns version v3 (PF engine)"
    assert r["dscr_min"]["field"] == "debt_metrics.dscr_min"


def test_what_no_engine_computes_says_so_and_is_never_filled():
    r = rows()
    for k in ("depreciation", "tax_by_year", "loss_carry_forward", "price_target_irr", "price_dscr",
              "tornado_irr", "operating_per_kg"):
        assert r[k]["status"] == ms.NOT_COMPUTED and r[k]["reason"], k


def test_a_value_the_version_does_not_hold_is_a_gap_with_a_reason_not_a_zero():
    r = rows()
    assert r["equity_payback"]["status"] == ms.NOT_COMPUTED and r["equity_payback"]["value"] is None


def test_without_a_returns_version_every_version_row_is_a_gap_and_run_rows_still_show():
    r = rows(version=None, note="No returns version cites this run.")
    assert r["lcop"]["status"] == ms.SHOWN and r["fixed_capital"]["status"] == ms.SHOWN
    for k in ("npv_unlevered", "irr_levered", "roe_avg", "dscr_min", "debt", "tax_rate", "peak_requirement"):
        assert r[k]["status"] == ms.NOT_COMPUTED and "returns version" in r[k]["reason"].lower(), k


def test_a_reader_who_is_shown_no_inputs_gets_a_stated_gap_not_a_wrong_reason():
    r = rows(version={**VERSION, "inputs": None})
    assert r["tax_rate"]["status"] == ms.NOT_COMPUTED
    assert "not shown to this reader" in r["tax_rate"]["reason"]


def test_no_verdict_words_in_any_row():
    text = " ".join(str(v) for row in ms.build(RUN, VERSION, None, "USD")["rows"] for v in row.values()).lower()
    for w in ("not viable", "viable", "meets", "fails", "scenario 3"):
        assert w not in text


def test_the_module_does_no_arithmetic_on_figures():
    """The brief: never fill a gap with a calculation. Only the unit relabel f-strings may appear."""
    tree = ast.parse(inspect.getsource(ms))
    ops = [n for n in ast.walk(tree) if isinstance(n, ast.BinOp)]
    assert not ops, [ast.dump(o) for o in ops]


def test_the_results_object_carries_the_set():
    src = inspect.getsource(tea_results.assemble)
    assert '"metric_set"' in src
