"""Weighting a cost index's own history, on screen, before anybody proposes a weighted fit.

JML asked for the manual calibration methodology to be reachable (7 Dec 2026). The computation
has existed in the PF engine since 5 December -- `pricing/cost_index_lbw.py` and
`POST /pf/index/forward-lbw`, the reduced LBW model with optional per-year weights -- and until
now it had no caller at all, so no administrator could see what a weighting does. This module is
that caller. It is deliberately the smallest honest one:

**It RECORDS NOTHING and it PROPOSES NOTHING.** Not a style choice -- two things are genuinely
missing and neither is this module's to invent:

  · a weight configuration is not yet a reference family. The window is `index_window_<CODE>`
    and a bound is `index_bound_<MODEL>_<PARAM>_<min|max>` because JML settled each key's shape.
    A weighting is a per-year vector, not a scalar, so `reference_parameter`'s one-value row does
    not hold it and the key shape is a decision, not a guess.
  · `index_calibration.{CAL}_one_per_input` is UNIQUE (index_code, series_sha256, horizon_years).
    A second model on the same series at the same horizon is refused by the database, so a
    reduced-LBW fit of the CEPCI's 63 points cannot be recorded beside the Gabillon one at all.
    Widening that constraint to include the model is a migration. Do NOT get around it by
    perturbing the series: the hash is what pins the window, and a perturbed one records a fit
    of points nobody chose.

So this screen previews, states both blockers by name, and stops. Nothing it returns can price a
TEA run, and no screen and no script approves a reference value.

**The headline diagnostic is the SANDWICH standard error, not the effective sample size.**
Measured on the CEPCI's 63 points, 5 Dec: weighting 2021-2023 three times takes alpha's
t from 2.27 to 1.33 and H2's from 2.16 to 1.27 -- both below any threshold anyone would accept --
while the effective sample size still reads 52.8 of 61. The one number a weighting workbench
naturally puts in its header is precisely the one that does not show the damage. So every preview
re-runs the UNIFORM fit beside the weighted one and reports what the weighting COST, parameter by
parameter.

**A weight attaches to a TRANSITION, not to a level.** The model differences adjacent years, so a
residual needs three levels and the first two years of the window are lag-only: they carry no
weight and are not zero-weighted. A weight named for 2021 weights the 2021 residual -- 2021's
growth against 2020's -- not the 2021 index level. Anything that presents a weight column beside
a level column is mislabelling it.

**A weighted objective is not a likelihood.** Only the RATIOS of the weights are a decision, so
scaling them all leaves the fit identical and multiplies the objective; the engine reports
`loglik_is_a_likelihood` and this module carries the warning through rather than printing a
log-likelihood that cannot be compared with anything.
"""
from __future__ import annotations

import math
import os
from typing import Any, Optional

from app.core import cost_index as ci
from app.core import reference_catalog as rc

PF_ENGINE_URL = os.getenv("PF_ENGINE_URL", os.getenv("GEX_ENGINE_URL", "http://localhost:8001"))

# Mirrors of the engine's own floors (`pricing/cost_index_lbw.py`). Mirrored, not imported: the
# engine is a separate service and the platform must refuse a hopeless configuration before
# spending a calibration on it. Each is a TECHNICAL floor and not a sufficient sample.
MIN_LEVELS = 6
MIN_POSITIVE_WEIGHTS = 4
MODEL = "REDUCED_LBW"
#: The model code the one declaration knows this model by (reference_catalog).
MODEL_CODE = "LBW"
METHODS = ("UNIFORM", "MANUAL", "DECAY", "ROLLING")

# Why there is no propose(), in the words the screen shows.
BLOCKED = [
    "A weight configuration is a per-year vector and `reference_parameter` holds one value a "
    "row, so there is no key shape for it yet. The window and the calibration bounds each "
    "needed JML's word on their key before they could be proposed; this needs the same.",
    "`index_calibration` refuses a second model on the same series at the same horizon "
    "(UNIQUE index_code, series_sha256, horizon_years), so a reduced-LBW fit cannot be recorded "
    "beside the Gabillon one. Widening that constraint to name the model is a migration.",
]
# The engine's own instruction, carried here so the screen states it before anyone asks for the
# button: even once a weighted fit CAN be recorded, it is SENSITIVITY until the weights are
# themselves an approved decision.
STANDING_WHEN_RECORDABLE = "SENSITIVITY"


class WeightingError(ValueError):
    """The configuration is refused, with the reason a person can act on."""


def transition_years(years: list[int]) -> list[int]:
    """The years a weight may name: one residual per year from the THIRD of the window on."""
    return list(years)[2:]


def _manual(spec: Any) -> dict[int, float]:
    """Parse a manual weighting. A year is whole or it is refused.

    `int(1990.5)` is 1990 and says nothing, and a year keys the weights and the weights hash --
    the same failure the engine refuses by name (`_year`). Refused here too, because a platform
    that truncates before the call makes the engine's refusal unreachable.
    """
    out: dict[int, float] = {}
    for key, value in (spec or {}).items():
        try:
            y = int(str(key).strip())
        except (TypeError, ValueError):
            raise WeightingError(f"{key!r} is not a calendar year") from None
        if str(key).strip() != str(y):
            raise WeightingError(f"{key!r} is not a whole calendar year")
        if y in out:
            raise WeightingError(f"year {y} is weighted twice")
        w = float(value)
        if not math.isfinite(w) or w < 0:
            raise WeightingError(f"the weight on {y} must be finite and not negative")
        out[y] = w
    return out


def weights_for(method: str, years: list[int], *, half_life: Optional[float] = None,
                window_years: Optional[int] = None,
                manual: Optional[dict] = None) -> dict[str, Any]:
    """The weight on every transition this configuration implies, computed HERE.

    Not in the browser: the screen must show the numbers that were actually sent to the engine,
    and a weighting recomputed in two places is a weighting that can differ between what is
    displayed and what was fitted.
    """
    m = str(method or "").upper()
    if m not in METHODS:
        raise WeightingError(f"{method!r} is not a methodology; one of {', '.join(METHODS)}")
    ends = transition_years(years)
    if not ends:
        raise WeightingError("the window carries no weighted transition at all")
    last = ends[-1]
    if m == "UNIFORM":
        over: dict[int, float] = {}
    elif m == "MANUAL":
        over = _manual(manual)
        unknown = sorted(set(over) - set(ends))
        if unknown:
            raise WeightingError(
                f"weights may only name a transition end year ({ends[0]}-{last}); refused: "
                f"{', '.join(str(y) for y in unknown)}. The first two levels of the window are "
                "lag-only: they carry no weight and are not zero-weighted.")
    elif m == "DECAY":
        if half_life is None or not math.isfinite(float(half_life)) or float(half_life) <= 0:
            raise WeightingError("a decay needs a half-life in years, greater than zero")
        over = {y: 0.5 ** ((last - y) / float(half_life)) for y in ends}
    else:                                                      # ROLLING
        n = int(window_years or 0)
        if n < MIN_POSITIVE_WEIGHTS + 2:
            raise WeightingError(
                f"a rolling window of {n} year(s) leaves fewer than {MIN_POSITIVE_WEIGHTS} "
                f"weighted transitions; the model needs at least {MIN_LEVELS} levels and "
                f"{MIN_POSITIVE_WEIGHTS} positive weights")
        keep = last - n + 1
        over = {y: (1.0 if y >= keep else 0.0) for y in ends}
    effective = [{"year": y, "weight": float(over.get(y, 1.0))} for y in ends]
    positive = sum(1 for e in effective if e["weight"] > 0)
    if positive < MIN_POSITIVE_WEIGHTS:
        raise WeightingError(
            f"{positive} transition(s) carry a positive weight; at least "
            f"{MIN_POSITIVE_WEIGHTS} must. Nothing is fitted to fewer.")
    total = sum(e["weight"] for e in effective)
    sq = sum(e["weight"] ** 2 for e in effective)
    return {
        "method": m, "overrides": over, "default_weight": 1.0,
        "effective": effective,
        "lag_only_years": list(years)[:2],
        "transition_first": ends[0], "transition_last": last,
        "positive_weight_count": positive,
        # Reported, never as the headline. See the module docstring: on the CEPCI it reads 52.8
        # of 61 for a configuration that puts two of three parameters below t = 1.4.
        "effective_sample_size": (total * total / sq) if sq else None,
        "uniform": all(e["weight"] == effective[0]["weight"] for e in effective),
        "is_a_likelihood": all(e["weight"] == 1.0 for e in effective),
    }


def _series(conn, code: str, first_year: Optional[int]) -> list[dict]:
    rows = ci.annual_series(conn, code, first_year=first_year) if first_year \
        else ci.annual_series(conn, code)
    if not rows:
        raise WeightingError(f"{code} holds no annual observations")
    years = [r["year"] for r in rows]
    if len(years) < MIN_LEVELS:
        raise WeightingError(f"{len(years)} annual level(s); this model needs at least "
                             f"{MIN_LEVELS}")
    gaps = [y for y in range(years[0], years[-1]) if y not in set(years)]
    if gaps:
        raise WeightingError(
            f"the levels must be consecutive: {code} is missing {', '.join(str(y) for y in gaps)}."
            " This model differences adjacent years and cannot straddle a gap.")
    return rows


def _fit(code: str, series: list[dict], horizon: int, cfg: dict,
         headers: Optional[dict]) -> dict[str, Any]:
    """One call to the engine. A failure is a refusal with its reason, never an empty preview."""
    import httpx

    from app.services.engine_auth import engine_auth_headers
    body: dict[str, Any] = {
        "index_name": code, "horizon_years": int(horizon),
        "series": [{"year": r["year"], "value": r["value"]} for r in series],
        "source": f"console weighting preview, {cfg['method']}, {series[0]['year']}-"
                  f"{series[-1]['year']}",
        "default_weight": cfg["default_weight"],
    }
    if cfg["overrides"]:
        body["weights"] = [{"year": y, "weight": w} for y, w in sorted(cfg["overrides"].items())]
    try:
        r = httpx.post(f"{PF_ENGINE_URL}/pf/index/forward-lbw",
                       headers=headers or engine_auth_headers(), timeout=180, json=body)
        r.raise_for_status()
    except Exception as exc:                                   # noqa: BLE001
        # A screen showing no fit and no reason reads as "this weighting is fine".
        raise WeightingError(f"the PF engine could not calibrate this weighting: {exc}") from exc
    return r.json()


def _t(params: dict, se: dict) -> dict[str, Optional[float]]:
    out: dict[str, Optional[float]] = {}
    for k, v in (params or {}).items():
        s = (se or {}).get(k)
        out[k] = (abs(float(v)) / float(s)) if s not in (None, 0) else None
    return out


def cost_of_weighting(weighted: dict, uniform: dict) -> dict[str, Any]:
    """What the weighting cost, parameter by parameter, in the one diagnostic that shows it.

    The engine returns the sandwich standard error because weighting makes the fit an
    M-estimator and the inverse Hessian then understates alpha's standard error by a factor of
    two. This compares the two fits on it, and names every parameter the weighting pushed below
    one and below two standard errors. It is the panel the effective sample size cannot replace.
    """
    wc, uc = weighted.get("calibration") or {}, uniform.get("calibration") or {}
    tw = _t(wc.get("params") or {}, wc.get("standard_errors") or {})
    tu = _t(uc.get("params") or {}, uc.get("standard_errors") or {})
    rows = []
    for k in sorted(set(tw) | set(tu)):
        rows.append({
            "parameter": k,
            "t_uniform": tu.get(k), "t_weighted": tw.get(k),
            "value_uniform": (uc.get("params") or {}).get(k),
            "value_weighted": (wc.get("params") or {}).get(k),
            "se_uniform": (uc.get("standard_errors") or {}).get(k),
            "se_weighted": (wc.get("standard_errors") or {}).get(k),
        })
    def below(limit: float) -> list[str]:
        return [r["parameter"] for r in rows
                if r["t_weighted"] is not None and r["t_uniform"] is not None
                and r["t_weighted"] < limit <= r["t_uniform"]]
    return {
        "basis": wc.get("standard_errors_basis") or "sandwich",
        "parameters": rows,
        "fell_below_one_se": below(1.0),
        "fell_below_two_se": below(2.0),
        # REPORTED, never scored. A threshold on an approval screen invites "it passed".
        "reading": "reported, not scored: these are the standard errors the data supports, and "
                   "whether a weighting that loosens them is worth it is the decision, not a "
                   "test it passes.",
    }


def preview(conn, code: str, *, method: str = "UNIFORM", first_year: Optional[int] = None,
            horizon_years: int = 5, half_life: Optional[float] = None,
            window_years: Optional[int] = None, manual: Optional[dict] = None,
            headers: Optional[dict] = None) -> dict[str, Any]:
    """What this weighting would give, beside what the uniform fit gives. Records nothing.

    Both fits, always, and in one call, so the pair cannot come from two different series or two
    different horizons -- the same reason the returns band case is computed in one engine call as
    the published figures.

    WITHDRAWN BY RULE 2 (JML, 9 December 2026). This workbench fits the reduced LBW model to a
    COST INDEX, and LBW is now the model for a renewable fuel's price curve and for nothing
    else. There is no switching it to the model that may be applied here: the Gabillon
    two-factor implementation has no weighting at all, which is the only reason this screen was
    built against LBW in the first place. So a weighted calibration of the CEPCI is not
    something the platform can currently offer, and saying that is better than offering a fit
    from a model that is not this subject's.

    Nothing governed is lost. It recorded nothing and proposed nothing -- both asserted by test
    against the three tables -- and `index_calibration.{CAL}_one_per_input` would have refused
    the fit anyway. What it DID establish stands in the record: every non-uniform weighting on
    the CEPCI's 63 points breaks identification (2021-2023 x3 takes alpha's t from 2.27 to 1.33
    while N_eff still reads 52.8 of 61), which is the measurement that argued against weighting.
    """
    raise WeightingError(
        rc.why_model_cannot_be_applied(MODEL_CODE, "COST_INDEX", code)
        + " A weighted fit is not available for a cost index by any other route either: the "
          "Gabillon two-factor implementation has no per-year weighting, so there is nothing "
          "to run this configuration in. The workbench recorded and proposed nothing, so no "
          "figure on record changes.")


def _preview_unreachable_by_rule_2(
            conn, code: str, *, method: str = "UNIFORM", first_year: Optional[int] = None,
            horizon_years: int = 5, half_life: Optional[float] = None,
            window_years: Optional[int] = None, manual: Optional[dict] = None,
            headers: Optional[dict] = None) -> dict[str, Any]:
    """The body `preview` had before rule 2 withdrew it. KEPT, not deleted, and unreachable.

    Deleting it would make widening `MODEL_FOR_SUBJECT` -- the one declaration -- silently drop
    a working, tested implementation, which is the same reason the registry's real-terms
    validity checks were kept when the terms guard made them unreachable (8 Dec). Every refusal
    below it is a real check on a real configuration and is still worth having the day a
    weighted calibration becomes something a subject of LBW's can carry.
    """
    series = _series(conn, code, first_year)
    years = [r["year"] for r in series]
    cfg = weights_for(method, years, half_life=half_life, window_years=window_years,
                      manual=manual)
    weighted = _fit(code, series, horizon_years, cfg, headers)
    uniform = weighted if cfg["is_a_likelihood"] else _fit(
        code, series, horizon_years, weights_for("UNIFORM", years), headers)
    cal = weighted.get("calibration") or {}
    return {
        "index_code": code, "model": MODEL, "model_name": weighted.get("model"),
        "measure": weighted.get("measure"),
        "first_year": years[0], "last_year": years[-1], "levels": len(years),
        "horizon_years": int(horizon_years),
        "minimum_levels": MIN_LEVELS, "minimum_positive_weights": MIN_POSITIVE_WEIGHTS,
        "weights": cfg,
        "calibration": cal, "forward": weighted.get("forward"),
        "uniform_calibration": uniform.get("calibration") or {},
        "uniform_forward": uniform.get("forward"),
        "cost": cost_of_weighting(weighted, uniform),
        "warnings": weighted.get("warnings") or [],
        "objective_is_a_likelihood": bool(cal.get("loglik_is_a_likelihood")),
        "records_nothing": True,
        "cannot_be_proposed": BLOCKED,
        "standing_when_recordable": STANDING_WHEN_RECORDABLE,
        "prices_nothing": "No TEA run is priced by this model. The forward in force comes from "
                          "the Gabillon two-factor fit, and this one has no approved reference "
                          "row and no way to be recorded.",
        "observation_notes": [{"year": r["year"], "value": r["value"], "kind": r.get("kind"),
                               "source": r.get("source"), "note": r.get("note")}
                              for r in series],
    }
