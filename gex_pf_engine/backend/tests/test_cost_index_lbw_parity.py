"""The production engine and the published reference model must compute the same thing.

Two implementations of one model exist on purpose: `pf_engine.pricing.cost_index_lbw` is what
prices, and `docs/reference/cost_index_lbw_model.py` in the platform repo is the readable one a
lender or a reviewer runs. The second is only worth having if it cannot drift from the first,
and until 5 Dec 2026 nothing checked that -- each was pinned to the SPEC fixture, so either
could have moved while the other stayed put on any input the fixture does not cover.

This compares them directly, on inputs the fixture does not cover, for everything a caller
reads: the parameters, the objective, both kinds of standard error, the Hessian condition, the
derived quantities, the whole forward with BOTH band conventions, and the refusals.

The series here is SYNTHETIC. The CEPCI record is the platform's and its licence is not this
repo's to assume, which is also why `test_cost_index_lbw.py` skips rather than copying it. What
parity needs is not the real series but inputs the two must agree on, and a deterministic
synthetic one is a better test: it exercises weightings the published fixture never visits.
"""
from __future__ import annotations

import importlib.util
import math
import pathlib

import pytest

from pf_engine.pricing import cost_index_lbw as E

#: The platform repo beside this one. Deliberately a fixed relative path and not a search: a
#: parity test that quietly tests nothing because it could not find the other file is worse
#: than no parity test.
REFERENCE = (pathlib.Path(__file__).resolve().parents[3]
             / "gex-platform-enhanced" / "docs" / "reference" / "cost_index_lbw_model.py")


def _reference():
    if not REFERENCE.exists():
        pytest.skip(f"the reference model is not on this machine at {REFERENCE}; parity with it "
                    f"is UNTESTED here, not satisfied")
    spec = importlib.util.spec_from_file_location("gex_reference_lbw", REFERENCE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = None


@pytest.fixture(scope="module")
def ref():
    return _reference()


def series(n: int = 63, first: int = 1963):
    """A deterministic series with a drift and a reversal, built without numpy or a seed."""
    years, values, v = [], [], 100.0
    for i in range(n):
        # A trend with a decaying cycle and one sharp jump, so the fit has something to find.
        v *= math.exp(0.030 + 0.035 * math.sin(i / 2.7) + (0.18 if i == n - 5 else 0.0))
        years.append(first + i)
        values.append(round(v, 4))
    return years, values


#: Weightings the published fixture does not visit, plus the two that it does.
CASES = {
    "uniform": ({}, 1.0),
    "all weights two": ({}, 2.0),
    "recent decade x3": ({y: 3.0 for y in range(2015, 2026)}, 1.0),
    "three years x3": ({y: 3.0 for y in range(2021, 2024)}, 1.0),
    "one year x7, rest half": ({2009: 7.0}, 0.5),
    "a zeroed decade": ({y: 0.0 for y in range(1990, 2000)}, 1.0),
    "steeply graded": ({1963 + i: 1.0 + i / 20 for i in range(2, 63)}, 1.0),
}


def _close(a, b, tol=5e-6, what=""):
    assert a is not None and b is not None, f"{what}: one side reported nothing ({a!r}, {b!r})"
    scale = max(1.0, abs(float(a)), abs(float(b)))
    assert abs(float(a) - float(b)) <= tol * scale, f"{what}: {a!r} against {b!r}"


@pytest.mark.parametrize("name", list(CASES))
def test_the_two_implementations_fit_the_same_numbers(ref, name):
    w, dw = CASES[name]
    ys, vs = series()
    e = E.calibrate(ys, vs, weights=w or None, default_weight=dw)
    r = ref.calibrate(ys, vs, weights=w or None, default_weight=dw)

    for k in ("alpha", "H1", "H2"):
        _close(e["params"][k], r["params"][k], what=f"{name}: {k}")
        _close(e["standard_errors"][k], r["standard_errors"][k], 1e-4,
               what=f"{name}: sandwich SE of {k}")
        _close(e["standard_errors_naive"][k], r["standard_errors_naive"][k], 1e-4,
               what=f"{name}: naive SE of {k}")
    _close(e["objective"], r["objective"], what=f"{name}: objective")
    _close(e["loglik"], r["loglik"], what=f"{name}: loglik")
    _close(e["hessian_condition"], r["hessian_condition"], 1e-3,
           what=f"{name}: Hessian condition")
    for k, rk in (("phi", "phi"), ("theta", "theta"), ("q", "q"),
                  ("mean_reversion_half_life_years", "half_life_years"),
                  ("long_run_log_growth", "long_run_log_growth"),
                  ("long_run_simple_growth", "long_run_simple_growth")):
        _close(e["derived"][k], r[rk], what=f"{name}: {k}")
    assert e["observations"] == r["observations"]
    assert e["transitions"] == r["residuals"]
    assert (e["first_year"], e["last_year"]) == (r["first_year"], r["last_year"])
    _close(e["weights"]["effective_sample_size"], r["effective_sample_size"],
           what=f"{name}: N_eff")
    _close(e["observed_log_growth_per_year"], r["observed_log_growth_per_year"],
           what=f"{name}: observed log growth")


@pytest.mark.parametrize("name", list(CASES))
def test_the_two_implementations_forecast_the_same_band(ref, name):
    w, dw = CASES[name]
    ys, vs = series()
    e = E.calibrate(ys, vs, weights=w or None, default_weight=dw)
    r = ref.calibrate(ys, vs, weights=w or None, default_weight=dw)
    ef = E.forward(e, vs, 15)
    rf = ref.forward(r, 15)
    assert [x["year"] for x in ef] == [x["year"] for x in rf]
    for a, b in zip(ef, rf):
        for k in ("expected", "median", "p05", "p95"):
            _close(a[k], b[k], 1e-5, what=f"{name}: {a['year']} {k}")
    # The reference carries P10/P90 as well; where the engine does, those must agree too.
    if "p10" in ef[0]:
        for a, b in zip(ef, rf):
            for k in ("p10", "p90"):
                _close(a[k], b[k], 1e-5, what=f"{name}: {a['year']} {k}")


@pytest.mark.parametrize("name", list(CASES))
def test_both_call_the_objective_the_same_thing(ref, name):
    """The half of parity that is a label, not a number — and the one that was wrong."""
    w, dw = CASES[name]
    ys, vs = series()
    e = E.calibrate(ys, vs, weights=w or None, default_weight=dw)
    r = ref.calibrate(ys, vs, weights=w or None, default_weight=dw)
    assert e["loglik_is_a_likelihood"] == r["loglik_is_a_likelihood"]
    assert e["uniform_weights"] == r["uniform_weights"]
    assert e["not_distinguished_from_zero"] == r["not_distinguished_from_zero"]


def test_equal_weights_that_are_not_one_are_not_a_likelihood(ref):
    """All-2 leaves the fit identical and doubles the objective. Both must say so."""
    ys, vs = series()
    for mod, call in ((E, lambda **k: E.calibrate(ys, vs, **k)),
                      (ref, lambda **k: ref.calibrate(ys, vs, **k))):
        one, two = call(), call(default_weight=2.0)
        assert one["loglik_is_a_likelihood"] is True, mod.__name__
        assert two["loglik_is_a_likelihood"] is False, mod.__name__
        assert two["uniform_weights"] is True, mod.__name__
        _close(two["loglik"], 2 * one["loglik"], 1e-5, what=f"{mod.__name__}: doubled objective")
        for k in ("alpha", "H1", "H2"):
            _close(one["params"][k], two["params"][k], 1e-5, what=f"{mod.__name__}: {k}")


@pytest.mark.parametrize("bad", [1990.5, "1990.5", float("nan"), True, "not a year", None])
def test_both_refuse_a_year_that_is_not_a_calendar_year(ref, bad):
    ys, vs = series()
    for mod in (E, ref):
        with pytest.raises(mod.LbwError):
            mod.calibrate([bad] + ys[1:], vs)
        with pytest.raises(mod.LbwError):
            mod.transition_years([bad] + ys[1:])
        with pytest.raises(mod.LbwError):
            mod.effective_weights(ys, {bad: 3.0})


def test_both_refuse_the_same_malformed_weights(ref):
    ys, vs = series()
    for mod in (E, ref):
        with pytest.raises(mod.LbwError):      # a year outside the transitions
            mod.effective_weights(ys, {ys[0]: 3.0})
        with pytest.raises(mod.LbwError):      # negative
            mod.effective_weights(ys, {2010: -1.0})
        with pytest.raises(mod.LbwError):      # too few positive weights left
            mod.effective_weights(ys, {y: 0.0 for y in ys[2:-2]})


def test_both_refuse_the_same_malformed_series(ref):
    ys, vs = series()
    for mod in (E, ref):
        with pytest.raises(mod.LbwError):      # a gap
            mod.calibrate(ys[:10] + ys[11:], vs[:10] + vs[11:])
        with pytest.raises(mod.LbwError):      # a repeated year
            mod.calibrate([ys[0]] + ys, [vs[0]] + vs)
        with pytest.raises(mod.LbwError):      # a non-positive level
            mod.calibrate(ys, [0.0] + vs[1:])
        with pytest.raises(mod.LbwError):      # too short
            mod.calibrate(ys[:4], vs[:4])


def test_the_reference_model_is_actually_on_this_machine():
    """`_reference()` skips when the file is absent, and a skip is not a pass. On the machine
    the two repos share, parity must be TESTED, so this fails rather than skips."""
    assert REFERENCE.exists(), (
        f"the reference model is missing at {REFERENCE}; every parity test above skipped")


# ── the reference model's own input handling ────────────────────────────────
# Not parity: the CSV reader and the self-check exist only in the reference model, and this is
# the only automated check on that file. Both were defects found by review on 5 Dec 2026.

def _csv(tmp_path, rows: str):
    p = tmp_path / "series.csv"
    p.write_text("year,value,kind\n" + rows)
    return p


def test_the_reference_refuses_a_csv_that_holds_a_year_twice(ref, tmp_path):
    """It used to keep whichever copy came last and report the same point count either way."""
    good = _csv(tmp_path, "".join(f"{y},{100 + y - 1990},PUBLISHED\n" for y in range(1990, 2000)))
    assert len(ref.read_history(good)[0]) == 10
    dup = _csv(tmp_path, "".join(f"{y},{100 + y - 1990},PUBLISHED\n" for y in range(1990, 2000))
               + "1995,999.0,PUBLISHED\n")
    with pytest.raises(ref.LbwError) as e:
        ref.read_history(dup)
    assert "1995" in str(e.value) and "more than once" in str(e.value)


def test_the_reference_refuses_a_csv_year_that_is_not_a_calendar_year(ref, tmp_path):
    bad = _csv(tmp_path, "1990,100,PUBLISHED\n1991.5,101,PUBLISHED\n")
    with pytest.raises(ref.LbwError):
        ref.read_history(bad)


def test_the_self_check_never_says_reproduced_when_it_was_not(ref, capsys, monkeypatch):
    """The message and the exit code must agree. It printed 'fixture reproduced' and then
    returned 1, so a failing run read as a passing one to anybody not checking $?."""
    assert ref.main(["cost_index_lbw_model.py"]) == 0
    assert "fixture reproduced" in capsys.readouterr().out

    broken = {k: (w, tuple(x * 1.5 for x in params), row)
              for k, (w, params, row) in ref.FIXTURE.items()}
    monkeypatch.setattr(ref, "FIXTURE", broken)
    rc = ref.main(["cost_index_lbw_model.py"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "NOT REPRODUCED" in out
    assert "fixture reproduced" not in out


# ── the contract, not only the answer ──────────────────────────────────────

def test_the_two_share_one_optimiser_contract(ref):
    """Agreeing today is not the same as being the same implementation.

    Moving the reference's starting point from (1.0, 0.05, 0.03) to (0.8, 0.06, 0.04) and
    re-running every test above changes NOTHING: on a well-behaved series both simplexes land
    on the same optimum inside the tolerance. So a comparison of results alone cannot see the
    optimiser drifting apart, and on a series where identification is weak -- a short window, or
    a heavily weighted one, which is exactly where this model is used -- the same drift WOULD
    move the answer. The contract is pinned here so it has to be changed deliberately, in both.
    """
    for name in ("X0", "MAXITER", "XATOL", "FATOL", "PENALTY",
                 "MIN_LEVELS", "MIN_POSITIVE_WEIGHTS", "Z95",
                 # JML, 8 Dec 2026: one horizon cap and one condition-number convention.
                 "MAX_HORIZON_YEARS", "CONDITION_BASIS"):
        a, b = getattr(E, name), getattr(ref, name)
        assert tuple(a) == tuple(b) if isinstance(a, tuple) else a == b, \
            f"{name} differs: engine {a!r}, reference {b!r}"
    # The band is p05/p95 in both. The reference also carries the workbook's P10/P90; the engine
    # must not quietly adopt it, because `funding.index_exposure` prices capital at the 95th.
    assert math.isclose(E.Z95, 1.6448536269514722, rel_tol=0, abs_tol=1e-15)
    assert not hasattr(E, "Z90") or E.Z90 != E.Z95


def test_neither_simplex_is_the_adaptive_variant(ref):
    """`adaptive=True` is a different algorithm with the same name, and scipy's default for it
    depends on the problem's dimension. The published fixture was run on the classical one."""
    import inspect
    for mod in (E, ref):
        src = inspect.getsource(mod._simplex)
        assert "adaptive=False" in src.replace(" ", "").replace('"', "").replace("'", "") \
            or "adaptive:False" in src.replace(" ", ""), f"{mod.__name__}: simplex variant unpinned"
        assert "adaptive=True" not in src.replace(" ", "")


# ── JML's decisions of 8 Dec 2026 on the v0.2 package ──────────────────────

@pytest.mark.parametrize("name", list(CASES))
def test_both_forward_tables_open_with_the_anchor_row(ref, name):
    """Decision 1: the table is horizon+1 rows and row 0 is the last OBSERVED level.

    Adopted from the v0.2 package so the two can be read side by side. The anchor carries no
    band -- nothing is forecast at zero horizon -- and every row states its own `horizon` and
    `basis`, because the table being one longer than the horizon is precisely the trap: a
    consumer reading `forward[5]` as five years out is wrong here, and wrong the other way
    against the Gabillon forward, which has no anchor row. Read by `year`.
    """
    w, dw = CASES[name]
    ys, vs = series()
    e = E.calibrate(ys, vs, weights=w or None, default_weight=dw)
    r = ref.calibrate(ys, vs, weights=w or None, default_weight=dw)
    for label, f, last in (("engine", E.forward(e, vs, 15), e["last_year"]),
                           ("reference", ref.forward(r, 15), r["last_year"])):
        assert len(f) == 16, f"{label}: {len(f)} rows for a 15-year horizon, expected 16"
        a = f[0]
        assert a["year"] == last, f"{label}: the anchor is not the last observed year"
        assert a["horizon"] == 0 and a["basis"] == "OBSERVED", f"{label}: anchor unlabelled"
        assert a["expected"] == a["median"] == a["p05"] == a["p95"] == pytest.approx(
            float(vs[-1]), rel=0, abs=0), f"{label}: the anchor carries a band"
        assert [x["horizon"] for x in f] == list(range(16)), f"{label}: horizons not 0..15"
        assert all(x["year"] - last == x["horizon"] for x in f), f"{label}: year/horizon differ"
        assert all(x["basis"] == "MODEL" for x in f[1:]), f"{label}: a forecast row is not MODEL"


def test_one_horizon_cap_governs_both_models_and_the_route(ref):
    """Decision 2: 1-100 everywhere.

    It was 1-15 in this engine, 1-100 in the v0.2 package and 30 in the specification. Three
    caps is none. The route must take the model's constant rather than declare its own, or the
    two drift apart again the first time one of them is edited.
    """
    assert E.MAX_HORIZON_YEARS == ref.MAX_HORIZON_YEARS == 100
    ys, vs = series()
    e = E.calibrate(ys, vs)
    r = ref.calibrate(ys, vs)
    assert len(E.forward(e, vs, E.MAX_HORIZON_YEARS)) == E.MAX_HORIZON_YEARS + 1
    assert len(ref.forward(r, ref.MAX_HORIZON_YEARS)) == ref.MAX_HORIZON_YEARS + 1
    for bad in (0, -1, E.MAX_HORIZON_YEARS + 1):
        with pytest.raises(E.LbwError):
            E.forward(e, vs, bad)
        with pytest.raises(ref.LbwError):
            ref.forward(r, bad)

    from pf_engine.routers import pricing as R
    src = pathlib.Path(R.__file__).read_text()
    assert "le=MAX_HORIZON_YEARS" in src, "a route declares its own horizon cap"
    assert "le=15" not in src and "le=30" not in src and "le=100" not in src, \
        "a route hard-codes a horizon cap instead of taking the model's"
    for model in (R.IndexForwardRequest, R.IndexForwardLbwRequest):
        caps = [m for f in [model.model_fields["horizon_years"]] for m in f.metadata]
        assert any(getattr(m, "le", None) == 100 for m in caps), f"{model.__name__}: cap not 100"


@pytest.mark.parametrize("name", list(CASES))
def test_the_closed_form_is_the_canonical_solution_in_both(ref, name):
    """Decision 5: `analytical` is the answer, not a check.

    The conditional likelihood factorises, so the maximum is reached by a weighted regression
    and one variance -- no search. What that buys is not accuracy (the two agree to 1.4e-14 in
    the objective) but REPRODUCIBILITY: the closed form has no starting point, so one series
    gives one fit. The v0.2 package's six starts all land on the same point with an objective
    spread of 4.3e-14, which means its `selected_start` is decided by floating-point noise.
    """
    w, dw = CASES[name]
    ys, vs = series()
    e = E.calibrate(ys, vs, weights=w or None, default_weight=dw)
    r = ref.calibrate(ys, vs, weights=w or None, default_weight=dw)
    assert e["solver"] == r["solver"] == "closed_form", \
        f"{name}: the search ran where the closed form exists ({e['solver']}/{r['solver']})"
    assert e["iterations"] == e["evaluations"] == 0, f"{name}: a closed form that iterated"

    # Bit-reproducible, which the simplex was not: the two implementations now agree exactly.
    for k in ("alpha", "H1", "H2"):
        assert e["params"][k] == r["params"][k], f"{name}: {k} differs in the last bits"
    again = E.calibrate(ys, vs, weights=w or None, default_weight=dw)
    assert again["params"] == e["params"], f"{name}: the same series gave two fits"

    # And it is genuinely the optimum: the search cannot beat it by more than rounding.
    wv = E.effective_weights([int(y) for y in ys], w or None, dw)
    import numpy as np
    searched = E._simplex(lambda q: E.nll(q, np.asarray(vs, float), wv), E.X0)
    assert searched["objective"] >= e["objective"] - 1e-9, \
        f"{name}: the search found a better objective than the closed form"


def test_the_closed_form_steps_aside_where_no_interior_maximum_exists(ref):
    """The simplex is still needed, and ONLY here: no interior maximum.

    phi = exp(-alpha) with alpha > 0, so this model cannot represent phi <= 0 at all. Where the
    weighted regression returns a negative phi the maximum lies on the boundary, which is the
    one case the closed form cannot reach. `analytical` must return None rather than a repaired
    number, and `calibrate` must fall back AND SAY SO -- a payload claiming `closed_form` for a
    searched fit is a false provenance on the one field that makes the fit reproducible.

    The series below is mildly negatively autocorrelated in log growth (found by search, six
    levels, the declared floor). Both implementations converge on it at alpha ~= 26, i.e. phi
    pushed against zero, which `at_bound` is there to report.
    """
    import numpy as np
    ys = list(range(1990, 1996))
    vs = [100.0, 98.188257, 102.995663, 104.101265, 106.873715, 115.637517]
    wv = E.effective_weights(ys, None, 1.0)
    assert E.analytical(np.asarray(vs, float), wv) is None
    assert ref.analytical(vs, wv) is None
    e, r = E.calibrate(ys, vs), ref.calibrate(ys, vs)
    assert e["solver"] == r["solver"] == "nelder_mead_fallback", "the fallback is not declared"
    assert e["iterations"] > 0, "a searched fit reporting no iterations"
    for k in ("alpha", "H1", "H2"):
        _close(e["params"][k], r["params"][k], 1e-4, what=f"fallback: {k}")


def test_a_fit_this_model_cannot_express_is_refused_by_name(ref, monkeypatch):
    """Found on 8 Dec 2026 while testing the fallback, and PRE-EXISTING.

    Where the search drives alpha towards zero, theta = H2/alpha and expm1(theta) overflow and
    `calibrate` raised OverflowError -- which a route turns into a 500, not a refusal. Every
    other bad input in this model is an LbwError; this one was not.

    Tested as a UNIT, by handing the pathological vector straight to the guard, because the
    branch is defensive: no CEPCI-shaped series found by search reaches it, and a behavioural
    test that cannot fire proves nothing. (Removing the guard and running every other test in
    this file leaves them all green -- measured.)
    """
    bad = [1e-300, 0.02, 1.0]          # alpha ~ 0 with positive H2: theta = 1e300
    for mod, patch in ((E, "_simplex"), (ref, "_simplex")):
        monkeypatch.setattr(mod, "analytical", lambda *a, **k: None)
        monkeypatch.setattr(mod, patch, lambda *a, **k: {
            "parameters": list(bad), "objective": -1.0, "initial_objective": 0.0,
            "iterations": 3, "evaluations": 9, "converged": True, "message": "forced"})
        with pytest.raises(mod.LbwError) as ex:
            mod.calibrate(list(range(1990, 1996)),
                          [100.0, 103.0, 106.0, 109.0, 112.0, 115.0])
        assert "a fit this model can express" in str(ex.value), \
            f"{mod.__name__}: refused for another reason"
        monkeypatch.undo()


def test_a_degenerate_fallback_fit_is_never_returned_silently(ref):
    """The other half of the same finding, and it is NOT fixed -- it is reported.

    On the series below both implementations converge at alpha = 6.7e-16, i.e. phi = 1: no mean
    reversion at all, and the long-run growth rate theta = H2/alpha comes back as -2.56e+13.
    That is finite, so the refusal above does not catch it, and -2,500,000,000,000% a year is
    not a number anybody should read as a fit.

    This module REPORTS rather than scores (the same reason `identified()` does not apply a
    significance threshold), so the fit is returned -- but the degeneracy must be on the
    payload, by name, every time. Whoever changes AT_BOUND should see this test fail.
    """
    ys = list(range(1990, 2001))
    vs = [100.0, 101.145576, 102.244441, 104.802549, 104.5751, 103.397474,
          98.41873, 91.29454, 81.623412, 72.63446, 63.017588]
    for name, mod in (("engine", E), ("reference", ref)):
        try:
            fit = mod.calibrate(ys, vs)
        except mod.LbwError:
            continue
        except Exception as ex:                                 # pragma: no cover - the defect
            raise AssertionError(
                f"{name}: {type(ex).__name__} escaped instead of LbwError: {ex}") from ex
        theta = fit["derived"]["theta"] if name == "engine" else fit["theta"]
        assert fit["solver"] == "nelder_mead_fallback"
        flagged = fit["at_bound"] if name == "engine" else fit["not_distinguished_from_zero"]
        assert "alpha" in flagged, (
            f"{name}: alpha = {fit['params']['alpha']:.3e} gives a long-run growth rate of "
            f"{theta:.3e} and the payload does not flag it")


def test_one_condition_number_convention_named_in_both(ref):
    """Decision 4: the 2-norm of the numerical Hessian in the REPORTED parameters.

    The v0.2 package reports the infinity norm of an ANALYTIC Hessian in (phi, c, q) -- a
    different matrix in a different parameterisation, ~30x larger on the CEPCI record (121,769
    against 3,865). Those two numbers must never appear in one column. An `ord` argument
    slipping into `np.linalg.cond` is how that would happen silently, so it is pinned by AST:
    a behavioural test cannot tell 3,865 from 121,769 without hard-coding one of them.
    """
    import ast
    assert E.CONDITION_BASIS == ref.CONDITION_BASIS
    low = E.CONDITION_BASIS.lower()
    assert "2-norm" in low and "alpha" in low and "numerical" in low, \
        "the condition basis does not name its norm and its parameterisation"
    for mod in (E, ref):
        tree = ast.parse(pathlib.Path(mod.__file__).read_text())
        calls = [n for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == "cond"]
        assert calls, f"{mod.__name__}: no condition number is computed"
        for c in calls:
            assert len(c.args) == 1 and not c.keywords, (
                f"{mod.__name__}: np.linalg.cond is given a norm argument; this model reports "
                "the 2-norm (its default) and nothing else")
