"""
Capital eligibility policy rules — the registry (GEX v5 Phase 1; JML, 15 Dec 2026).
===================================================================================
What a bank (or GEX by default) requires before an instrument is worth engaging
on. Schema: alembic 144 (`capital_policy_rule`). PostgreSQL only. Nothing here
decides eligibility — that is the Phase 2 evaluator.

One row per threshold per instrument per institution. The first rule found wins:

  1. BANK_PROJECT   the bank's terms for this project
  2. BANK           the bank's policy for all its clients
  3. PROJECT_OWNER  entered by the project's owner for a bank that is not a GEX
                    client; labelled, visible on that project only, no approval
  4. GEX_DEFAULT    GEX's default rules

and where nothing is found the answer is NO_APPROVED_POLICY, never a default in code.

Two thresholds GEX already holds as decision-test values (the P90 DSCR floor and
the offtake minimum for senior debt, `app/core/decision_policy.py`). Their GEX
default is that row; a second copy here is refused.

Who may read or write a row is row-level security (144), so every function takes a
connection bound to the caller's company and never commits.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from app.core.bankability_engine import CAPITAL_TYPE_LABELS, GATE_INDEX, STATE_ORDER

BANK_PROJECT, BANK, PROJECT_OWNER, GEX_DEFAULT = (
    "BANK_PROJECT", "BANK", "PROJECT_OWNER", "GEX_DEFAULT")
RESOLUTION_ORDER = (BANK_PROJECT, BANK, PROJECT_OWNER, GEX_DEFAULT)
LABELS = {
    BANK_PROJECT: "Bank terms for this project",
    BANK: "Bank policy",
    PROJECT_OWNER: "Entered by project owner (not confirmed by the bank)",
    GEX_DEFAULT: "Default bank rules - GEX",
}
GEX = "GEX"
NO_APPROVED_POLICY = "NO_APPROVED_POLICY"

INSTRUMENTS = tuple(CAPITAL_TYPE_LABELS)
FINANCING_MODELS = ("PROJECT_FINANCE", "BALANCE_SHEET", "ANY")

# (instrument, condition) -> the decision test whose GEX row IS the GEX default.
DECISION_TEST_DEFAULTS = {
    ("SENIOR_DEBT_COMMITMENT", "dscr_min"): "dscr_floor_p90",
    ("SENIOR_DEBT_COMMITMENT", "offtake_coverage_min"): "offtake_coverage_min",
}


class PolicyError(ValueError):
    """A request the registry refuses. `status` is the HTTP code to answer with."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


# ── The closed list of conditions, each with its own reading of a value ─────

def _gates(v: str) -> str:
    ids = [g.strip() for g in v.split(",") if g.strip()]
    unknown = [g for g in ids if g not in GATE_INDEX]
    if not ids or unknown:
        raise PolicyError(f"required_gates is a comma-separated list of gate ids "
                          f"{tuple(GATE_INDEX)}; got {v!r}")
    return ",".join(g for g in GATE_INDEX if g in ids)


def _number(low: float, high: Optional[float], what: str):
    def check(v: str) -> str:
        try:
            x = float(v)
        except ValueError:
            raise PolicyError(f"{what}: {v!r} is not a number") from None
        if not (x > low and (high is None or x <= high)):
            bound = f"above {low:g}" + (f" and at most {high:g}" if high is not None else "")
            raise PolicyError(f"{what} must be {bound}; got {v!r}")
        return f"{x:g}"
    return check


def _one_of(allowed: tuple[str, ...], what: str):
    def check(v: str) -> str:
        x = v.strip().upper()
        if x not in allowed:
            raise PolicyError(f"{what} must be one of {allowed}; got {v!r}")
        return x
    return check


CONDITIONS = {
    "required_gates": _gates,
    "dscr_min": _number(0, None, "dscr_min (P90)"),
    "offtake_coverage_min": _number(0, 1, "offtake_coverage_min (a fraction)"),
    "maturity_min": _one_of(tuple(s.value for s in STATE_ORDER), "maturity_min"),
    "financing_model": _one_of(FINANCING_MODELS, "financing_model"),
    "offtake_ladder_min": _one_of(tuple(f"O{i}" for i in range(8)), "offtake_ladder_min"),
    "epc_ladder_min": _one_of(tuple(f"E{i}" for i in range(7)), "epc_ladder_min"),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _registered(conn, name: str) -> Optional[str]:
    """The company_id registered under this id or name, else None."""
    row = conn.execute(
        "SELECT company_id FROM tenants WHERE lower(company_id) = lower(?) "
        "OR lower(company_name) = lower(?)", (name, name)).fetchone()
    return dict(row)["company_id"] if row else None


def _validate(conn, level: str, institution_id: str, instrument: str, condition: str,
              value: Any, source_name: str, project_id: Optional[str]) -> dict:
    if level not in LABELS:
        raise PolicyError(f"level must be one of {tuple(LABELS)}; got {level!r}")
    if instrument not in INSTRUMENTS:
        raise PolicyError(f"instrument must be one of {INSTRUMENTS}; got {instrument!r}")
    check = CONDITIONS.get(condition)
    if check is None:
        raise PolicyError(f"unknown condition {condition!r}: the list is closed "
                          f"{tuple(CONDITIONS)}")
    if not (source_name or "").strip():
        raise PolicyError("source_name is required")
    if (level in (BANK_PROJECT, PROJECT_OWNER)) != bool(project_id):
        raise PolicyError(f"{level} {'needs' if not project_id else 'takes no'} project_id")

    institution_id = (institution_id or "").strip()
    if not institution_id:
        raise PolicyError("institution_id is required")
    if level == GEX_DEFAULT:
        if institution_id != GEX:
            raise PolicyError("a GEX default rule belongs to GEX")
        key = DECISION_TEST_DEFAULTS.get((instrument, condition))
        if key:
            raise PolicyError(f"the GEX default for {instrument} {condition} is the decision-test "
                              f"value {key!r}: propose it in the reference registry, once", 409)
    elif level == PROJECT_OWNER:
        if _registered(conn, institution_id):
            raise PolicyError(f"{institution_id!r} is a registered GEX client: it enters its own "
                              "rules", 409)
        if institution_id == GEX:
            raise PolicyError("GEX is not a bank")
    elif _registered(conn, institution_id) != institution_id:
        raise PolicyError(f"{institution_id!r} is not a registered company", 422)

    return {"level": level, "institution_id": institution_id, "project_id": project_id,
            "instrument": instrument, "condition": condition,
            "value": check(str(value).strip()), "source_name": source_name.strip()}


def get_rule(conn, rule_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM capital_policy_rule WHERE rule_id = ?",
                       (rule_id,)).fetchone()
    return dict(row) if row else None


def _live(conn, level: str, institution_id: str, instrument: str, condition: str,
          project_id: Optional[str]) -> Optional[dict]:
    match = ("lower(institution_id) = lower(?)" if level == PROJECT_OWNER
             else "institution_id = ?")
    row = conn.execute(
        f"SELECT * FROM capital_policy_rule WHERE level = ? AND {match} "
        "AND instrument = ? AND condition = ? AND COALESCE(project_id, '') = ? "
        "AND state IN ('approved', 'entered')",
        (level, institution_id, instrument, condition, project_id or "")).fetchone()
    return dict(row) if row else None


def _insert(conn, row: dict) -> dict:
    cols = list(row)
    conn.execute(
        f"INSERT INTO capital_policy_rule ({', '.join(cols)}) "
        f"VALUES ({', '.join('?' for _ in cols)})", tuple(row[c] for c in cols))
    return get_rule(conn, row["rule_id"])


def _changed_one(cur, rule_id: str, verb: str) -> None:
    if cur.rowcount != 1:
        raise PolicyError(f"could not {verb} {rule_id}: not writable for this company, or no "
                          "longer in that state", 409)


def _end(conn, rule_id: str, from_states: tuple[str, str], state: str, actor: str,
         reason: str) -> None:
    done = conn.execute(
        "UPDATE capital_policy_rule SET state = ?, ended_by = ?, ended_at = ?, end_reason = ? "
        "WHERE rule_id = ? AND state IN (?, ?)",
        (state, actor, _now(), reason, rule_id, *from_states))
    _changed_one(done, rule_id, state)


def propose(conn, *, level: str, institution_id: str, instrument: str, condition: str,
            value: Any, source_name: str, actor: str, project_id: Optional[str] = None,
            note: Optional[str] = None) -> dict:
    """A GEX or bank rule, awaiting a second person. Nothing reads it until approved."""
    if level == PROJECT_OWNER:
        raise PolicyError("a project owner's rule is entered, not proposed")
    row = _validate(conn, level, institution_id, instrument, condition, value, source_name,
                    project_id)
    row.update(rule_id=str(uuid.uuid4()), state="proposed", proposed_by=actor,
               proposed_at=_now(), note=note)
    return _insert(conn, row)


def enter(conn, *, institution_id: str, project_id: str, instrument: str, condition: str,
          value: Any, source_name: str, actor: str, note: Optional[str] = None) -> dict:
    """A project owner states its bank's requirement. In force at once, for that project only."""
    row = _validate(conn, PROJECT_OWNER, institution_id, instrument, condition, value,
                    source_name, project_id)
    current = _live(conn, PROJECT_OWNER, row["institution_id"], instrument, condition, project_id)
    if current:
        _end(conn, current["rule_id"], ("approved", "entered"), "superseded", actor,
             "replaced by a newer entry")
    row.update(rule_id=str(uuid.uuid4()), state="entered", proposed_by=actor,
               proposed_at=_now(), note=note,
               supersedes_rule_id=current["rule_id"] if current else None)
    return _insert(conn, row)


def _pending(conn, rule_id: str) -> dict:
    row = get_rule(conn, rule_id)
    if row is None:
        raise PolicyError(f"no capital policy rule {rule_id}", 404)
    if row["state"] != "proposed":
        raise PolicyError(f"{rule_id} is {row['state']}, not proposed", 409)
    return row


def approve(conn, rule_id: str, actor: str) -> dict:
    row = _pending(conn, rule_id)
    if row["proposed_by"] == actor:
        raise PolicyError("the approver must not be the proposer", 403)
    current = _live(conn, row["level"], row["institution_id"], row["instrument"],
                    row["condition"], row["project_id"])
    if current:
        _end(conn, current["rule_id"], ("approved", "entered"), "superseded", actor,
             f"superseded by {rule_id}")
    done = conn.execute(
        "UPDATE capital_policy_rule SET state = 'approved', approved_by = ?, approved_at = ?, "
        "supersedes_rule_id = ? WHERE rule_id = ? AND state = 'proposed'",
        (actor, _now(), current["rule_id"] if current else None, rule_id))
    _changed_one(done, rule_id, "approve")
    return get_rule(conn, rule_id)


def reject(conn, rule_id: str, actor: str, reason: str) -> dict:
    _pending(conn, rule_id)
    done = conn.execute(
        "UPDATE capital_policy_rule SET state = 'rejected', ended_by = ?, ended_at = ?, "
        "end_reason = ? WHERE rule_id = ? AND state = 'proposed'",
        (actor, _now(), reason, rule_id))
    _changed_one(done, rule_id, "reject")
    return get_rule(conn, rule_id)


def withdraw(conn, rule_id: str, actor: str, reason: str) -> dict:
    """Take a rule out of force. An approved rule: its approver only."""
    row = get_rule(conn, rule_id)
    if row is None:
        raise PolicyError(f"no capital policy rule {rule_id}", 404)
    if row["state"] not in ("approved", "entered"):
        raise PolicyError(f"{rule_id} is {row['state']}, not in force", 409)
    if not (reason or "").strip():
        raise PolicyError("a withdrawal must say why", 422)
    if row["state"] == "approved" and row["approved_by"] != actor:
        raise PolicyError(f"only the approver may withdraw this rule: {row['approved_by']!r}", 403)
    _end(conn, rule_id, ("approved", "entered"), "withdrawn", actor, reason.strip())
    return get_rule(conn, rule_id)


def resolve(conn, *, institution_id: str, instrument: str, condition: str,
            project_id: Optional[str] = None) -> dict:
    """The rule in force for this institution and threshold, and whose it is.

    `outcome` is FOUND or NO_APPROVED_POLICY. A row the caller's company may not
    read is invisible here (RLS), so it never leaks into another company's answer.
    """
    if instrument not in INSTRUMENTS or condition not in CONDITIONS:
        raise PolicyError(f"unknown instrument or condition: {instrument!r} {condition!r}")
    for level in RESOLUTION_ORDER:
        if level in (BANK_PROJECT, PROJECT_OWNER) and not project_id:
            continue
        row = _live(conn, level, GEX if level == GEX_DEFAULT else institution_id, instrument,
                    condition, project_id if level in (BANK_PROJECT, PROJECT_OWNER) else None)
        if row:
            return {"outcome": "FOUND", "value": row["value"], "level": level,
                    "label": LABELS[level], "rule_id": row["rule_id"],
                    "source": row["source_name"]}
    key = DECISION_TEST_DEFAULTS.get((instrument, condition))
    if key:
        from app.core import decision_policy
        approved = decision_policy.resolve(key, party=GEX, conn=conn)["approved"]
        if approved and approved["value"] is not None:
            return {"outcome": "FOUND", "value": f"{approved['value']:g}", "level": GEX_DEFAULT,
                    "label": LABELS[GEX_DEFAULT], "rule_id": approved["ref_id"],
                    "source": approved["source"]}
    return {"outcome": NO_APPROVED_POLICY, "value": None, "level": None, "label": None,
            "rule_id": None, "source": None}
