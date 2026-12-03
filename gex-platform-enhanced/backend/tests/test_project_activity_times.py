"""A recorded activity event is never given the time of the read (25 Nov 2026).

`routes_project_activity` used to fill a missing `updated_at`, `evaluated_at` or
commitment time with `datetime.now()`, so an undated record appeared to have
happened at the moment the screen was opened. Now:

- a recorded event whose row has no time carries `timestamp: None`;
- only `project_truth` events, which are computed at read and labelled so on
  screen, carry the read time;
- the evidence event takes the latest DATED row (PostgreSQL sorts NULL first
  under DESC), and an undated one only when no row carries a time.

Offline: a SQLite file in tmp_path, the commitment store monkeypatched. No
database, no dev store.
"""
from __future__ import annotations

import ast
import sqlite3
from pathlib import Path

import pytest

from app.api.v1 import routes_project_activity as rpa

SOURCE = Path(rpa.__file__).read_text()


@pytest.fixture()
def store(tmp_path, monkeypatch):
    db = tmp_path / "activity.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE bankability_evidence (project_id TEXT, evidence_key TEXT, status TEXT,
            submitted_by TEXT, verified_by TEXT, updated_at TEXT);
        CREATE TABLE bankability_snapshots (project_id TEXT, current_state TEXT, evaluated_at TEXT);
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(rpa, "DB_PATH", str(db))
    monkeypatch.setattr(rpa, "evidence_is_postgres", lambda: False)
    return db


def _insert(db, sql, *rows):
    conn = sqlite3.connect(db)
    conn.executemany(sql, rows)
    conn.commit()
    conn.close()


def test_an_undated_evidence_row_has_no_time(store):
    _insert(store, "INSERT INTO bankability_evidence VALUES (?,?,?,?,?,?)",
            ("p1", "site_lease", "SUBMITTED", "usr_a", None, None))
    [event] = rpa._load_evidence_event("p1", "P1")
    assert event["timestamp"] is None
    assert rpa.ProjectActivityEventOut(**event).timestamp is None


def test_the_latest_dated_evidence_row_wins_over_an_undated_one(store, monkeypatch):
    _insert(store, "INSERT INTO bankability_evidence VALUES (?,?,?,?,?,?)",
            ("p1", "undated_key", "SUBMITTED", "usr_a", None, None),
            ("p1", "dated_key", "VERIFIED", "usr_a", "usr_rev", "2026-11-20T09:15:00+00:00"))
    # Put NULL first, as PostgreSQL's ORDER BY ... DESC does.
    real = rpa._evidence_store

    class NullsFirst:
        def __init__(self):
            self.c = real()

        def execute(self, sql, params):
            return self.c.execute(sql.replace("ORDER BY updated_at DESC",
                                              "ORDER BY updated_at IS NOT NULL, updated_at DESC"), params)

        def close(self):
            self.c.close()

    monkeypatch.setattr(rpa, "_evidence_store", NullsFirst)
    [event] = rpa._load_evidence_event("p1", "P1")
    assert event["timestamp"] == "2026-11-20T09:15:00+00:00"
    assert event["actor"] == "usr_rev"
    assert "dated_key" in event["details"]


def test_an_undated_snapshot_has_no_time(store):
    _insert(store, "INSERT INTO bankability_snapshots VALUES (?,?,?)", ("p1", "CONCEPT", None))
    [event] = rpa._load_snapshot_event("p1", "P1", {"task_router": {}})
    assert event["timestamp"] is None


def test_a_dated_snapshot_keeps_its_time(store):
    _insert(store, "INSERT INTO bankability_snapshots VALUES (?,?,?)",
            ("p1", "CONCEPT", "2026-10-30 10:37:22"))
    [event] = rpa._load_snapshot_event("p1", "P1", {"task_router": {}})
    assert event["timestamp"] == "2026-10-30 10:37:22"


def test_an_undated_commitment_has_no_time(monkeypatch):
    monkeypatch.setattr(rpa, "get_commitments_for_project",
                        lambda pid, company_id: [{"commitment_id": "c1", "status": "SIGNED_BY_INITIATOR"}])
    [event] = rpa._load_commitment_events("p1", "P1")
    assert event["timestamp"] is None


def test_only_derived_events_carry_the_read_time():
    """By AST: `_read_time_iso()` is called only inside the project_truth loader,
    and no recorded loader names it."""
    tree = ast.parse(SOURCE)
    callers = set()
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef):
            for node in ast.walk(fn):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                        and node.func.id in {"_read_time_iso", "_now_iso"}):
                    callers.add(fn.name)
    assert callers == {"_load_truth_blocker_events"}


def test_derived_events_are_marked_project_truth():
    events = rpa._load_truth_blocker_events(
        "p1", "P1", {"molecule": "NH3", "task_router": {"qualified_offers_count": 2,
                                                       "pricing_reference_ready": False,
                                                       "evidence_confirmed_pct": 10}})
    assert len(events) == 2
    assert all(e["source"] == "project_truth" and e["timestamp"] for e in events)
