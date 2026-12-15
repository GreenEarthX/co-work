"""The admissible region is an INPUT, not a constant in this module (6 Dec 2026).

`BOUNDS` was written as a guard against a degenerate optimum. The parameter envelope changed what
it is: on an annual cost index both edges of the widened band are produced by vectors sitting on
declared bounds, and the platform prices construction at the top of that band. So the caller whose
figure is governed sends the region a named person approved, and the answer states whether it did.

The series here is SIMULATED. The CEPCI record is the platform's and its licence is not this
repo's to assume.
"""
from __future__ import annotations

import ast
import inspect
import math
import pathlib

import numpy as np
import pytest

from pf_engine.pricing.gabillon import history as H
from pf_engine.pricing.gabillon.engine import GabillonParams

TRUE = GabillonParams(kappa=0.9, sigma_S=0.03, sigma_L=0.03, rho=0.1, mu_L=0.03, lambda_S=0.0)
TIGHT = {"kappa": (0.5, 2.0), "sigma_S": (0.01, 0.1), "sigma_L": (0.01, 0.1),
         "rho": (-0.5, 0.5), "mu_L": (0.0, 0.06)}


def _series(n: int = 30, seed: int = 7) -> tuple[list[int], list[float]]:
    rng = np.random.default_rng(seed)
    years = list(range(1990, 1990 + n))
    lvl, idx, out = math.log(100.0), math.log(100.0), []
    for _ in years:
        zl, zs = rng.standard_normal(2)
        lvl += TRUE.mu_L - TRUE.sigma_L ** 2 / 2 + TRUE.sigma_L * zl
        idx += TRUE.kappa * (lvl - idx) - TRUE.sigma_S ** 2 / 2 + TRUE.sigma_S * zs
        out.append(math.exp(idx))
    return years, out


def test_no_bounds_is_exactly_what_it_always_was():
    """The six calibrations on record were made under the module's own defaults, so passing None
    must reproduce them bit for bit — otherwise this change silently restates the record."""
    yrs, vals = _series()
    assert H.validate_bounds(None) == {k: (float(a), float(b)) for k, (a, b) in H.BOUNDS.items()}
    fit = H.calibrate(yrs, vals)
    assert fit["bounds_supplied"] is False
    assert fit["bounds"] == H.validate_bounds(None)


def test_a_caller_s_region_is_the_one_the_fit_runs_in():
    yrs, vals = _series()
    fit = H.calibrate(yrs, vals, bounds=TIGHT)
    assert fit["bounds_supplied"] is True
    assert fit["bounds"] == {k: (float(a), float(b)) for k, (a, b) in TIGHT.items()}
    for name in H._NAMES:
        lo, hi = TIGHT[name]
        v = getattr(fit["params"], name)
        assert lo - 1e-9 <= v <= hi + 1e-9, f"{name} = {v} is outside the region it was given"


def test_a_tighter_region_cannot_fit_better():
    """A subset of the parameter space cannot contain a higher maximum. If it does, the bounds are
    not being applied — the single most likely way this seam breaks silently."""
    yrs, vals = _series()
    assert H.calibrate(yrs, vals, bounds=TIGHT)["loglik"] <= \
        H.calibrate(yrs, vals)["loglik"] + 1e-6


@pytest.mark.parametrize("bad, why", [
    ({"kappa": (0.05, 5.0)}, "partial set"),
    ({**TIGHT, "extra": (0.0, 1.0)}, "unexpected name"),
    ({**TIGHT, "kappa": (0.0, 5.0)}, "zero speed"),
    ({**TIGHT, "sigma_L": (-0.1, 0.5)}, "negative volatility"),
    ({**TIGHT, "rho": (-1.0, 0.5)}, "rho at -1"),
    ({**TIGHT, "rho": (-0.5, 1.0)}, "rho at +1"),
    ({**TIGHT, "mu_L": (0.1, 0.1)}, "empty interval"),
    ({**TIGHT, "mu_L": (0.2, 0.1)}, "inverted interval"),
    ({**TIGHT, "kappa": (float("nan"), 5.0)}, "not finite"),
])
def test_a_region_the_mathematics_does_not_admit_is_refused(bad, why):
    with pytest.raises(ValueError):
        H.validate_bounds(bad)


def test_a_partial_set_is_never_completed_from_the_defaults():
    """The refusal that matters most. Three endpoints silently topped up with the module's own
    seven would price a run in a region nobody chose, and the run would still say which set it
    used — truthfully naming a set that was half somebody's and half the engine's."""
    with pytest.raises(ValueError, match="silently completed"):
        H.validate_bounds({"kappa": (0.5, 2.0), "rho": (-0.5, 0.5)})


def test_the_envelope_profiles_the_region_the_maximum_was_found_in():
    """Not the module's: a fit made under a caller's bounds and profiled under the engine's would
    report a region whose own maximum lies outside it."""
    yrs, vals = _series()
    fit = H.calibrate(yrs, vals, bounds=TIGHT)
    env = H.parameter_envelope(yrs, vals, fit, 5, grid=5, refine=2)
    # every candidate the envelope accepted must lie inside the caller's region
    for name, (lo, hi) in TIGHT.items():
        i = H._NAMES.index(name)
        for row in env["forward"]:
            for side in ("p05_set_by", "p95_set_by"):
                v = row[side].get("value")
                if row[side].get("parameter") == name and v is not None:
                    assert lo - 1e-6 <= v <= hi + 1e-6, f"{name} candidate {v} outside {lo}..{hi}"


def test_the_envelope_reads_its_region_from_the_fit_and_not_from_the_module():
    """An AST pin. A behavioural test cannot tell the two apart when the caller's bounds and the
    module's happen to agree, which is the common case and therefore the dangerous one."""
    src = inspect.getsource(H.parameter_envelope)
    tree = ast.parse(src.lstrip())
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_transformed_bounds"]
    assert calls, "parameter_envelope no longer asks for the transformed bounds"
    for c in calls:
        assert c.args, "_transformed_bounds() with no argument falls back to the module's BOUNDS"
        arg = ast.unparse(c.args[0])
        assert "fit" in arg, f"the region comes from {arg}, not from the fit"


def test_the_starting_points_stay_a_real_multistart():
    """The failure this catches is INVISIBLE in the answer, which is why it needs its own test.

    L-BFGS-B projects a start outside its box onto the boundary. Under a region that excludes the
    module's own start values, several of the six starts then land on the SAME corner — the
    multistart silently becomes one start, nothing is reported, and the fit is merely worse.
    Measured: without the clipping this region leaves 2 distinct starts of 6; with it, 6.
    """
    odd = {"kappa": (3.0, 5.0), "sigma_S": (0.2, 0.5), "sigma_L": (0.2, 0.5),
           "rho": (0.8, 0.95), "mu_L": (0.10, 0.15)}
    tb = H._transformed_bounds(odd)
    starts = H._starts(tb, growth=0.03)
    assert len(starts) == 6
    assert len({tuple(round(v, 12) for v in x) for x in starts}) == 6, \
        "starts collapsed onto the region's boundary — the multistart is no longer one"
    for x in starts:
        for (lo, hi), v in zip(tb, x):
            assert lo < v < hi, f"start coordinate {v} is not strictly inside {lo}..{hi}"
    # and the fit still lands inside the region it was given
    yrs, vals = _series()
    fit = H.calibrate(yrs, vals, bounds=odd)
    for name, (lo, hi) in odd.items():
        v = getattr(fit["params"], name)
        assert lo - 1e-9 <= v <= hi + 1e-9, f"{name} = {v} escaped {lo}..{hi}"


def test_the_answer_states_whether_the_caller_supplied_the_region():
    """A FACT about the call, not a governance claim: the engine cannot know whether a supplied
    set was approved by anybody. The platform records that separately and checks the two agree."""
    yrs, vals = _series()
    series = [{"year": y, "value": v} for y, v in zip(yrs, vals)]
    plain = H.history_forward(series, 3, "ZZ_TEST", "simulated")
    given = H.history_forward(series, 3, "ZZ_TEST", "simulated", bounds=TIGHT)
    assert plain["calibration"]["bounds_supplied_by_caller"] is False
    assert given["calibration"]["bounds_supplied_by_caller"] is True
    assert plain["calibration"]["bounds"] == H.validate_bounds(None)
    assert given["calibration"]["bounds"] == H.validate_bounds(TIGHT)


def test_the_route_accepts_a_region_as_a_list_and_a_duplicate_name_is_a_refusal():
    """A list of records, not an object: a repeated parameter then leaves the set one short and is
    refused by name, instead of the last one quietly winning."""
    path = pathlib.Path(H.__file__).resolve().parents[2] / "routers" / "pricing.py"
    src = path.read_text()
    assert "class ParameterBound" in src
    assert "bounds: list[ParameterBound] | None = None" in src
    dup = [{"parameter": "kappa", "low": 0.1, "high": 1.0},
           {"parameter": "kappa", "low": 0.2, "high": 2.0}]
    with pytest.raises(ValueError, match="missing"):
        H.validate_bounds({b["parameter"]: (b["low"], b["high"]) for b in dup})
