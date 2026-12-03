"""
A project's evaluation basis (alembic 134; India demo v4, D1/D2, JML 29 Nov 2026).

Before: the TEA discounted at the cost basis's wacc_pct and the returns at a WACC derived from the capital stack, so
one project showed figures at two rates; the currency was fixed in code. Now the owner states ONE currency and ONE
rate per project, versioned, readable by the owner only (a rate is commercial).
Through the real routes on a throwaway PostgreSQL database (conftest.pg_store), as the runtime role.
"""
from __future__ import annotations

import json

import psycopg2
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from pg_support import connect_dsn

OWNER, OTHER = "test_eb_owner", "test_eb_other"
PID, PID2 = "proj_TEST_eb_h2", "proj_TEST_eb_unstated"
USERS = {"u_eb_cfo": (OWNER, "FINANCE_TREASURY"), "u_eb_eng": (OWNER, "ENGINEERING"),
         "u_eb_other": (OTHER, "EXECUTIVE")}
USD = {"currency": "USD", "rate": 0.10, "rate_basis": "nominal",
       "source": "Research pack GEX_India_Demo: discount_rate 10 % nominal USD (sponsor screening hurdle)"}


def _h(uid):
    company, fn = USERS[uid]
    return {"x-test-payload": json.dumps({"user_id": uid, "company_id": company, "company_name": company,
                                          "business_function": fn, "is_platform_admin": False})}


def _q(pg_store, sql, params=(), company="PLATFORM_ADMIN"):
    conn = connect_dsn(pg_store)
    cur = conn.cursor()
    cur.execute("SET app.current_company_id = %s", (company,))
    try:
        cur.execute(sql, params)
        rows = cur.fetchall() if cur.description else []
        conn.commit()
    finally:
        conn.close()
    return rows


@pytest.fixture(scope="module")
def client(pg_store):
    for c in (OWNER, OTHER):
        _q(pg_store, "INSERT INTO tenants (company_id, company_name, company_type) VALUES (%s, %s, 'PRODUCER') "
                     "ON CONFLICT DO NOTHING", (c, c))
    for pid in (PID, PID2):
        _q(pg_store, "INSERT INTO projects (project_id, project_name, owner_tenant_id, molecule) VALUES "
                     "(%s, %s, %s, 'H2') ON CONFLICT DO NOTHING", (pid, f"TEST {pid}", OWNER))
    from app.api.v1 import routes_calculation_chain as r
    from app.db import session
    saved = session._sync_engine
    session._sync_engine = None
    app = FastAPI()

    @app.middleware("http")
    async def bind(request: Request, call_next):
        from app.core.request_tenant import (reset_current_company, reset_current_user, set_current_company,
                                             set_current_user)
        raw = request.headers.get("x-test-payload")
        payload = json.loads(raw) if raw else None
        request.state.user_payload = payload
        t1 = set_current_company((payload or {}).get("company_id"))
        t2 = set_current_user((payload or {}).get("user_id"))
        try:
            return await call_next(request)
        finally:
            reset_current_company(t1)
            reset_current_user(t2)

    app.include_router(r.chain_router)
    app.include_router(r.cost_basis_router)
    yield TestClient(app)
    if session._sync_engine is not None:
        session._sync_engine.dispose()
    session._sync_engine = saved


def _url(pid=PID):
    return f"/api/v1/calculation-chain/{pid}/evaluation-basis"


def test_nothing_is_assumed_before_the_owner_states_it(client):
    r = client.get(_url(PID2), headers=_h("u_eb_cfo"))
    assert r.status_code == 404 and r.json()["detail"]["code"] == "NOT_STATED"


def test_the_owners_cfo_states_it_and_each_statement_is_a_version(client):
    r = client.put(_url(), json=USD, headers=_h("u_eb_cfo"))
    assert r.status_code == 200, r.text
    b = r.json()["basis"]
    assert (b["currency"], b["rate"], b["rate_basis"], b["version"], b["stated_by"]) == ("USD", 0.10, "nominal", 1,
                                                                                          "u_eb_cfo")
    r = client.put(_url(), json={**USD, "rate": 0.12, "source": "Revised sponsor hurdle"}, headers=_h("u_eb_cfo"))
    hist = r.json()["history"]
    assert [h["version"] for h in hist] == [1, 2] and [h["rate"] for h in hist] == [0.10, 0.12]
    assert r.json()["basis"]["version"] == 2
    client.put(_url(), json=USD, headers=_h("u_eb_cfo"))             # back to the pack's 10 % (version 3)


def test_engineering_reads_it_but_does_not_state_it(client):
    assert client.get(_url(), headers=_h("u_eb_eng")).status_code == 200
    r = client.put(_url(), json=USD, headers=_h("u_eb_eng"))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "OWNER_ONLY"


def test_another_company_neither_reads_nor_states_it(client):
    assert client.get(_url(), headers=_h("u_eb_other")).status_code == 403
    assert client.put(_url(), json=USD, headers=_h("u_eb_other")).status_code == 403


@pytest.mark.parametrize("change, code", [
    ({"rate": 10}, "RATE"),                                          # a percentage, not a fraction
    ({"rate": -0.01}, "RATE"),
    ({"currency": "US$"}, "CURRENCY"),
    ({"rate_basis": "after-tax"}, "RATE_BASIS"),
    ({"source": "  "}, "SOURCE_REQUIRED"),
])
def test_a_statement_is_complete_and_in_its_units(client, change, code):
    r = client.put(_url(), json={**USD, **change}, headers=_h("u_eb_cfo"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == code


def test_a_company_with_project_access_reads_other_datasets_but_not_the_rate(pg_store, client):
    _q(pg_store, "INSERT INTO project_access (project_id, company_id, actor_type, access_role) VALUES "
                 "(%s, %s, 'BUYER', 'STAKEHOLDER')", (PID, OTHER))
    _q(pg_store, "INSERT INTO project_dataset (project_id, kind, payload, source) VALUES (%s, 'deal_inputs', '{}', "
                 "'test') ON CONFLICT DO NOTHING", (PID,))
    kinds = {r["kind"] for r in _q(pg_store, "SELECT kind FROM project_dataset WHERE project_id = %s", (PID,),
                                   company=OTHER)}
    assert "deal_inputs" in kinds and "evaluation_basis" not in kinds
    assert _q(pg_store, "SELECT count(*) AS n FROM evaluation_basis_history WHERE project_id = %s", (PID,),
              company=OTHER)[0]["n"] == 0


def test_the_database_refuses_what_the_route_refuses(pg_store, client):
    bad = json.dumps({**USD, "rate": 10})
    with pytest.raises(psycopg2.Error):
        _q(pg_store, "UPDATE project_dataset SET payload = %s WHERE project_id = %s AND kind = 'evaluation_basis'",
           (bad, PID), company=OWNER)
    # The owner writes this kind only. RLS hides another kind's row from its UPDATE (no error, nothing changed).
    _q(pg_store, "UPDATE project_dataset SET payload = '{\"x\": 1}' WHERE project_id = %s AND kind = 'deal_inputs'",
       (PID,), company=OWNER)
    assert _q(pg_store, "SELECT payload FROM project_dataset WHERE project_id = %s AND kind = 'deal_inputs'",
              (PID,))[0]["payload"] == {}
    with pytest.raises(psycopg2.Error):
        _q(pg_store, "INSERT INTO project_dataset (project_id, kind, payload, source) VALUES (%s, 'term_sheet', "
                     "'{}', 'x')", (PID,), company=OWNER)


@pytest.mark.parametrize("sql", ["UPDATE evaluation_basis_history SET source = 'x'",
                                 "DELETE FROM evaluation_basis_history",
                                 "INSERT INTO evaluation_basis_history (project_id, version, payload, source) "
                                 "VALUES ('proj_TEST_eb_h2', 99, '{}', 'x')"])
def test_the_history_is_written_by_the_trigger_alone(pg_store, client, sql):
    for company in (OWNER, "PLATFORM_ADMIN"):
        with pytest.raises(psycopg2.Error):
            _q(pg_store, sql, company=company)


# ── step 2: the cost basis and the TEA run follow the basis (D1) ──

def test_a_form_save_under_a_usd_basis_refuses_eur_catalogue_prices(client):
    client.put(_url(), json=USD, headers=_h("u_eb_cfo"))
    r = client.post(f"/api/v1/cost-basis/{PID}", headers=_h("u_eb_eng"), json={
        "molecule": "H2", "equipment": [{"equipment_id": "PEM_ELEC_120MW", "quantity": 1}], "capacity_factor": 0.4})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "CATALOGUE_CURRENCY"


def test_a_tea_run_from_a_cost_basis_saved_before_the_basis_is_refused(pg_store, client):
    client.put(_url(), json=USD, headers=_h("u_eb_cfo"))
    cfg = {"molecule": "H2", "wacc_pct": 0.08, "equipment": []}                     # EUR (no currency), 8 %
    _q(pg_store, "INSERT INTO cost_basis_version (version_id, project_id, owner_tenant_id, version_number, molecule, "
                 "configuration, result, catalogue_sha256, content_sha256, saved_by, status) VALUES (%s, %s, %s, 1, "
                 "'H2', %s, '{}', 'x', %s, 'u_eb_eng', 'READY') ON CONFLICT DO NOTHING",
       ("cb_eb_old", PID, OWNER, json.dumps(cfg), "f" * 64))
    r = client.post(f"/api/v1/cost-basis/{PID}/cb_eb_old/tea", json={"stated": {}}, headers=_h("u_eb_eng"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "BASIS_CHANGED"
