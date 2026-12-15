"""
The calibration behind an index forward, as a record (R6, 4 Dec 2026).
===================================================================================================
One row per calibration run of a cost index (migration 137), append-only. This module is the one
read and write path, as `cost_index` is for observations.

What it is for: a forward reaches the registry as low / base / high per year. That is the output.
R6's point is that the output is not the answer to "why this number?" — the window, n, the
log-likelihood, every parameter with its standard error, which parameters sat on a bound and the
exact series are. All of it comes back from the PF engine's `POST /pf/index/forward`; `record()`
stores it as given, computing nothing of its own.

Two links, deliberately in both directions:
  * `produced_keys` — the `index_forward_<CODE>_<PERIOD>` keys the run was calibrated to produce,
    so a calibration is traceable before any of its rows is approved (or if none ever is);
  * the proposal's `source_name` begins with `Calibration <uuid>.`, read back by `for_key()`.

Nothing here approves, gates or scores. A calibration is evidence for the person approving the
rows it produced.
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterable, Optional

from app.core import reference_catalog as rc

CITATION = re.compile(r"\bCalibration ([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b")


class CalibrationError(ValueError):
    """A calibration the record will not take. The database's own refusals come through as-is."""


def cite(calibration_id: str) -> str:
    """The prefix a proposal carries so its calibration can be found again. One spelling, here."""
    return f"Calibration {calibration_id}."


def citation_in(text: Optional[str]) -> Optional[str]:
    m = CITATION.search(text or "")
    return m.group(1) if m else None


def _j(v: Any) -> Any:
    return json.loads(v) if isinstance(v, str) else v


def _row(r: dict) -> dict:
    out = dict(r)
    for k in ("params", "standard_errors", "on_a_bound", "bounds", "fixed", "produced_keys",
              "forward", "forward_envelope", "bounds_used"):
        if k in out:
            out[k] = _j(out[k])
    if "calibration_id" in out:
        out["calibration_id"] = str(out["calibration_id"])
    return out


def record(conn, *, index_code: str, response: dict, window_first: str, window_last: str,
           produced_keys: Iterable[str], horizon_years: int, last_observed: Optional[float],
           actor: str, note: Optional[str] = None, standing: str = "BASIS",
           terms: str = "NOMINAL", deflator_code: Optional[str] = None,
           deflator_sha256: Optional[str] = None,
           band_basis: Optional[str] = None,
           bounds_basis: Optional[str] = None) -> dict:
    """Store one calibration exactly as the engine returned it.

    `response` is the whole `POST /pf/index/forward` body. Nothing is recomputed: if the engine
    did not report a field, this refuses rather than substitute a default, because a calibration
    missing its standard errors or its series hash cannot answer the question it exists to answer.

    `terms` is NOMINAL or REAL (R4, migration 138). A REAL run was fitted on the index DIVIDED by
    its deflator, so `response`'s own `series_sha256` is already the hash of the deflated series;
    `deflator_sha256` is the hash of the divisor, without which the fit cannot be reproduced.

    `band_basis` (migration 140) is which band the rows this calibration produced actually carry:
    CONDITIONAL, or PARAMETER_ENVELOPE if they carry the band widened for the uncertainty in the
    fitted parameters. PARAMETER_ENVELOPE requires the engine to have returned
    `forward_parameter_envelope`, which is stored beside it -- a widened band with no envelope on
    record is a figure a reader cannot check. Left None, the question was not put: every
    calibration recorded before 6 Dec 2026 is in that position and must not be relabelled.

    `bounds_basis` (migration 141) is where the admissible region came from: APPROVED if every
    endpoint was an approved `index_bound_<MODEL>_<PARAM>_<side>` reference row, ENGINE_DEFAULT if
    the engine's own declared bounds applied. It is checked against the engine's own statement of
    fact (`calibration.bounds_supplied_by_caller`), because the two are different claims and a run
    that priced on the defaults must not be recorded as having priced on an approved region.
    Left None, the question was not put. `bounds_used` is always the endpoints as applied.
    """
    cal = (response or {}).get("calibration") or {}
    missing = [k for k in ("observations", "loglik", "params", "standard_errors",
                           "parameters_on_a_bound", "bounds", "fixed", "series_sha256", "method")
               if cal.get(k) is None]
    if missing:
        raise CalibrationError(
            f"the engine's calibration is missing {', '.join(missing)}; a calibration that cannot "
            f"state what it was fitted on and how well is not recorded")
    if standing not in ("BASIS", "SENSITIVITY"):
        raise CalibrationError(f"standing must be BASIS or SENSITIVITY, got {standing!r}")
    # Which model may be applied to which subject is ONE declaration (JML, 9 Dec 2026):
    # Gabillon calibrates the CEPCI forward curve, LBW calibrates a renewable fuel curve, and
    # neither crosses. This table holds COST INDEX calibrations, so both halves of the rule are
    # one question here -- an LBW fit of a cost index and a Gabillon fit of some other index are
    # refused by the same call.
    #
    # The engine states its own code. A response from a build that does not keeps the latitude
    # `bounds_basis` gives `bounds_supplied_by_caller` -- it is taken to be the subject's
    # declared model -- EXCEPT where its own parameters identify a DIFFERENT model, which is
    # then what is refused. Both halves are needed:
    #   * the fallback alone could not tell an old Gabillon build apart from an LBW fit that
    #     failed to name itself, and would have recorded the second as the first;
    #   * identification alone would refuse a partial or stub Gabillon response, which is a
    #     response this platform has always accepted and which claims nothing false.
    # The asymmetry is the point: a model is recognised from the parameters it reports (the two
    # sets are disjoint), so a fit that names no model can be caught claiming the wrong one,
    # while one that reports nothing recognisable asserts nothing to catch.
    stated = (response or {}).get("model_code")
    identified = rc.model_from_parameters(cal.get("params") or {})
    model_code = str(stated or identified or rc.model_for_subject("COST_INDEX")
                     or "").strip().upper()
    if not rc.model_may_be_applied(model_code, "COST_INDEX", index_code):
        raise CalibrationError(
            f"this calibration is not recorded: "
            f"{rc.why_model_cannot_be_applied(model_code, 'COST_INDEX', index_code)}")
    keys = sorted({str(k) for k in produced_keys})
    if not keys:
        raise CalibrationError("a calibration must name the parameter keys it was run to produce")
    if terms not in ("NOMINAL", "REAL"):
        raise CalibrationError(f"terms must be NOMINAL or REAL, got {terms!r}")
    if terms == "REAL" and not (deflator_code and deflator_sha256):
        raise CalibrationError(
            "a real-terms calibration must name its deflator and the hash of the deflator series "
            "it divided by; without both the fit cannot be reproduced")
    if terms == "NOMINAL" and (deflator_code or deflator_sha256):
        raise CalibrationError("a nominal calibration has no deflator")
    envelope = (response or {}).get("forward_parameter_envelope")
    if band_basis not in (None, "CONDITIONAL", "PARAMETER_ENVELOPE"):
        raise CalibrationError(
            f"band_basis must be CONDITIONAL or PARAMETER_ENVELOPE, got {band_basis!r}")
    if band_basis == "PARAMETER_ENVELOPE" and not envelope:
        raise CalibrationError(
            "the rows are said to carry the parameter envelope, but the engine returned none "
            "(ask /pf/index/forward for parameter_envelope: true). A widened band with no "
            "envelope on record cannot be checked by the person approving it")
    if bounds_basis not in (None, "APPROVED", "ENGINE_DEFAULT"):
        raise CalibrationError(
            f"bounds_basis must be APPROVED or ENGINE_DEFAULT, got {bounds_basis!r}")
    # The engine states a FACT -- whether this call supplied bounds -- and the platform states the
    # governance claim. They must agree: an APPROVED region the engine never received would be a
    # fit made under the defaults with an approval recorded against it, and the other way round a
    # caller's own set would be recorded as the engine's declared one.
    supplied = cal.get("bounds_supplied_by_caller")
    if bounds_basis and supplied is not None:
        if bounds_basis == "APPROVED" and not supplied:
            raise CalibrationError(
                "bounds_basis is APPROVED but the engine reports it received no bounds, so this "
                "fit was made in the engine's own declared region, not an approved one")
        if bounds_basis == "ENGINE_DEFAULT" and supplied:
            raise CalibrationError(
                "bounds_basis is ENGINE_DEFAULT but the caller supplied bounds; record what was "
                "actually applied")
    rows = conn.execute(
        "INSERT INTO index_calibration (index_code, window_first, window_last, observations, "
        "series_sha256, model, method, loglik, params, standard_errors, on_a_bound, bounds, "
        "fixed, observed_growth, filtered_level, last_observed, engine, horizon_years, "
        "produced_keys, forward, note, recorded_by, standing, terms, deflator_code, "
        "deflator_sha256, band_basis, forward_envelope, bounds_basis, bounds_used) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
        "?, ?, ?, ?) "
        "RETURNING calibration_id",
        (index_code, str(window_first), str(window_last), int(cal["observations"]),
         cal["series_sha256"], response.get("model") or "unstated", cal["method"],
         float(cal["loglik"]), json.dumps(cal["params"]), json.dumps(cal["standard_errors"]),
         json.dumps(cal["parameters_on_a_bound"]), json.dumps(cal["bounds"]),
         json.dumps(cal["fixed"]), cal.get("observed_log_growth_per_year"),
         cal.get("filtered_long_term_level"), last_observed,
         cal.get("engine_version") or "unstated", int(horizon_years), json.dumps(keys),
         json.dumps(response.get("forward") or []), note, actor, standing,
         terms, deflator_code, deflator_sha256, band_basis,
         json.dumps(envelope) if envelope else None, bounds_basis,
         json.dumps(cal["bounds"]) if bounds_basis else None)).fetchall()
    return {"calibration_id": str(rows[0]["calibration_id"])}


def get(conn, calibration_id: str) -> Optional[dict]:
    rows = conn.execute("SELECT * FROM index_calibration WHERE calibration_id = ?",
                        (calibration_id,)).fetchall()
    return _row(rows[0]) if rows else None


def find_by_input(conn, index_code: str, series_sha256: str, horizon_years: int) -> Optional[dict]:
    """The calibration already on record for this exact input, if any.

    `index_calibration_one_per_input` makes re-recording the same series at the same horizon an
    error, which is correct -- it is one calibration, not two. So a script that may be re-run has
    to ask this first and cite what it finds, rather than insert and fail.
    """
    rows = conn.execute(
        "SELECT * FROM index_calibration WHERE index_code = ? AND series_sha256 = ? "
        "AND horizon_years = ?", (index_code, series_sha256, int(horizon_years))).fetchall()
    return _row(rows[0]) if rows else None


def for_index(conn, index_code: str, *, limit: int = 20) -> list[dict]:
    """Newest first. A re-calibration is a new row, so the first is the latest run, not the one
    in force -- what is in force is whichever forward rows a person approved."""
    return [_row(r) for r in conn.execute(
        "SELECT * FROM index_calibration WHERE index_code = ? "
        "ORDER BY calibrated_at DESC LIMIT ?", (index_code, limit)).fetchall()]


def sensitivities(conn, index_code: str, *, limit: int = 10) -> list[dict]:
    """The windows that were run to inform the choice and quoted beside it, never proposed from."""
    return [_row(r) for r in conn.execute(
        "SELECT * FROM index_calibration WHERE index_code = ? AND standing = 'SENSITIVITY' "
        "ORDER BY calibrated_at DESC LIMIT ?", (index_code, limit)).fetchall()]


def for_key(conn, parameter_key: str, *, source_name: Optional[str] = None) -> Optional[dict]:
    """The calibration behind one `index_forward_<CODE>_<PERIOD>` row.

    The row's own `source_name` is authoritative when it carries a citation: it names the exact
    run that produced that row's numbers. Falling back to `produced_keys` finds a calibration run
    FOR that key, which may be a later re-calibration whose rows nobody approved -- so the answer
    says which way it was found.
    """
    cited = citation_in(source_name)
    if cited:
        hit = get(conn, cited)
        if hit:
            return {**hit, "found_by": "CITED"}
    rows = conn.execute(
        "SELECT * FROM index_calibration WHERE produced_keys @> ?::jsonb "
        "AND standing = 'BASIS' ORDER BY calibrated_at DESC LIMIT 1",
        (json.dumps([parameter_key]),)).fetchall()
    if not rows:
        return None
    return {**_row(rows[0]), "found_by": "PRODUCED_KEYS"}


def identified(cal: dict) -> dict:
    """Which of the forward's drivers this fit actually identifies.

    Not a score and not a gate: a plain reading of the fit the engine reported. A parameter the
    optimiser left on a bound, or one with no standard error, is not estimated from the data --
    its band is not a band. This is the single thing a person approving a forward most needs and
    is least likely to work out from a prose paragraph.
    """
    on_bound = set(cal.get("on_a_bound") or [])
    se = cal.get("standard_errors") or {}
    drivers = ("kappa", "sigma_L", "mu_L")
    out = {}
    for k in sorted(set(cal.get("params") or {})):
        s = se.get(k)
        v = (cal.get("params") or {}).get(k)
        ident = (k not in on_bound) and isinstance(s, (int, float)) and s > 0
        # Estimated is not the same as distinguishable from zero. A standard error as large as
        # the value itself is an honest fit of a parameter the data does not pin down -- the
        # CEPCI's kappa on 1990-2025 is 0.200 +- 0.177. Reported, never scored: how much
        # imprecision matters is the approver's judgement, not this module's.
        strong = (ident and isinstance(v, (int, float)) and abs(v) > s) or None
        out[k] = {"value": v, "standard_error": s, "on_a_bound": k in on_bound,
                  "identified": ident,
                  "distinguishable_from_zero": bool(strong) if ident else None}
    unidentified = sorted(k for k in drivers if not out.get(k, {}).get("identified", False))
    imprecise = sorted(k for k in drivers
                       if out.get(k, {}).get("identified") and
                       out[k]["distinguishable_from_zero"] is False)
    notes = []
    if unidentified:
        notes.append("A driver left on a bound or without a standard error is not estimated from "
                     "the data; the band around a forward that rests on it is not a band.")
    if imprecise:
        notes.append("A driver whose standard error is as large as the driver is estimated but not "
                     f"distinguishable from zero ({', '.join(imprecise)}).")
    if not notes:
        notes.append("Every forward driver is estimated from the data with a standard error "
                     "smaller than the estimate.")
    return {"parameters": out, "forward_drivers": list(drivers),
            "drivers_unidentified": unidentified,
            "drivers_not_distinguishable_from_zero": imprecise,
            "all_drivers_identified": not unidentified,
            "note": " ".join(notes)}


# ── the window is a decision, so it is read from the registry, never from this file ───────────

class WindowPolicyError(RuntimeError):
    """The window policy cannot be read, or says two contradictory things. Never a default."""


def window_policy(conn, index_code: str) -> dict:
    """What has been decided about how this index may be calibrated (R4, 4 Dec 2026).

    The decision is an approved `index_window_<CODE>` row (nominal) or
    `index_window_<CODE>_real_<DEFLATOR>` (real, against that deflator). One row says three
    things at once: the terms, the first year of the window, and the range of first years that
    was examined before choosing.

    Reported, not enforced: the states are APPROVED, AWAITING_APPROVAL, NOT_PROPOSED and
    CONFLICT. CONFLICT is two approved rows for one index — two different windows or two
    different terms both in force, which is not a choice. Use `require_window` where a caller
    must not proceed without one; a screen shows the state instead.
    """
    from app.core.reference_catalog import parse_index_window
    rows = conn.execute(
        "SELECT ref_id, parameter_key, state, value_low, value_base, value_high, source_name, "
        "source_class, note, approved_by, approved_at, proposed_by, proposed_at "
        "FROM reference_parameter WHERE parameter_key LIKE ? AND state IN ('approved', 'proposed') "
        "ORDER BY proposed_at", (f"index_window_{index_code}%",)).fetchall()
    mine = []
    for r in rows:
        parsed = parse_index_window(r["parameter_key"])
        # The LIKE is a prefix match, so `index_window_CEPCI%` also returns a DIFFERENT index
        # whose code begins with this one's. The parse is what decides.
        if not parsed or parsed[0] != index_code:
            continue
        code, deflator = parsed
        mine.append({
            "ref_id": str(r["ref_id"]), "parameter_key": r["parameter_key"],
            "state": r["state"], "terms": "REAL" if deflator else "NOMINAL",
            "deflator_code": deflator,
            "window_first": int(r["value_base"]) if r["value_base"] is not None else None,
            "windows_examined": [int(r["value_low"]) if r["value_low"] is not None else None,
                                 int(r["value_high"]) if r["value_high"] is not None else None],
            "source_name": r["source_name"], "note": r["note"],
            "decided_by": r["approved_by"] if r["state"] == "approved" else None,
            "decided_at": str(r["approved_at"]) if r["state"] == "approved" and r["approved_at"]
                          else None,
            "proposed_by": r["proposed_by"],
        })
    approved = [m for m in mine if m["state"] == "approved"]
    proposed = [m for m in mine if m["state"] == "proposed"]
    if len(approved) > 1:
        return {"index_code": index_code, "state": "CONFLICT", "approved": approved,
                "proposed": proposed,
                # Name the action that EXISTS. This said "supersede all but one", which nothing
                # could do: reject refuses an approved row and approve supersedes only within one
                # key. Migration 139 added the withdrawal, and only the approver may use it.
                "message": f"{len(approved)} estimation windows are approved for {index_code} "
                           f"({', '.join(a['parameter_key'] for a in approved)}). One index is "
                           f"fitted one way: withdraw all but one on the staff console — each by "
                           f"the person who approved it. Nothing chooses between them here."}
    if approved:
        return {"index_code": index_code, "state": "APPROVED", "window": approved[0],
                "proposed": proposed}
    if proposed:
        return {"index_code": index_code, "state": "AWAITING_APPROVAL", "proposed": proposed,
                "message": f"{len(proposed)} window(s) proposed for {index_code}; none approved. "
                           f"A person approves one on the staff console — no script does."}
    return {"index_code": index_code, "state": "NOT_PROPOSED", "proposed": [],
            "message": f"No estimation window has been proposed for {index_code}."}


def require_window(conn, index_code: str) -> dict:
    """The approved window, or a refusal. For a caller that must not pick a window itself."""
    policy = window_policy(conn, index_code)
    if policy["state"] != "APPROVED":
        raise WindowPolicyError(
            policy.get("message") or f"no approved estimation window for {index_code}")
    return policy["window"]
