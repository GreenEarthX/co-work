"""
Delegated technical edit (India demo E2, 27 Nov 2026): the owner's executive lets ONE outside engineer
save cost bases and run the TEA on its project, and nothing else.

Before: every chain write was owner-only, so a separate EPC company could not enter equipment at all.
Through the real routes on a throwaway PostgreSQL database (conftest.pg_store), as the runtime role.
"""
from __future__ import annotations

import json

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from pg_support import connect_dsn

OWNER, EPC, IE = "test_td_owner", "test_td_epc", "test_td_ie"
PID = "proj_TEST_td"
USERS = {   # user_id: (company, function, state)
    "u_td_exec": (OWNER, "EXECUTIVE", "ACTIVE"), "u_td_comm": (OWNER, "COMMERCIAL", "ACTIVE"),
    "u_td_own_eng": (OWNER, "ENGINEERING", "ACTIVE"),
    "u_td_epc_eng": (EPC, "ENGINEERING", "ACTIVE"), "u_td_epc_exec": (EPC, "EXECUTIVE", "ACTIVE"),
    "u_td_epc_pending": (EPC, "ENGINEERING", "PENDING"), "u_td_ie_eng": (IE, "ENGINEERING", "ACTIVE"),
}
CONFIG = {"molecule": "H2", "location_jurisdiction": "IN", "capacity_factor": 0.34,
          "equipment": [{"equipment_id": "PEM_ELEC_10MW", "quantity": 1}]}


def _h(uid):
    company, fn, _ = USERS[uid]
    return {"x-test-payload": json.dumps({"user_id": uid, "company_id": company, "company_name": company,
                                          "business_function": fn, "is_platform_admin": False})}


def _q(pg_store, sql, params=(), company="PLATFORM_ADMIN"):
    conn = connect_dsn(pg_store)
    cur = conn.cursor()
    cur.execute("SET app.current_company_id = %s", (company,))
    cur.execute(sql, params)
    rows = cur.fetchall() if cur.description else []
    conn.commit()
    conn.close()
    return rows


@pytest.fixture(scope="module")
def client(pg_store):
    for c in (OWNER, EPC, IE):
        _q(pg_store, "INSERT INTO tenants (company_id, company_name, company_type) VALUES (%s, %s, 'PRODUCER') "
                     "ON CONFLICT DO NOTHING", (c, c))
    for uid, (c, fn, state) in USERS.items():
        _q(pg_store, "INSERT INTO auth_users (user_id, email, password_hash, company_id, company_name, company_type, "
                     "business_function, user_name, account_state) VALUES (%s, %s, 'x', %s, %s, 'PRODUCER', %s, %s, %s) "
                     "ON CONFLICT DO NOTHING", (uid, f"{uid}@test-td.invalid", c, c, fn, f"TEST {uid}", state))
    _q(pg_store, "INSERT INTO projects (project_id, project_name, owner_tenant_id, molecule) VALUES "
                 "(%s, 'TEST delegate plant', %s, 'H2') ON CONFLICT DO NOTHING", (PID, OWNER))
    # the independent engineer's company reviews this project
    _q(pg_store, "INSERT INTO project_access (project_id, company_id, actor_type, access_role) VALUES "
                 "(%s, %s, 'INDEPENDENT_ENGINEER', 'REVIEWER')", (PID, IE))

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

    app.include_router(r.cost_basis_router)
    app.include_router(r.chain_router)
    yield TestClient(app)
    if session._sync_engine is not None:
        session._sync_engine.dispose()
    session._sync_engine = saved


def _grant(client, uid="u_td_epc_eng", by="u_td_exec"):
    return client.post(f"/api/v1/calculation-chain/{PID}/technical-delegates", json={"user_id": uid,
                       "reason": "EPC contract"}, headers=_h(by))


def test_before_a_grant_the_outside_engineer_can_neither_read_nor_write(client):
    assert client.get(f"/api/v1/calculation-chain/{PID}", headers=_h("u_td_epc_eng")).status_code == 403
    assert client.post(f"/api/v1/cost-basis/{PID}", json=CONFIG, headers=_h("u_td_epc_eng")).status_code == 403


@pytest.mark.parametrize("uid, by, status, code", [
    ("u_td_epc_eng", "u_td_comm", 403, "OWNER_EXECUTIVE_ONLY"),       # only the owner's executive grants
    ("u_td_epc_eng", "u_td_epc_exec", 403, "OWNER_EXECUTIVE_ONLY"),   # nor the EPC's own executive
    ("u_td_epc_exec", "u_td_exec", 422, "NOT_ENGINEERING"),
    ("u_td_epc_pending", "u_td_exec", 422, "ACCOUNT_NOT_ACTIVE"),
    ("u_td_own_eng", "u_td_exec", 422, "OWN_COMPANY"),
    ("u_td_ie_eng", "u_td_exec", 422, "COMPANY_REVIEWS_PROJECT"),     # whoever reviews does not design
    ("u_nobody", "u_td_exec", 422, "UNKNOWN_USER"),
])
def test_a_grant_is_refused_to_the_wrong_grantor_or_grantee(client, uid, by, status, code):
    r = _grant(client, uid=uid, by=by)
    assert r.status_code == status, r.text
    assert r.json()["detail"]["code"] == code


def test_the_delegate_saves_a_cost_basis_in_the_owners_record_under_its_own_name(client, pg_store):
    assert _grant(client).status_code == 201
    assert _grant(client).status_code == 409                       # one grant at a time
    r = client.post(f"/api/v1/cost-basis/{PID}", json=CONFIG, headers=_h("u_td_epc_eng"))
    assert r.status_code == 201, r.text
    [row] = _q(pg_store, "SELECT owner_tenant_id, saved_by, saved_by_function FROM cost_basis_version "
                         "WHERE project_id = %s", (PID,))
    assert (row["owner_tenant_id"], row["saved_by"], row["saved_by_function"]) == (OWNER, "u_td_epc_eng", "ENGINEERING")


def test_the_delegate_reads_cost_bases_and_runs_but_no_financing(client):
    r = client.get(f"/api/v1/calculation-chain/{PID}", headers=_h("u_td_epc_eng"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["cost_bases"]) == 1
    assert body["financing_cases"] == [] and body["returns_versions"] == []
    assert body["viewer"]["is_technical_delegate"] is True and body["viewer"]["is_owner"] is False


def test_the_delegate_runs_the_tea_in_the_owners_tenant(client, monkeypatch):
    from app.api.v1 import routes_calculation_chain as r
    seen = {}

    async def fake_run(project_id, request, body, db, link):
        seen["tenant"] = db.execute("SELECT current_setting('app.current_company_id', true) AS c").fetchone()["c"]
        seen["run_by"] = link["run_by"]
        raise HTTPException(status_code=418, detail="stop after the tenant check")

    monkeypatch.setattr(r, "run_compute", fake_run)
    monkeypatch.setattr(r, "_fuel_id", lambda molecule: "GREEN_H2")     # no fuel catalogue in a throwaway database
    vid = client.get(f"/api/v1/calculation-chain/{PID}", headers=_h("u_td_epc_eng")).json()["cost_bases"][0]["version_id"]
    stated = {"process_type": {"value": "Fluids", "basis": "gas process"},
              "loc_factor": {"value": 1.0, "basis": "priced locally"}}
    resp = client.post(f"/api/v1/cost-basis/{PID}/{vid}/tea", json={"stated": stated}, headers=_h("u_td_epc_eng"))
    assert resp.status_code == 418, resp.text
    assert seen == {"tenant": OWNER, "run_by": "u_td_epc_eng"}


def test_the_delegate_gets_nothing_commercial(client):
    h = _h("u_td_epc_eng")
    assert client.post(f"/api/v1/calculation-chain/{PID}/financing", json={}, headers=h).status_code in (403, 422)
    assert client.post(f"/api/v1/calculation-chain/{PID}/financing", json={}, headers=h).status_code != 201
    assert client.get(f"/api/v1/calculation-chain/{PID}/returns-seed", headers=h).status_code == 403
    assert _grant(client, uid="u_td_epc_eng", by="u_td_epc_eng").status_code == 403
    files = {"file": ("w.xlsx", b"not a workbook", "application/octet-stream")}
    r = client.post(f"/api/v1/cost-basis/{PID}/workbook/commit", files=files,
                    data={"expected_file_sha256": "x", "tab": "financing"}, headers=h)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "OWNER_ONLY"


def test_the_delegates_workbook_carries_the_technical_record_only(client):
    r = client.get(f"/api/v1/cost-basis/{PID}/workbook/template", headers=_h("u_td_epc_eng"))
    assert r.status_code == 200
    assert "_technical.xlsx" in r.headers["content-disposition"]


def test_an_engineer_whose_company_designs_the_plant_cannot_be_appointed_its_reviewer(client):
    from app.core import reviewer_appointments as ra
    from app.core import technical_delegate as td
    from app.core.db_backend import domain_connection
    assert td.company_is_delegate(EPC, PID) is True and td.company_is_delegate(IE, PID) is False
    conn = domain_connection(company_id="PLATFORM_ADMIN")
    try:
        with pytest.raises(ra.AppointmentRefused) as e:
            ra.appoint(conn, project_id=PID, owner_company_id=OWNER, appointee_user_id="u_td_epc_eng",
                       role="INDEPENDENT_ENGINEER", appointer={"user_id": "u_td_gex_staff"},
                       instructed_by="TEST lender", instruction_sha256="a" * 64, write_project_access=True)
        assert e.value.code == "COMPANY_DESIGNS_PROJECT"
    finally:
        conn.rollback()
        conn.close()


def test_the_owner_lists_and_revokes_and_the_delegate_loses_access(client):
    listed = client.get(f"/api/v1/calculation-chain/{PID}/technical-delegates", headers=_h("u_td_exec")).json()
    [d] = [x for x in listed["delegates"] if x["status"] == "active"]
    assert listed["can_manage"] is True and d["user_id"] == "u_td_epc_eng"
    assert listed["people"]["u_td_epc_eng"]["organisation"] == EPC
    r = client.delete(f"/api/v1/calculation-chain/{PID}/technical-delegates/{d['entitlement_id']}",
                      headers=_h("u_td_exec"))
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    assert client.get(f"/api/v1/calculation-chain/{PID}", headers=_h("u_td_epc_eng")).status_code == 403
    assert client.post(f"/api/v1/cost-basis/{PID}", json=CONFIG, headers=_h("u_td_epc_eng")).status_code == 403
