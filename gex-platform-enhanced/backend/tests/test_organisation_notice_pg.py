"""
An organisation's display notice (alembic 131, India demo E6, 27 Nov 2026).

GEX staff set it; a tenant cannot set, change or remove its own (or anyone's); every reader sees it
beside the name: the people map, the person label and the signed-in role payload.
Throwaway PostgreSQL database (conftest.pg_store), connected as the runtime role gex_app.
"""
from __future__ import annotations

import psycopg2
import pytest

from pg_support import connect_dsn

BANK, OTHER = "test_on_bank", "test_on_other"
NOTICE = "Illustrative — not affiliated with or endorsed by Macquarie"


def _conn(pg_store, company):
    conn = connect_dsn(pg_store)
    conn.cursor().execute("SET app.current_company_id = %s", (company,))
    return conn


@pytest.fixture(scope="module")
def seeded(pg_store):
    from app.db import session
    saved = session._sync_engine
    session._sync_engine = None
    conn = _conn(pg_store, "PLATFORM_ADMIN")
    cur = conn.cursor()
    for c, name in ((BANK, "Macquarie (illustrative demo account) — Sydney"), (OTHER, "Test ON Other")):
        cur.execute("INSERT INTO tenants (company_id, company_name, company_type) VALUES (%s, %s, 'THIRD_PARTY') "
                    "ON CONFLICT DO NOTHING", (c, name))
    cur.execute("INSERT INTO auth_users (user_id, email, password_hash, company_id, company_name, company_type, "
                "business_function, user_name) VALUES ('u_on_banker', 'banker@test-on.invalid', 'x', %s, "
                "'Macquarie (illustrative demo account) — Sydney', 'THIRD_PARTY', 'FINANCE_TREASURY', 'TEST Banker') "
                "ON CONFLICT DO NOTHING", (BANK,))
    cur.execute("INSERT INTO organisation_notice (company_id, notice, set_by) VALUES (%s, %s, 'u_gex_staff')",
                (BANK, NOTICE))
    conn.commit()
    conn.close()
    yield
    if session._sync_engine is not None:
        session._sync_engine.dispose()
    session._sync_engine = saved


@pytest.mark.parametrize("sql", [
    "UPDATE organisation_notice SET notice = 'Affiliated' WHERE company_id = 'test_on_bank'",
    "DELETE FROM organisation_notice WHERE company_id = 'test_on_bank'",
])
def test_the_organisation_itself_cannot_change_or_remove_its_notice(pg_store, seeded, sql):
    conn = _conn(pg_store, BANK)
    cur = conn.cursor()
    cur.execute(sql)
    assert cur.rowcount == 0                       # RLS: the row is not the tenant's to touch
    conn.rollback()
    conn.close()


def test_a_tenant_cannot_set_a_notice(pg_store, seeded):
    conn = _conn(pg_store, OTHER)
    with pytest.raises(psycopg2.Error):
        conn.cursor().execute("INSERT INTO organisation_notice (company_id, notice, set_by) "
                              "VALUES ('test_on_other', 'Endorsed by GEX', 'u_other')")
    conn.rollback()
    conn.close()


def test_every_tenant_reads_the_notice(pg_store, seeded):
    conn = _conn(pg_store, OTHER)
    cur = conn.cursor()
    cur.execute("SELECT notice FROM organisation_notice WHERE company_id = %s", (BANK,))
    assert cur.fetchone()["notice"] == NOTICE
    conn.close()


def test_the_people_map_and_label_carry_the_notice(pg_store, seeded):
    from app.core import tea_display
    people = tea_display.read_people(["u_on_banker"])
    assert people["u_on_banker"]["organisation_notice"] == NOTICE
    assert tea_display.person_label(people, "u_on_banker") == (
        f"TEST Banker, Macquarie (illustrative demo account) — Sydney ({NOTICE})")


def test_the_signed_in_role_carries_the_notice_and_others_none(pg_store, seeded):
    from app.core.auth import role_payload_from_user
    base = {"company_type": "THIRD_PARTY", "business_function": "FINANCE_TREASURY", "user_name": "TEST Banker"}
    assert role_payload_from_user({**base, "company_id": BANK, "company_name": "M"})["company_notice"] == NOTICE
    assert role_payload_from_user({**base, "company_id": OTHER, "company_name": "O"})["company_notice"] is None
