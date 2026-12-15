"""A cost index is a record (R2, migration 136, 3 Dec 2026).

The rules these pin are the DATABASE's, not the module's: a period must fit its
index's declared frequency, a revision must target the same index and period, and
an observation never changes once written. They are tested through real inserts in
a transaction that is always ROLLED BACK, so the dev database is not written.
"""
from __future__ import annotations

import psycopg2
import pytest

from app.core import cost_index as ci
from pg_support import requires_pg

CEPCI = "CEPCI"
PROBE = "ZZ_TEST_INDEX"


@pytest.fixture
def pg():
    """One shim connection as PLATFORM_ADMIN, always rolled back.

    The shim (`fuelref_connection`) is what the application uses, so the module
    functions are exercised through the real path rather than a raw cursor. One
    connection throughout, because a probe index inserted here is not visible to
    any other connection until it commits -- and it never does.
    """
    requires_pg()
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")
    try:
        yield conn
    finally:
        conn.rollback()                      # nothing this test did survives
        conn.close()


def _register(conn, code=PROBE, frequency="ANNUAL"):
    conn.execute(
        "INSERT INTO cost_index (index_code, label, publisher, licence, basis, region, frequency, "
        "proposed_by) VALUES (?, 'TEST index', 'TEST publisher', 'TEST licence', '2020 = 100', "
        "'EU', ?, 'TEST')", (code, frequency))
    return code


def _obs(conn, code, period, value=100.0, kind="PUBLISHED", note=None, revision_of=None):
    rows = conn.execute(
        "INSERT INTO cost_index_observation (index_code, period, value, kind, source, note, "
        "revision_of, recorded_by) VALUES (?, ?, ?, ?, 'TEST', ?, ?, 'TEST') RETURNING obs_id",
        (code, period, value, kind, note, revision_of)).fetchall()
    return rows[0]["obs_id"]


# ── the CEPCI the loader put there ────────────────────────────────────────────

def test_the_cepci_is_registered_with_a_licence_and_a_basis(pg):
    conn = pg
    ix = ci.index(conn, CEPCI)
    assert ix is not None, "migration 136 registers the CEPCI"
    assert ix["frequency"] == "ANNUAL" and ix["basis"].startswith("1957-59")
    assert ix["licence"].strip(), "an index without stated licence terms must not be registered"
    assert ix["state"] in {"proposed", "approved", "retired"}


def test_the_whole_supplied_history_is_in_the_record(pg):
    conn = pg
    series = ci.annual_series(conn, CEPCI)
    assert len(series) == 63 and series[0]["year"] == 1963 and series[-1]["year"] == 2025


def test_a_derived_level_is_not_in_the_published_series(pg):
    conn = pg
    allv = {r["year"]: r for r in ci.annual_series(conn, CEPCI)}
    pub = {r["year"] for r in ci.published_series(conn, CEPCI)}
    derived = {y for y, r in allv.items() if r["kind"] == "DERIVED"}
    assert derived, "2025 is derived; if the publisher states a level, revise it and update this test"
    assert not (derived & pub), "published_series() leaked a derived level"
    assert derived <= set(allv), "the full series must still carry it, labelled"


# ── the database's rules ─────────────────────────────────────────────────────

def test_a_period_must_fit_the_indexs_declared_frequency(pg):
    conn = pg
    _register(conn, frequency="ANNUAL")
    with pytest.raises(psycopg2.errors.RaiseException, match="ANNUAL"):
        _obs(conn, PROBE, "2025-Q1")


def test_a_quarterly_index_refuses_a_bare_year(pg):
    conn = pg
    _register(conn, code="ZZ_TEST_Q", frequency="QUARTERLY")
    _obs(conn, "ZZ_TEST_Q", "2025-Q1")                       # fits
    with pytest.raises(psycopg2.errors.RaiseException, match="QUARTERLY"):
        _obs(conn, "ZZ_TEST_Q", "2025")


def test_one_original_observation_per_period(pg):
    conn = pg
    _register(conn)
    _obs(conn, PROBE, "2025")
    with pytest.raises(psycopg2.errors.UniqueViolation):
        _obs(conn, PROBE, "2025", value=101.0)


def test_a_revision_must_target_the_same_index_and_period(pg):
    conn = pg
    _register(conn)
    first = _obs(conn, PROBE, "2024")
    with pytest.raises(psycopg2.errors.RaiseException, match="same index and period"):
        _obs(conn, PROBE, "2025", revision_of=first)


def test_a_revision_supersedes_without_erasing(pg):
    conn = pg
    _register(conn)
    first = _obs(conn, PROBE, "2024", value=100.0)
    _obs(conn, PROBE, "2024", value=104.0, revision_of=first)
    rows = ci.observations(conn, PROBE)
    assert len(rows) == 2, "the superseded row must still be there to explain an older figure"
    assert ci.in_force(conn, PROBE)["2024"]["value"] == 104.0
    old = next(r for r in rows if r["obs_id"] == first)
    assert old["in_force"] is False and old["superseded_by"] is not None


def test_a_derived_level_with_no_note_is_refused(pg):
    """A derived level must say how it was derived, or it is indistinguishable from a guess."""
    conn = pg
    _register(conn)
    with pytest.raises(psycopg2.errors.CheckViolation):
        _obs(conn, PROBE, "2025", kind="DERIVED", note=None)


def test_a_derived_level_with_a_note_is_accepted(pg):
    conn = pg
    _register(conn)
    _obs(conn, PROBE, "2025", kind="DERIVED", note="publisher reported +1.6% on 2024")
    assert ci.in_force(conn, PROBE)["2025"]["kind"] == "DERIVED"


def test_an_observation_is_append_only_for_the_runtime(pg):
    """gex_app holds SELECT and INSERT on the observations and nothing else (136 asserts it)."""
    conn = pg
    rows = conn.execute("SELECT privilege_type FROM information_schema.role_table_grants "
                "WHERE grantee = 'gex_app' AND table_name = 'cost_index_observation'").fetchall()
    assert {r["privilege_type"] for r in rows} == {"SELECT", "INSERT"}


def test_both_tables_force_row_level_security(pg):
    conn = pg
    rows = {r["relname"]: r for r in conn.execute(
        "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' "
        "AND relname IN ('cost_index', 'cost_index_observation')").fetchall()}
    assert len(rows) == 2
    for name, r in rows.items():
        assert r["relrowsecurity"] and r["relforcerowsecurity"], f"{name} is not FORCED"


def test_annual_series_refuses_to_collapse_a_non_annual_index(pg):
    conn = pg
    _register(conn, code="ZZ_TEST_M", frequency="MONTHLY")
    _obs(conn, "ZZ_TEST_M", "2025-03")
    with pytest.raises(ci.CostIndexError, match="does not collapse"):
        ci.annual_series(conn, "ZZ_TEST_M")


def test_an_unknown_index_is_refused_not_invented(pg):
    conn = pg
    assert ci.index(conn, "ZZ_NO_SUCH_INDEX") is None
    with pytest.raises(ci.CostIndexError, match="no such cost index"):
        ci.annual_series(conn, "ZZ_NO_SUCH_INDEX")
    with pytest.raises(ci.CostIndexError, match="register it in cost_index first"):
        ci.record(conn, {"index_code": "ZZ_NO_SUCH_INDEX", "period": "2025", "value": 1.0,
                         "source": "TEST"}, actor="TEST")


# ── the provenance revision of 8 Dec 2026 ─────────────────────────────────────

def test_a_revision_may_correct_only_the_source(pg):
    """What `scripts/revise_cepci_provenance_20261208.py` relies on.

    A provenance correction is a revision like any other: same value, same kind, new `source`.
    The record is append-only, so this is the ONLY way the recorded attribution can be brought
    into line with the load file -- the loader skips a period it already holds, and nothing
    rewrites a row. `annual_series` must then report the new source, or the correction is
    invisible to everything downstream (including the bridge, which sends `source` per year).
    """
    conn = pg
    _register(conn)
    first = conn.execute(
        "INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
        "recorded_by) VALUES (?, '2024', 800.3, 'PUBLISHED', 'JML 2026-12-03', 'TEST') "
        "RETURNING obs_id", (PROBE,)).fetchall()[0]["obs_id"]
    ci.record(conn, {"index_code": PROBE, "period": "2024", "value": 800.3, "kind": "PUBLISHED",
                     "source": "Towering Skills (republisher, not the publisher)",
                     "revision_of": first}, actor="TEST")

    live = ci.in_force(conn, PROBE)
    assert set(live) == {"2024"}, "a revision must not add a period"
    assert live["2024"]["source"].startswith("Towering Skills")
    assert float(live["2024"]["value"]) == 800.3 and live["2024"]["kind"] == "PUBLISHED"
    # The old row survives and says what replaced it.
    old = next(r for r in ci.observations(conn, PROBE) if r["obs_id"] == first)
    assert old["in_force"] is False and old["superseded_by"] == live["2024"]["obs_id"]
    assert old["source"] == "JML 2026-12-03"
    # And the series a deflator prices with carries the corrected attribution.
    series = ci.annual_series(conn, PROBE)
    assert [r["source"] for r in series] == [live["2024"]["source"]]


def test_a_second_revision_wins_so_the_correction_is_idempotent_by_choice_not_by_luck(pg):
    """Revisions CHAIN, and `in_force` follows the chain to its end.

    That is why the provenance script skips a period whose in-force source is already the
    file's: re-running it would otherwise stack a second, identical revision on top. Nothing
    stops that at the database level -- the uniqueness constraint covers ORIGINALS only -- so
    the idempotency has to be the script's, and this is the behaviour it is written against.
    """
    conn = pg
    _register(conn)
    a = _obs(conn, PROBE, "2024", value=800.3)
    b = ci.record(conn, {"index_code": PROBE, "period": "2024", "value": 800.3,
                         "kind": "PUBLISHED", "source": "second", "revision_of": a},
                  actor="TEST")["obs_id"]
    c = ci.record(conn, {"index_code": PROBE, "period": "2024", "value": 800.3,
                         "kind": "PUBLISHED", "source": "third", "revision_of": b},
                  actor="TEST")["obs_id"]
    live = ci.in_force(conn, PROBE)
    assert live["2024"]["obs_id"] == c and live["2024"]["source"] == "third"
    rows = {r["obs_id"]: r for r in ci.observations(conn, PROBE)}
    assert rows[a]["superseded_by"] == b and rows[b]["superseded_by"] == c
    assert rows[c]["superseded_by"] is None
    assert len(rows) == 3, "a revision must not erase what it supersedes"


def test_the_runtime_still_cannot_update_a_recorded_observation(pg):
    """The guarantee the revision route exists to respect.

    A provenance correction must go through an INSERT, because `gex_app` holds SELECT and
    INSERT on this table and nothing else. If an UPDATE ever becomes possible, the cheap fix
    would be to rewrite `source` in place and the supersession chain would stop existing.
    """
    import os
    from app.core.db_backend import fuelref_connection
    _register(pg)
    _obs(pg, PROBE, "2024")
    grants = {r["privilege_type"] for r in pg.execute(
        "SELECT privilege_type FROM information_schema.role_table_grants "
        "WHERE grantee = 'gex_app' AND table_name = 'cost_index_observation'").fetchall()}
    assert grants == {"SELECT", "INSERT"}, f"gex_app holds {sorted(grants)} on the record"
    assert "UPDATE" not in grants and "DELETE" not in grants
    assert os.environ.get("DATABASE_URL"), "export DATABASE_URL — see the Tests section"
    fuelref_connection  # the shim this module is exercised through
