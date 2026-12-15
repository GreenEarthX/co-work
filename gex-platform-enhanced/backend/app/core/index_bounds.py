"""The calibration bounds in force — the admissible region a named person approved.

6 December 2026. `BOUNDS` in the PF engine's `pricing/gabillon/history.py` was five intervals
in a source file, written as a guard against a degenerate optimum. Measuring the parameter
envelope changed what they are: on the CEPCI's 63 points BOTH edges of the 2030 band are
produced by vectors sitting on three declared bounds at once (kappa on its 0.05 floor, rho at
-0.95, mu_L at its 15% ceiling), and `funding.index_exposure` prices construction at the top of
that band. So the width of a capital figure depends on them, and they had no recorded
provenance.

They are now reference rows, one per ENDPOINT (`index_bound_GABILLON2F_KAPPA_min`), approved on
the staff console like the estimation window. This module is the one read path.

WHAT IT DOES NOT DO: fail closed. `require_window` refuses a calibration with no approved
window, because the window IS the series and a fit without that decision has no provenance at
all. The bounds are different in two ways that matter:

  * the engine has a working default, so there is no state in which nothing can be computed;
  * six calibrations are already on record under the engine's default, and the three screens
    that calibrate (the window preview, the two propose scripts) would stop answering the moment
    this module existed, before anybody had a chance to approve a row.

So a caller gets the approved set when there is one and the engine's own default otherwise, and
the run RECORDS which (`bounds_basis` = APPROVED | ENGINE_DEFAULT, migration 141). Fail-open and
loud: the figure is still produced, and it says what region produced it.

A PARTIAL set is refused, not completed. Mixing three approved endpoints with seven defaults
would price a run under a region nobody chose and let it be recorded as APPROVED.
"""
from __future__ import annotations

from typing import Optional

# Registry parameter name -> the name the engine's `bounds` argument uses. Explicit, not a case
# transform: a silent `.upper()` would quietly rename a parameter the day an engine uses another
# casing, and the rename would look like an approved bound going missing.
ENGINE_NAMES: dict[str, dict[str, str]] = {
    "GABILLON2F": {"KAPPA": "kappa", "SIGMA_S": "sigma_S", "SIGMA_L": "sigma_L",
                   "RHO": "rho", "MU_L": "mu_L"},
    "LBW": {"ALPHA": "alpha", "H1": "H1", "H2": "H2"},
}


class BoundsError(Exception):
    """Raised when the recorded bounds cannot be read or do not make an interval."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def _rows(conn, model: str) -> list[dict]:
    """Every proposed or approved endpoint row for one model, by PARSE not by prefix."""
    from app.core.reference_catalog import parse_index_bound
    found = conn.execute(
        "SELECT ref_id, parameter_key, state, value_low, value_base, value_high, source_name, "
        "source_class, note, approved_by, approved_at, proposed_by, proposed_at "
        "FROM reference_parameter WHERE parameter_key LIKE ? AND state IN ('approved', 'proposed') "
        "ORDER BY parameter_key, proposed_at", (f"index_bound_{model}%",)).fetchall()
    out = []
    for r in found:
        parsed = parse_index_bound(dict(r)["parameter_key"])
        # The LIKE is a prefix match, so a model code beginning with this one's would come back
        # too. The parse decides, and it only admits declared model codes.
        if not parsed or parsed[0] != model:
            continue
        _, param, side = parsed
        d = dict(r)
        out.append({
            "ref_id": str(d["ref_id"]), "parameter_key": d["parameter_key"],
            "parameter": param, "side": side, "state": d["state"],
            "value": float(d["value_base"]) if d["value_base"] is not None else None,
            "considered": [None if d["value_low"] is None else float(d["value_low"]),
                           None if d["value_high"] is None else float(d["value_high"])],
            "source_name": d["source_name"], "note": d["note"],
            "decided_by": d["approved_by"] if d["state"] == "approved" else None,
            "decided_at": str(d["approved_at"]) if d["state"] == "approved" and d["approved_at"]
                          else None,
            "proposed_by": d["proposed_by"],
        })
    return out


def bounds_policy(conn, model: str) -> dict:
    """What has been decided about the admissible region for one model's calibration.

    States: APPROVED (every endpoint in force), PARTIAL (some but not all — refused as a set,
    never completed from the defaults), AWAITING_APPROVAL, NOT_PROPOSED, CONFLICT.

    CONFLICT is UNREACHABLE through the database as it stands, and that is measured, not assumed:
    `uq_refparam_one_approved` already refuses a second approved row under one key. It is kept
    because the window's CONFLICT is a different shape — two different KEYS, nominal against
    real, which that constraint does not touch — so a future migration relaxing it must not
    silently turn two regions into a chosen one. Nothing here picks between them.

    Reported, not enforced: a caller takes `bounds_for_engine`.
    """
    from app.core.reference_catalog import CALIBRATION_MODELS
    if model not in CALIBRATION_MODELS:
        raise BoundsError(f"{model!r} is not a declared calibration model "
                          f"({sorted(CALIBRATION_MODELS)})", 404)
    params = CALIBRATION_MODELS[model][1]
    expected = {(p, s) for p in params for s in ("min", "max")}
    rows = _rows(conn, model)
    approved = [r for r in rows if r["state"] == "approved"]
    proposed = [r for r in rows if r["state"] == "proposed"]
    by_key: dict[tuple[str, str], list[dict]] = {}
    for r in approved:
        by_key.setdefault((r["parameter"], r["side"]), []).append(r)
    duplicated = {k: v for k, v in by_key.items() if len(v) > 1}
    base = {"model": model, "approved": approved, "proposed": proposed,
            "endpoints_expected": sorted(f"{p}_{s}" for p, s in expected)}
    if duplicated:
        held = ", ".join(sorted(f"{p}_{s}" for p, s in duplicated))
        return {**base, "state": "CONFLICT",
                "message": f"{model}: two approved rows for {held}. One endpoint is one number: "
                           f"withdraw all but one on the staff console, each by the person who "
                           f"approved it."}
    have = set(by_key)
    if have == expected:
        return {**base, "state": "APPROVED"}
    if have:
        short = ", ".join(sorted(f"{p}_{s}" for p, s in expected - have))
        return {**base, "state": "PARTIAL",
                "message": f"{model}: {len(have)} of {len(expected)} endpoints are approved; "
                           f"{short} are not. A partial region is not used — it would price a "
                           f"run under bounds nobody chose. The engine's own defaults apply until "
                           f"the set is complete, and a run records that they did."}
    if proposed:
        return {**base, "state": "AWAITING_APPROVAL",
                "message": f"{model}: {len(proposed)} endpoint(s) proposed, none approved. A "
                           f"person approves them on the staff console — no script does."}
    return {**base, "state": "NOT_PROPOSED",
            "message": f"{model}: no calibration bound has been proposed. The engine's own "
                       f"declared defaults apply and a run records that they did."}


def bounds_for_engine(conn, model: str = "GABILLON2F") -> tuple[Optional[list[dict]], str, dict]:
    """`(bounds payload for the engine or None, basis, policy)`.

    `basis` is APPROVED when every endpoint is in force and ENGINE_DEFAULT otherwise. The payload
    is a list of records — `[{"parameter": "kappa", "low": .., "high": ..}]` — because the engine
    refuses a partial set by name, and a list makes a missing parameter a refusal instead of a
    key quietly filled in.

    An unreadable registry is NOT silently an ENGINE_DEFAULT run: that would turn a connection
    error into a recorded governance claim. It raises, and the caller decides.
    """
    from app.core.reference_catalog import CALIBRATION_MODELS
    policy = bounds_policy(conn, model)
    if policy["state"] != "APPROVED":
        return None, "ENGINE_DEFAULT", policy
    names = ENGINE_NAMES[model]
    missing = sorted(set(CALIBRATION_MODELS[model][1]) - set(names))
    if missing:                      # a model declared in the catalogue with no engine mapping
        raise BoundsError(
            f"{model}: {missing} have approved bounds but no engine parameter name in "
            f"index_bounds.ENGINE_NAMES, so the set cannot be sent without renaming something.")
    pairs: dict[str, dict[str, float]] = {}
    for r in policy["approved"]:
        pairs.setdefault(r["parameter"], {})[r["side"]] = r["value"]
    payload = []
    for param, sides in sorted(pairs.items()):
        lo, hi = sides.get("min"), sides.get("max")
        if lo is None or hi is None or lo >= hi:
            raise BoundsError(
                f"{model} {param}: approved endpoints are ({lo}, {hi}), which is not an interval. "
                f"Withdraw one on the staff console and propose the pair again.")
        payload.append({"parameter": names[param], "low": lo, "high": hi})
    return payload, "APPROVED", policy
