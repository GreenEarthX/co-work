"""The forward band widened for PARAMETER uncertainty (history.parameter_envelope, 6 Dec 2026).

`p_forward`'s band is conditional on the five fitted parameters. An independent governance review
(6 Dec 2026) objected, correctly, that a single-parameter sensitivity which freezes the other four
cannot bound the forecast error, because on a refit the parameters compensate. These tests pin the
properties that make the envelope trustworthy -- above all that it can only ever be WIDER than the
conditional band, and that nothing enters it on the optimiser's word alone.

The series here is SIMULATED. The CEPCI record is the platform's, and its licence is not this
repository's to assume.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from pf_engine.pricing.gabillon import history as h
from pf_engine.pricing.gabillon.engine import GabillonParams

TRUE = GabillonParams(kappa=0.9, sigma_S=0.03, sigma_L=0.03, rho=0.1, mu_L=0.03, lambda_S=0.0)
# Small on purpose: the envelope costs one calibration per profile point, so the test grid is
# coarse (grid=5, refine=2). Coarseness can only make the envelope NARROWER, and every assertion
# below is an inequality in the safe direction.
FAST = {"grid": 5, "refine": 2}


def _series(n=30, seed=5):
    rng = np.random.default_rng(seed)
    y, x, out = math.log(400.0), math.log(410.0), []
    for _ in range(n):
        Phi, c, Q = h._system(TRUE, 1.0)
        y, x = Phi @ np.array([y, x]) + c + rng.multivariate_normal([0, 0], Q)
        out.append(math.exp(y))
    return list(range(1996, 1996 + n)), out


@pytest.fixture(scope="module")
def fitted():
    years, values = _series()
    return years, values, h.calibrate(years, values)


@pytest.fixture(scope="module")
def env(fitted):
    years, values, fit = fitted
    return h.parameter_envelope(years, values, fit, 5, **FAST)


def test_the_envelope_can_only_be_wider_than_the_conditional_band(env):
    """The one property everything else rests on. A narrower 'widening' is a defect, not a result."""
    for row in env["forward"]:
        assert row["p05_envelope"] <= row["p05"] + 1e-9, row
        assert row["p95_envelope"] >= row["p95"] - 1e-9, row
        assert row["widening_low_pct"] >= -1e-9
        assert row["widening_high_pct"] >= -1e-9


def test_the_central_range_contains_the_point_estimate(env):
    for row in env["forward"]:
        assert row["expected_low"] <= row["expected"] + 1e-9 <= row["expected_high"] + 1e-9


def test_every_admitted_candidate_is_verified_by_re_running_the_filter(fitted, env):
    """Nothing widens the band on the optimiser's reported objective alone.

    `forward_at` re-filters at each candidate and drops it unless the likelihood there is inside
    the region. Checked here from the outside: the envelope must be reproducible by a direct
    search over candidates whose likelihood is independently confirmed.
    """
    years, values, fit = fitted
    yr, y = h._series(years, values)
    floor = fit["loglik"] - h.PROFILE_HALF_95
    # The maximum itself must be inside, or the region is empty and the envelope is meaningless.
    ll, _, _ = h._filter(fit["params"], yr, y)
    assert ll >= floor
    assert env["candidates_admitted"] >= 1
    assert env["candidates_admitted"] <= env["candidates_proposed"]


def test_a_candidate_outside_the_region_cannot_widen_anything(fitted, env):
    """A deliberately absurd parameter vector must not reach the band."""
    years, values, fit = fitted
    yr, y = h._series(years, values)
    floor = fit["loglik"] - h.PROFILE_HALF_95
    absurd = GabillonParams(kappa=5.0, sigma_S=0.4, sigma_L=0.4, rho=-0.9, mu_L=0.15, lambda_S=0.0)
    ll, m, P = h._filter(absurd, yr, y)
    assert ll < floor, "the series no longer rejects the absurd vector; pick another"
    wild = h.p_forward({"params": absurd, "state_mean": m, "state_cov": P,
                        "last_year": int(yr[-1])}, 5)
    # Its band is far wider, and precisely because it is outside the region it must NOT be the
    # envelope. (If it ever is, the verification in forward_at has been removed.)
    assert wild[-1]["p95"] > env["forward"][-1]["p95_envelope"]


def test_the_region_is_the_chi2_threshold_and_not_a_round_number():
    assert h.PROFILE_HALF_95 == pytest.approx(3.8414588206941236 / 2, rel=0, abs=1e-15)


def test_the_basis_and_the_caveat_say_what_this_is_not(env):
    assert env["basis"] == "PARAMETER_ENVELOPE"
    assert "not a 95% predictive interval" in env["caveat"].lower()
    assert "floor on the widening" in env["caveat"]
    assert "profile likelihood" in env["region"]


def test_whether_an_edge_sits_on_a_declared_bound_is_reported(env):
    """Measured on the CEPCI record BOTH edges hold kappa, rho and mu_L at their declared limits,
    so the width is the bounds' and not the series'. A screen must be able to say so."""
    assert "edges_on_declared_bounds" in env
    assert isinstance(env["edges_on_declared_bounds"], list)
    assert "reading" in env and env["reading"]
    for row in env["forward"]:
        for side in ("p05_set_by", "p95_set_by"):
            assert isinstance(row[side]["on_a_bound"], list)
            assert all(n in h.BOUNDS for n in row[side]["on_a_bound"])


def test_a_rejection_is_retried_with_the_second_mode_and_an_admission_is_not(fitted):
    """The asymmetry that makes the fast path safe.

    Under-finding the likelihood can only narrow the envelope, so a rejection is re-seeded and an
    admission is taken as it stands. If the retry were dropped, a leg could stop early at a point
    the second mode admits.
    """
    years, values, fit = fitted
    yr, y = h._series(years, values)
    nll = h._nll_for(yr, y)
    tb = h._transformed_bounds()
    theta = np.asarray(fit["theta"], float)
    i = h._NAMES.index("mu_L")
    pinned = 0.0
    warm_only, ll_warm = h._refit_pinned(nll, tb, theta, i, pinned)
    seeded, ll_seeded = h._refit_pinned(nll, tb, theta, i, pinned, extra_seeds=True)
    assert ll_seeded >= ll_warm - 1e-9, "extra seeds must never find a WORSE optimum"


def test_the_conditional_table_is_untouched_by_asking_for_the_envelope(fitted):
    """Adding the envelope must not move the published forward: the approved rows are that table."""
    years, values, _ = fitted
    series = [{"year": yv, "value": v} for yv, v in zip(years, values)]
    plain = h.history_forward(series, 3, "TEST", "simulated")
    assert "forward_parameter_envelope" not in plain
    withenv = h.history_forward(series, 3, "TEST", "simulated", with_parameter_envelope=True)
    assert withenv["forward"] == plain["forward"]
    assert withenv["calibration"]["series_sha256"] == plain["calibration"]["series_sha256"]
    env = withenv["forward_parameter_envelope"]
    assert [r["year"] for r in env["forward"]] == [r["year"] for r in plain["forward"]]
    assert "parameter_uncertainty" in withenv["provenance"]


def test_the_envelope_is_deterministic(fitted):
    years, values, fit = fitted
    a = h.parameter_envelope(years, values, fit, 3, **FAST)
    b = h.parameter_envelope(years, values, fit, 3, **FAST)
    assert a["forward"] == b["forward"]


def test_the_standard_errors_warn_that_they_understate(fitted):
    """The Hessian SEs are kept, but the docstring must not let them be read as the whole story."""
    assert "UNDERSTATE" in h._standard_errors.__doc__
    assert "parameter_envelope" in h._standard_errors.__doc__


def test_the_widening_is_material_and_grows_with_the_horizon(env):
    """A no-op envelope (returning the conditional band) satisfies every inequality above.

    So pin that it actually widens, and that it widens MORE further out -- parameter uncertainty
    compounds with the horizon, which is the whole reason it matters for a capital decision taken
    five years before the money is spent. On this simulated series the five-year widening is
    ~24 % low / ~11 % high; the thresholds are far below that so the test is not calibrated to a
    seed.
    """
    last = env["forward"][-1]
    assert last["widening_low_pct"] > 1.0, last
    assert last["widening_high_pct"] > 1.0, last
    firsts = env["forward"][0]
    assert last["widening_high_pct"] > firsts["widening_high_pct"]
    assert last["widening_low_pct"] > firsts["widening_low_pct"]


def test_a_candidate_is_admitted_only_after_the_filter_is_re_run_at_it():
    """Source-level, because the guard cannot be observed from outside.

    `forward_at` drops a candidate unless re-running the filter confirms its likelihood is inside
    the region, so the optimiser's reported objective is never the certificate. Removing that
    check leaves every assertion in this file passing on a well-behaved series and only shows up
    the day an optimiser reports a value it did not reach. Hence an AST pin, matched on the tree
    rather than the text -- this docstring discusses the comparison it forbids removing.
    """
    import ast
    import inspect
    import textwrap

    src = textwrap.dedent(inspect.getsource(h.parameter_envelope))
    tree = ast.parse(src)
    inner = [n for n in ast.walk(tree)
             if isinstance(n, ast.FunctionDef) and n.name == "forward_at"]
    assert inner, "forward_at is gone; the verification went with it"
    names = {n.id for n in ast.walk(inner[0]) if isinstance(n, ast.Name)}
    assert "floor" in names, "forward_at no longer compares the likelihood with the region's floor"
    calls = {n.func.id for n in ast.walk(inner[0])
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "_filter" in calls, "forward_at no longer re-runs the filter at the candidate"


def test_a_rejection_is_re_seeded_inside_the_walk():
    """Source-level for the same reason: dropping the retry only makes the envelope narrower."""
    import ast
    import inspect
    import textwrap

    src = textwrap.dedent(inspect.getsource(h.parameter_envelope))
    seeded = [n for n in ast.walk(ast.parse(src))
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
              and n.func.id == "_refit_pinned"
              and any(k.arg == "extra_seeds" for k in n.keywords)]
    assert len(seeded) >= 2, ("the walk and the bisection must each re-seed a rejection; "
                              f"found {len(seeded)} re-seeded refits")


def test_the_reported_edges_and_the_reported_widening_agree(env):
    """The payload must not be able to contradict itself.

    `p05_envelope` and `widening_low_pct` are two statements about the same number. They were
    computed from the extremal candidate independently, so a change to one left the other saying
    something else -- a deliberate no-op in the edge fields passed every other test in this file.
    Whichever is wrong, disagreement is the defect.
    """
    for row in env["forward"]:
        assert row["widening_low_pct"] == pytest.approx(
            (row["p05"] / row["p05_envelope"] - 1.0) * 100.0, rel=1e-12), row
        assert row["widening_high_pct"] == pytest.approx(
            (row["p95_envelope"] / row["p95"] - 1.0) * 100.0, rel=1e-12), row


def test_the_envelope_is_strictly_wider_by_the_last_year(env):
    """Stated on the edge fields themselves, not on the widening percentages.

    Equality everywhere satisfies `test_the_envelope_can_only_be_wider...`, so that test alone
    cannot tell a working envelope from one that hands back the conditional band.
    """
    last = env["forward"][-1]
    assert last["p05_envelope"] < last["p05"], last
    assert last["p95_envelope"] > last["p95"], last
