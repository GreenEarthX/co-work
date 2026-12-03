"""
A reader's review of a published returns version (alembic 132, India demo E4, 27 Nov 2026).

Before: a bank could read the version the owner shared and record nothing against it. Now it records
CONDITIONS, QUESTIONS or DECLINED (never "approved") on that version; the owner sees every review,
another lender sees none, nobody changes one, and a later version shows the review as superseded.
Through the real routes on a throwaway PostgreSQL database (conftest.pg_store), as the runtime role.
"""
from __future__ import annotations

import json

import psycopg2
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from pg_support import connect_dsn

OWNER, BANK, OTHER_BANK = "test_rr_owner", "test_rr_bank", "test_rr_bank2"
PID, CASE = "proj_TEST_rr", "proj_TEST_rr:base"
USERS = {"u_rr_cfo": (OWNER, "FINANCE_TREASURY"), "u_rr_eng": (OWNER, "ENGINEERING"),
         "u_rr_banker": (BANK, "FINANCE_TREASURY"), "u_rr_banker2": (OTHER_BANK, "FINANCE_TREASURY")}


def _h(uid):
    company, fn = USERS[uid]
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


def _version(pg_store, vid, n, case=CASE):
    _q(pg_store, "INSERT INTO returns_case_version (version_id, case_id, project_id, owner_tenant_id, case_name, "
                 "version_number, scenario, valuation_boundary, model_version, inputs, results, provenance, "
                 "content_sha256, published_by) VALUES (%s, %s, %s, %s, 'Base case', %s, 'BASE', 'FULL_PROJECT', "
                 "'1.3.0', '{}', '{}', '{}', %s, 'u_rr_cfo')", (vid, case, PID, OWNER, n, "c" * 62 + str(n).zfill(2)))


@pytest.fixture(scope="module")
def client(pg_store):
    for c in (OWNER, BANK, OTHER_BANK):
        _q(pg_store, "INSERT INTO tenants (company_id, company_name, company_type) VALUES (%s, %s, 'PRODUCER') "
                     "ON CONFLICT DO NOTHING", (c, c))
    _q(pg_store, "INSERT INTO projects (project_id, project_name, owner_tenant_id, molecule) VALUES "
                 "(%s, 'TEST review plant', %s, 'H2') ON CONFLICT DO NOTHING", (PID, OWNER))
    _version(pg_store, "v_rr_1", 1)
    from app.core import entitlements as ent
    from app.db import session
    saved = session._sync_engine
    session._sync_engine = None
    for uid in ("u_rr_banker", "u_rr_banker2"):
        ent.grant_entitlement(user_id=uid, project_id=PID, granted_by="u_rr_cfo",
                              capability="RETURNS_SHARE:v_rr_1", reason="TEST")

    from app.api.v1 import routes_returns_cases as r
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

    app.include_router(r.router)
    yield TestClient(app)
    if session._sync_engine is not None:
        session._sync_engine.dispose()
    session._sync_engine = saved


URL = f"/api/v1/returns-cases/{PID}/versions/v_rr_1/reviews"
CONDITIONS = {"decision": "CONDITIONS", "conditions": ["CAPEX reduced by a priced EPC offer",
              "Methanol offtake contracted before credit committee"], "note": "Economics do not support debt."}


@pytest.mark.parametrize("body, code", [
    ({"decision": "APPROVED", "conditions": ["x"]}, "DECISION_INVALID"),     # GEX records no approval
    ({"decision": "CONDITIONS", "conditions": []}, "ITEMS_REQUIRED"),
    ({"decision": "DECLINED", "conditions": []}, "REASON_REQUIRED"),
])
def test_a_review_needs_a_valid_decision_and_its_items(client, body, code):
    r = client.post(URL, json=body, headers=_h("u_rr_banker"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == code


def test_the_owner_does_not_review_its_own_case(client):
    r = client.post(URL, json=CONDITIONS, headers=_h("u_rr_cfo"))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "READER_REVIEWS_ONLY"


def test_the_shared_bank_records_conditions_under_its_own_name(client, pg_store):
    r = client.post(URL, json=CONDITIONS, headers=_h("u_rr_banker"))
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["reviewer_user_id"], body["reviewer_company_id"], body["decision"]) == ("u_rr_banker", BANK, "CONDITIONS")
    assert body["basis"]["basis"] == "CURRENT"
    [row] = _q(pg_store, "SELECT conditions FROM returns_case_review WHERE review_id = %s", (body["review_id"],))
    assert row["conditions"] == CONDITIONS["conditions"]


def test_a_reader_without_a_share_on_that_version_records_nothing(client, pg_store):
    _version(pg_store, "v_rr_unshared", 1, case="proj_TEST_rr:downside")     # another case, not shared
    r = client.post(f"/api/v1/returns-cases/{PID}/versions/v_rr_unshared/reviews", json=CONDITIONS,
                    headers=_h("u_rr_banker"))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "RETURNS_NOT_SHARED"


def test_the_owner_sees_every_review_and_another_lender_sees_none(client):
    client.post(URL, json={"decision": "QUESTIONS", "conditions": ["What is the CO2 supplier?"]},
                headers=_h("u_rr_banker2"))
    owner = client.get(f"/api/v1/returns-cases/{PID}/reviews", headers=_h("u_rr_cfo")).json()
    assert {r["reviewer_company_id"] for r in owner["reviews"]} == {BANK, OTHER_BANK}
    bank = client.get(f"/api/v1/returns-cases/{PID}/reviews", headers=_h("u_rr_banker")).json()
    assert {r["reviewer_company_id"] for r in bank["reviews"]} == {BANK}
    assert client.get(f"/api/v1/returns-cases/{PID}/reviews", headers=_h("u_rr_eng")).status_code == 403


def test_a_review_is_never_changed_or_removed_and_a_company_cannot_write_as_another(pg_store):
    for sql in ("UPDATE returns_case_review SET decision = 'DECLINED', note = 'x'",
                "DELETE FROM returns_case_review"):
        with pytest.raises(psycopg2.Error):
            _q(pg_store, sql)                                   # even GEX staff: trigger
    with pytest.raises(psycopg2.Error):
        _q(pg_store, "INSERT INTO returns_case_review (review_id, version_id, project_id, owner_tenant_id, "
                     "reviewer_user_id, reviewer_company_id, decision, conditions) VALUES ('r_x', 'v_rr_1', %s, %s, "
                     "'u_rr_banker', %s, 'CONDITIONS', '[\"x\"]')", (PID, OWNER, BANK), company=OTHER_BANK)


def test_a_later_version_shows_the_earlier_review_as_superseded(client, pg_store):
    _version(pg_store, "v_rr_2", 2)
    bank = client.get(f"/api/v1/returns-cases/{PID}/reviews", headers=_h("u_rr_banker")).json()
    [mine] = bank["reviews"]
    assert mine["basis"]["basis"] == "SUPERSEDED" and mine["basis"]["superseded_by"] == "v_rr_2"
