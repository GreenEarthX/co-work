"""The UNLEVERED return at the top of the cost index's band (GEX R7, 7 Dec 2026).

What these tests are for. `funding.index_exposure` already prices the FUNDING decision at the top
of the band; the RETURN was still published at the expected capital alone, so a committee read a
plan that was short against an NPV that assumed it never happened. This is the other half, and it
is unlevered ONLY: project flows carry no financing, so a capital figure alone determines them,
while every levered figure would need the overrun's funding decided first.

Three things here are load-bearing and none of them shows up in a figure, which is why each has
its own test:

  * the BASE case must be untouched -- a sensitivity that moves the published figure is not a
    sensitivity;
  * the discount rate must NOT move with the capital. Under a derived rate the project hurdle is a
    WACC over the case's own equity, so a higher FCI raises the equity and moves the rate: the
    figure would then differ from the base for two reasons at once and the comparison would be
    worthless. `_fixed_hurdle` is what prevents it;
  * no levered figure may leak into the block, by any name.
"""
import math

import pytest

from pf_engine.core.returns import (INDEX_BAND_WITHHELD, compute_returns, index_band_case)

BASE = dict(fci_eur=300_000_000.0, operating_years=20, revenue_y1_eur=90_000_000.0,
            opex_y1_eur=40_000_000.0, tax_rate=0.25, depreciation_years=15,
            construction_schedule_eur=[90_000_000.0, 150_000_000.0, 60_000_000.0],
            debt_eur=180_000_000.0, interest_rate=0.06, debt_tenor_years=15,
            cost_of_equity=0.12, currency="USD", discount_rate=0.10)
HIGH = 306_180_000.0          # +2.06%, the measured North Sea figure


def band(**over):
    high = over.pop("index_high_fci", HIGH)
    return compute_returns(**{**BASE, **over}, index_high_fci=high)["index_band_case"]


def test_no_band_is_computed_unless_the_caller_states_one():
    assert "index_band_case" not in compute_returns(**BASE)


def test_the_published_figures_are_untouched_by_the_band_case():
    a, b = compute_returns(**BASE), compute_returns(**BASE, index_high_fci=HIGH)
    for k in ("fci_eur", "unlevered_irr", "levered_irr", "npv_unlevered_eur", "npv_levered_eur",
              "payback_years", "equity_payback_years", "equity_at_fid_eur", "idc_eur",
              "equity_invested_eur", "hurdle", "debt_metrics", "schedule", "flows", "downside"):
        assert a[k] == b[k], k
    # The provenance digest is of the inputs that produced the base figures, and those are the same.
    assert a["provenance"]["inputs_sha256"] == b["provenance"]["inputs_sha256"]


def test_the_capital_is_the_caller_s_figure_and_the_schedule_scales_with_it():
    ib = band()
    assert ib["applies"] is True
    assert ib["construction_expected"] == 300_000_000.0
    assert ib["construction_at_index_high"] == HIGH
    assert ib["fci_applied"] == pytest.approx(HIGH)        # the engine priced that capital, not a factor
    assert ib["increase"] == pytest.approx(6_180_000.0)
    assert ib["increase_pct"] == pytest.approx(0.0206)


def test_a_higher_capital_lowers_the_unlevered_return_and_the_deltas_reconcile():
    a, ib = compute_returns(**BASE), band()
    assert ib["npv_unlevered_eur"] < a["npv_unlevered_eur"]
    assert ib["unlevered_irr"] < a["unlevered_irr"]
    # The deltas must be what the two figures imply: a block whose delta disagrees with its own
    # figures is wrong whichever side is wrong.
    assert ib["delta_npv_unlevered"] == pytest.approx(ib["npv_unlevered_eur"] - a["npv_unlevered_eur"])
    assert ib["delta_unlevered_irr_bps"] == pytest.approx(
        round((ib["unlevered_irr"] - a["unlevered_irr"]) * 10_000, 1))
    assert ib["delta_unlevered_irr_bps"] < 0


def test_the_rate_does_not_move_with_the_capital_under_a_stated_rate():
    a, ib = compute_returns(**BASE), band()
    assert ib["evaluation_rate"]["basis"] == "STATED"
    assert ib["evaluation_rate"]["rate"] == a["evaluation_rate"]["rate"] == 0.10


def test_the_rate_does_not_move_with_the_capital_under_a_DERIVED_rate():
    """The one that would go wrong silently, and did: the first version of this block copied the BASE
    case's `evaluation_rate` into its output, so removing `_fixed_hurdle` left every test green --
    the label stayed right while the figure beside it was discounted at another rate.

    No rate stated: the project hurdle is a WACC over this case's own equity, and a higher FCI raises
    the equity. So the assertion has to be on the FIGURE, not on the label."""
    inputs = {k: v for k, v in BASE.items() if k != "discount_rate"}
    a = compute_returns(**inputs)
    ib = compute_returns(**inputs, index_high_fci=HIGH)["index_band_case"]
    base_rate = a["evaluation_rate"]["rate"]
    assert a["evaluation_rate"]["basis"] == "DERIVED"
    assert ib["evaluation_rate"]["rate"] == base_rate

    # The rate WOULD have moved: price the same capital with the hurdle left free.
    scaled = {**inputs, "fci_eur": HIGH,
              "construction_schedule_eur": [c * HIGH / 300_000_000.0
                                            for c in BASE["construction_schedule_eur"]]}
    drifted = compute_returns(**scaled)
    assert drifted["evaluation_rate"]["rate"] != base_rate

    # And the block's NPV is the one at the BASE rate, not the drifted one. This is the assertion the
    # label-only version was missing: the two differ by millions.
    fixed = compute_returns(**scaled, _fixed_hurdle=a["hurdle"])
    assert ib["npv_unlevered_eur"] == pytest.approx(fixed["npv_unlevered_eur"])
    assert ib["npv_unlevered_eur"] != pytest.approx(drifted["npv_unlevered_eur"])


def test_the_block_reports_the_rate_its_own_re_run_used():
    """Not the base case's copied across. A rate label beside a figure discounted at another rate is
    worse than no label: a reader cannot tell, and every arithmetic check still passes."""
    inputs = {k: v for k, v in BASE.items() if k != "discount_rate"}
    full = compute_returns(**inputs, index_high_fci=HIGH)
    ib = full["index_band_case"]
    scaled = {**inputs, "fci_eur": HIGH,
              "construction_schedule_eur": [c * HIGH / 300_000_000.0
                                            for c in BASE["construction_schedule_eur"]]}
    at_base = compute_returns(**scaled, _fixed_hurdle=full["hurdle"])
    assert ib["evaluation_rate"] == at_base["evaluation_rate"]


def test_the_construction_schedule_is_scaled_so_the_re_run_still_reconciles():
    """The engine refuses a schedule that does not total the FCI within 0.5%, so raising the capital
    without scaling the schedule is a hard failure -- but it would surface as an unrelated 422. Pin
    the shares instead: each year carries the same proportion of the higher capital."""
    full = compute_returns(**BASE, index_high_fci=HIGH)
    ib = full["index_band_case"]
    assert ib["fci_applied"] == pytest.approx(HIGH)
    shares = [c / sum(BASE["construction_schedule_eur"]) for c in BASE["construction_schedule_eur"]]
    # Re-run the same shock the block ran and read its own construction rows.
    scaled = compute_returns(**{**BASE, "fci_eur": HIGH,
                                "construction_schedule_eur": [c * HIGH / 300_000_000.0
                                                              for c in BASE["construction_schedule_eur"]]},
                             _fixed_hurdle=full["hurdle"])
    assert scaled["reconciliation"]["difference_eur"] == pytest.approx(0.0, abs=1.0)
    rows = [r["capex"] for r in scaled["construction"] if r["capex"]]
    assert [r / HIGH for r in rows] == pytest.approx(shares)


def test_not_one_levered_figure_appears_in_the_block():
    ib = band()
    leaked = [k for k in ib if "lever" in k.lower() and "unlever" not in k.lower()]
    assert leaked == [], leaked
    for name in ("equity_at_fid_eur", "equity_invested_eur", "idc_eur", "debt_metrics", "dscr_min",
                 "hurdle", "hurdle_test", "equity_payback_years", "roe_avg_annual"):
        assert name not in ib, name


def test_the_withheld_figures_are_named_with_the_reason_and_not_merely_absent():
    """A missing figure reads as "nothing to report". A named one reads as "nobody has decided"."""
    w = band()["withheld"]
    assert "levered_irr" in w["figures"] and "npv_levered_eur" in w["figures"]
    assert "equity_payback_years" in w["figures"] and "dscr_min" in w["figures"]
    assert "funding" in w["reason"].lower()
    assert "equity" in w["reason"].lower()        # the assumption that is NOT made, said out loud
    assert w is INDEX_BAND_WITHHELD or w == INDEX_BAND_WITHHELD


def test_a_band_top_equal_to_the_base_moves_nothing_and_says_why():
    ib = band(index_high_fci=300_000_000.0)
    assert ib["applies"] is True and ib["moves_nothing"] is True
    assert ib["increase"] == 0.0 and ib["delta_npv_unlevered"] == 0.0
    assert "must state it" in ib["reason"]        # an unstated price year looks exactly like this
    assert ib["npv_unlevered_eur"] == compute_returns(**BASE)["npv_unlevered_eur"]


def test_a_band_top_below_the_base_is_refused_by_name():
    with pytest.raises(ValueError, match="never below its base"):
        compute_returns(**BASE, index_high_fci=290_000_000.0)


def test_the_basis_says_what_was_swapped_and_what_the_schedule_assumption_is():
    ib = band()
    assert "unchanged" in ib["basis"] and "BASE case's rate" in ib["basis"]
    assert "scaled in proportion" in ib["schedule_basis"]
    assert ib["currency"] == "USD"


def test_the_screening_case_works_too_with_no_construction_schedule():
    inputs = {k: v for k, v in BASE.items() if k != "construction_schedule_eur"}
    ib = compute_returns(**inputs, index_high_fci=HIGH)["index_band_case"]
    assert ib["applies"] is True and ib["fci_applied"] == pytest.approx(HIGH)


def test_the_band_case_does_not_recurse_or_carry_a_shock_set():
    """`index_high_fci` must not reach the re-run, or each shock row would price a band of its
    own, once per row, for nothing -- and a band case inside a band case is meaningless."""
    ib = band()
    assert "index_band_case" not in ib and "downside" not in ib and "screening_case" not in ib


def test_the_provenance_check_names_the_capital_and_says_the_levered_side_is_withheld():
    full = compute_returns(**BASE, index_high_fci=HIGH)
    row = next(c for c in full["provenance"]["validation_checks"]
               if c["check"] == "cost-index band carried into the unlevered return")
    assert row["outcome"] == "PASS"
    assert "306,180,000" in row["detail"] and "withheld" in row["detail"]
    plain = next(c for c in compute_returns(**BASE)["provenance"]["validation_checks"]
                 if c["check"] == "cost-index band carried into the unlevered return")
    assert plain["outcome"] == "NOT_APPLICABLE"


def test_the_unlevered_figures_do_not_depend_on_the_debt_which_is_why_this_half_is_honest():
    """The claim the whole design rests on, checked rather than asserted: unlevered flows carry no
    financing, so the band case needs no funding assumption. Change the debt and the unlevered
    figures at the band's top are identical."""
    a = band()
    b = band(debt_eur=60_000_000.0, debt_tenor_years=10)
    assert a["npv_unlevered_eur"] == pytest.approx(b["npv_unlevered_eur"])
    assert a["unlevered_irr"] == pytest.approx(b["unlevered_irr"])
    assert a["payback_years"] == pytest.approx(b["payback_years"])


def test_the_route_accepts_the_field(service_client):
    r = service_client.post("/api/v1/model/returns/calculate",
                            json={**BASE, "index_high_fci": HIGH})
    assert r.status_code == 200, r.text
    ib = r.json()["returns"]["index_band_case"]
    assert ib["applies"] is True and math.isclose(ib["fci_applied"], HIGH, rel_tol=1e-9)
    bad = service_client.post("/api/v1/model/returns/calculate",
                              json={**BASE, "index_high_fci": 1.0})
    assert bad.status_code == 422 and "never below its base" in bad.text


def test_the_rate_consistency_guard_is_a_unit_and_is_tested_as_one():
    """With `_fixed_hurdle` in place the two rates are equal by construction, so this guard can never
    fire on the live path and no behavioural test can reach it -- exactly the shape of a line that
    quietly stops working. It is called directly instead, with a base case claiming a rate the re-run
    did not use: a figure discounted at one rate and labelled with another is the defect it exists to
    make impossible, and a silent pass would be worse than a crash.
    """
    full = compute_returns(**BASE)
    lying = {**full, "evaluation_rate": {**full["evaluation_rate"], "rate": 0.42}}
    with pytest.raises(ValueError, match="differ for two reasons at once"):
        index_band_case(full["provenance"]["inputs"], full["hurdle"], lying, HIGH)
    # and with an honest base it answers, at that base's rate
    ib = index_band_case(full["provenance"]["inputs"], full["hurdle"], full, HIGH)
    assert ib["evaluation_rate"]["rate"] == full["evaluation_rate"]["rate"] == 0.10
