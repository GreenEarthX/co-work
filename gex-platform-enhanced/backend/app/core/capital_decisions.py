"""
What an institution decided (steps 4-6). Schema: alembic 145. GEX records these
and never computes them. Who may read or write a row is row-level security, so
every function takes a connection bound to the caller and never commits.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timezone
from typing import Optional

from app.core.capital_policy import INSTRUMENTS, PolicyError

STEP_NAMES = {4: "CONDITIONAL_APPROVAL", 5: "BINDING_COMMITMENT", 6: "AVAILABLE_FOR_DRAWDOWN"}
TWO_PERSON_STEPS = (5, 6)
IN_EFFECT = ("recorded", "confirmed")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _public(row) -> dict:
    d = dict(row)
    d["step_name"] = STEP_NAMES[d["step"]]
    d["in_effect"] = d["state"] in IN_EFFECT
    return d


def get_event(conn, event_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM capital_decision_event WHERE event_id = ?",
                       (event_id,)).fetchone()
    return _public(row) if row else None


def events_for(conn, project_id: str) -> list[dict]:
    """Every live event on the project that this connection may read."""
    return [_public(r) for r in conn.execute(
        "SELECT * FROM capital_decision_event WHERE project_id = ? AND state <> 'withdrawn' "
        "ORDER BY institution_id, instrument, step", (project_id,)).fetchall()]


def record(conn, *, project_id: str, institution_id: str, instrument: str, step: int,
           decided_at: str, evidence_sha256: str, actor: str,
           conditions: Optional[str] = None, notes: Optional[str] = None) -> dict:
    if instrument not in INSTRUMENTS:
        raise PolicyError(f"instrument must be one of {INSTRUMENTS}; got {instrument!r}")
    if step not in STEP_NAMES:
        raise PolicyError("step must be 4, 5 or 6: steps 1-3 are computed, never recorded")
    try:
        decided = date.fromisoformat(decided_at[:10])
    except ValueError:
        raise PolicyError(f"decided_at must be a date (YYYY-MM-DD); got {decided_at!r}") from None
    if decided > date.today():
        raise PolicyError("decided_at is in the future")
    if not re.fullmatch(r"[0-9a-f]{64}", evidence_sha256 or ""):
        raise PolicyError("evidence_sha256 must be the sha256 of the supporting document")
    if not conn.execute("SELECT 1 FROM tenants WHERE company_id = ?", (institution_id,)).fetchone():
        raise PolicyError(f"{institution_id!r} is not a registered company", 422)
    live = [e for e in events_for(conn, project_id)
            if e["institution_id"] == institution_id and e["instrument"] == instrument]
    if any(e["step"] == step for e in live):
        raise PolicyError(f"step {step} is already recorded; withdraw it first", 409)
    if step == 6 and not any(e["step"] == 5 and e["in_effect"] for e in live):
        raise PolicyError("funds are drawable only after a confirmed binding commitment", 409)

    row = {"event_id": str(uuid.uuid4()), "project_id": project_id,
           "institution_id": institution_id, "instrument": instrument, "step": step,
           "decided_at": decided.isoformat(), "recorded_at": _now(), "recorded_by": actor,
           "evidence_sha256": evidence_sha256, "conditions": conditions, "notes": notes,
           "state": "awaiting_confirmation" if step in TWO_PERSON_STEPS else "recorded"}
    cols = list(row)
    conn.execute(f"INSERT INTO capital_decision_event ({', '.join(cols)}) "
                 f"VALUES ({', '.join('?' for _ in cols)})", tuple(row[c] for c in cols))
    return get_event(conn, row["event_id"])


def _existing(conn, event_id: str) -> dict:
    event = get_event(conn, event_id)
    if event is None:
        raise PolicyError(f"no capital decision {event_id}", 404)
    return event


def confirm(conn, event_id: str, actor: str) -> dict:
    event = _existing(conn, event_id)
    if event["state"] != "awaiting_confirmation":
        raise PolicyError(f"{event_id} is {event['state']}, not awaiting confirmation", 409)
    if event["recorded_by"] == actor:
        raise PolicyError("the second person must not be the one who recorded it", 403)
    done = conn.execute(
        "UPDATE capital_decision_event SET state = 'confirmed', confirmed_by = ?, "
        "confirmed_at = ? WHERE event_id = ? AND state = 'awaiting_confirmation'",
        (actor, _now(), event_id))
    if done.rowcount != 1:
        raise PolicyError("not writable for this company", 403)
    return get_event(conn, event_id)


def withdraw(conn, event_id: str, actor: str, reason: str) -> dict:
    event = _existing(conn, event_id)
    if event["state"] == "withdrawn":
        raise PolicyError(f"{event_id} is already withdrawn", 409)
    if not (reason or "").strip():
        raise PolicyError("a withdrawal must say why", 422)
    done = conn.execute(
        "UPDATE capital_decision_event SET state = 'withdrawn', ended_by = ?, ended_at = ?, "
        "end_reason = ? WHERE event_id = ? AND state <> 'withdrawn'",
        (actor, _now(), reason.strip(), event_id))
    if done.rowcount != 1:
        raise PolicyError("not writable for this company", 403)
    return get_event(conn, event_id)
