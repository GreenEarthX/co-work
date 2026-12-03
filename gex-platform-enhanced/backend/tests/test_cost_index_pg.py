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
