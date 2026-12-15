"""The reduced LBW cost-index model: parity with JML's specification, and the three things
about it that are easy to get wrong (the band, the meaning of a weight, the standard errors).

The real CEPCI series is NOT copied into this repository -- the platform's record is the one
authority and its licence terms are not this repo's to assume. Tests that need it read it and
SKIP when it is absent, the same discipline as the platform's requires_pg(). The logic tests
use a synthetic series and need nothing.
"""
from __future__ import annotations

import csv
import math
import pathlib

import numpy as np
import pytest

from pf_engine.pricing.cost_index_lbw import (
    AT_BOUND, X0, Z95, LbwError, calibrate, contributions, effective_weights, forward,
    lbw_forward, nll, transition_years, triple, weights_sha256,
)
from pf_engine.pricing.gabillon.history import series_sha256

Z90 = 1.2815515655446004
RECORD = (pathlib.Path(__file__).resolve().parents[3]
          / "gex-platform-enhanced/backend/data/reference/cepci_annual.csv")

# Section 9 of the specification, rerun by JML on 5 December 2026 with the supplied
# gabillon_weighted.py: alpha, H1, H2, N_eff, objective, then the 2040 row E / P10 / P50 / P90.
SPEC = {
    "uniform": ((1.199154928, 0.071941080, 0.040619660, 61.0000, -103.577133844),
                (1379.95606, 986.91135, 1341.02216, 1822.19044), {}),
    "2015-2025 x3": ((1.356001467, 0.086235246, 0.045012098, 46.2349, -129.889775961),
                     (1374.92764, 954.84748, 1329.76822, 1851.90154),
                     {y: 3.0 for y in range(2015, 2026)}),
    "2021-2023 x3": ((1.576091639, 0.096396688, 0.062243400, 52.8118, -101.588242949),
                     (1509.67035, 1053.64133, 1461.29620, 2026.67315),
                     {y: 3.0 for y in range(2021, 2024)}),
}


def cepci():
    if not RECORD.exists():
        pytest.skip(f"the platform's CEPCI record is not readable at {RECORD}")
    rows = {}
    with open(RECORD, newline="") as fh:
        for r in csv.DictReader(line for line in fh if not line.startswith("#")):
            rows[int(r["year"])] = float(r["value"])
    years = sorted(rows)
    return years, [rows[y] for y in years]


def synthetic(n=30, a=1.1, h1=0.07, h2=0.04, seed=7):
    """A series from the model's own dynamics, so the logic tests do not depend on the record."""
    rng = np.random.default_rng(seed)
    phi, theta = math.exp(-a), h2 / a
    q = h1 * h1 * (-math.expm1(-2 * a)) / (2 * a)
    g, lv, out = theta, math.log(100.0), [100.0]
    for _ in range(n - 1):
        g = theta + phi * (g - theta) + math.sqrt(q) * rng.standard_normal()
        lv += g
        out.append(math.exp(lv))
    return list(range(1990, 1990 + n)), out


# --------------------------------------------------------------- A01: parity

@pytest.mark.parametrize("name", list(SPEC))
def test_the_specification_fixture_reproduces(name):
    years, values = cepci()
    (a, h1, h2, n_eff, obj), row, wcfg = SPEC[name]
    fit = calibrate(years, values, weights=wcfg or None)
    assert fit["params"]["alpha"] == pytest.approx(a, abs=1e-5)
    assert fit["params"]["H1"] == pytest.approx(h1, abs=1e-5)
    assert fit["params"]["H2"] == pytest.approx(h2, abs=1e-5)
    assert fit["weights"]["effective_sample_size"] == pytest.approx(n_eff, abs=1e-4)
    assert fit["objective"] == pytest.approx(obj, abs=1e-5)

    f = forward(fit, values, 15)[-1]
    assert f["year"] == 2040
    expected, p10, p50, p90 = row
    # Expected and the median carry no percentile, so they are compared directly.
    assert f["expected"] == pytest.approx(expected, abs=1e-3)
    assert f["median"] == pytest.approx(p50, abs=1e-3)
    # The band is ours, so the workbook's P10/P90 are reconstructed from our sigma.
    sd = math.log(f["p95"] / f["median"]) / Z95
    assert f["median"] * math.exp(Z90 * sd) == pytest.approx(p90, abs=1e-3)
    assert f["median"] * math.exp(-Z90 * sd) == pytest.approx(p10, abs=1e-3)


def test_the_optimiser_contract_is_the_one_the_fixture_was_run_under():
    assert X0 == (1.0, 0.05, 0.03)
    from pf_engine.pricing import cost_index_lbw as m
    assert (m.MAXITER, m.XATOL, m.FATOL) == (5000, 1e-8, 1e-10)


# ------------------------------------------------- the band is p05/p95, not P10/P90

def test_the_band_is_the_ninety_fifth_not_the_ninetieth():
    years, values = synthetic()
    fit = calibrate(years, values)
    f = forward(fit, values, 10)[-1]
    sd = math.log(f["p95"] / f["median"]) / Z95
    assert f["p95"] > f["median"] * math.exp(Z90 * sd), \
        "p95 must exceed the workbook's P90, or capital exposure is understated"
    assert f["p05"] == pytest.approx(f["median"] * math.exp(-Z95 * sd), rel=1e-12)
    assert f["expected"] == pytest.approx(f["median"] * math.exp(0.5 * sd * sd), rel=1e-9)


def test_the_understatement_is_stated_on_the_real_series():
    years, values = cepci()
    fit = calibrate(years, values)
    f = forward(fit, values, 15)[-1]
    sd = math.log(f["p95"] / f["median"]) / Z95
    p90 = f["median"] * math.exp(Z90 * sd)
    assert f["p95"] / p90 - 1 > 0.08, "the two columns differ by more than 8% at 2040"


# ----------------------------------------------------- A02, A03: what a weight does

def test_a_weight_touches_one_residual_and_the_right_one():
    years, values = synthetic()
    w = effective_weights(years, {years[5]: 4.0})
    ends = transition_years(years)
    assert ends[0] == years[2] and len(w) == len(years) - 2
    assert [x for x, y in zip(w, ends) if y == years[5]] == [4.0]
    assert all(x == 1.0 for x, y in zip(w, ends) if y != years[5])


def test_the_first_two_years_cannot_be_weighted():
    years, values = synthetic()
    for y in years[:2]:
        with pytest.raises(LbwError, match="lag-only"):
            effective_weights(years, {y: 2.0})


def test_a_zero_weight_drops_a_residual_and_moves_no_anchor():
    years, values = synthetic()
    target = years[-1]
    base, zeroed = calibrate(years, values), calibrate(years, values, weights={target: 0.0})
    assert zeroed["weights"]["positive_weight_count"] == base["transitions"] - 1
    assert zeroed["last_observed_log_growth"] == base["last_observed_log_growth"]
    assert forward(zeroed, values, 1)[0]["year"] == forward(base, values, 1)[0]["year"]
    # The dynamics changed; where the index stands did not.
    assert zeroed["params"] != base["params"]
    # The params dict and the ordered triple must both work here.
    c = contributions(base["params"], np.asarray(values, float))
    assert np.allclose(c, contributions(triple(base["params"]), np.asarray(values, float)))
    w = effective_weights(years, {target: 0.0})
    assert nll(base["params"], np.asarray(values, float), w) == pytest.approx(
        float(np.sum(c)) - float(c[-1]), rel=1e-12)


# ---------------------------------------------------------- A14: only ratios matter

def test_scaling_every_weight_changes_the_objective_and_not_the_fit():
    years, values = synthetic()
    a = calibrate(years, values, weights={years[10]: 3.0})
    b = calibrate(years, values, weights={years[10]: 21.0}, default_weight=7.0)
    for k in ("alpha", "H1", "H2"):
        assert b["params"][k] == pytest.approx(a["params"][k], abs=1e-6)
    assert b["weights"]["effective_sample_size"] == pytest.approx(
        a["weights"]["effective_sample_size"], rel=1e-12)
    assert b["objective"] == pytest.approx(7.0 * a["objective"], rel=1e-6)


def test_the_weight_hash_is_of_the_decision_not_of_the_scale():
    years, _ = synthetic()
    one = weights_sha256(years, effective_weights(years, {years[10]: 3.0}))
    seven = weights_sha256(years, effective_weights(years, {years[10]: 21.0}, 7.0))
    other = weights_sha256(years, effective_weights(years, {years[10]: 4.0}))
    assert one == seven, "the same decision at two scales is one decision"
    assert one != other, "a different ratio is a different decision"
    assert one != weights_sha256(years, effective_weights(years, {years[11]: 3.0}))


# ------------------------------------------- A04, A05: refusals, never a repaired fit

def test_a_gap_in_the_years_is_refused():
    years, values = synthetic()
    with pytest.raises(LbwError, match="consecutive"):
        calibrate(years[:5] + years[6:], values[:5] + values[6:])


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
def test_a_level_that_is_not_positive_and_finite_is_refused(bad):
    years, values = synthetic()
    values = list(values); values[7] = bad
    with pytest.raises(LbwError, match="finite and positive"):
        calibrate(years, values)


def test_a_weight_on_an_unknown_year_is_refused():
    years, values = synthetic()
    with pytest.raises(LbwError, match="transition end year"):
        calibrate(years, values, weights={years[-1] + 5: 2.0})


@pytest.mark.parametrize("bad", [-1.0, float("nan")])
def test_a_weight_that_is_negative_or_not_finite_is_refused(bad):
    years, values = synthetic()
    with pytest.raises(LbwError):
        calibrate(years, values, weights={years[10]: bad})


def test_fewer_than_four_positive_weights_is_refused_before_the_optimiser():
    years, values = synthetic()
    w = {y: 0.0 for y in transition_years(years)}
    w.update({y: 1.0 for y in transition_years(years)[:3]})
    with pytest.raises(LbwError, match="positive"):
        calibrate(years, values, weights=w)
    with pytest.raises(LbwError, match="positive"):
        calibrate(years, values, default_weight=0.0)


def test_too_few_levels_is_refused():
    years, values = synthetic(5)
    with pytest.raises(LbwError, match="at least 6"):
        calibrate(years, values)


def test_the_same_year_weighted_twice_is_refused_at_the_boundary():
    years, values = synthetic()
    with pytest.raises(LbwError, match="twice"):
        lbw_forward([{"year": y, "value": v} for y, v in zip(years, values)], 5, "X", "s",
                    weights=[{"year": years[10], "weight": 2.0},
                             {"year": years[10], "weight": 3.0}])


# ------------------------------------------------- standard errors and identification

def test_the_three_parameters_are_distinguished_from_zero_on_the_real_series():
    years, values = cepci()
    fit = calibrate(years, values)
    assert fit["not_distinguished_from_zero"] == []
    assert fit["at_bound"] == []
    for name in ("alpha", "H1", "H2"):
        s = fit["standard_errors"][name]
        assert s and abs(fit["params"][name]) / s > 2.0


def test_weighting_widens_the_standard_errors_that_the_inverse_hessian_hides():
    years, values = cepci()
    fit = calibrate(years, values, weights={y: 3.0 for y in range(2015, 2026)})
    naive, sand = fit["standard_errors_naive"]["alpha"], fit["standard_errors"]["alpha"]
    assert sand > 1.5 * naive, (
        "under weighting the sandwich must be materially wider than the inverse Hessian; "
        "quoting the naive standard error would overstate the precision")
    assert fit["standard_errors_basis"].startswith("sandwich")


def test_a_weighted_objective_is_not_offered_as_a_likelihood():
    years, values = synthetic()
    assert calibrate(years, values)["loglik_is_a_likelihood"] is True
    weighted = calibrate(years, values, weights={years[10]: 3.0})
    assert weighted["loglik_is_a_likelihood"] is False
    out = lbw_forward([{"year": y, "value": v} for y, v in zip(years, values)], 5, "X", "s",
                      weights=[{"year": years[10], "weight": 3.0}])
    assert any("quasi-likelihood" in w for w in out["warnings"])
    assert out["calibration"]["uniform_weights"] is False


# ------------------------------------------------------ the record's required shape

def test_the_response_carries_every_field_the_calibration_record_requires():
    years, values = cepci()
    out = lbw_forward([{"year": y, "value": v} for y, v in zip(years, values)], 5,
                      "CEPCI", "GEX record")
    cal = out["calibration"]
    # index_calibration.record() refuses a response missing any of these.
    for key in ("observations", "loglik", "params", "standard_errors",
                "parameters_on_a_bound", "bounds", "fixed", "series_sha256", "method"):
        assert key in cal and cal[key] is not None, key
    assert out["model"] and "LBW" in out["model"]
    assert all(isinstance(v, float) for v in cal["standard_errors"].values())
    assert cal["weights"]["weights_sha256"]


def test_the_series_hash_is_the_same_function_as_the_two_factor_fit_uses():
    years, values = cepci()
    out = lbw_forward([{"year": y, "value": v} for y, v in zip(years, values)], 5, "CEPCI", "s")
    assert out["calibration"]["series_sha256"] == series_sha256(years, values), \
        "the same input must hash the same way whichever model is fitted to it"


def test_the_two_models_are_not_offered_as_comparable():
    years, values = cepci()
    out = lbw_forward([{"year": y, "value": v} for y, v in zip(years, values)], 5, "CEPCI", "s")
    assert "NOT comparable" in out["provenance"]["model"]
    assert "p05/p95" in out["provenance"]["band"]


def test_the_forward_is_anchored_at_the_last_observation():
    years, values = cepci()
    fit = calibrate(years, values)
    rows = forward(fit, values, 5)
    # Row 0 is the anchor -- the last OBSERVED level, no band (JML, 8 Dec 2026, adopting the
    # v0.2 package's shape). So a 5-year horizon is 6 rows and the first FORECAST is rows[1].
    assert [r["year"] for r in rows] == list(range(years[-1], years[-1] + 6))
    anchor = rows[0]
    assert anchor["horizon"] == 0 and anchor["basis"] == "OBSERVED"
    assert anchor["expected"] == anchor["p05"] == anchor["p95"] == values[-1]
    first = rows[1]
    assert first["horizon"] == 1 and first["basis"] == "MODEL"
    assert first["p05"] < first["median"] < first["p95"]
    # One year out, the median is the last level carried forward by one modelled growth.
    mu = fit["derived"]["theta"] + fit["derived"]["phi"] * (
        fit["last_observed_log_growth"] - fit["derived"]["theta"])
    assert first["median"] == pytest.approx(values[-1] * math.exp(mu), rel=1e-12)


def test_the_horizon_must_be_at_least_one_year():
    years, values = synthetic()
    with pytest.raises(LbwError, match="at least one year"):
        forward(calibrate(years, values), values, 0)
