"""
Management subprojects (alembic 133, India demo E1, 27 Nov 2026).

Before: a hydrogen plant and the e-methanol unit it feeds were two unrelated projects, so the hydrogen
was either counted twice or shown as bought from outside, and no consolidated view existed.
Through the real routes on a throwaway PostgreSQL database (conftest.pg_store), as the runtime role.
The PF engine is faked; what is asserted is which flows it is GIVEN.
"""
from __future__ import annotations

import json

import psycopg2
import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from pg_support import connect_dsn

OWNER, OTHER = "test_sp_owner", "test_sp_other"
H2, MEOH, THIRD, FOREIGN = "proj_TEST_sp_h2", "proj_TEST_sp_meoh", "proj_TEST_sp_third", "proj_TEST_sp_foreign"
USERS = {"u_sp_exec": (OWNER, "EXECUTIVE"), "u_sp_eng": (OWNER, "ENGINEERING"), "u_sp_other": (OTHER, "EXECUTIVE")}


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


def _published(pg_store, pid, vid, schedule, flows, hurdle, currency=None, number=1):
    chain = {"checks": [], "source_versions": {"cost_basis": {"version_id": f"cb_{pid}"}},
             **({"currency": currency} if currency else {})}
    results = {"schedule": schedule, "flows": {"unlevered": flows, "levered": flows, "first_period": 0},
               "hurdle": {"project_hurdle": hurdle}, "npv_unlevered_eur": -1.0, "unlevered_irr": None}
    _q(pg_store, "INSERT INTO returns_case_version (version_id, case_id, project_id, owner_tenant_id, case_name, "
                 "version_number, scenario, valuation_boundary, model_version, inputs, results, provenance, "
                 "input_versions, content_sha256, published_by) VALUES (%s, %s, %s, %s, 'Base case', %s, 'BASE', "
                 "'FULL_PROJECT', '1.3.0', '{}', %s, '{}', %s, %s, 'u_sp_exec')",
       (vid, f"{pid}:base", pid, OWNER, number, json.dumps(results), json.dumps({"chain": chain}),
        "d" * 60 + vid[-4:]))


def _cost_basis(pg_store, pid, boundary):
    cfg = {"molecule": "E_METHANOL", "plant_boundary": boundary}
    _q(pg_store, "INSERT INTO cost_basis_version (version_id, project_id, owner_tenant_id, version_number, molecule, "
                 "configuration, result, catalogue_sha256, content_sha256, saved_by, status) VALUES (%s, %s, %s, 1, "
                 "'E_METHANOL', %s, '{}', 'x', %s, 'u_sp_eng', 'READY')",
       (f"cb_{pid}", pid, OWNER, json.dumps(cfg), "e" * 64))


@pytest.fixture(scope="module")
def client(pg_store):
    for c in (OWNER, OTHER):
        _q(pg_store, "INSERT INTO tenants (company_id, company_name, company_type) VALUES (%s, %s, 'PRODUCER') "
                     "ON CONFLICT DO NOTHING", (c, c))
    for pid, owner in ((H2, OWNER), (MEOH, OWNER), (THIRD, OWNER), (FOREIGN, OTHER)):
        _q(pg_store, "INSERT INTO projects (project_id, project_name, owner_tenant_id, molecule) VALUES "
                     "(%s, %s, %s, 'H2') ON CONFLICT DO NOTHING", (pid, f"TEST {pid}", owner))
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
    yield TestClient(app)
    if session._sync_engine is not None:
        session._sync_engine.dispose()
    session._sync_engine = saved


def _link(client, parent, sub, uid="u_sp_exec"):
    return client.post(f"/api/v1/calculation-chain/{parent}/subprojects", json={"subproject_id": sub}, headers=_h(uid))


def test_only_the_owners_executive_links_and_only_its_own_projects(client):
    assert _link(client, H2, MEOH, uid="u_sp_eng").status_code == 403
    r = _link(client, H2, FOREIGN)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "NOT_SAME_OWNER"


def test_a_link_is_one_level_and_one_parent(client):
    assert _link(client, H2, MEOH).status_code == 201
    assert _link(client, H2, MEOH).json()["detail"]["code"] == "ALREADY_LINKED"
    r = _link(client, MEOH, THIRD)                                   # a subproject is never a parent
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LINK_REFUSED"


def test_a_link_and_a_transfer_are_records_nobody_changes(pg_store):
    for sql in ("UPDATE project_subproject_link SET note = 'x'", "DELETE FROM project_subproject_link"):
        with pytest.raises(psycopg2.Error):
            _q(pg_store, sql)
    with pytest.raises(psycopg2.Error):                              # another company cannot link into it
        _q(pg_store, "INSERT INTO project_subproject_link (subproject_id, parent_project_id, linked_by) "
                     "VALUES (%s, %s, 'x')", (THIRD, H2), company=OTHER)


@pytest.mark.parametrize("streams, code", [
    ([], "STREAMS_REQUIRED"),
    ([{"stream": "hydrogen", "quantity": 134.01, "unit": "t/yr"}], "STREAM_INCOMPLETE"),
    ([{"stream": "hydrogen", "quantity": 0, "unit": "t/yr", "basis": "x"}], "QUANTITY_INVALID"),
    ([{"stream": "hydrogen", "quantity": 1, "unit": "t/yr", "basis": "x", "transfer_price_eur_per_unit": -1}],
     "PRICE_INVALID"),
])
def test_a_transfer_states_each_stream_fully(client, streams, code):
    r = client.post(f"/api/v1/calculation-chain/{H2}/subprojects/{MEOH}/transfers", json={"streams": streams},
                    headers=_h("u_sp_eng"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == code


TRANSFER = [{"stream": "hydrogen", "quantity": 134.01, "unit": "t/yr", "basis": "50% of usable H2 by mass",
             "transfer_price_eur_per_unit": 5000.0},
            {"stream": "electricity", "quantity": 744.5, "unit": "MWh/yr", "basis": "methanol unit demand",
             "transfer_price_eur_per_unit": 0.0}]


def test_the_owners_engineer_records_versions_of_the_transfer(client):
    r = client.post(f"/api/v1/calculation-chain/{H2}/subprojects/{MEOH}/transfers", json={"streams": TRANSFER},
                    headers=_h("u_sp_eng"))
    assert r.status_code == 201, r.text
    assert r.json()["version_number"] == 1
    listed = client.get(f"/api/v1/calculation-chain/{H2}/subprojects", headers=_h("u_sp_exec")).json()
    [s] = listed["subprojects"]
    assert s["subproject_id"] == MEOH and s["transfer"]["streams"][0]["quantity"] == 134.01
    seen_from_sub = client.get(f"/api/v1/calculation-chain/{MEOH}/subprojects", headers=_h("u_sp_exec")).json()
    assert seen_from_sub["parent"]["parent_project_id"] == H2
    assert seen_from_sub["parent"]["parent_project_name"]            # a name on screen, never only the id


def test_a_tea_run_taking_hydrogen_from_the_parent_needs_a_transfer_covering_it(client):
    from app.api.v1 import routes_calculation_chain as r
    from app.core import pre_fid_access
    from app.core.request_tenant import reset_current_company, set_current_company
    cb = {"configuration": {"plant_boundary": {"boundary.hydrogen": {"value": "INTERNAL_TRANSFER"}}}}
    tok = set_current_company(OWNER)
    try:
        acc = pre_fid_access.Access(project_id=MEOH, project_name=None, owner_tenant=OWNER, basis="owner",
                                    sections=(), tenant=OWNER, user_id="u_sp_eng")
        r._check_internal_transfers(acc, cb, {"quote_plant": {"on_site_supply": {"hydrogen": {"t_per_year": 134.0}}}})
        with pytest.raises(HTTPException) as e:
            r._check_internal_transfers(acc, cb, {"quote_plant": {"on_site_supply": {"hydrogen": {"t_per_year": 200}}}})
        assert e.value.detail["code"] == "INTERNAL_TRANSFER_NOT_RECORDED"
        third = pre_fid_access.Access(project_id=THIRD, project_name=None, owner_tenant=OWNER, basis="owner",
                                      sections=(), tenant=OWNER, user_id="u_sp_eng")
        with pytest.raises(HTTPException) as e:
            r._check_internal_transfers(third, cb, {"quote_plant": {"on_site_supply": {"hydrogen": {"t_per_year": 1}}}})
        assert e.value.detail["code"] == "NOT_A_SUBPROJECT"
    finally:
        reset_current_company(tok)


def test_the_consolidated_view_adds_the_cases_and_eliminates_the_transfer(client, pg_store, monkeypatch):
    _cost_basis(pg_store, MEOH, {"boundary.hydrogen": {"value": "INTERNAL_TRANSFER"}})
    _published(pg_store, H2, "v_sp_h2_0001", [{"year": 1, "revenue": 800.0, "opex": 500.0, "ebitda": 300.0,
                                               "fcf_unlevered": 300.0}], [-1000.0, 300.0], 0.09)
    _published(pg_store, MEOH, "v_sp_me_0001", [{"year": 1, "revenue": 900.0, "opex": 700.0, "ebitda": 200.0,
                                                 "fcf_unlevered": 200.0}], [-400.0, 200.0], 0.10)
    sent = {}

    async def engine(path, method="GET", json_data=None, request=None):
        sent.update(path=path, body=json_data)
        return {"npv": -123.0, "irr": None, "rate": json_data["rate"]}

    from app.api.v1 import routes_finance_model
    monkeypatch.setattr(routes_finance_model, "_call_model", engine)
    r = client.get(f"/api/v1/calculation-chain/{H2}/consolidated", headers=_h("u_sp_exec"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert sent["path"] == "/returns/flow-metrics"
    assert sent["body"] == {"flows": [-1400.0, 500.0], "first_period": 0, "rate": 0.09,   # the parent's hurdle
                            "currency": "EUR"}                                  # legacy versions: EUR
    _engine_accepts(sent["body"])
    [y1] = body["years"]
    assert y1["consolidated"]["revenue"] == 1700.0                   # external sales only, added
    assert y1["elimination_eur"] == -(134.01 * 5000.0)               # the transfer, shown and taken out
    assert body["internal_amount_eur_per_year"] == 134.01 * 5000.0
    assert {c["result"] for c in body["checks"] if "hydrogen" in c["check"]} == {"PASS"}
    assert body["consolidated_returns"]["npv"] == -123.0


def test_the_consolidated_view_is_the_owners_financial_functions_and_read_on_the_parent(client):
    assert client.get(f"/api/v1/calculation-chain/{H2}/consolidated", headers=_h("u_sp_eng")).status_code == 403
    r = client.get(f"/api/v1/calculation-chain/{MEOH}/consolidated", headers=_h("u_sp_exec"))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "IS_A_SUBPROJECT"
    assert client.get(f"/api/v1/calculation-chain/{H2}/subprojects", headers=_h("u_sp_other")).status_code == 403


def _engine_accepts(body: dict) -> None:
    """The body must pass the PF engine's own request model (27 Nov 2026: the mock above accepted a body the real
    engine refused with 422, found live by the India demo seed)."""
    import sys
    from pathlib import Path
    engine = Path(__file__).resolve().parents[3] / "gex_pf_engine" / "backend"
    assert engine.is_dir(), f"the PF engine repository is expected beside this one: {engine}"
    if str(engine) not in sys.path:
        sys.path.insert(0, str(engine))
    from pf_engine.api.routes_model import FlowMetricsRequest
    FlowMetricsRequest(**body)


# ── D1/D2 (29 Nov 2026): one currency and the owner's rate in the consolidated view ──

def test_the_consolidated_view_uses_one_currency_and_the_owners_rate(client, pg_store, monkeypatch):
    sent = {}

    async def engine(path, method="GET", json_data=None, request=None):
        sent.update(body=json_data)
        return {"npv": -1.0, "irr": None, "rate": json_data["rate"], "currency": json_data.get("currency")}

    from app.api.v1 import routes_finance_model
    monkeypatch.setattr(routes_finance_model, "_call_model", engine)
    url = f"/api/v1/calculation-chain/{H2}/consolidated"
    basis = {"currency": "USD", "rate": 0.10, "rate_basis": "nominal", "source": "sponsor screening hurdle"}
    assert client.put(f"/api/v1/calculation-chain/{H2}/evaluation-basis", json=basis,
                      headers=_h("u_sp_exec")).status_code == 200
    r = client.get(url, headers=_h("u_sp_exec"))                        # segments still EUR, basis now USD
    assert r.status_code == 409 and r.json()["detail"]["code"] == "CURRENCY_MISMATCH"
    _published(pg_store, H2, "v_sp_h2_0002", [{"year": 1, "revenue": 800.0, "opex": 500.0, "ebitda": 300.0,
                                               "fcf_unlevered": 300.0}], [-1000.0, 300.0], 0.09, "USD", 2)
    r = client.get(url, headers=_h("u_sp_exec"))                        # parent USD, subproject EUR
    assert r.status_code == 409 and "proj_TEST_sp_meoh EUR" in r.json()["detail"]["message"]
    _published(pg_store, MEOH, "v_sp_me_0002", [{"year": 1, "revenue": 900.0, "opex": 700.0, "ebitda": 200.0,
                                                 "fcf_unlevered": 200.0}], [-400.0, 200.0], 0.10, "USD", 2)
    r = client.get(url, headers=_h("u_sp_exec"))
    assert r.status_code == 200, r.text
    assert sent["body"]["rate"] == 0.10 and sent["body"]["currency"] == "USD"     # not the parent's 9 % hurdle
    _engine_accepts(sent["body"])
    assert r.json()["currency"] == "USD" and "evaluation basis" in r.json()["rate_basis"]
    from currency_guard import amounts_without_currency
    assert amounts_without_currency(r.json()) == []
    r = client.get(url + "?rate=0.08", headers=_h("u_sp_exec"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "RATE_CONFLICT"
