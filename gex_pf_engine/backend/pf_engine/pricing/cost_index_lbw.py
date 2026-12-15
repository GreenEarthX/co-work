"""Reduced LBW forecast of an engineering cost index, with optional year weights.

JML supplied this model on 5 December 2026 (`gabillon_weighted.py`, spec v1.0) as the
calibration behind his own CEPCI workbook. It is NOT the Gabillon two-factor model in
`pricing/gabillon/history.py` and shares nothing with it but the SciPy simplex: different
state, different likelihood, different parameters. Both are forecasts under P; neither is a
traded forward curve, because a cost index is not traded.

The state is mean-reverting annual LOG GROWTH, not the index level:

    dg = (H2 - alpha*g) dt + H1 dW          phi = exp(-alpha)
    theta = H2/alpha                        c   = (1 - phi)*theta
    q = H1^2 * (1 - exp(-2*alpha)) / (2*alpha)
    r[t] = g[t] - phi*g[t-1] - c
    NLL  = 0.5 * sum_t w[t] * (ln(2*pi*q) + r[t]^2 / q)

Why it is worth having beside the two-factor fit, measured on the GEX 63-point CEPCI record
(1963-2025) on 5 Dec 2026: all THREE of its parameters are distinguished from zero (t 2.3 to
3.7 on sandwich standard errors), where the two-factor fit on the same points estimates only
three of five -- sigma_S sits on its floor and rho's standard error is 108. Parsimony, not
accuracy: a rolling-origin backtest over 45 one-year-ahead test dates (1981-2025, expanding
window, both models refitted at every origin) puts the two models within 4.9% on RMSE with a
paired t of -1.57, and NEITHER beats forecasting the historical mean log growth. Do not claim
this model forecasts better. It is easier to defend.

THREE THINGS THAT MUST NOT BE QUIETLY CHANGED
---------------------------------------------
1. The band is p05/p95 (Z95), as everywhere else in GEX. The reference `cepci_curve` uses
   1.2815... = Phi^-1(0.90). `funding.index_exposure` prices construction "at the index's 95%",
   so a P90 in that column understates the capital exposure -- by 9.1% at 2040 on the uniform
   fit (p95 1987.7 against a P90 of 1822.2). A band is not a band; say which one.
2. Only the RATIOS of weights are a decision. Scaling every weight by a constant scales the
   objective by that constant and leaves the optimum unchanged (verified to 2e-8: default 1 /
   override 3 gives the same fit as default 7 / override 21). So `weights_sha256` hashes the
   MEAN-NORMALISED weights -- two configurations that are the same decision must not record as
   two different ones.
3. A weighted objective is a quasi-likelihood. Its magnitude is not comparable across weight
   configurations or against the uniform fit, and the inverse Hessian understates its standard
   errors badly (alpha 0.411 naive against 0.856 sandwich on the 2015-2025 x3 configuration).
   Standard errors here are the sandwich; the naive ones are reported only to be compared.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Optional, Sequence

import numpy as np
from scipy.optimize import minimize

from pf_engine.pricing.gabillon.history import series_sha256

# Phi^-1(0.95). The platform's band, not the workbook's Phi^-1(0.90). See note 1 above.
Z95 = 1.6448536269514722
PENALTY = 1e100

# alpha and H1 must be positive; H2 may be negative (an index can shrink in the long run).
# Nelder-Mead is unconstrained, so nothing sits exactly on a bound the way L-BFGS-B's
# parameters do -- a parameter is flagged when the solver has pushed it against the floor.
BOUNDS = {"alpha": (0.0, None), "H1": (0.0, None), "H2": (None, None)}
AT_BOUND = {"alpha": 1e-6, "H1": 1e-6}

# A condition number means nothing without its matrix AND its norm, and the two
# implementations of this model disagree on BOTH. Ours is the 2-norm of the numerical Hessian
# in the REPORTED parameters, which is what a reader of those parameters wants to know. The
# v0.2 package reports the infinity norm of an ANALYTIC Hessian in the natural parameters
# (phi, c, q), pushed to (alpha, H1, H2) only for the standard errors -- a different matrix in
# a different parameterisation, numerically ~30x larger on the CEPCI record (121,769 against
# 3,865). The two are not comparable and must never be put in one column. JML, 8 Dec 2026:
# one convention, the 2-norm, named in the payload.
CONDITION_BASIS = ("2-norm of the numerical Hessian of the weighted negative log-likelihood, "
                   "in the reported parameters (alpha, H1, H2)")

# The specification's optimiser contract, which the acceptance fixture depends on. Classical
# Nelder-Mead on scaled coordinates, not the adaptive variant.
X0 = (1.0, 0.05, 0.03)
MAXITER = 5000
XATOL = 1e-8
FATOL = 1e-10
MIN_LEVELS = 6            # four weighted transitions need six levels
# One cap across this model, the reference implementation and the v0.2 package (JML, 8 Dec
# 2026). It was 15 here, 100 there and 30 in the specification; three caps is none. The
# router imports THIS constant rather than declaring its own, so there is one number.
MAX_HORIZON_YEARS = 100
MIN_POSITIVE_WEIGHTS = 4


class LbwError(ValueError):
    """The input or the configuration is refused. Never a silently repaired fit."""


def _year(y: Any, what: str = "year") -> int:
    """A calendar year, refused rather than truncated.

    `int(1990.5)` is 1990 and says nothing. A window, a weight and a series hash are all keyed
    on years, so a silently truncated one moves the fit while every year printed beside it still
    reads correct -- the same failure mode as a restated level inside an unchanged window.
    Booleans are integers in Python and are refused by name.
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


def _levels(years: Sequence[int], values: Sequence[float]) -> tuple[list[int], np.ndarray]:
    ys = [_year(y) for y in years]
    vs = np.asarray([float(v) for v in values], float)
    if len(ys) != len(vs):
        raise LbwError("years and values must be the same length")
    if len(ys) < MIN_LEVELS:
        raise LbwError(f"at least {MIN_LEVELS} annual levels are required, got {len(ys)}")
    if any(b - a != 1 for a, b in zip(ys, ys[1:])):
        raise LbwError("the levels must be consecutive annual years with no gap; "
                       "this model differences adjacent years and cannot straddle one")
    if not np.all(np.isfinite(vs)) or np.any(vs <= 0):
        raise LbwError("every level must be finite and positive")
    return ys, vs


def transition_years(years: Sequence[int]) -> list[int]:
    """The years a weight can be attached to: one residual per year from the third on.

    A residual needs the growth of its own year and of the year before, so it needs three
    levels. The first two years are lag-only -- they carry no weight and are not zero-weighted.
    """
    return [_year(y) for y in years][2:]


def effective_weights(years: Sequence[int], overrides: Optional[dict[int, float]] = None,
                      default_weight: float = 1.0) -> np.ndarray:
    ends = transition_years(years)
    o = ({} if overrides is None else
         {_year(k, "a weight's year"): float(v) for k, v in overrides.items()})
    unknown = sorted(set(o) - set(ends))
    if unknown:
        raise LbwError(
            f"weights may only name a transition end year ({ends[0]}-{ends[-1]}); "
            f"refused: {unknown}. The first two levels of the window are lag-only.")
    if not math.isfinite(default_weight) or default_weight < 0:
        raise LbwError("the default weight must be finite and not negative")
    w = np.array([o.get(y, float(default_weight)) for y in ends], float)
    if not np.all(np.isfinite(w)) or np.any(w < 0):
        raise LbwError("every weight must be finite and not negative")
    if np.count_nonzero(w) < MIN_POSITIVE_WEIGHTS:
        raise LbwError(f"at least {MIN_POSITIVE_WEIGHTS} transitions must carry a positive "
                       f"weight, got {int(np.count_nonzero(w))}")
    return w


def weights_sha256(years: Sequence[int], w: Sequence[float]) -> str:
    """A hash of the weight DECISION, which is the mean-normalised weights.

    Normalised because the absolute level carries no information: it scales the objective and
    leaves the fit identical. Hashing the raw weights would record one decision as two.
    """
    a = np.asarray(w, float)
    if a.sum() <= 0:
        raise LbwError("the weights sum to zero")
    norm = a * (len(a) / a.sum())
    pairs = [[int(y), float(f"{v:.12g}")] for y, v in zip(transition_years(years), norm)]
    return hashlib.sha256(json.dumps(pairs, separators=(",", ":")).encode()).hexdigest()


def triple(p) -> tuple[float, float, float]:
    """(alpha, H1, H2) from either an ordered sequence or a `calibrate` result's params dict.

    `calibrate` returns params as a mapping and these two take a sequence; iterating a mapping
    yields its keys, so passing one straight through failed on float('alpha') instead of saying
    so. Accept both rather than leave that edge for a caller to find.
    """
    if hasattr(p, "get"):
        return (float(p["alpha"]), float(p["H1"]), float(p["H2"]))
    a, h1, h2 = p
    return (float(a), float(h1), float(h2))


def contributions(p, levels: np.ndarray) -> np.ndarray:
    """The per-transition negative log-likelihood contributions, one per weighted year.

    Kept separate from the total because the sandwich standard errors need the individual
    gradients, and because a total alone cannot be checked against its own parts.
    """
    a, h1, h2 = triple(p)
    if a <= 0 or h1 <= 0:
        return np.full(max(len(levels) - 2, 0), PENALTY)
    y = np.log(levels[1:] / levels[:-1])
    phi = math.exp(-a)
    q = h1 * h1 * (-math.expm1(-2 * a)) / (2 * a)
    if not (q > 0) or not math.isfinite(q):
        return np.full(len(y) - 1, PENALTY)
    r = y[1:] - phi * y[:-1] - h2 / a * (1 - phi)
    return 0.5 * (math.log(2 * math.pi * q) + r * r / q)


def nll(p, levels: np.ndarray, w: np.ndarray) -> float:
    c = contributions(p, levels)
    if not np.all(np.isfinite(c)) or np.any(c >= PENALTY):
        return PENALTY
    v = float(np.sum(w * c))
    return v if math.isfinite(v) else PENALTY


def _simplex(fun, x0: Sequence[float]) -> dict[str, Any]:
    """The reference implementation's scaled classical simplex, reproduced.

    Reproduced rather than imported so the engine has no dependency on a file outside the
    repository, and pinned by a parity test against the specification's own fixture. The scale
    of H2 is 0.05, not 0.03: the reference takes max(|x0|, 0.05) per coordinate.
    """
    x = np.asarray(x0, float)
    s = np.maximum(np.abs(x), 0.05)

    def expand(z: np.ndarray) -> np.ndarray:
        return x + s * np.asarray(z, float)

    def f(z):
        return fun(expand(z))

    if f(np.zeros(len(x))) >= PENALTY:
        raise LbwError("the initial parameters are infeasible for this series")
    vertices = np.vstack([np.zeros(len(x)), 0.05 * np.eye(len(x))])
    for i in range(1, len(vertices)):
        if f(vertices[i]) >= PENALTY:
            vertices[i] *= -1
        if f(vertices[i]) >= PENALTY:
            raise LbwError("no feasible starting simplex could be built for this series")
    initial = f(vertices[0])
    r = minimize(f, vertices[0], method="Nelder-Mead",
                 options=dict(initial_simplex=vertices, maxiter=MAXITER,
                              xatol=XATOL, fatol=FATOL, adaptive=False))
    return {"parameters": expand(r.x).tolist(), "objective": float(r.fun),
            "initial_objective": float(initial), "iterations": int(r.nit),
            "evaluations": int(r.nfev), "converged": bool(r.success and r.fun < PENALTY),
            "message": str(r.message)}


def analytical(levels: np.ndarray, w: np.ndarray) -> Optional[list[float]]:
    """The exact interior maximiser, in closed form. THIS IS THE ANSWER, not a check.

    The conditional likelihood factorises, so there is nothing to search for. Write the
    transition as

        y_t = phi y_{t-1} + c + e_t,   e_t ~ N(0, q),   c = theta (1 - phi)

    Given any q > 0, q enters the weighted sum of squares only as a positive multiplier, so it
    cancels from the first-order conditions in (phi, c): those are solved exactly by a weighted
    least-squares regression of this year's log growth on last year's and a constant. Setting
    the derivative in q to zero then gives q as the weighted mean squared residual. Both
    sub-problems are closed-form, so the joint maximum is too.

    Returns None where no INTERIOR maximum exists -- a regression that does not identify both
    coefficients, phi outside (0, 1) (alpha = -log phi would then be non-positive, outside
    BOUNDS), or a degenerate residual variance. `calibrate` falls back to the simplex there,
    which is the only case the simplex is still needed for: with positivity-only bounds an
    interior closed-form solution always satisfies BOUNDS.
    """
    g = np.log(levels[1:] / levels[:-1])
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


def _standard_errors(p, levels: np.ndarray, w: np.ndarray) -> dict[str, Any]:
    """Naive (inverse Hessian) and sandwich standard errors, by central differences.

    The sandwich is the one to quote. Weighting makes this an M-estimator, not maximum
    likelihood, and the inverse Hessian then understates the standard error of alpha by a
    factor of two on the specification's own example configurations.
    """
    p = np.asarray(triple(p), float)
    k = len(p)
    h = np.maximum(np.abs(p) * 1e-4, 1e-7)

    def total(d):
        return nll(p + d, levels, w)

    A = np.zeros((k, k))
    for i in range(k):
        for j in range(k):
            ei = np.zeros(k); ei[i] = h[i]
            ej = np.zeros(k); ej[j] = h[j]
            A[i, j] = (total(ei + ej) - total(ei - ej) - total(-ei + ej) + total(-ei - ej)) \
                / (4 * h[i] * h[j])
    G = np.zeros((len(w), k))
    for i in range(k):
        ei = np.zeros(k); ei[i] = h[i]
        G[:, i] = (contributions(p + ei, levels) - contributions(p - ei, levels)) / (2 * h[i])
    try:
        Ai = np.linalg.inv(A)
    except np.linalg.LinAlgError:
        return {"sandwich": None, "naive": None, "condition": None,
                "condition_basis": CONDITION_BASIS,
                "note": "the Hessian is singular: these parameters are not jointly identified"}
    B = (G * (w ** 2)[:, None]).T @ G
    def pos(m):
        d = np.diag(m)
        return [float(math.sqrt(v)) if v > 0 and math.isfinite(v) else None for v in d]
    return {"sandwich": pos(Ai @ B @ Ai), "naive": pos(Ai),
            "condition": float(np.linalg.cond(A)), "condition_basis": CONDITION_BASIS,
            "note": None}


def calibrate(years: Sequence[int], values: Sequence[float], *,
              weights: Optional[dict[int, float]] = None,
              default_weight: float = 1.0) -> dict[str, Any]:
    ys, levels = _levels(years, values)
    w = effective_weights(ys, weights, default_weight)
    # The closed form IS the maximiser (see `analytical`), so it is the canonical path and the
    # simplex is the fallback for the one case it cannot reach. Taking the search as canonical
    # cost reproducibility for nothing: measured on the CEPCI record the two agree to 7e-08 in
    # the parameters and 1.4e-14 in the objective, and the six starts of the v0.2 package all
    # land on the same point with an objective spread of 4.3e-14 -- so its `selected_start` is
    # chosen by floating-point noise, not by the likelihood. The closed form has no start.
    closed = analytical(levels, w)
    if closed is not None:
        fit = {"parameters": closed, "objective": float(nll(closed, levels, w)),
               "initial_objective": None, "iterations": 0, "evaluations": 0,
               "converged": True, "solver": "closed_form",
               "message": "closed form: weighted least squares in (phi, c), then q as the "
                          "weighted mean squared residual. No search was performed."}
        if not math.isfinite(fit["objective"]) or fit["objective"] >= PENALTY:
            closed = None
    if closed is None:
        fit = _simplex(lambda p: nll(p, levels, w), X0)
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
    se = _standard_errors(fit["parameters"], levels, w)

    names = ("alpha", "H1", "H2")
    sand = se["sandwich"] or [None] * 3
    uniform = bool(np.allclose(w, w[0]))
    # Equal weights are not the same thing as weights of ONE. All-2 leaves the fit identical
    # (only the RATIOS of the weights are a decision) but doubles the objective, so what is
    # reported as `loglik` is then 2x the log-likelihood. Reported as a likelihood it would be
    # compared with another fit's and the comparison would be meaningless. The weights hash
    # already normalises by the mean for the same reason; this is the other half of that.
    is_likelihood = bool(np.allclose(w, 1.0))
    growth = np.log(levels[1:] / levels[:-1])
    nz = int(np.count_nonzero(w))
    n_eff = float(w.sum() ** 2 / float(np.sum(w * w)))
    return {
        "params": {"alpha": float(a), "H1": float(h1), "H2": float(h2)},
        "derived": {"phi": math.exp(-a), "theta": h2 / a,
                    "q": h1 * h1 * (-math.expm1(-2 * a)) / (2 * a),
                    "mean_reversion_half_life_years": math.log(2) / a,
                    "long_run_log_growth": h2 / a,
                    "long_run_simple_growth": math.expm1(h2 / a)},
        "standard_errors": {n: s for n, s in zip(names, sand)},
        "standard_errors_naive": {n: s for n, s in zip(names, se["naive"] or [None] * 3)},
        "standard_errors_basis": "sandwich (A^-1 B A^-1); weighting makes this an M-estimator",
        "hessian_condition": se["condition"],
        "hessian_condition_basis": se.get("condition_basis", CONDITION_BASIS),
        "solver": fit["solver"],
        "at_bound": [n for n, v in zip(names, fit["parameters"])
                     if n in AT_BOUND and abs(v) <= AT_BOUND[n]],
        "not_distinguished_from_zero": [n for n, v, s in zip(names, fit["parameters"], sand)
                                        if s is None or s <= 0 or abs(v) <= s],
        "objective": fit["objective"], "loglik": -fit["objective"],
        "loglik_is_a_likelihood": is_likelihood,
        "observations": len(ys), "transitions": len(w),
        "first_year": ys[0], "last_year": ys[-1],
        "uniform_weights": uniform,
        "weights": {"effective": [{"year": y, "weight": float(x)}
                                  for y, x in zip(transition_years(ys), w)],
                    "default_weight": float(default_weight),
                    "overrides": {int(k): float(v) for k, v in (weights or {}).items()},
                    "effective_sample_size": n_eff,
                    "positive_weight_count": nz,
                    "weights_sha256": weights_sha256(ys, w)},
        "observed_log_growth_per_year": float(growth.mean()),
        "last_observed_log_growth": float(growth[-1]),
        "iterations": fit["iterations"], "evaluations": fit["evaluations"],
        "initial_objective": fit["initial_objective"], "message": fit["message"],
    }


def forward(fit: dict[str, Any], levels: Sequence[float], horizon_years: int) -> list[dict]:
    """The forecast table, anchored at the last observed level and the last observed growth.

    The anchor is the last observation even when its own transition carries zero weight: a
    weight changes what the dynamics were estimated from, never where the index now stands.
    """
    if horizon_years < 1:
        raise LbwError("the horizon must be at least one year")
    if horizon_years > MAX_HORIZON_YEARS:
        raise LbwError(f"the horizon must be at most {MAX_HORIZON_YEARS} years")
    phi, theta, q = fit["derived"]["phi"], fit["derived"]["theta"], fit["derived"]["q"]
    i0 = float(np.asarray(levels, float)[-1])
    mu = fit["last_observed_log_growth"]
    m = v = wv = 0.0
    # Row 0 is the ANCHOR: the last observed level itself, at zero horizon, with no band
    # because nothing is forecast there. JML, 8 Dec 2026, adopting the v0.2 package's shape so
    # the two tables can be read side by side. It makes the table one row longer than the
    # horizon, which is exactly why every row carries `horizon` and `basis`: a consumer that
    # takes `forward[5]` to mean "five years out" is wrong here and wrong in the other
    # direction against the Gabillon forward, which has no anchor row. KEY ON `year`.
    out = [{"year": fit["last_year"], "horizon": 0, "basis": "OBSERVED",
            "expected": i0, "median": i0, "p05": i0, "p95": i0}]
    for tau in range(1, int(horizon_years) + 1):
        mu = theta + phi * (mu - theta)
        m += mu
        wv = 1.0 + phi * wv
        v += q * wv * wv
        sd = math.sqrt(v)
        out.append({"year": fit["last_year"] + tau, "horizon": tau, "basis": "MODEL",
                    "expected": i0 * math.exp(m + 0.5 * v),
                    "p05": i0 * math.exp(m - Z95 * sd),
                    "median": i0 * math.exp(m),
                    "p95": i0 * math.exp(m + Z95 * sd)})
    return out


def _engine_version() -> str:
    from pf_engine import __version__
    return f"pf_engine {__version__}"


def lbw_forward(series: Sequence[dict], horizon_years: int, index_name: str, source: str, *,
                weights: Optional[Sequence[dict]] = None,
                default_weight: float = 1.0) -> dict[str, Any]:
    """The calibration and the forward table, in the shape the GEX calibration record takes.

    `index_calibration.record()` refuses a response missing any of observations, loglik, params,
    standard_errors, parameters_on_a_bound, bounds, fixed, series_sha256 or method, so every one
    of them is here. It records nothing on its own: a forward reaches a TEA run only as an
    approved reference row, and a weighted fit should be recorded SENSITIVITY, never BASIS,
    until the weights themselves are an approved decision.
    """
    years = [int(s["year"]) for s in series]
    values = [float(s["value"]) for s in series]
    o: dict[int, float] = {}
    for entry in weights or []:
        y = int(entry["year"])
        if y in o:
            raise LbwError(f"year {y} is weighted twice")
        o[y] = float(entry["weight"])
    fit = calibrate(years, values, weights=o or None, default_weight=default_weight)
    uniform = fit["uniform_weights"]
    is_likelihood = fit["loglik_is_a_likelihood"]
    warnings: list[str] = []
    if not is_likelihood:
        warnings.append(
            "a weighted fit: its objective is a quasi-likelihood and must not be compared with "
            "the unweighted fit's, nor with another weighting's"
            + ("" if not uniform else
               ". These weights are equal but are not 1, so the objective is the "
               "log-likelihood scaled by that weight"))
    weakened = [n for n in fit["not_distinguished_from_zero"]]
    if weakened:
        warnings.append(
            "not distinguished from zero at one standard error: " + ", ".join(weakened)
            + (". Weighting concentrates the fit on fewer transitions and widens the standard "
               "errors; the effective sample size does not show this on its own" if not uniform
               else ""))
    return {
        "index": index_name,
        "measure": "P",
        # See history.py: the code the consumer governs by. GEX applies this model to a
        # renewable fuel's price curve only.
        "model_code": "LBW",
        "model": "Reduced LBW, mean-reverting annual log growth of a cost index "
                 "(pf_engine.pricing.cost_index_lbw); JML spec v1.0, 5 Dec 2026",
        "calibration": {
            "method": "weighted quasi-maximum likelihood on annual log-growth transitions, "
                      "classical Nelder-Mead on scaled coordinates"
                      if not is_likelihood else
                      "conditional maximum likelihood on annual log-growth transitions, "
                      "classical Nelder-Mead on scaled coordinates",
            "observations": fit["observations"], "transitions": fit["transitions"],
            "first_year": fit["first_year"], "last_year": fit["last_year"],
            "source": source, "loglik": fit["loglik"],
            "loglik_is_a_likelihood": fit["loglik_is_a_likelihood"],
            "objective": fit["objective"],
            "series_sha256": series_sha256(years, values),
            "engine_version": _engine_version(),
            "params": fit["params"], "derived": fit["derived"],
            "standard_errors": fit["standard_errors"],
            "standard_errors_naive": fit["standard_errors_naive"],
            "standard_errors_basis": fit["standard_errors_basis"],
            "hessian_condition": fit["hessian_condition"],
            "hessian_condition_basis": fit["hessian_condition_basis"],
            "solver": fit["solver"],
            "bounds": BOUNDS, "parameters_on_a_bound": fit["at_bound"],
            "not_distinguished_from_zero": fit["not_distinguished_from_zero"],
            "observed_log_growth_per_year": fit["observed_log_growth_per_year"],
            "last_observed_log_growth": fit["last_observed_log_growth"],
            "weights": fit["weights"], "uniform_weights": uniform,
            "iterations": fit["iterations"], "evaluations": fit["evaluations"],
            # The optimiser contract still matters, but only on the fallback path: the
            # closed form has no start, no tolerance and no iteration count, which is the
            # point of preferring it. `solver` says which path produced these parameters.
            "fixed": {"x0": list(X0), "maxiter": MAXITER, "xatol": XATOL, "fatol": FATOL,
                      "adaptive": False, "optimiser": "scipy Nelder-Mead (classical)",
                      "applies_to": "the nelder_mead_fallback path only",
                      "max_horizon_years": MAX_HORIZON_YEARS},
        },
        "forward": forward(fit, values, horizon_years),
        "warnings": warnings,
        "provenance": {
            "model": "not the Gabillon two-factor model: the state is annual log growth, not "
                     "the index level, and the two likelihoods are NOT comparable -- one is the "
                     "density of 63 levels, the other of 61 growth transitions",
            "band": "90% P-measure interval, reported as p05/p95 (Z=1.6449). The reference "
                    "workbook's cepci_curve reports P10/P90 (Z=1.2816); they are not the same "
                    "column and GEX prices capital exposure at the 95th",
            "weights": "only the ratios of the weights are a decision; scaling them all changes "
                       "the objective and not the fit, so the hash is of the mean-normalised set",
            "forward": "MODEL: replaced by the published value for its year as soon as one "
                       "exists. Row 0 is the ANCHOR -- the last OBSERVED level, no band -- so "
                       "the table is horizon+1 rows long. Read it by `year`, never by position: "
                       "the Gabillon forward carries no anchor row",
            "solver": "the closed form is the exact interior maximiser and is the canonical "
                      "path; the simplex runs only where no interior maximum exists",
        },
    }
