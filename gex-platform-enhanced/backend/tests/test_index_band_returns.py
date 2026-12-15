"""The cost index's band reaches the RETURNS decision (R7, second half, 7 Dec 2026).

The capital half landed on 4 Dec: `funding.index_exposure` reports what the plan's remaining need
becomes at the top of the band. The return was still published at the expected capital alone, so the
two screens disagreed and neither said so -- the plan read short by USD 5.6 m while the NPV beside it
assumed that never happened.

This half sends the band's capital into the published returns version, through the chain, so the
figure is stored and hashed with the version rather than recomputed per reader. The LEVERED return is
deliberately left unfilled: see `test_the_levered_side_is_left_unfilled_on_purpose`.

The test that earns its keep is `test_both_decisions_take_the_same_capital_from_the_same_band`. The
two readings were built three days apart, and a band read twice is worse than a band read once.
"""
from __future__ import annotations

import pytest

from app.core import calculation_chain as cc
from app.core import funding
from app.core import index_band as ibm
from tests.test_calculation_chain import OWNER, STATED, TERMS, _base, _cb, _fin

FCI = 300e6
HIGH = 306.18e6          # +2.06%, the increase measured on the live North Sea run


def _band(*, applies=True, base=FCI, high=HIGH, reason=None, error=None, band=True) -> dict:
    ib: dict = {"not_covered": ["power"]}
    if error:
        ib["error"] = error
    elif applies:
        ib.update({"applies": True, "base": {"fixed_capital": base},
                   "index_high": {"fixed_capital": high}})
    else:
        ib.update({"applies": False, "reason": reason or "no forward year"})
    return ib


def _with_band(cb, **kw):
    base = _base(cb)
    ti = dict(base["tea_inputs"])
    ti["analysis"] = {"index_band": _band(**kw)}
    return {**base, "tea_inputs": ti}


def _built(base_case, cb=None):
    cb = cb or _cb()
    return cc.returns_inputs(cost_basis=cb, base_case=base_case, financing=_fin(cb), stated=STATED,
                             project_capex_eur=None, approved_gearing=None)


def _check(out) -> dict:
    return next(c for c in out["checks"] if c["check"] == "Returns at the top of the cost-index band")


# ── the figure reaches the engine ───────────────────────────────────────────────────────────────
def test_the_band_s_capital_is_sent_to_the_engine_as_a_chain_field():
    cb = _cb()
    out = _built(_with_band(cb), cb)
    assert out["inputs"]["index_high_fci"] == HIGH
    assert out["inputs"]["fci_eur"] == FCI            # the published capital is untouched
    assert "306,180,000" in _check(out)["detail"]
    assert "+2.06%" in _check(out)["detail"]


def test_it_cannot_be_typed_because_it_is_the_chain_s():
    """Typing it would be stating a capital overrun by hand and publishing it as the index's own
    measurement. The same rule that protects the FCI protects this."""
    assert "index_high_fci" in cc.CHAIN_FIELDS
    cb = _cb()
    with pytest.raises(cc.ChainError) as e:
        cc.returns_inputs(cost_basis=cb, base_case=_with_band(cb), financing=_fin(cb),
                          stated={**STATED, "index_high_fci": {"value": 400e6, "source": "a hunch"}},
                          project_capex_eur=None, approved_gearing=None)
    assert e.value.code == "CHAIN_CONFLICT"


# ── four refusals, each a figure withheld rather than guessed ───────────────────────────────────
def test_a_run_with_no_band_sends_nothing_and_says_so_in_the_checks():
    cb = _cb()
    base = _base(cb)                                   # its analysis holds no index_band
    out = _built(base, cb)
    assert "index_high_fci" not in out["inputs"]
    assert "records no cost-index band" in _check(out)["detail"]
    assert "expected capital alone" in _check(out)["detail"]


def test_a_band_that_does_not_apply_carries_its_own_reason_through():
    cb = _cb()
    out = _built(_with_band(cb, applies=False, reason="The cost base and every quote year are "
                                                      "published CEPCI years: no forward, so no band."), cb)
    assert "index_high_fci" not in out["inputs"]
    assert "no forward, so no band" in _check(out)["detail"]


def test_a_band_priced_on_another_run_s_capital_is_not_compared():
    cb = _cb()
    out = _built(_with_band(cb, base=250e6, high=260e6), cb)
    assert "index_high_fci" not in out["inputs"]
    assert "not the same run" in _check(out)["detail"]


def test_a_band_recording_no_fixed_capital_is_refused():
    cb = _cb()
    out = _built(_with_band(cb, high=0.0), cb)
    assert "index_high_fci" not in out["inputs"]
    assert "no fixed capital to compare" in _check(out)["detail"]


def test_a_run_whose_band_errored_is_refused_with_the_error():
    cb = _cb()
    out = _built(_with_band(cb, error="engine 503"), cb)
    assert "index_high_fci" not in out["inputs"]
    assert "503" in _check(out)["detail"]


def test_the_check_is_always_present_so_a_missing_band_is_never_a_silent_omission():
    cb = _cb()
    for case in (_with_band(cb), _base(cb), _with_band(cb, applies=False)):
        assert _check(_built(case, cb))["result"] == "REPORTED"


# ── the tie: one band, one capital, two decisions ───────────────────────────────────────────────
def test_both_decisions_take_the_same_capital_from_the_same_band():
    """The capital decision and the returns decision must price the SAME plant. They read the band
    through `core.index_band` and nowhere else; if either grew its own reading, this fails."""
    cb = _cb()
    base = _with_band(cb)
    returns_high = _built(base, cb)["inputs"]["index_high_fci"]
    exposure = funding.index_exposure(base, fci=FCI, total_uses=FCI, received=0.0, binding=FCI,
                                      unknown=[], ccy="USD")
    assert exposure["applies"] is True
    assert exposure["construction_at_index_high"] == pytest.approx(returns_high)
    assert exposure["construction_expected"] == pytest.approx(FCI)
    # and the module itself is the single source both went through
    _, high, refusal = ibm.capital(ibm.read(base), fci=FCI, ccy="USD")
    assert refusal is None and high == returns_high


@pytest.mark.parametrize("kw,fragment", [
    ({"band": False}, "records no cost-index band"),
    ({"applies": False, "reason": "no forward year"}, "no forward year"),
    ({"base": 250e6, "high": 260e6}, "not the same run"),
    ({"high": 0.0}, "no fixed capital"),
])
def test_both_decisions_refuse_for_the_same_reason(kw, fragment):
    cb = _cb()
    base = _base(cb) if kw.get("band") is False else _with_band(cb, **kw)
    assert fragment in _check(_built(base, cb))["detail"]
    assert fragment in funding.index_exposure(base, fci=FCI, total_uses=FCI, received=0.0,
                                              binding=FCI, unknown=[], ccy="USD")["reason"]


# ── what is deliberately NOT done ───────────────────────────────────────────────────────────────
def test_the_levered_side_is_left_unfilled_on_purpose():
    """JML, 7 Dec 2026. The higher capital has to be funded by something -- more equity, more debt at
    this case's rate, or not at all -- and that is the owner's and its lenders' decision. Taking it
    as equity (the convention of the engine's own CAPEX shock rows) would publish a gearing, a DSCR
    and an equity return nobody agreed. So the chain sends the capital and the engine reports the
    unlevered figures only; the funding question is answered where it belongs, on the plan."""
    from app.api.v1.routes_returns_cases import PUBLISHED_FIGURES
    assert "index_band_case" in PUBLISHED_FIGURES
    from app.core.tea_results import NOT_COMPUTED
    assert "levered_return_at_the_index_band" in NOT_COMPUTED
    assert "funding" in NOT_COMPUTED["levered_return_at_the_index_band"]


def test_the_band_is_read_in_one_place_only():
    """`core.index_band` owns the path `tea_inputs.analysis.index_band`. Two modules walking it is
    how the capital and the returns screens come to price different plants."""
    import ast
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1] / "app"
    allowed = {"core/index_band.py",
               "api/v1/routes_tea.py",              # stores the band the TEA engine computed
               "core/tea_report_workbook.py"}       # exports the band the run already recorded
    offenders = []
    for path in root.rglob("*.py"):
        rel = str(path.relative_to(root))
        if rel in allowed:
            continue
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if (isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant)
                    and node.slice.value == "index_band"):
                offenders.append(f"{rel}:{node.lineno}")
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "get" and node.args
                    and isinstance(node.args[0], ast.Constant) and node.args[0].value == "index_band"):
                offenders.append(f"{rel}:{node.lineno}")
    assert offenders == [], f"these read the band outside core/index_band.py: {offenders}"


# ── the committee statement says it in words, as a fact and never a verdict ─────────────────────
def _statement(band):
    from app.core.tea_results import statement
    return statement(lcop=2.08, ref=None, npv=19_329_783.0, irr=0.1089, rate=0.10, rate_basis="STATED",
                     payback_d=11.2, life=20, currency="USD", computed=True, band=band)


def test_the_statement_names_the_band_s_capital_and_npv_and_no_verdict():
    said = _statement({"applies": True, "construction_at_index_high": 278_635_280.0,
                       "increase_pct": 0.0206, "npv_unlevered_eur": 14_292_664.0, "unlevered_irr": 0.0912})
    assert "278.64 M USD" in said and "+2.06 %" in said
    assert "14.29 M USD" in said and "9.12 %" in said
    assert "levered return at that capital is not computed" in said
    for word in ("hurdle", "clears", "still positive", "remains", "acceptable", "comfortable"):
        assert word not in said.lower(), word


def test_the_statement_says_nothing_about_a_band_there_is_none_of():
    for band in (None, {"applies": False, "reason": "no forward year"}):
        assert "cost index's band" not in _statement(band)


def test_a_band_that_moves_nothing_is_not_stated_as_a_second_figure():
    """Repeating the published NPV as though it were a separate result at a higher capital reads as
    confirmation. A band that moves nothing says so on the screen, not in the statement."""
    said = _statement({"applies": True, "moves_nothing": True, "construction_at_index_high": 273_017_360.0,
                       "increase_pct": 0.0, "npv_unlevered_eur": 19_329_783.0, "unlevered_irr": 0.1089})
    assert "cost index's band" not in said
