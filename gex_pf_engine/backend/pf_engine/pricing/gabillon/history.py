"""
Gabillon two-factor model calibrated to a HISTORICAL index series; P-measure forwards (20 Nov 2026).

JML, 20 Nov 2026: "the CEPCI index limitation ... fails to consider a forward price via a curve.
Calibrate the forward curve using the past CEPCI indices, with the Gabillon forward curve." The
TEA engine prices in a fixed cost year and the published CEPCI ends there, so a quote dated later
cannot be converted. This module supplies the missing years.

Same model as engine.py (GabillonCurveEngine.simulate_paths), in logs Y = ln S, X = ln L:
    dX = (mu_L - sigma_L^2 / 2) dt + sigma_L dW_L
    dY = (kappa (X - Y) - sigma_S^2 / 2) dt + sigma_S dW_S,     corr(dW_S, dW_L) = rho
The spot S is the published index; L, the long-term level it reverts to, is latent. The system
is linear and Gaussian, so it is discretised EXACTLY (Van Loan) over each gap between
observations (CEPCI has 1987 then 1990 onwards) and fitted by maximum likelihood with a Kalman
filter. No market quotes a cost index: there is no market price of risk, so the forward used for
escalation is the P-measure expectation E[S_T] (lambda_S = 0, declared), with a band.

What it is not: a forecast anyone guarantees. ~35 annual points identify mu_L (the long-run
growth) reasonably and kappa, sigma_L, rho weakly; the standard errors and the band say so.
A published index value always replaces the forward for its year.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict
from typing import Sequence

import numpy as np
from scipy.linalg import expm
from scipy.optimize import minimize

from pf_engine.pricing.gabillon.engine import GabillonParams

MEASUREMENT_SD = 0.002          # log noise of a published annual average (0.2%), fixed and declared
# Bounds on the parameters, economically meaningful for an annual cost index. Without them the
# likelihood runs to a degenerate corner (kappa -> 0: the latent level stops influencing the index,
# and sigma_L, rho, mu_L become unidentified). A parameter that ends ON a bound is reported.
# They are the ENGINE DEFAULT, not the last word: a caller may send its own, and the platform
# sends the set a named person approved (`index_bound_GABILLON2F_*` reference rows). These numbers
# are load-bearing on a capital figure -- parameter_envelope's edges sit on three of them at once
# on the CEPCI's 63 points, and funding.index_exposure prices construction at the top of that
# band -- so a run states which set it used and whether the caller supplied it.
BOUNDS = {"kappa": (0.05, 5.0), "sigma_S": (0.002, 0.5), "sigma_L": (0.002, 0.5), "rho": (-0.95, 0.95),
          "mu_L": (-0.05, 0.15)}
# What the model's own mathematics admits, whatever a caller sends. A zero speed removes the
# second factor, a zero volatility removes the shock, and atanh(+-1) is undefined.
_POSITIVE_PARAMS = ("kappa", "sigma_S", "sigma_L")
PRIOR_L_SD = 0.5                # diffuse-ish prior on the latent long-term level at the first year
Z90 = 1.6448536269514722
# chi2(1) at 95% is 3.8414588..., and a one-parameter profile admits theta while the log-likelihood
# is within HALF of that of the maximum. Used by parameter_envelope, nowhere else.
PROFILE_HALF_95 = 1.9207294103470618
_NAMES = ("kappa", "sigma_S", "sigma_L", "rho", "mu_L")


def _system(p: GabillonParams, dt: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(Phi, c, Q): z_{t+dt} = Phi z_t + c + eta, eta ~ N(0, Q), exact for the linear SDE."""
    A = np.array([[-p.kappa, p.kappa], [0.0, 0.0]])
    b = np.array([-0.5 * p.sigma_S ** 2, p.mu_L - 0.5 * p.sigma_L ** 2])
    cov = p.rho * p.sigma_S * p.sigma_L
    S = np.array([[p.sigma_S ** 2, cov], [cov, p.sigma_L ** 2]])
    M = np.zeros((3, 3))
    M[:2, :2], M[:2, 2] = A, b
    E = expm(M * dt)
    Phi, c = E[:2, :2], E[:2, 2]
    V = np.zeros((4, 4))
    V[:2, :2], V[:2, 2:], V[2:, 2:] = -A, S, A.T
    F = expm(V * dt)
    Q = F[2:, 2:].T @ F[:2, 2:]
    return Phi, c, 0.5 * (Q + Q.T)


def _params(theta: Sequence[float]) -> GabillonParams:
    lk, lss, lsl, arho, mu = theta
    return GabillonParams(kappa=math.exp(lk), sigma_S=math.exp(lss), sigma_L=math.exp(lsl),
                          rho=math.tanh(arho), mu_L=mu, lambda_S=0.0)


def _filter(p: GabillonParams, years: np.ndarray, y: np.ndarray) -> tuple[float, np.ndarray, np.ndarray]:
    """(log-likelihood of observations 2..n, filtered mean, filtered covariance at the last year)."""
    H = np.array([1.0, 0.0])
    systems: dict = {}
    R = MEASUREMENT_SD ** 2
    m = np.array([y[0], y[0]])
    P = np.diag([R, PRIOR_L_SD ** 2])
    ll = 0.0
    for k in range(1, len(y)):
        dt = float(years[k] - years[k - 1])
        if dt not in systems:
            systems[dt] = _system(p, dt)
        Phi, c, Q = systems[dt]
        m = Phi @ m + c
        P = Phi @ P @ Phi.T + Q
        v = y[k] - H @ m
        s = H @ P @ H + R
        if s <= 0:
            return -1e12, m, P
        K = P @ H / s
        m = m + K * v
        P = P - np.outer(K, H @ P)
        ll += -0.5 * (math.log(2 * math.pi * s) + v * v / s)
    return ll, m, P


def _series(years: Sequence[int], values: Sequence[float]) -> tuple[np.ndarray, np.ndarray]:
    """(years, log values) sorted, validated. The one place the input is prepared."""
    yr = np.asarray(years, float)
    order = np.argsort(yr)
    yr, y = yr[order], np.log(np.asarray(values, float)[order])
    if len(y) < 10 or np.any(np.diff(yr) <= 0):
        raise ValueError("calibrate needs at least 10 strictly increasing yearly observations")
    return yr, y


def _nll_for(yr: np.ndarray, y: np.ndarray):
    """The negative log-likelihood as the optimiser sees it. Shared by calibrate and the envelope,
    so a profile is taken against the SAME objective that produced the maximum -- a separately
    written copy would drift and the profile would compare two different likelihoods."""
    def nll(theta):
        try:
            ll, _, _ = _filter(_params(theta), yr, y)
        except (np.linalg.LinAlgError, ValueError, OverflowError):
            return 1e12
        return -ll if np.isfinite(ll) else 1e12
    return nll


def validate_bounds(bounds: dict | None) -> dict:
    """A caller's bounds, checked and returned as plain floats; None gives the engine default.

    The whole set or nothing: a partial set silently mixed with the defaults would mean a run
    priced under bounds nobody chose, and the run's own record of which set it used would be a
    half-truth. Refusals here are mathematical, not editorial -- the engine does not know, and
    must not guess, whether a caller's interval is a good one.
    """
    if bounds is None:
        return {k: (float(lo), float(hi)) for k, (lo, hi) in BOUNDS.items()}
    missing = sorted(set(BOUNDS) - set(bounds))
    extra = sorted(set(bounds) - set(BOUNDS))
    if missing or extra:
        raise ValueError(
            f"bounds must name exactly {sorted(BOUNDS)}: missing {missing}, unexpected {extra}. "
            "A partial set would be silently completed from the engine's own defaults.")
    out = {}
    for name in BOUNDS:
        pair = bounds[name]
        if len(tuple(pair)) != 2:
            raise ValueError(f"bounds[{name!r}] must be (low, high)")
        lo, hi = (float(v) for v in pair)
        if not (math.isfinite(lo) and math.isfinite(hi)) or lo >= hi:
            raise ValueError(f"bounds[{name!r}] = ({lo}, {hi}): need a finite low < high")
        if name in _POSITIVE_PARAMS and lo <= 0:
            raise ValueError(
                f"bounds[{name!r}] low is {lo}: a speed or volatility must be strictly positive")
        if name == "rho" and not -1.0 < lo < hi < 1.0:
            raise ValueError(f"bounds['rho'] = ({lo}, {hi}): must lie strictly inside -1..1")
        out[name] = (lo, hi)
    return out


def _transformed_bounds(bounds: dict | None = None) -> list[tuple[float, float]]:
    """Bounds in the optimiser's coordinates (log for the positives, atanh for rho)."""
    b = validate_bounds(bounds)
    return [(math.log(b["kappa"][0]), math.log(b["kappa"][1])),
            (math.log(b["sigma_S"][0]), math.log(b["sigma_S"][1])),
            (math.log(b["sigma_L"][0]), math.log(b["sigma_L"][1])),
            (math.atanh(b["rho"][0]), math.atanh(b["rho"][1])), b["mu_L"]]


def _on_a_bound(theta, tb) -> list[str]:
    """Which coordinates of `theta` sit on a declared bound. Reported, never silently accepted."""
    return [n for n, (lo, hi), v in zip(_NAMES, tb, theta)
            if abs(v - lo) < 1e-6 or abs(v - hi) < 1e-6]


def _natural(i: int, v: float) -> float:
    """One transformed coordinate back in natural units, for reporting."""
    return math.exp(v) if i in (0, 1, 2) else (math.tanh(v) if i == 3 else v)


# The six starting points as values, and where to put each one when the region in force excludes
# it. CLIPPING IS NOT ENOUGH, measured: under kappa in 3..5 all three of 0.2, 1.0 and 3.0 clip to
# the same floor, so the multistart becomes one start in disguise. A fraction of the region keeps
# them apart. Each default is inside the engine's own bounds, so this changes nothing there.
_K0 = ((0.2, 0.15), (1.0, 0.50), (3.0, 0.85))
_R0 = ((-0.3, 0.30), (0.3, 0.70))


def _starts(tb: Sequence[tuple[float, float]], growth: float) -> list[list[float]]:
    """The six starting points, each strictly INSIDE whatever region is in force.

    Why this is not cosmetic: L-BFGS-B projects a start outside its box onto the boundary, so a
    tight region silently collapses several of the six onto one corner. Nothing fails and nothing
    is reported -- the fit is merely worse. Where the default start is outside the region it is
    placed at a FRACTION of the region instead, which keeps the six distinct.
    """
    def place(i: int, v: float, frac: float) -> float:
        lo, hi = tb[i]
        return v if lo < v < hi else lo + frac * (hi - lo)

    return [[place(0, math.log(k0), kf), place(1, math.log(0.04), 0.5),
             place(2, math.log(0.02), 0.5), place(3, math.atanh(r0), rf),
             place(4, growth, 0.5)]
            for k0, kf in _K0 for r0, rf in _R0]


def calibrate(years: Sequence[int], values: Sequence[float], bounds: dict | None = None) -> dict:
    """Maximum likelihood over (kappa, sigma_S, sigma_L, rho, mu_L), several starts.

    `bounds` overrides the engine default for this call only. The fit CARRIES the effective set,
    so `_standard_errors` and `parameter_envelope` read it from the fit rather than from the
    module -- the alternative is a profile taken against a different admissible region than the
    maximum was found in, which would report a region the maximum is not even inside.
    """
    eff = validate_bounds(bounds)
    yr, y = _series(years, values)
    growth = (y[-1] - y[0]) / (yr[-1] - yr[0])
    nll = _nll_for(yr, y)
    tb = _transformed_bounds(eff)
    best = None
    for x0 in _starts(tb, growth):
        res = minimize(nll, x0, method="L-BFGS-B", bounds=tb)
        if best is None or res.fun < best.fun:
            best = res
    theta = best.x
    p = _params(theta)
    ll, m, P = _filter(p, yr, y)
    at_bound = [name for name, (lo, hi), v in zip(_NAMES, tb, theta)
                if abs(v - lo) < 1e-6 or abs(v - hi) < 1e-6]
    return {"params": p, "theta": theta, "loglik": ll, "state_mean": m, "state_cov": P,
            "last_year": int(yr[-1]), "first_year": int(yr[0]), "n": int(len(y)), "at_bound": at_bound,
            "bounds": eff, "bounds_supplied": bounds is not None,
            "standard_errors": _standard_errors(nll, theta, at_bound), "observed_growth": growth}


def _standard_errors(nll, theta: np.ndarray, at_bound: Sequence[str] = ()) -> dict:
    """Approximate SEs from a numerical Hessian over the parameters NOT on a bound, natural scale.

    These UNDERSTATE how little this series pins down: on the CEPCI's 63 points the one-parameter
    profile admits kappa anywhere in 0.05..5.0 while this reports 1.92 +- 0.71. Use
    parameter_envelope for anything that must not understate.
    """
    names = _NAMES
    free = [i for i, n_ in enumerate(names) if n_ not in at_bound]
    full = np.array(theta, float)

    def sub_nll(x):
        t = full.copy()
        t[free] = x
        return nll(t)
    out = _hessian_se(sub_nll, full[free])
    se = dict.fromkeys(names)
    lk, lss, lsl, arho, _ = theta
    scale = {"kappa": math.exp(lk), "sigma_S": math.exp(lss), "sigma_L": math.exp(lsl),
             "rho": 1 - math.tanh(arho) ** 2, "mu_L": 1.0}
    for i, sd in zip(free, out):
        se[names[i]] = None if sd is None else scale[names[i]] * sd
    return se


def _hessian_se(nll, theta: np.ndarray) -> list:
    n, h = len(theta), 1e-4
    Hm = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            e_i, e_j = np.eye(n)[i] * h, np.eye(n)[j] * h
            Hm[i, j] = (nll(theta + e_i + e_j) - nll(theta + e_i - e_j)
                        - nll(theta - e_i + e_j) + nll(theta - e_i - e_j)) / (4 * h * h)
    try:
        diag = np.diag(np.linalg.inv(Hm))
    except np.linalg.LinAlgError:
        return [None] * n
    return [math.sqrt(d) if d > 0 else None for d in diag]


def p_forward(fit: dict, horizon_years: int) -> list[dict]:
    """E[S] and a 90% band for each year after the last observation, P-measure, with the
    filtered uncertainty of the latent level carried forward."""
    p = fit["params"]
    out = []
    for tau in range(1, horizon_years + 1):
        Phi, c, Q = _system(p, float(tau))
        m = Phi @ fit["state_mean"] + c
        V = Phi @ fit["state_cov"] @ Phi.T + Q
        mY, vY = float(m[0]), float(max(V[0, 0], 0.0))
        out.append({"year": fit["last_year"] + tau, "expected": math.exp(mY + 0.5 * vY),
                    "p05": math.exp(mY - Z90 * math.sqrt(vY)), "p95": math.exp(mY + Z90 * math.sqrt(vY)),
                    "median": math.exp(mY)})
    return out


# Seeds for a pinned refit, in the optimiser's coordinates, besides the warm start. The
# likelihood of a two-factor fit on annual data has TWO modes and they are far apart: fast
# reversion with an almost noiseless index (the CEPCI maximum: kappa 1.92, sigma_S on its floor)
# and slow reversion with a noisy one (kappa ~0.1, sigma_S ~0.04, sigma_L ~0.14). Measured: a
# warm-started continuation walking mu_L down from the maximum cannot cross between them, so it
# reported the profile boundary at 1.95% when the second mode admits 1.3% -- and the envelope came
# out 1.5% too narrow at 2030 as a result. These seeds are both modes, so each profile point is
# evaluated against both.
_REFIT_SEEDS = ((0.2, 0.004, 0.02, -0.3), (3.0, 0.04, 0.14, -0.9))


def _refit_pinned(nll, tb, theta_start, i: int, value_t: float, extra_seeds: bool = False):
    """Re-maximise the likelihood with coordinate `i` held at `value_t`. Returns (theta, loglik).

    The warm start alone is tried unless `extra_seeds`, because the asymmetry is total: a refit
    that UNDER-finds the likelihood at a profile point cannot widen anything -- it can only drop
    an admissible parameter vector and make the envelope narrower. So an admitted point needs no
    second opinion (its likelihood is a certificate), and only a REJECTION is worth paying the
    extra seeds for. Measured on the CEPCI record: seeding every point costs 170 s and seeding
    only the rejections costs 24 s for the same envelope.
    """
    bounds = list(tb)
    bounds[i] = (value_t, value_t)
    starts = [np.array(theta_start, float)]
    if extra_seeds:
        for k0, ss0, sl0, r0 in _REFIT_SEEDS:
            starts.append(np.array([math.log(k0), math.log(ss0), math.log(sl0), math.atanh(r0),
                                    float(theta_start[4])], float))
    best = None
    for x0 in starts:
        x0 = np.array(x0, float)
        x0[i] = value_t
        x0 = np.clip(x0, [b[0] for b in tb], [b[1] for b in tb])
        x0[i] = value_t
        res = minimize(nll, x0, method="L-BFGS-B", bounds=bounds)
        if best is None or res.fun < best.fun:
            best = res
    return best.x, -float(best.fun)


def parameter_envelope(years: Sequence[int], values: Sequence[float], fit: dict,
                       horizon_years: int, grid: int = 9, refine: int = 6) -> dict:
    """Widen each year's band for the uncertainty in the FITTED PARAMETERS (6 Dec 2026).

    `p_forward`'s band answers "given these five parameters, where will the index be?" It carries
    the process noise and the filtered uncertainty of the latent level, and it is conditional on
    the parameters being exactly right. They are not. On the CEPCI's 63 annual points the
    one-parameter profile likelihood admits mu_L from about 1.35% to its upper bound, and the
    resulting 2030 band runs 695..1317 against the conditional 770..1187 -- about 10 percentage
    points wider on each side, with the 95th percentile understated by roughly 11%. Since
    `funding.index_exposure` prices construction AT that 95th percentile, the conditional band
    understates capital exposure. This function is the figure that does not.

    WHAT IT IS: for every parameter vector the data admits at 95% confidence, the conditional
    band is computed; the envelope is the lowest p05 and the highest p95 over that set.

    WHAT IT IS NOT, and this must be said wherever it is shown: it is NOT a 95% predictive
    interval with the parameters integrated out. Combining a 95% confidence region on the
    parameters with a 90% predictive band is not one coherent confidence statement -- it is a
    deliberately conservative envelope. A reader told "95%" would be misled; `basis` says
    PARAMETER_ENVELOPE and `caveat` says this in words.

    HOW THE REGION IS EXPLORED: the maximum, plus the one-parameter profile paths. Each path pins
    one coordinate on a grid across its bounds and re-maximises over the other four, so the
    candidates follow the likelihood ridge rather than a box around the maximum -- which matters
    here, because the ridge is where the compensation lives (pin sigma_S twenty times high and
    kappa falls from 1.92 to 0.23 to pay for it). Walking outward from the maximum and
    warm-starting each refit from the last keeps the continuation on one branch; a cold start at a
    far grid point can land in a worse optimum, which would silently DROP an admissible candidate
    and make the envelope too narrow.

    THE GRID ALONE IS NOT ENOUGH, measured. Nine points across mu_L's bounds step by 2.5
    percentage points, which admitted 2.5% and rejected 0.0% while the real boundary is near
    1.3% -- so the grid stopped more than a point inside the region and the 2030 low end came out
    723 instead of 695, 4% too optimistic. Wherever a leg crosses from admitted to rejected the
    boundary is now BISECTED (`refine` halvings, to 1/64 of a grid step) and the walk stops there:
    along a profile path the likelihood is taken to keep falling once it has crossed the
    threshold, which is the usual assumption behind a profile interval and is what makes the
    early stop safe as well as cheaper than the full grid.

    Approximate by construction even so: the extremum could lie in the region's interior away
    from every single-parameter path, so this is a floor on the widening, never a ceiling.
    """
    yr, y = _series(years, values)
    nll = _nll_for(yr, y)
    # From the FIT, never from the module: the region profiled must be the one the maximum was
    # found in. A fit made under a caller's bounds and profiled under the engine's would report a
    # region whose own maximum is outside it.
    tb = _transformed_bounds(fit.get("bounds"))
    theta_hat = np.asarray(fit["theta"], float)
    floor = float(fit["loglik"]) - PROFILE_HALF_95

    def forward_at(theta):
        """The forward at `theta`, and None unless the likelihood there is INDEPENDENTLY verified.

        The optimiser's own reported objective is not accepted as the certificate: a candidate
        only widens the band if re-running the filter at its parameters confirms it is inside the
        region. That is cheap here (the filter has to run anyway to get the state the forward
        starts from) and it is the difference between quoting a measured widening and quoting an
        optimiser artefact.
        """
        p = _params(theta)
        ll, m, P = _filter(p, yr, y)
        if not np.isfinite(ll) or ll < floor:
            return None
        return p_forward({"params": p, "state_mean": m, "state_cov": P,
                          "last_year": int(yr[-1])}, horizon_years)

    tested, rejected_then_admitted = 0, 0
    cands = [{"theta": theta_hat, "loglik": float(fit["loglik"]), "parameter": None, "value": None}]
    for i, name in enumerate(_NAMES):
        lo, hi = tb[i]
        here = float(theta_hat[i])
        below = [v for v in np.linspace(lo, hi, grid) if v < here][::-1]   # outward from the max
        above = [v for v in np.linspace(lo, hi, grid) if v > here]
        for leg in (below, above):
            start, edge_v, edge_th = theta_hat, here, theta_hat
            for v in leg:
                tested += 1
                th, ll = _refit_pinned(nll, tb, start, i, float(v))
                if ll < floor:                               # only a rejection gets a retry
                    th, ll = _refit_pinned(nll, tb, start, i, float(v), extra_seeds=True)
                    rejected_then_admitted += 1 if ll >= floor else 0
                if ll >= floor:
                    start, edge_v, edge_th = th, float(v), th   # warm start: stay on one branch
                    cands.append({"theta": th, "loglik": ll, "parameter": name,
                                  "value": _natural(i, float(v))})
                    continue
                # Crossed out of the region between edge_v and v: find the boundary, then stop.
                inside, outside, warm = edge_v, float(v), edge_th
                for _ in range(refine):
                    mid = 0.5 * (inside + outside)
                    tested += 1
                    thm, llm = _refit_pinned(nll, tb, warm, i, mid)
                    if llm < floor:
                        thm, llm = _refit_pinned(nll, tb, warm, i, mid, extra_seeds=True)
                        rejected_then_admitted += 1 if llm >= floor else 0
                    if llm >= floor:
                        inside, warm = mid, thm
                        cands.append({"theta": thm, "loglik": llm, "parameter": name,
                                      "value": _natural(i, mid)})
                    else:
                        outside = mid
                break

    conditional = p_forward(fit, horizon_years)
    curves = []
    for c in cands:
        f = forward_at(c["theta"])
        if f is not None:
            c = dict(c, on_a_bound=_on_a_bound(c["theta"], tb))
            curves.append((c, f))

    rows = []
    for k, base in enumerate(conditional):
        lowest = min(curves, key=lambda cf: cf[1][k]["p05"])
        highest = max(curves, key=lambda cf: cf[1][k]["p95"])
        exp_lo = min(cf[1][k]["expected"] for cf in curves)
        exp_hi = max(cf[1][k]["expected"] for cf in curves)
        # ONE value feeds both the reported edge and the reported widening. They were computed
        # from `lowest`/`highest` independently, which meant a change to either could leave the
        # other saying something else -- a no-op in the edges still reported the old widening, and
        # a deliberate break went undetected by the tests. Derive both from these two names.
        env_lo, env_hi = lowest[1][k]["p05"], highest[1][k]["p95"]
        rows.append({
            "year": base["year"],
            "expected": base["expected"], "p05": base["p05"], "p95": base["p95"],
            "p05_envelope": env_lo, "p95_envelope": env_hi,
            "expected_low": exp_lo, "expected_high": exp_hi,
            # WHICH PARAMETERS ARE AT THEIR DECLARED LIMIT AT THE EDGE is not a detail. Measured
            # on the CEPCI record, both edges are produced by vectors sitting on THREE bounds at
            # once (kappa at its 0.05 floor, rho at -0.95, mu_L at its 15% ceiling), so the width
            # is set by the declared bounds rather than by the series. A screen that shows -16.5%
            # without showing that is misreporting it as a measurement.
            "p05_set_by": {"parameter": lowest[0]["parameter"], "value": lowest[0]["value"],
                           "on_a_bound": lowest[0].get("on_a_bound", [])},
            "p95_set_by": {"parameter": highest[0]["parameter"], "value": highest[0]["value"],
                           "on_a_bound": highest[0].get("on_a_bound", [])},
            "widening_low_pct": (base["p05"] / env_lo - 1.0) * 100.0,
            "widening_high_pct": (env_hi / base["p95"] - 1.0) * 100.0,
        })
    edge_bounds = sorted({n for r in rows for k in ("p05_set_by", "p95_set_by")
                          for n in r[k]["on_a_bound"]})
    return {
        "basis": "PARAMETER_ENVELOPE",
        "edges_on_declared_bounds": edge_bounds,
        "reading": ("the width is set by the DECLARED BOUNDS, not by the series: the parameter "
                    f"vectors at the edges hold {', '.join(edge_bounds)} at their declared limits. "
                    "Widening or tightening those bounds moves this band directly, so the bounds "
                    "are a judgement to be recorded, not a technical detail."
                    if edge_bounds else
                    "the width is set by the series: no parameter at an edge sits on a declared "
                    "bound."),
        "region": "one-parameter profile likelihood, chi2(1) at 95% (log-likelihood within "
                  f"{PROFILE_HALF_95:.4f} of the maximum)",
        "candidates_tested": tested, "candidates_admitted": len(curves),
        "candidates_proposed": len(cands),
        "candidates_recovered_by_reseeding": rejected_then_admitted,
        "conditional_basis": "the p05/p95 columns are p_forward's, conditional on the fitted "
                             "parameters; the _envelope columns are not",
        "caveat": "NOT a 95% predictive interval with the parameters integrated out: a 95% "
                  "confidence region on the parameters combined with a 90% predictive band is a "
                  "conservative envelope, not one confidence statement. It is also a floor on the "
                  "widening, because only the single-parameter profile paths are explored.",
        "forward": rows,
    }


def _engine_version() -> str:
    from pf_engine import __version__
    return f"pf_engine {__version__}"


def series_sha256(years: Sequence[int], values: Sequence[float]) -> str:
    """A hash of the exact series this calibration was fitted on (R6, 4 Dec 2026).

    The caller chooses the estimation window by choosing which points to send, and the window
    moves the answer: on the CEPCI, 1963 against 1990 moves the 2030 forward by about 8.5%. So
    "why this number?" cannot be answered by naming a first and last year -- a restated level
    inside the window changes the fit without changing either. This hash pins the actual input.

    Deterministic by construction: sorted by year, each value repr'd through json at full double
    precision, no whitespace. Do not "tidy" it by rounding -- the fit is not rounded.
    """
    pairs = [[int(y), float(v)] for y, v in sorted(zip(years, values))]
    return hashlib.sha256(json.dumps(pairs, separators=(",", ":")).encode()).hexdigest()


def history_forward(series: Sequence[dict], horizon_years: int, index_name: str, source: str,
                    with_parameter_envelope: bool = False, bounds: dict | None = None) -> dict:
    """The calibration and the forward table, with provenance.

    `with_parameter_envelope` adds `forward_parameter_envelope`: the same forward widened for the
    uncertainty in the fitted parameters. Off by default because it costs ~45 extra calibrations,
    and because the caller that must not understate (a forward being PROPOSED for approval) is not
    the caller that wants it fast (a window preview on a screen, with a person waiting).
    """
    years = [int(s["year"]) for s in series]
    values = [float(s["value"]) for s in series]
    fit = calibrate(years, values, bounds=bounds)
    p = fit["params"]
    out = {
        "index": index_name,
        "measure": "P",
        # The code the consumer governs by. A model that does not name itself leaves the
        # caller to infer which model answered, and GEX applies Gabillon to the CEPCI
        # forward curve only -- an inference is not a fact it can refuse on.
        "model_code": "GABILLON2F",
        "model": "Gabillon (1991) two-factor, spot reverting to a drifting long-term level (pf_engine.pricing.gabillon)",
        "calibration": {"method": "Kalman-filter maximum likelihood, exact discretisation over each gap",
                        "observations": fit["n"], "first_year": fit["first_year"], "last_year": fit["last_year"],
                        "source": source, "loglik": fit["loglik"],
                        # R6: what it was fitted on, and by what. A bank asking "why this number?"
                        # needs the input pinned, not just the window's first and last year.
                        "series_sha256": series_sha256(years, values),
                        "engine_version": _engine_version(),
                        "params": {k: float(v) for k, v in asdict(p).items() if k != "lambda_S"},
                        "standard_errors": fit["standard_errors"], "bounds": fit["bounds"],
                        # A FACT about this call, not a governance claim: the engine cannot know
                        # whether a supplied set was approved by anybody. The platform records
                        # bounds_basis (APPROVED | ENGINE_DEFAULT) from its own registry.
                        "bounds_supplied_by_caller": fit["bounds_supplied"],
                        "parameters_on_a_bound": fit["at_bound"],
                        "observed_log_growth_per_year": fit["observed_growth"],
                        "filtered_long_term_level": math.exp(float(fit["state_mean"][1])),
                        "fixed": {"lambda_S": 0.0, "measurement_sd": MEASUREMENT_SD, "prior_L_sd": PRIOR_L_SD}},
        "forward": p_forward(fit, horizon_years),
        "provenance": {"lambda_S": "fixed 0: a cost index has no market price of risk; the forward is E_P[S_T]",
                       "forward": "MODEL: replaced by the published value for its year as soon as one exists",
                       "band": "90% P-measure interval from the calibrated dynamics and the filtered "
                               "state, CONDITIONAL on the fitted parameters"},
    }
    if with_parameter_envelope:
        out["forward_parameter_envelope"] = parameter_envelope(years, values, fit, horizon_years)
        out["provenance"]["parameter_uncertainty"] = (
            "forward_parameter_envelope widens the band over the parameter vectors the data admits "
            "at 95%; see its own caveat. The `forward` table is unchanged.")
    return out
