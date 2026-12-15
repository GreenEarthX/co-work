"""Choosing a cost index's estimation window, on screen, before anyone proposes it.

The window -- which years the forward is fitted to -- moves the answer. On the CEPCI it moves
the 2030 central by 5.2% and the top of the band by 11.1%, which is why it is an approved
reference row and not a constant (R4, 4 Dec 2026). Until now the only way to put a window
forward was to run a script that fitted four hardcoded starts. This module lets a GEX
administrator try any admissible start, see what it costs in precision, and propose that one.

Two rules it exists to keep:

**A preview RECORDS NOTHING.** It calibrates and returns; no reference row, no
`index_calibration`, no observation. Trying a window must be free, or nobody will try the one
that disagrees with them.

**A proposal is not an approval.** `reference_registry.approve` refuses the proposer, so the
administrator who proposes a window needs a second one to approve it -- and `_refuse_a_second_window`
means whatever stands today must be withdrawn first. This module proposes and stops.

The floor is the ENGINE's: `IndexForwardRequest.series` has `min_length=10`, mirrored by
`reference_registry.MIN_CALIBRATION_POINTS`. It is a technical floor and not a sufficient
sample -- measured on the CEPCI, a 36-point window already pins sigma_L to its bound and leaves
kappa at t = 0.86. The preview reports that so the choice is made with it in view.
"""
from __future__ import annotations

import os
from typing import Any, Optional

from app.core import cost_index as ci
from app.core import index_calibration as ical
from app.core import reference_catalog as rc
from app.core import reference_registry as reg

PF_ENGINE_URL = os.getenv("PF_ENGINE_URL", os.getenv("GEX_ENGINE_URL", "http://localhost:8001"))
MIN_POINTS = reg.MIN_CALIBRATION_POINTS
SOURCE_CLASS = "gex_assumption"


class WindowChoiceError(ValueError):
    """The choice is refused, with the reason a person can act on."""


def _key(code: str, deflator: Optional[str]) -> str:
    # `_real_` is lowercase and a code is not: that is what makes the split unambiguous, so the
    # deflator's own case must survive. Lowercasing it produced a key the catalogue cannot parse.
    return f"index_window_{code}" + (f"_real_{deflator}" if deflator else "")


def candidates(conn, code: str, *, deflator: Optional[str] = None) -> dict[str, Any]:
    """Every first year the record admits, and how many points each leaves.

    The last year is never a choice: it is whatever the record now holds. So the number of
    points IS the first year, and a year added to the record widens every window by one
    without anybody re-approving it.
    """
    series = ci.annual_series(conn, code)
    if not series:
        raise WindowChoiceError(f"{code} holds no annual observations")
    years = [r["year"] for r in series]
    dyears = None
    if deflator:
        dyears = {r["year"] for r in ci.annual_series(conn, deflator)}
    usable = [y for y in years if dyears is None or y in dyears]
    rows = []
    for first in usable:
        n = len([y for y in usable if y >= first])
        rows.append({"first_year": first, "points": n, "admissible": n >= MIN_POINTS})
    return {
        "index_code": code, "deflator_code": deflator,
        "last_year": years[-1], "last_value": series[-1]["value"],
        "total_points": len(usable),
        "minimum_points": MIN_POINTS,
        "gaps": [y for y in range(years[0], years[-1]) if y not in set(years)],
        "latest_admissible_first_year": max(
            (r["first_year"] for r in rows if r["admissible"]), default=None),
        "candidates": rows,
    }


def _refusals(conn, code: str, first_year: int, deflator: Optional[str]) -> list[str]:
    """Everything wrong with this choice, checked BEFORE the engine is asked to fit it.

    Cheap checks first on purpose: a calibration is a real call, and a window below the floor
    must not spend one only to be refused by the registry afterwards.
    """
    out: list[str] = []

    # Rule 1 (JML, 9 Dec 2026): Gabillon calibrates the CEPCI forward curve and nothing else.
    # An estimation window IS a Gabillon fit, so the subject has to be the CEPCI. Taken first
    # and returned alone, because every check below it is about how good a fit of this index
    # would be, and that question does not arise for an index this model is not applied to.
    if not rc.model_may_be_applied(
            rc.model_for_subject("COST_INDEX") or "", "COST_INDEX", code):
        return [rc.why_model_cannot_be_applied(
            rc.model_for_subject("COST_INDEX") or "", "COST_INDEX", code)]

    # The registry's own deflator checks no longer run on this path: a real-deflated STUDY can
    # no longer become a reference row (8 Dec 2026), so `_check_index_window` refuses it before
    # it reaches them. They have to run somewhere -- a study fitted against an unregistered
    # deflator, or one at another frequency, is not a weaker study but a fit nobody can
    # reproduce. Taken FIRST, because `candidates` RAISES on an unknown or non-annual code and a
    # screen needs the reason, not a traceback.
    def _freq(c: str) -> Optional[str]:
        return (ci.index(conn, c) or {}).get("frequency")

    f_code = _freq(code)
    if f_code is None:
        return [f"no cost index {code!r} is registered"]
    if f_code != "ANNUAL":
        return [f"{code} is {f_code}; a Gabillon calibration takes annual points and no "
                f"collapse rule has been recorded"]
    if deflator and deflator != code:
        f_def = _freq(deflator)
        if f_def is None:
            return [f"no cost index {deflator!r} is registered, so nothing deflates {code}"]
        if f_def != f_code:
            return [f"{code} is {f_code} and {deflator} is {f_def}; a real fit needs both series "
                    f"at one frequency and no collapse rule has been recorded"]

    c = candidates(conn, code, deflator=deflator)
    held = {r["first_year"]: r for r in c["candidates"]}
    if first_year not in held:
        out.append(f"{first_year} is not a year {code} holds"
                   + (f" with {deflator}" if deflator else "")
                   + f"; the record runs {c['candidates'][0]['first_year']}-{c['last_year']}")
        return out
    n = held[first_year]["points"]
    if n < MIN_POINTS:
        out.append(f"a window from {first_year} leaves {n} point(s); the engine needs at least "
                   f"{MIN_POINTS}")
    if deflator and deflator == code:
        out.append("an index cannot be its own deflator")
    return out


def _proposal_refusal(code: str, deflator: Optional[str]) -> Optional[str]:
    """Why this window cannot be PROPOSED, though it can be previewed and recorded.

    Deliberately NOT part of `_refusals`, which gates the preview itself. A real-deflated fit is
    a legitimate study -- four of the CEPCI's are on record as SENSITIVITY calibrations and they
    are how anyone knows what the nominal window costs -- so it must stay free to run here. What
    it must not do is occupy an approval slot: three of them did, and the production gate
    deadlocked on them (`reference_catalog.PRICING_TERMS`).

    Stated by the screen BEFORE the button, not raised after the click: a refusal a person meets
    only by pressing Propose reads as a fault in the platform rather than a rule.
    """
    from app.core.reference_catalog import terms_can_price, why_terms_cannot_price
    terms = "REAL" if deflator else "NOMINAL"
    if terms_can_price(terms):
        return None
    return why_terms_cannot_price(terms, deflator)


def preview(conn, code: str, first_year: int, *, horizon_years: int = 5,
            deflator: Optional[str] = None, headers: Optional[dict] = None) -> dict[str, Any]:
    """What this window would give. Calibrates; records nothing.

    Returns the fit with its standard errors and -- the reason this screen exists -- a plain
    reading of which parameters the data actually supports, so a shorter window's cost is
    visible before it is proposed rather than after it is approved.
    """
    from app.core import index_bounds as ib
    # The admissible region the fit runs in is itself an approved decision (141). A preview must
    # show the region it will actually be proposed under, or the person choosing a window reads a
    # fit nobody can reproduce once the bounds are in force.
    bounds, bounds_basis, bounds_policy = ib.bounds_for_engine(conn, "GABILLON2F")
    refusals = _refusals(conn, code, first_year, deflator)
    c = candidates(conn, code, deflator=deflator)
    points = next((r["points"] for r in c["candidates"] if r["first_year"] == first_year), 0)
    base = {"index_code": code, "first_year": first_year, "last_year": c["last_year"],
            "points": points, "minimum_points": MIN_POINTS, "deflator_code": deflator,
            "terms": "REAL" if deflator else "NOMINAL",
            "horizon_years": horizon_years, "refusals": refusals, "records_nothing": True,
            "bounds_basis": bounds_basis, "bounds_policy": bounds_policy,
            "proposal_refusal": (pr := _proposal_refusal(code, deflator)),
            "can_be_proposed": pr is None}
    if refusals:
        return {**base, "calibration": None}

    series = [{"year": r["year"], "value": r["value"]}
              for r in ci.annual_series(conn, code, first_year=first_year)]
    if deflator:
        d = {r["year"]: r["value"] for r in ci.annual_series(conn, deflator)}
        series = [{"year": p["year"], "value": p["value"] / d[p["year"]]} for p in series]

    import httpx
    from app.services.engine_auth import engine_auth_headers
    try:
        r = httpx.post(f"{PF_ENGINE_URL}/pf/index/forward",
                       headers=headers or engine_auth_headers(), timeout=180,
                       json={"index_name": code, "series": series,
                             "horizon_years": horizon_years,
                             "source": f"console window preview, {code} {first_year}-"
                                       f"{c['last_year']}",
                             **({"bounds": bounds} if bounds else {})})
        r.raise_for_status()
    except Exception as exc:                                   # noqa: BLE001
        # Never a silent empty preview: a screen that shows no fit and no reason reads as
        # "this window is fine".
        raise WindowChoiceError(
            f"the PF engine could not calibrate this window: {exc}") from exc
    out = r.json()
    cal = out["calibration"]
    return {**base, "calibration": cal, "forward": out.get("forward"),
            "model": out.get("model"),
            "identification": ical.identified(
                {"params": cal["params"], "standard_errors": cal.get("standard_errors"),
                 "on_a_bound": cal.get("parameters_on_a_bound")}),
            "warnings": _warnings(points, cal, bounds_basis)}


def _warnings(points: int, cal: dict, bounds_basis: str = "ENGINE_DEFAULT") -> list[str]:
    """Said in words, because a table of standard errors is not a warning to most readers."""
    out = []
    if bounds_basis != "APPROVED":
        # Not a refusal: the engine's defaults are declared and documented, and this screen has
        # to keep answering. But a parameter reported "on a bound" is sitting on a number nobody
        # approved, and the band's width depends on it.
        out.append("the admissible region is the engine's own declared default — no approved "
                   "index_bound_GABILLON2F_* reference rows are in force, so any parameter "
                   "reported on a bound sits on a number nobody has approved")
    onb = cal.get("parameters_on_a_bound") or []
    se = cal.get("standard_errors") or {}
    if onb:
        out.append(f"on a bound, so not estimated from the data: {', '.join(onb)}")
    weak = [k for k, v in (cal.get("params") or {}).items()
            if (s := se.get(k)) and abs(v) <= abs(s)]
    if weak:
        out.append(f"not distinguished from zero at one standard error: {', '.join(weak)}")
    if points < 30:
        out.append(f"{points} points is above the engine's floor but is a short sample for a "
                   "five-parameter fit; read the standard errors before proposing it")
    return out


def propose(conn, code: str, first_year: int, *, actor: str, examined: list[int],
            deflator: Optional[str] = None, note: Optional[str] = None,
            basis: Optional[str] = None) -> dict[str, Any]:
    """Put this window forward as a reference row. Proposing is not approving.

    `examined` is the first years the proposer actually looked at, and it is recorded as the
    row's low/high. A window proposed without having looked at any other is a different claim
    from one chosen out of five, and the record should be able to tell them apart.
    """
    refusal = _proposal_refusal(code, deflator)
    if refusal:
        # Refused here as well as in reference_registry.propose, which is the backstop for every
        # other caller. This one exists so the console gets the reason in its own words.
        raise WindowChoiceError(refusal)
    refusals = _refusals(conn, code, first_year, deflator)
    if refusals:
        raise WindowChoiceError("; ".join(refusals))
    seen = sorted({int(y) for y in (examined or [])} | {int(first_year)})
    row = {
        "parameter_key": _key(code, deflator), "pathway": "ANY", "region": "ANY",
        "value_low": float(min(seen)), "value_base": float(first_year),
        "value_high": float(max(seen)), "unit": "-",
        "source_class": SOURCE_CLASS,
        "source_name": basis or (
            f"Estimation window for {code}, chosen on the GEX staff console: first year "
            f"{first_year}" + (f", real terms deflated by {deflator}" if deflator else ", nominal")
            + f". First years examined: {', '.join(str(y) for y in seen)}."),
        "note": note,
    }
    return reg.propose(conn, row, actor)
