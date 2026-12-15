"""
The cost index's band reaches the funding decision (R7, 4 Dec 2026).
===================================================================================================
`run_index_band` in the TEA engine has priced the 5% and 95% cases since 20 Nov 2026, and the TEA
run report has shown them. Nothing carried them into `funding.reconcile`, so a plan exactly funded
at the EXPECTED capital reported a remaining need of zero — which is the decision R7 says is the
one that matters.

Pure unit tests: `index_exposure` takes the base-case dict and numbers, and touches no database.
"""
from __future__ import annotations

from app.core import funding

FCI = 273_017_360.0
HIGH = 278_635_280.0


def base_case(*, applies=True, base=FCI, high=HIGH, reason=None, not_covered=("power",),
              error=None, band=True):
    ib: dict = {"not_covered": list(not_covered)}
    if error:
        ib["error"] = error
    elif applies:
        ib.update({"applies": True, "base": {"fixed_capital": base},
                   "index_high": {"fixed_capital": high},
                   "index_low": {"fixed_capital": base - (high - base)}})
    else:
        ib.update({"applies": False, "reason": reason or "no forward year"})
    analysis = {"index_band": ib} if band else {}
    return {"claim_id": "CLM-MBC-test", "capex_eur": FCI, "tea_inputs": {"analysis": analysis}}


def call(bc, *, fci=FCI, total_uses=FCI, received=0.0, binding=FCI, unknown=()):
    return funding.index_exposure(bc, fci=fci, total_uses=total_uses, received=received,
                                  binding=binding, unknown=list(unknown), ccy="USD")


# ── the figure R7 asked for ─────────────────────────────────────────────────────────────────────
def test_a_plan_funded_at_the_expected_capital_is_short_at_the_top_of_the_band():
    out = call(base_case())
    assert out["applies"] is True
    assert out["increase"] == 5_617_920.0
    assert out["increase_pct"] == 0.0206
    assert out["remaining_need_at_index_high"] == 5_617_920.0
    assert out["additional_need"] == 5_617_920.0
    assert out["covered"] is False


def test_only_construction_moves_every_other_use_is_the_stated_figure():
    """The band prices the plant again; it says nothing about working capital or financing costs."""
    out = call(base_case(), total_uses=FCI + 40_000_000.0, binding=FCI + 40_000_000.0)
    assert out["total_uses_at_index_high"] == FCI + 40_000_000.0 + 5_617_920.0
    assert out["increase"] == 5_617_920.0


def test_a_plan_with_headroom_is_still_covered_at_the_top_of_the_band():
    out = call(base_case(), binding=FCI + 10_000_000.0)
    assert out["covered"] is True and out["remaining_need_at_index_high"] == 0.0


def test_the_band_carries_what_it_does_not_cover():
    assert call(base_case(not_covered=("power", "quote accuracy")))["not_covered"] == \
        ["power", "quote accuracy"]


# ── the four refusals ───────────────────────────────────────────────────────────────────────────
def test_a_run_with_no_band_says_so_rather_than_reporting_zero_exposure():
    out = call(base_case(band=False))
    assert out["applies"] is False and "records no cost-index band" in out["reason"]
    assert "increase" not in out


def test_a_band_that_does_not_apply_carries_its_own_reason_through():
    out = call(base_case(applies=False, reason="The cost base and every quote year are published "
                                               "CEPCI years: no forward, so no band."))
    assert out["applies"] is False and "no forward, so no band" in out["reason"]


def test_a_stated_construction_figure_is_not_moved_by_the_index():
    out = call(base_case(), fci=None)
    assert out["applies"] is False
    assert "not the TEA run's fixed capital" in out["reason"]


def test_a_band_priced_on_another_run_is_refused_not_mixed():
    out = call(base_case(base=100_000_000.0, high=102_000_000.0))
    assert out["applies"] is False and "not the same run" in out["reason"]
    assert "increase" not in out


def test_a_band_recording_no_fixed_capital_is_refused():
    bc = base_case()
    bc["tea_inputs"]["analysis"]["index_band"]["index_high"] = {}
    assert call(bc)["applies"] is False


def test_an_engine_error_is_reported_with_its_message():
    out = call(base_case(error="the engine answered 503"))
    assert out["applies"] is False and "503" in out["reason"]


# ── the two edges reconcile itself has ──────────────────────────────────────────────────────────
def test_a_zero_exposure_says_why_instead_of_passing_as_a_clean_result():
    """base == high happens when no line is priced before the cost-base year. That is a real
    answer, but it is also what an unstated quote price year looks like, so it must say so."""
    out = call(base_case(high=FCI))
    assert out["applies"] is True and out["increase"] == 0.0
    assert out["moves_nothing"] is True and "must state it" in out["reason"]


def test_with_a_use_unstated_a_need_that_nets_to_zero_is_unknown_not_zero():
    out = call(base_case(), total_uses=1_000.0, unknown=["WORKING_CAPITAL"])
    assert out["remaining_need_at_index_high"] is None
    assert out["additional_need"] is None
    assert out["total_is_floor"] is True


# ── it is reported, never a limitation ──────────────────────────────────────────────────────────
def test_reconcile_reports_the_exposure_and_does_not_make_it_a_defect():
    plan = {"sources": [{"name": "Equity", "type": "SPONSOR_EQUITY", "amount_eur": FCI,
                         "available_eur": FCI, "obligation": "BINDING", "in_plan": True}],
            # every required use stated, so the need is a figure and not a floor
            "uses": [{"kind": "WORKING_CAPITAL", "amount_eur": 0.0, "reason": "financed on invoice"},
                     {"kind": "FINANCING_COSTS", "amount_eur": 0.0, "reason": "none"},
                     {"kind": "RESERVES", "amount_eur": 0.0, "reason": "none required"},
                     {"kind": "DEVELOPMENT", "amount_eur": 0.0, "reason": "spent"}]}
    rec = funding.reconcile(plan, base_case=base_case(), terms={})
    assert rec["remaining_need_eur"] == 0.0            # expected case: fully funded
    ie = rec["index_exposure"]
    assert ie["applies"] is True and ie["remaining_need_at_index_high"] == 5_617_920.0
    assert not any("INDEX" in l["code"] for l in rec["limitations"])


def test_reconcile_still_answers_with_no_base_case_at_all():
    rec = funding.reconcile({"sources": [], "uses": []}, base_case=None, terms={})
    assert rec["index_exposure"]["applies"] is False
