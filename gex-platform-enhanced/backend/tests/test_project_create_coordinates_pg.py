"""
Project create: an optional map position, and the country as jurisdiction (India demo E5, 27 Nov 2026).

Before: /projects/new collected no coordinates, so a created project never reached the map, and
every created project was stored with jurisdiction 'EU' whatever its country.
Throwaway PostgreSQL database (conftest.pg_store).
"""
from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pg_support import connect_dsn

OWNER = "test_pc_owner"
PAYLOAD = {"user_id": "u_pc_exec", "company_id": OWNER, "company_name": "Test PC Owner",
           "business_function": "EXECUTIVE", "is_platform_admin": False, "email": "exec@test-pc.invalid"}
BODY = {"name": "TEST coordinates plant", "molecule": "H2", "location": "Kandla area, Kutch, Gujarat",
        "country": "in", "capacity_mtpd": 0.734, "capex_eur": 1.0, "power_model": "OFF_GRID_BTM",
        "financing_model": "PROJECT_FINANCE", "phase": "development"}


@pytest.fixture(scope="module")
def client(pg_store):
    conn = connect_dsn(pg_store)
    cur = conn.cursor()
    cur.execute("SET app.current_company_id = 'PLATFORM_ADMIN'")
    cur.execute("INSERT INTO tenants (company_id, company_name, company_type) VALUES (%s, 'Test PC Owner', "
                "'PRODUCER') ON CONFLICT DO NOTHING", (OWNER,))
    conn.commit()
    conn.close()

    from app.api.v1 import routes_projects
    from app.db import session
    saved_auth, saved_engine = routes_projects._require_user, session._sync_engine
    routes_projects._require_user = lambda authorization: dict(PAYLOAD)
    session._sync_engine = None
    app = FastAPI()
    app.include_router(routes_projects.router, prefix="/api/v1/projects")
    yield TestClient(app)
    routes_projects._require_user = saved_auth
    if session._sync_engine is not None:
        session._sync_engine.dispose()
    session._sync_engine = saved_engine


def _rows(pg_store, sql, params):
    conn = connect_dsn(pg_store)
    cur = conn.cursor()
    cur.execute("SET app.current_company_id = 'PLATFORM_ADMIN'")
    cur.execute(sql, params)
    out = cur.fetchall()
    conn.close()
    return out


def test_stated_coordinates_are_stored_as_the_creators_statement(client, pg_store):
    r = client.post("/api/v1/projects", json={**BODY, "lat": 23.03, "lng": 70.22})
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["lat"], body["lng"], body["country"]) == (23.03, 70.22, "IN")
    [row] = _rows(pg_store, "SELECT profile, verification_state, verified_by, source, created_by "
                            "FROM project_profile WHERE project_id = %s", (body["id"],))
    assert row["profile"] == {"lat": 23.03, "lng": 70.22}
    assert (row["verification_state"], row["verified_by"]) == ("UNVERIFIED", None)   # stated, verified by nobody
    assert "creator" in row["source"] and row["created_by"] == PAYLOAD["email"]


def test_the_country_is_the_jurisdiction_not_eu(client, pg_store):
    r = client.post("/api/v1/projects", json={**BODY, "name": "TEST jurisdiction plant"})
    assert r.status_code == 201, r.text
    [row] = _rows(pg_store, "SELECT jurisdiction, country FROM projects WHERE project_id = %s", (r.json()["id"],))
    assert (row["jurisdiction"], row["country"]) == ("IN", "IN")


def test_no_coordinates_write_no_profile_and_no_zero_pin(client, pg_store):
    r = client.post("/api/v1/projects", json={**BODY, "name": "TEST no position plant"})
    assert r.status_code == 201, r.text
    assert (r.json()["lat"], r.json()["lng"]) == (None, None)
    assert _rows(pg_store, "SELECT 1 FROM project_profile WHERE project_id = %s", (r.json()["id"],)) == []


@pytest.mark.parametrize("extra", [{"lat": 23.03}, {"lng": 70.22}, {"lat": 91.0, "lng": 70.22},
                                   {"lat": 23.03, "lng": 181.0}])
def test_one_coordinate_or_an_impossible_one_is_refused(client, pg_store, extra):
    name = "TEST refused " + json.dumps(extra)
    r = client.post("/api/v1/projects", json={**BODY, "name": name, **extra})
    assert r.status_code == 422, r.text
    assert _rows(pg_store, "SELECT 1 FROM projects WHERE project_name = %s", (name,)) == []


# ── CapEx is optional (India demo v4 Phase 3, 29 Nov 2026) ───────────────────────────────────────
# The record field is EUR. A project priced in USD (D1), or one whose CapEx is not known, states none:
# it is stored as NULL, never 0, and its plant figure comes from its TEA run.

def test_no_capex_is_stored_as_null_never_zero(client, pg_store):
    body = {k: v for k, v in BODY.items() if k != "capex_eur"}
    r = client.post("/api/v1/projects", json={**body, "name": "TEST no capex plant"})
    assert r.status_code == 201, r.text
    [row] = _rows(pg_store, "SELECT capex_eur FROM projects WHERE project_id = %s", (r.json()["id"],))
    assert row["capex_eur"] is None
    r = client.post("/api/v1/projects", json={**body, "name": "TEST null capex plant", "capex_eur": None})
    assert r.status_code == 201, r.text
    [row] = _rows(pg_store, "SELECT capex_eur FROM projects WHERE project_id = %s", (r.json()["id"],))
    assert row["capex_eur"] is None


def test_a_negative_capex_is_still_refused(client, pg_store):
    r = client.post("/api/v1/projects", json={**BODY, "name": "TEST negative capex", "capex_eur": -1.0})
    assert r.status_code == 422, r.text
    assert _rows(pg_store, "SELECT 1 FROM projects WHERE project_name = %s", ("TEST negative capex",)) == []
