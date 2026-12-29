"""Peer position (TEA results brief B5). Synthetic rows only, no database: the cohort rules must hold anywhere."""
import json

import pytest

from app.core import peer_position as pp


def run(i, lcop, fixed=1000.0, tonnes=100.0, ccy="USD", claim=None):
    return {"claim_id": claim or f"CLM-{i}", "lcop": lcop, "nameplate_capacity": tonnes, "nameplate_unit": "t_per_year",
            "tea_inputs": {"analysis": {"breakdown": {"capital_costs": {"fixed_capital": fixed}},
                                        "cost_basis": {"currency": ccy}}}}


def cand(i, lcop, molecule="H2", country="IN", ccy="USD", tonnes=100.0, **kw):
    return {"project": f"p{i}", "molecule": molecule, "country": country,
            "run": run(i, lcop, tonnes=tonnes, ccy=ccy, fixed=1000.0 * i), **kw}


ME = {"project": "me", "molecule": "H2", "country": "IN", "run": run(0, 5.0)}


def test_below_five_is_no_comparison_and_says_so():
    out = pp.compute(ME, [cand(i, 3 + i) for i in range(1, 5)])
    assert out["status"] == "NO_COMPARISON" and out["message"] == "No available comparison." and out["metrics"] == []


def test_five_comparable_projects_give_quartiles_and_a_position():
    out = pp.compute(ME, [cand(i, float(i)) for i in range(1, 6)])   # 1..5
    m = next(x for x in out["metrics"] if x["key"] == "levelized_cost")
    assert (m["p25"], m["p50"], m["p75"]) == (2.0, 3.0, 4.0) and m["n"] == 5
    assert m["position"] == "at or above the 75th percentile"           # 5.0 >= P75
    assert "5 comparable GEX projects" in m["message"]


def test_the_project_itself_never_counts():
    pool = [cand(i, float(i)) for i in range(1, 5)] + [{**cand(9, 1.0), "project": "me"}]
    assert pp.compute(ME, pool)["status"] == "NO_COMPARISON"


def test_other_molecule_and_other_currency_are_not_peers_and_nothing_is_converted():
    pool = [cand(i, float(i)) for i in range(1, 5)] + [cand(7, 9.0, molecule="NH3"), cand(8, 9.0, ccy="EUR")]
    assert pp.compute(ME, pool)["status"] == "NO_COMPARISON"


def test_molecule_spellings_match():
    assert pp._norm("e-Methanol") == pp._norm("E_METHANOL")


def test_region_then_scale_band_narrow_only_while_five_remain():
    pool = ([cand(i, float(i), country="IN", tonnes=100) for i in range(1, 6)]
            + [cand(i, float(i), country="DE", tonnes=100) for i in range(6, 9)])
    out = pp.compute(ME, pool)
    assert out["cohort"]["matched_dimensions"] == ["molecule", "region", "scale band"]
    assert out["n"] == 5
    pool2 = [cand(i, float(i), country="IN" if i < 3 else "DE") for i in range(1, 8)]   # only 2 in region
    out2 = pp.compute(ME, pool2)
    assert out2["cohort"]["matched_dimensions"] == ["molecule"] and out2["n"] == 7


def test_a_peer_far_in_scale_leaves_the_scale_band_but_stays_in_region():
    pool = [cand(i, float(i), tonnes=100) for i in range(1, 5)] + [cand(5, 5.0, tonnes=100000)]
    out = pp.compute(ME, pool)
    assert out["cohort"]["matched_dimensions"] == ["molecule", "region"] and out["n"] == 5


def test_test_fixtures_are_excluded_and_benchmark_only_is_counted_not_listed():
    pool = [cand(i, float(i)) for i in range(1, 5)] + [cand(5, 5.0, test_fixture=True)]
    assert pp.compute(ME, pool)["status"] == "NO_COMPARISON"
    pool = [cand(i, float(i), benchmark_only=(i <= 2)) for i in range(1, 6)]
    out = pp.compute(ME, pool)
    assert out["status"] == "SHOWN" and out["cohort"]["includes_benchmark_only"] == 2


def test_no_peer_identity_or_figure_leaves_the_module():
    pool = [cand(i, 10.0 + i, claim=f"SECRET-CLAIM-{i}") for i in range(1, 6)]
    text = json.dumps(pp.compute(ME, pool), default=str)
    for i in range(1, 6):
        assert f"SECRET-CLAIM-{i}" not in text and f'"p{i}"' not in text
    assert "11.0" not in text.replace("P25 11.00", "")       # a single peer's figure is never listed


def test_snapshot_hash_is_one_way_and_changes_with_the_figures():
    a = pp.compute(ME, [cand(i, float(i)) for i in range(1, 6)])
    b = pp.compute(ME, [cand(i, float(i) + (0.5 if i == 3 else 0)) for i in range(1, 6)])
    assert a["snapshot_hash"].startswith("sha256:") and a["snapshot_hash"] != b["snapshot_hash"]


def test_metrics_the_runs_do_not_carry_are_named_unavailable_never_estimated():
    out = pp.compute(ME, [cand(i, float(i)) for i in range(1, 6)])
    assert {"installed_capital_per_kw", "specific_electricity", "completion_rate", "tie"} <= set(out["metrics_unavailable"])
    assert {m["key"] for m in out["metrics"]} == set(pp.METRICS)


def test_a_run_without_the_metric_is_not_computed_not_zero():
    me = {**ME, "run": {**run(0, 5.0), "nameplate_unit": "kg_per_day"}}
    out = pp.compute(me, [cand(i, float(i)) for i in range(1, 6)])
    m = next(x for x in out["metrics"] if x["key"] == "fixed_capital_per_annual_tonne")
    assert m["status"] == "NOT_COMPUTED" and m["position"] is None


def test_sentences_carry_no_verdict_words():
    out = pp.compute(ME, [cand(i, float(i)) for i in range(1, 6)])
    text = " ".join(m["message"] for m in out["metrics"]).lower()
    for w in ("viable", "meets", "fails", "good", "poor", "competitive", "better", "worse"):
        assert w not in text


def test_the_flag_is_off_by_default_and_the_payload_then_carries_nothing():
    from app.core.config import settings
    assert settings.PEER_POSITION_ENABLED is False
    assert pp.exposure("any", {}, internal=True) is None


def test_percentile_interpolates():
    assert pp.percentile([1.0, 2.0, 3.0, 4.0], .5) == 2.5


def test_no_comparison_branch_leaks_nothing_either():
    out = pp.compute(ME, [cand(i, float(i), claim=f"SECRET-{i}") for i in range(1, 4)])
    text = json.dumps(out, default=str)
    assert out["status"] == "NO_COMPARISON" and "SECRET" not in text and '"p1"' not in text and "peers" not in out


def rv(irr, dscr, status="COMPUTED"):
    return pp.returns_figures({"results": {"unlevered_irr": irr, "debt_metrics": {"dscr_min": dscr, "llcr_status": status}}})


def test_returns_figures_read_as_stored_and_no_debt_means_no_dscr():
    assert rv(0.08, 1.4) == {"unlevered_irr": 0.08, "min_dscr": 1.4}
    assert rv(None, None) == {"unlevered_irr": None, "min_dscr": None}            # never 0
    assert pp.returns_figures({"results": {"unlevered_irr": 0.05}})["min_dscr"] is None
    assert rv(0.05, 1.2, status="NOT_COMPUTED")["min_dscr"] is None
    assert pp.returns_figures(None) == {"unlevered_irr": None, "min_dscr": None}


def test_irr_and_dscr_enter_the_cohort_with_percent_and_ratio_wording():
    pool = [{**cand(i, float(i)), "returns": rv(0.02 * i, 0.5 * i)} for i in range(1, 6)]
    me = {**ME, "returns": rv(0.07, 1.6)}
    out = pp.compute(me, pool)
    irr = next(m for m in out["metrics"] if m["key"] == "unlevered_irr")
    dscr = next(m for m in out["metrics"] if m["key"] == "min_dscr")
    assert (irr["p25"], irr["p50"], irr["p75"]) == (0.04, 0.06, 0.08) and "7.00%" in irr["message"]
    assert irr["position"] == "between the 50th and 75th percentiles"
    assert dscr["p50"] == 1.5 and dscr["position"] == "between the 50th and 75th percentiles" and "1.60" in dscr["message"]
    assert "unlevered_irr" not in out["metrics_unavailable"] and "min_dscr" not in out["metrics_unavailable"]


def test_a_peer_without_debt_counts_for_irr_but_not_for_dscr():
    pool = [{**cand(i, float(i)), "returns": rv(0.02 * i, 0.5 * i if i > 2 else None)} for i in range(1, 6)]
    out = pp.compute({**ME, "returns": rv(0.07, 1.6)}, pool)
    assert next(m for m in out["metrics"] if m["key"] == "unlevered_irr")["n"] == 5
    d = next(m for m in out["metrics"] if m["key"] == "min_dscr")
    assert d["status"] == "NO_COMPARISON" and d["n"] == 3


def test_a_version_in_another_currency_than_its_run_is_not_used():
    run_usd = run(1, 3.0)
    assert pp._same_currency({**rv(0.1, 1.0), "_currency": "EUR"}, run_usd) is None
    assert pp._same_currency({**rv(0.1, 1.0), "_currency": "USD"}, run_usd) == rv(0.1, 1.0)


def test_returns_figures_change_the_snapshot_hash():
    a = pp.compute({**ME, "returns": rv(.07, 1.6)}, [{**cand(i, float(i)), "returns": rv(.02 * i, .5 * i)} for i in range(1, 6)])
    b = pp.compute({**ME, "returns": rv(.07, 1.6)}, [{**cand(i, float(i)), "returns": rv(.02 * i + (.01 if i == 2 else 0), .5 * i)} for i in range(1, 6)])
    assert a["snapshot_hash"] != b["snapshot_hash"]


def test_latest_live_version_skips_withdrawn_even_when_newest():
    rows = [{"claim_id": "A", "published_at": "2026-12-02", "withdrawn": False, "n": 2},
            {"claim_id": "A", "published_at": "2026-12-03", "withdrawn": True, "n": 3},
            {"claim_id": "A", "published_at": "2026-12-01", "withdrawn": False, "n": 1},
            {"claim_id": "B", "published_at": "2026-12-01", "withdrawn": True, "n": 9}]
    got = pp.latest_live(rows)
    assert got["A"]["n"] == 2 and "B" not in got
