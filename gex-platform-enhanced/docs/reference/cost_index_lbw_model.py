#!/usr/bin/env python3
"""The reduced LBW cost-index model: equations, calibration, forward, standard errors.

Self-contained on purpose. It needs numpy and scipy and nothing else -- no GEX import, no
database, no network -- so a colleague or a lender's adviser can read it, run it and reproduce
every published number from the index history alone.

    python3 cost_index_lbw_model.py [path/to/cepci_annual.csv]

The platform runs the same mathematics from
`gex_pf_engine/backend/pf_engine/pricing/cost_index_lbw.py`, reached over HTTP at
`POST /pf/index/forward-lbw`. That module adds the provenance a record needs (series hash,
weight hash, refusals) and is the one the platform calls. This file is the readable one.
Supplied by JML as `gabillon_weighted.py` on 5 December 2026; reviewed and rebuilt here.

"The same mathematics" is TESTED, not asserted: `tests/test_cost_index_lbw_parity.py` in the
engine repo loads this file and compares the two on seven weightings the published fixture never
visits, and pins the optimiser contract as well as the results -- moving X0 here changes none of
the numbers on a well-behaved series, so comparing answers alone would not see them drift.

THE MODEL
---------
The state is the index's annual LOG GROWTH, reverting to a long-run mean -- not the index
level. A cost index is not traded: there is no spot, no storage, no convenience yield and no
futures curve to fit, so a two-factor commodity structure has nothing in this series to
identify it against.

    g[t] = ln( I[t] / I[t-1] )                      annual log growth
    dg   = (H2 - alpha*g) dt + H1 dW                Ornstein-Uhlenbeck on that growth

    phi   = exp(-alpha)                             one-year persistence of growth
    theta = H2 / alpha                              long-run log growth
    c     = (1 - phi) * theta
    q     = H1^2 * (1 - exp(-2*alpha)) / (2*alpha)   one-year innovation variance

    r[t]  = g[t] - phi*g[t-1] - c                   one-step prediction residual
    NLL   = 0.5 * sum_t w[t] * ( ln(2*pi*q) + r[t]^2 / q )

Three parameters: alpha > 0, H1 > 0, H2 free (an index may shrink in the long run). With N
annual levels there are N-2 residuals: the first two levels are lag-only and carry no weight.

THE FORECAST
------------
Anchored at the last observed level and the last observed growth. A weight changes what the
dynamics were estimated from; it never changes where the index now stands.

    mu[0] = g[last]                                 the last observed growth
    mu[k] = theta + phi*(mu[k-1] - theta)
    M[k]  = M[k-1] + mu[k]                           expected cumulative log growth
    W[k]  = 1 + phi*W[k-1]                           W[0] = 0
    V[k]  = V[k-1] + q*W[k]^2                        variance of M[k]

    expected[k] = I0 * exp(M[k] + V[k]/2)            the mean of a lognormal
    median[k]   = I0 * exp(M[k])
    p05, p95    = I0 * exp(M[k] -/+ 1.6449*sqrt(V[k]))
    P10, P90    = I0 * exp(M[k] -/+ 1.2816*sqrt(V[k]))

BOTH bands are returned and both are labelled, because the difference is not cosmetic: GEX
prices capital exposure at the 95th percentile, and the reference workbook reports the 90th.
On the uniform 63-point fit they differ by 9.1% at 2040 (p95 1987.7 against P90 1822.2).
Quote one or the other; never carry a P90 in a column that says 95%.
"""
from __future__ import annotations

import csv
import math
import pathlib
import sys
from typing import Mapping, Optional, Sequence

import numpy as np
from scipy.optimize import minimize

Z95 = 1.6448536269514722   # Phi^-1(0.95): GEX's band
Z90 = 1.2815515655446004   # Phi^-1(0.90): the reference workbook's band

# One cap across this file, pf_engine.pricing.cost_index_lbw and the v0.2 package, which
# allowed 1-100 against this file's 1-15 and the specification's proposed 30 (JML, 8 Dec 2026).
# A long horizon is a research range: the band there is wider than the level.
MAX_HORIZON_YEARS = 100

# A condition number means nothing without its matrix AND its norm, and the two
# implementations of this model disagreed on both. This is the 2-norm of the numerical Hessian
# in the REPORTED parameters. The v0.2 package reports the infinity norm of an ANALYTIC
# Hessian in the natural parameters (phi, c, q): a different matrix in a different
# parameterisation, ~30x larger on the CEPCI record (121,769 against 3,865), and not
# comparable with this one. One convention, named in the payload.
CONDITION_BASIS = ("2-norm of the numerical Hessian of the weighted negative log-likelihood, "
                   "in the reported parameters (alpha, H1, H2)")
PENALTY = 1e100

# The optimiser contract the published fixture was produced under. Changing any of these
# changes the published numbers, so they are constants and not arguments.
X0 = (1.0, 0.05, 0.03)
MAXITER, XATOL, FATOL = 5000, 1e-8, 1e-10

MIN_LEVELS = 6             # four weighted residuals need six levels
MIN_POSITIVE_WEIGHTS = 4

# The five rows proposed to the GEX reference registry on 4 December 2026 from the Gabillon
# two-factor fit of the SAME 63 points: (p05, expected, p95). Quoted here only so this file can
# show that two different models give the same answer. Nothing here reads the registry.
GABILLON_PROPOSED = {2026: (778.2, 837.3, 899.2), 2027: (764.6, 866.4, 981.7),
                     2028: (756.0, 897.8, 1066.2), 2029: (761.8, 930.5, 1136.6),
                     2030: (770.5, 964.7, 1187.1)}


class LbwError(ValueError):
    """The input is refused. There is no silently repaired fit."""


# --------------------------------------------------------------------------- the likelihood

def growth(levels: Sequence[float]) -> np.ndarray:
    a = np.asarray(levels, float)
    return np.log(a[1:] / a[:-1])


def contributions(p, levels: Sequence[float]) -> np.ndarray:
    """One negative log-likelihood contribution per residual, in year order.

    Separate from the total so the sandwich standard errors can use the individual gradients,
    and so a total can be checked against its own parts.
    """
    if hasattr(p, "get"):
        a, h1, h2 = float(p["alpha"]), float(p["H1"]), float(p["H2"])
    else:
        a, h1, h2 = (float(x) for x in p)
    y = growth(levels)
    if a <= 0 or h1 <= 0:
        return np.full(len(y) - 1, PENALTY)
    phi = math.exp(-a)
    q = h1 * h1 * (-math.expm1(-2 * a)) / (2 * a)
    if not (q > 0 and math.isfinite(q)):
        return np.full(len(y) - 1, PENALTY)
    r = y[1:] - phi * y[:-1] - h2 / a * (1 - phi)
    return 0.5 * (math.log(2 * math.pi * q) + r * r / q)


def nll(p, levels: Sequence[float], w: np.ndarray) -> float:
    c = contributions(p, levels)
    if not np.all(np.isfinite(c)) or np.any(c >= PENALTY):
        return PENALTY
    v = float(np.sum(w * c))
    return v if math.isfinite(v) else PENALTY


# ------------------------------------------------------------------------------- the weights

def _year(y, what: str = "year") -> int:
    """A calendar year, refused rather than truncated.

    `int(1990.5)` is 1990 and says nothing. The window, the weights and the series hash are all
    keyed on years, so a silently truncated one moves the fit while every year printed beside it
    still reads correct. Booleans are integers in Python and are refused by name.
    """
    if isinstance(y, bool):
        raise LbwError(f"{what} must be a calendar year, got the boolean {y!r}")
    if isinstance(y, int):
        return y
    try:
        f = float(y)
    except (TypeError, ValueError):
        raise LbwError(f"{what} must be a calendar year, got {y!r}") from None
    if not math.isfinite(f) or f != int(f):
        raise LbwError(f"{what} must be a whole calendar year, got {y!r}")
    return int(f)


def transition_years(years: Sequence[int]) -> list[int]:
    """The years a weight may name. The first two levels are lag-only, not zero-weighted."""
    return [_year(y) for y in years][2:]


def effective_weights(years: Sequence[int], overrides: Optional[Mapping[int, float]] = None,
                      default_weight: float = 1.0) -> np.ndarray:
    ends = transition_years(years)
    o = {_year(k, "a weight's year"): float(v) for k, v in (overrides or {}).items()}
    unknown = sorted(set(o) - set(ends))
    if unknown:
        raise LbwError(f"a weight may only name a transition end year "
                       f"({ends[0]}-{ends[-1]}); refused: {unknown}")
    if not math.isfinite(default_weight) or default_weight < 0:
        raise LbwError("the default weight must be finite and not negative")
    w = np.array([o.get(y, float(default_weight)) for y in ends], float)
    if not np.all(np.isfinite(w)) or np.any(w < 0):
        raise LbwError("every weight must be finite and not negative")
    if np.count_nonzero(w) < MIN_POSITIVE_WEIGHTS:
        raise LbwError(f"at least {MIN_POSITIVE_WEIGHTS} residuals must carry a positive weight")
    return w


# ------------------------------------------------------------- calibration and its precision

def _simplex(fun, x0=X0) -> dict:
    """Classical Nelder-Mead on scaled coordinates, as the published fixture was run.

    Not the adaptive variant. Each coordinate is scaled by max(|x0_i|, 0.05), so H2's scale is
    0.05 and not 0.03; the initial simplex is a 5% step along each scaled axis, flipped where
    that step is infeasible.
    """
    x = np.asarray(x0, float)
    s = np.maximum(np.abs(x), 0.05)
    expand = lambda z: x + s * np.asarray(z, float)
    f = lambda z: fun(expand(z))
    if f(np.zeros(len(x))) >= PENALTY:
        raise LbwError("the initial parameters are infeasible for this series")
    v = np.vstack([np.zeros(len(x)), 0.05 * np.eye(len(x))])
    for i in range(1, len(v)):
        if f(v[i]) >= PENALTY:
            v[i] *= -1
        if f(v[i]) >= PENALTY:
            raise LbwError("no feasible starting simplex could be built")
    r = minimize(f, v[0], method="Nelder-Mead",
                 options=dict(initial_simplex=v, maxiter=MAXITER, xatol=XATOL,
                              fatol=FATOL, adaptive=False))
    return {"parameters": expand(r.x).tolist(), "objective": float(r.fun),
            "iterations": int(r.nit), "evaluations": int(r.nfev),
            "converged": bool(r.success and r.fun < PENALTY), "message": str(r.message)}


def standard_errors(p, levels: Sequence[float], w: np.ndarray) -> dict:
    """Sandwich and naive standard errors, by central differences.

    QUOTE THE SANDWICH. Weighting the likelihood makes this an M-estimator rather than maximum
    likelihood, and the inverse Hessian then understates the standard error of alpha by a factor
    of two on the published example configurations. With uniform weights the sandwich is the
    usual heteroskedasticity-robust one and the two are close.

        A = sum_t w[t] * d2 l[t]          B = sum_t w[t]^2 * g[t] g[t]'
        var = A^-1 B A^-1                 naive = A^-1
    """
    p = np.asarray(p if not hasattr(p, "get") else [p["alpha"], p["H1"], p["H2"]], float)
    k = len(p)
    h = np.maximum(np.abs(p) * 1e-4, 1e-7)
    A = np.zeros((k, k))
    for i in range(k):
        for j in range(k):
            ei = np.zeros(k); ei[i] = h[i]
            ej = np.zeros(k); ej[j] = h[j]
            A[i, j] = (nll(p + ei + ej, levels, w) - nll(p + ei - ej, levels, w)
                       - nll(p - ei + ej, levels, w) + nll(p - ei - ej, levels, w)) \
                / (4 * h[i] * h[j])
    G = np.zeros((len(w), k))
    for i in range(k):
        ei = np.zeros(k); ei[i] = h[i]
        G[:, i] = (contributions(p + ei, levels) - contributions(p - ei, levels)) / (2 * h[i])
    try:
        Ai = np.linalg.inv(A)
    except np.linalg.LinAlgError:
        return {"sandwich": [None] * k, "naive": [None] * k, "condition": None}
    se = lambda m: [float(math.sqrt(v)) if v > 0 and math.isfinite(v) else None
                    for v in np.diag(m)]
    B = (G * (w ** 2)[:, None]).T @ G
    return {"sandwich": se(Ai @ B @ Ai), "naive": se(Ai),
            "condition": float(np.linalg.cond(A))}


def analytical(levels, w: np.ndarray) -> Optional[list]:
    """The exact interior maximiser, in closed form. THIS IS THE ANSWER, not a check.

    The conditional likelihood factorises, so there is nothing to search for. Writing the
    transition as y_t = phi y_{t-1} + c + e_t with e_t ~ N(0, q) and c = theta (1 - phi):

      * q enters the weighted sum of squares only as a positive multiplier, so it cancels from
        the first-order conditions in (phi, c), which are then solved exactly by a weighted
        least-squares regression of this year's log growth on last year's and a constant;
      * the derivative in q set to zero gives q as the weighted mean squared residual.

    Returns None where no INTERIOR maximum exists: a regression that does not identify both
    coefficients, phi outside (0, 1) (alpha = -log phi would be non-positive, outside BOUNDS),
    or a degenerate residual variance. `calibrate` falls back to the simplex only there.
    """
    vs = np.asarray(levels, float)
    g = np.log(vs[1:] / vs[:-1])
    x, y = g[:-1], g[1:]
    if len(x) != len(w):
        raise LbwError("the weights and the transitions are different lengths")
    X = np.column_stack((x, np.ones(len(x))))
    sw = np.sqrt(w)
    coef, _, rank, _ = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)
    if rank != 2:
        return None
    phi, c = float(coef[0]), float(coef[1])
    if not 0.0 < phi < 1.0:
        return None
    r = y - X @ coef
    q = float(np.sum(w * r * r) / float(w.sum()))
    if not (q > 0) or not math.isfinite(q):
        return None
    a = -math.log(phi)
    h1 = math.sqrt(2 * a * q / (-math.expm1(-2 * a)))
    h2 = a * c / (1 - phi)
    if not all(math.isfinite(v) for v in (a, h1, h2)):
        return None
    return [a, h1, h2]


def calibrate(years: Sequence[int], values: Sequence[float], *,
              weights: Optional[Mapping[int, float]] = None,
              default_weight: float = 1.0) -> dict:
    ys = [_year(y) for y in years]
    vs = np.asarray([float(v) for v in values], float)
    if len(ys) != len(vs):
        raise LbwError("years and values must be the same length")
    if len(ys) < MIN_LEVELS:
        raise LbwError(f"at least {MIN_LEVELS} annual levels are required")
    if any(b - a != 1 for a, b in zip(ys, ys[1:])):
        raise LbwError("the levels must be consecutive annual years: this model differences "
                       "adjacent years and cannot straddle a gap")
    if not np.all(np.isfinite(vs)) or np.any(vs <= 0):
        raise LbwError("every level must be finite and positive")

    w = effective_weights(ys, weights, default_weight)
    # The closed form IS the maximiser (see `analytical`), so it is canonical and the simplex
    # is the fallback for the one case it cannot reach. Measured on the CEPCI record the two
    # agree to 7e-08 in the parameters and 1.4e-14 in the objective; the v0.2 package's six
    # starts all land on the same point with an objective spread of 4.3e-14, so its
    # `selected_start` is chosen by floating-point noise. The closed form has no start, which
    # is why it is preferred: the fit is then bit-reproducible.
    closed = analytical(vs, w)
    if closed is not None:
        obj = float(nll(closed, vs, w))
        if math.isfinite(obj) and obj < PENALTY:
            fit = {"parameters": closed, "objective": obj, "iterations": 0, "evaluations": 0,
                   "converged": True, "solver": "closed_form",
                   "message": "closed form: weighted least squares in (phi, c), then q as the "
                              "weighted mean squared residual. No search was performed."}
        else:
            closed = None
    if closed is None:
        fit = _simplex(lambda p: nll(p, vs, w))
        fit["solver"] = "nelder_mead_fallback"
        if not fit["converged"]:
            raise LbwError(f"the calibration did not converge: {fit['message']}")
    a, h1, h2 = fit["parameters"]
    # Pre-existing, found on 8 Dec 2026 while testing the fallback: where the search drives
    # alpha towards zero, theta = H2/alpha and long_run_simple_growth = expm1(theta) overflow
    # and `calibrate` raised OverflowError -- a 500, not a refusal. A fit the model cannot
    # express is refused by name.
    try:
        _derived_ok = all(math.isfinite(v) for v in (
            math.exp(-a), h2 / a, math.log(2) / a,
            h1 * h1 * (-math.expm1(-2 * a)) / (2 * a), math.expm1(h2 / a)))
    except (OverflowError, ZeroDivisionError, ValueError):
        _derived_ok = False
    if not _derived_ok:
        raise LbwError(
            "this series does not admit a fit this model can express: the fitted mean "
            f"reversion (alpha = {a!r}) leaves the long-run growth rate unbounded")
    se = standard_errors(fit["parameters"], vs, w)

    names = ("alpha", "H1", "H2")
    uniform = bool(np.allclose(w, w[0]))
    # Equal weights are not weights of ONE. All-2 leaves the fit identical -- only the RATIOS of
    # the weights are a decision -- but doubles the objective, so `loglik` is then twice the
    # log-likelihood and comparing it with another fit's would be meaningless.
    is_likelihood = bool(np.allclose(w, 1.0))
    g = growth(vs)
    return {
        "params": dict(zip(names, (float(a), float(h1), float(h2)))),
        "phi": math.exp(-a), "theta": h2 / a, "q": h1 * h1 * (-math.expm1(-2 * a)) / (2 * a),
        "half_life_years": math.log(2) / a,
        "long_run_log_growth": h2 / a, "long_run_simple_growth": math.expm1(h2 / a),
        "standard_errors": dict(zip(names, se["sandwich"])),
        "standard_errors_naive": dict(zip(names, se["naive"])),
        "t_statistics": {n: (None if not s else float(v) / s)
                         for n, v, s in zip(names, fit["parameters"], se["sandwich"])},
        "not_distinguished_from_zero": [n for n, v, s in zip(names, fit["parameters"],
                                                             se["sandwich"])
                                        if not s or abs(v) <= s],
        "hessian_condition": se["condition"],
        "hessian_condition_basis": CONDITION_BASIS,
        "solver": fit["solver"],
        # With weights of one this is a log-likelihood. Otherwise it is a quasi-likelihood (or,
        # under equal weights that are not one, a scaled one): its magnitude cannot be compared
        # across weightings, nor with the unweighted fit's.
        "objective": fit["objective"], "loglik": -fit["objective"],
        "loglik_is_a_likelihood": is_likelihood,
        "objective_is_scaled_by": (None if is_likelihood or not uniform else float(w[0])),
        "observations": len(ys), "residuals": len(w),
        "first_year": ys[0], "last_year": ys[-1], "last_level": float(vs[-1]),
        "uniform_weights": uniform,
        "effective_sample_size": float(w.sum() ** 2 / float(np.sum(w * w))),
        "positive_weight_count": int(np.count_nonzero(w)),
        "weights": {y: float(x) for y, x in zip(transition_years(ys), w)},
        "observed_log_growth_per_year": float(g.mean()),
        "last_observed_log_growth": float(g[-1]),
        "iterations": fit["iterations"], "evaluations": fit["evaluations"],
    }


def forward(fit: dict, horizon_years: int = 15) -> list[dict]:
    """The forecast table, with the ANCHOR row first.

    Row 0 is the last OBSERVED level at zero horizon, with no band because nothing is forecast
    there, so the table is horizon+1 rows long (JML, 8 Dec 2026, adopting the v0.2 package's
    shape so the two can be read side by side). That is exactly why every row carries `horizon`
    and `basis`: a consumer reading `forward[5]` as "five years out" is wrong here, and wrong
    the other way against the Gabillon forward, which has no anchor row. KEY ON `year`.
    """
    if horizon_years < 1:
        raise LbwError("the horizon must be at least one year")
    if horizon_years > MAX_HORIZON_YEARS:
        raise LbwError(f"the horizon must be at most {MAX_HORIZON_YEARS} years")
    phi, theta, q = fit["phi"], fit["theta"], fit["q"]
    i0, mu = fit["last_level"], fit["last_observed_log_growth"]
    m = v = wv = 0.0
    rows = [{"year": fit["last_year"], "horizon": 0, "basis": "OBSERVED",
             "expected": i0, "median": i0, "p05": i0, "p95": i0, "P10": i0, "P90": i0}]
    for tau in range(1, int(horizon_years) + 1):
        mu = theta + phi * (mu - theta)
        m += mu
        wv = 1.0 + phi * wv
        v += q * wv * wv
        sd = math.sqrt(v)
        rows.append({"year": fit["last_year"] + tau, "horizon": tau, "basis": "MODEL",
                     "expected": i0 * math.exp(m + 0.5 * v),
                     "median": i0 * math.exp(m),
                     "p05": i0 * math.exp(m - Z95 * sd), "p95": i0 * math.exp(m + Z95 * sd),
                     "P10": i0 * math.exp(m - Z90 * sd), "P90": i0 * math.exp(m + Z90 * sd)})
    return rows


# ------------------------------------------------------------------------------ reading a CSV

DEFAULT_CSV = (pathlib.Path(__file__).resolve().parents[2]
               / "backend/data/reference/cepci_annual.csv")


def read_history(path: pathlib.Path) -> tuple[list[int], list[float], dict[int, str]]:
    """year,value[,kind,...] with '#' comment lines. The GEX record's own format."""
    rows: dict[int, tuple[float, str]] = {}
    with open(path, newline="") as fh:
        for r in csv.DictReader(line for line in fh if not line.startswith("#")):
            y = _year(r["year"], f"the year column of {path.name}")
            # A duplicate year used to overwrite silently, so a file holding 1987 twice fitted
            # whichever copy came last and reported the same 63 points either way. A restatement
            # is a new observation citing the one it revises, in the RECORD; a second row for one
            # year in a flat file is a broken file.
            if y in rows:
                raise LbwError(f"{path.name} holds {y} more than once: "
                               f"{rows[y][0]} and then {float(r['value'])}. "
                               "A restatement is a revision in the record, not a second row.")
            rows[y] = (float(r["value"]), (r.get("kind") or "").strip())
    ys = sorted(rows)
    return ys, [rows[y][0] for y in ys], {y: rows[y][1] for y in ys}


# ------------------------------------------------------------------------------- self-check

#: The tolerance the self-check passes at. Named, because the message and the exit code must
#: agree: printing "fixture reproduced" and then exiting 1 is worse than printing nothing.
FIXTURE_TOLERANCE = 1e-4

#: Section 9 of the implementation specification, 5 December 2026:
#: (alpha, H1, H2, N_eff, objective) and the 2040 row (expected, P10, P50, P90).
FIXTURE = {
    "uniform": ({}, (1.199154928, 0.071941080, 0.040619660, 61.0, -103.577133844),
                (1379.95606, 986.91135, 1341.02216, 1822.19044)),
    "2015-2025 weight 3": ({y: 3.0 for y in range(2015, 2026)},
                           (1.356001467, 0.086235246, 0.045012098, 46.2349, -129.889775961),
                           (1374.92764, 954.84748, 1329.76822, 1851.90154)),
    "2021-2023 weight 3": ({y: 3.0 for y in range(2021, 2024)},
                           (1.576091639, 0.096396688, 0.062243400, 52.8118, -101.588242949),
                           (1509.67035, 1053.64133, 1461.29620, 2026.67315)),
}


def main(argv: Sequence[str]) -> int:
    path = pathlib.Path(argv[1]) if len(argv) > 1 else DEFAULT_CSV
    if not path.exists():
        print(f"no index history at {path}")
        return 2
    years, values, kinds = read_history(path)
    derived = [y for y, k in kinds.items() if k == "DERIVED"]
    print(f"history: {path}")
    print(f"  {len(years)} annual levels, {years[0]}-{years[-1]}, last {values[-1]}")
    print(f"  derived (not published) levels: {derived or 'none'}")
    print(f"  realised log growth over the window: "
          f"{growth(values).mean() * 100:.3f}%/yr\n")

    worst = 0.0
    for name, (wcfg, params, row) in FIXTURE.items():
        fit = calibrate(years, values, weights=wcfg or None)
        f = forward(fit, 15)[-1]
        got = (fit["params"]["alpha"], fit["params"]["H1"], fit["params"]["H2"],
               fit["effective_sample_size"], fit["objective"])
        gotrow = (f["expected"], f["P10"], f["median"], f["P90"])
        d = max([abs(x - y) for x, y in zip(got, params)]
                + [abs(x - y) for x, y in zip(gotrow, row)])
        worst = max(worst, d)
        ts = fit["t_statistics"]
        print(f"{name}")
        print(f"  alpha {got[0]:.9f}  H1 {got[1]:.9f}  H2 {got[2]:.9f}")
        print(f"  t-statistics (sandwich): " + "  ".join(
            f"{k} {v:5.2f}" for k, v in ts.items()))
        print(f"  N_eff {got[3]:.4f}   objective {got[4]:.9f}   "
              f"{'log-likelihood' if fit['loglik_is_a_likelihood'] else 'QUASI-likelihood'}")
        print(f"  half-life {fit['half_life_years']:.2f} y   "
              f"long-run growth {fit['long_run_simple_growth'] * 100:.3f}%/yr")
        if fit["not_distinguished_from_zero"]:
            print(f"  NOT distinguished from zero: "
                  f"{', '.join(fit['not_distinguished_from_zero'])}")
        print(f"  2040  expected {gotrow[0]:.5f}  P10 {gotrow[1]:.5f}  "
              f"P50 {gotrow[2]:.5f}  P90 {gotrow[3]:.5f}")
        print(f"  largest difference against the published fixture: {d:.2e}\n")

    ok = worst < FIXTURE_TOLERANCE
    print(f"fixture {'reproduced' if ok else 'NOT REPRODUCED'}; worst difference anywhere "
          f"{worst:.2e}, tolerance {FIXTURE_TOLERANCE:.0e}\n")
    if not ok:
        print("The published fixture was not reproduced. Nothing below should be relied on.\n")

    fit = calibrate(years, values)
    print("uniform fit, the years GEX would price, against the Gabillon two-factor rows "
          "proposed from the same 63 points:")
    print(f"  {'year':4s}  {'p05':>8s} {'expected':>9s} {'p95':>8s}   "
          f"{'Gabillon expected':>17s}  {'difference':>10s}")
    for r in forward(fit, 5):
        g = GABILLON_PROPOSED.get(r["year"])
        diff = f"{(r['expected'] / g[1] - 1) * 100:+9.2f}%" if g else "          "
        print(f"  {r['year']}  {r['p05']:8.1f} {r['expected']:9.1f} {r['p95']:8.1f}   "
              f"{(g[1] if g else float('nan')):17.1f}  {diff}")
    print("\nTwo different models, built on different states, agree to about 0.1% on the")
    print("central path and 0.3% on the band. Both are, in effect, extrapolating the realised")
    print("long-run drift: the half-life is well under a year, so last year's growth is")
    print("forgotten by the second forecast year. The forward's content is the band.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
