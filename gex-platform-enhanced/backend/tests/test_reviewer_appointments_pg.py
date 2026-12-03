"""
Reviewer appointments on PostgreSQL: the project_access row that RLS needs before
a reviewer's write is accepted, written in the SAME transaction as the role and
the assignment.

Every test runs inside one transaction that is ROLLED BACK, so the development
database is left exactly as found. The test account and the appointment never
commit. Uses the TEST fixture project proj_TEST_gates_reference (owner
hamburgone_com) and the registered tenant `nordlb`, which holds no access to it.
"""
from __future__ import annotations

import contextlib

import pytest

from pg_support import pg_dsn, requires_pg

PID = "proj_TEST_gates_reference"
OWNER = "hamburgone_com"
SHA = "b" * 64


@contextlib.contextmanager
def _tx(company: str):
    """A runtime (gex_app) connection bound to `company`, always rolled back."""
    requires_pg()
    from app.core.db_backend import PostgresConnection

    conn = PostgresConnection(pg_dsn(), company_id=company)
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


def _seed(conn, user_id: str, company: str) -> None:
    if conn.execute("SELECT 1 FROM projects WHERE project_id = ?", (PID,)).fetchone() is None:
        pytest.skip(f"{PID} not loaded (scripts/load_comprehension_test_project.py)")
    conn.execute("INSERT INTO auth_users (user_id, email, password_hash, company_id, company_name, company_type, "
                 "business_function, user_name, account_state) VALUES (?,?,?,?,?,?,?,?,?)",
                 (user_id, f"{user_id}@test.invalid", "TEST-not-a-hash", company, "TEST", "THIRD_PARTY",
                  "EXECUTIVE", f"TEST {user_id}", "ACTIVE"))


def _firm(conn, company: str, services: list, is_test: bool = True) -> None:
    conn.execute("INSERT INTO reviewer_firm (company_id, firm_kind, services, description, is_test, registered_by) "
                 "VALUES (?, 'LEGAL_AND_FINANCIAL_ADVISORY', ?, 'TEST firm', ?, 'TEST') ON CONFLICT (company_id) DO UPDATE "
                 "SET services = EXCLUDED.services", (company, services, is_test))


def _has_access(conn, company: str) -> bool:
    return bool(conn.execute("SELECT app_company_has_project_access(?, ?) AS ok", (PID, company)).fetchone()["ok"])


def test_an_appointment_writes_the_access_row_rls_needs_in_one_transaction():
    from app.core import reviewer_appointments as ra

    with _tx("PLATFORM_ADMIN") as conn:          # a GEX admin's request binds this
        _seed(conn, "u_TEST_pg_adviser", "nordlb")
        _firm(conn, "nordlb", ["LENDERS_ADVISER"])
        assert not _has_access(conn, "nordlb")
        ra.appoint(conn, project_id=PID, owner_company_id=OWNER, appointee_user_id="u_TEST_pg_adviser",
                   role="LENDERS_ADVISER", appointer={"user_id": "u_TEST_pg_staff"},
                   instructed_by="TEST lender", instruction_sha256=SHA, write_project_access=True)
        assert _has_access(conn, "nordlb")
        row = conn.execute("SELECT access_role, granted_by FROM project_access WHERE project_id = ? "
                           "AND company_id = ? AND actor_type = ?", (PID, "nordlb", "LENDERS_ADVISER")).fetchone()
        assert (row["access_role"], row["granted_by"]) == ("REVIEWER", "u_TEST_pg_staff")

        ra.revoke(conn, project_id=PID, appointee_user_id="u_TEST_pg_adviser", role="LENDERS_ADVISER",
                  write_project_access=True)
        assert not _has_access(conn, "nordlb")   # the REVIEWER row goes with the last appointee


def test_an_unregistered_company_is_refused_not_created():
    from app.core import reviewer_appointments as ra

    with _tx("PLATFORM_ADMIN") as conn:
        _seed(conn, "u_TEST_pg_unregistered", "test_no_such_tenant")
        with pytest.raises(ra.AppointmentRefused) as exc:
            ra.appoint(conn, project_id=PID, owner_company_id=OWNER, appointee_user_id="u_TEST_pg_unregistered",
                       role="INDEPENDENT_ENGINEER", appointer={"user_id": "u_TEST_pg_staff"},
                       instructed_by="TEST lender", instruction_sha256=SHA, write_project_access=True)
        assert exc.value.code == "REVIEWER_COMPANY_NOT_REGISTERED"
        assert conn.execute("SELECT 1 FROM tenants WHERE company_id = 'test_no_such_tenant'").fetchone() is None


# ── A reviewer is a firm, hired by any party (JML, 24 Nov 2026) ──────────────────

def _appoint(ra, conn, user: str, role: str, instructed_by: str = "TEST lender"):
    return ra.appoint(conn, project_id=PID, owner_company_id=OWNER, appointee_user_id=user, role=role,
                      appointer={"user_id": "u_TEST_pg_staff"}, instructed_by=instructed_by,
                      instruction_sha256=SHA, write_project_access=True)


def test_a_company_not_registered_as_a_reviewer_firm_cannot_be_appointed():
    from app.core import reviewer_appointments as ra

    with _tx("PLATFORM_ADMIN") as conn:
        _seed(conn, "u_TEST_pg_nofirm", "nordlb")
        if conn.execute("SELECT 1 FROM reviewer_firm WHERE company_id = 'nordlb'").fetchone():
            pytest.skip("nordlb is registered as a reviewer firm in this database")
        with pytest.raises(ra.AppointmentRefused) as exc:
            _appoint(ra, conn, "u_TEST_pg_nofirm", "LENDERS_ADVISER")
        assert exc.value.code == "REVIEWER_FIRM_NOT_REGISTERED"


def test_a_firm_is_appointed_only_for_a_role_it_offers():
    from app.core import reviewer_appointments as ra

    with _tx("PLATFORM_ADMIN") as conn:
        _seed(conn, "u_TEST_pg_offer", "nordlb")
        _firm(conn, "nordlb", ["LENDERS_ADVISER"])
        with pytest.raises(ra.AppointmentRefused) as exc:
            _appoint(ra, conn, "u_TEST_pg_offer", "INDEPENDENT_ENGINEER")
        assert exc.value.code == "ROLE_NOT_OFFERED"


def test_the_owner_may_instruct_and_the_appointment_says_so_with_the_firms_identity():
    from app.core import reviewer_appointments as ra

    with _tx("PLATFORM_ADMIN") as conn:
        _seed(conn, "u_TEST_pg_ownerhire", "nordlb")
        _firm(conn, "nordlb", ["LENDERS_ADVISER"], is_test=True)
        out = _appoint(ra, conn, "u_TEST_pg_ownerhire", "LENDERS_ADVISER", instructed_by=OWNER)
        assert out["instruction"] == {"by": OWNER, "by_owner": True, "label": "instructed by the owner"}
        assert out["firm"]["services"] == ["LENDERS_ADVISER"] and out["firm"]["is_test"]
        assert out["firm"]["label"].endswith("(TEST fixture, not a real firm)")     # no claim about what it counts for
        assert "TEST fixture" in out["firm"]["label"]
        other = ra.instruction_record("TEST lender", False)
        assert other["label"] == "instructed by TEST lender"


def test_firms_are_readable_by_any_tenant_and_written_by_gex_only():
    with _tx("nordlb") as conn:
        conn.execute("SELECT count(*) AS n FROM reviewer_firm").fetchone()      # read: allowed
        with pytest.raises(Exception):
            conn.execute("INSERT INTO reviewer_firm (company_id, firm_kind, services, description, is_test, "
                         "registered_by) VALUES ('nordlb', 'ENGINEERING', ARRAY['INDEPENDENT_ENGINEER'], 'x', false, 'x')")
