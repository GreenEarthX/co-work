"""
The cost-index record on screen, and the one write (R2/R3, 3 Dec 2026).
===================================================================================================
`GET /api/v1/gex-console/cost-indices` reads the record and says what a calibration of an index
would take. `POST /api/v1/cost-index/{code}/observations` is the only write, and it is GEX staff's.

Runs in the throwaway PostgreSQL database (conftest.pg_store), with the same stand-in for the ABAC
middleware as test_gex_console_pg.py: the payload arrives on `request.state.user_payload`.

The two routers are mounted on ONE app here on purpose -- the write must be reachable while the
console itself stays GET-only, and that separation is the point of having two modules.
"""
from __future__ import annotations

import json

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _any_cost_index_is_a_subject(monkeypatch):
    """This file fits THROWAWAY index codes, so rule 1's "the CEPCI and nothing else" has to be
    widened for it. See pg_support.admit_any_cost_index; the rule is owned by
    tests/test_model_subject_rules.py, which runs with it in force."""
    from tests.pg_support import admit_any_cost_index
    admit_any_cost_index(monkeypatch)

STAFF = {"user_id": "u_ci_staff", "company_id": "greenearthx", "is_platform_admin": True}
TENANT = {"user_id": "u_ci_tenant", "company_id": "etfuels_sa", "is_platform_admin": False}

ANNUAL = "TEST_CI_ANNUAL"
MONTHLY = "TEST_CI_MONTHLY"


@pytest.fixture(scope="module")
def client(pg_store):
    from app.db import session
    from pg_support import connect_dsn

    conn = connect_dsn(pg_store)
    cur = conn.cursor()
    cur.execute("SET app.current_company_id = 'PLATFORM_ADMIN'")
    for code, label, freq in ((ANNUAL, "TEST annual index", "ANNUAL"),
                              (MONTHLY, "TEST monthly index", "MONTHLY")):
        cur.execute(
            "INSERT INTO cost_index (index_code, label, publisher, licence, basis, region, "
            "frequency, proposed_by) VALUES (%s, %s, 'TEST', 'TEST licence', '2021=100', 'ANY', "
            "%s, 'TEST') ON CONFLICT DO NOTHING", (code, label, freq))
    # 12 published annual points, enough for the engine's minimum of 10, plus one derived
    for i in range(12):
        cur.execute("INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
                    "recorded_by) VALUES (%s, %s, %s, 'PUBLISHED', 'TEST', 'TEST') "
                    "ON CONFLICT DO NOTHING", (ANNUAL, str(2000 + i), 100.0 + i))
    cur.execute("INSERT INTO cost_index_observation (index_code, period, value, kind, source, note, "
                "recorded_by) VALUES (%s, '2012', 113.0, 'DERIVED', 'TEST', 'derived in the "
                "fixture from a stated rate', 'TEST') ON CONFLICT DO NOTHING", (ANNUAL,))
    cur.execute("INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
                "recorded_by) VALUES (%s, '2024-01', 99.5, 'PUBLISHED', 'TEST', 'TEST') "
                "ON CONFLICT DO NOTHING", (MONTHLY,))
    conn.commit()
    conn.close()

    from app.api.v1 import routes_cost_index, routes_gex_console

    app = FastAPI()

    @app.middleware("http")
    async def bind(request: Request, call_next):
        raw = request.headers.get("x-test-payload")
        request.state.user_payload = json.loads(raw) if raw else None
        return await call_next(request)

    app.include_router(routes_gex_console.router, prefix="/api/v1/gex-console")
    app.include_router(routes_cost_index.router, prefix="/api/v1/cost-index")
    saved = session._sync_engine
    session._sync_engine = None
    try:
        yield TestClient(app)
    finally:
        if session._sync_engine is not None:
            session._sync_engine.dispose()
        session._sync_engine = saved


def _get(client, path, payload=STAFF):
    h = {"x-test-payload": json.dumps(payload)} if payload else {}
    return client.get(path, headers=h)


def _post(client, code, body, payload=STAFF):
    h = {"x-test-payload": json.dumps(payload)} if payload else {}
    return client.post(f"/api/v1/cost-index/{code}/observations", json=body, headers=h)


# ── the read ────────────────────────────────────────────────────────────────────────────────────
def test_the_record_lists_every_index_with_its_licence_and_coverage(client):
    d = _get(client, "/api/v1/gex-console/cost-indices").json()
    by = {r["index_code"]: r for r in d["indices"]}
    assert ANNUAL in by and MONTHLY in by
    a = by[ANNUAL]
    assert a["licence"] and a["basis"] == "2021=100" and a["frequency"] == "ANNUAL"
    assert a["observations"] == 13 and a["first_period"] == "2000" and a["last_period"] == "2012"
    assert a["last"]["period"] == "2012"


def test_a_tenant_cannot_read_the_record(client):
    assert _get(client, "/api/v1/gex-console/cost-indices", TENANT).status_code == 403
    assert _get(client, "/api/v1/gex-console/cost-indices", None).status_code == 401


def test_observations_come_back_newest_first_with_their_kind_and_who_recorded_them(client):
    d = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()
    obs = d["observations"]
    # newest first: the DERIVED 2012 then the published 2011. One original per period, so 2012
    # appears once -- the unique index forbids a second original.
    assert [o["period"] for o in obs[:2]] == ["2012", "2011"]
    assert {o["kind"] for o in obs} == {"PUBLISHED", "DERIVED"}
    assert all(o["recorded_by"] for o in obs)


def test_an_unknown_index_is_404_not_an_empty_screen(client):
    r = _get(client, "/api/v1/gex-console/cost-indices?code=NOPE")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "NO_SUCH_INDEX"


# ── the calibration inputs ──────────────────────────────────────────────────────────────────────
def test_the_window_is_offered_as_an_input_over_published_points_only(client):
    cal = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()["calibration"]
    f = {x["name"]: x for x in cal["fields"]}
    # 12 published years; the derived 2012 must not be offered as a window endpoint
    assert f["window_first"]["options"] == [str(y) for y in range(2000, 2012)]
    assert f["window_first"]["value"] == "2000" and f["window_last"]["value"] == "2011"
    assert cal["derived"] == {"points_available": 12, "minimum_points": 10, "enough": True}
    assert cal["blocked"] is None


def test_lambda_s_is_shown_as_fixed_not_as_a_field_to_fill(client):
    cal = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()["calibration"]
    lam = next(x for x in cal["fields"] if x["name"] == "lambda_S")
    assert lam["kind"] == "fixed" and lam["value"] == 0 and "not traded" in lam["note"]


def test_the_horizon_carries_the_engines_own_limits(client):
    cal = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()["calibration"]
    h = next(x for x in cal["fields"] if x["name"] == "horizon_years")
    assert (h["min"], h["max"]) == (1, 15)


def test_a_non_annual_index_says_why_it_cannot_be_calibrated_yet(client):
    cal = _get(client, f"/api/v1/gex-console/cost-indices?code={MONTHLY}").json()["calibration"]
    assert cal["blocked"] and "not annual" in cal["blocked"]
    assert cal["derived"]["points_available"] == 0
    assert next(x for x in cal["fields"] if x["name"] == "window_first")["options"] == []


def test_the_screen_states_that_a_calibration_is_only_a_proposal(client):
    cal = _get(client, "/api/v1/gex-console/cost-indices").json()["calibration"]
    assert "approves" in cal["result_is_a_proposal"]


# ── the write ───────────────────────────────────────────────────────────────────────────────────
def test_staff_record_an_observation_and_the_actor_is_the_token(client):
    r = _post(client, ANNUAL, {"period": "2013", "value": 120.5, "source": "TEST publisher"})
    assert r.status_code == 201, r.text
    assert r.json()["recorded_by"] == "u_ci_staff"
    obs = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()["observations"]
    row = next(o for o in obs if o["period"] == "2013")
    assert float(row["value"]) == 120.5 and row["recorded_by"] == "u_ci_staff"


def test_a_tenant_cannot_record_an_observation(client):
    r = _post(client, ANNUAL, {"period": "2099", "value": 1.0, "source": "x"}, TENANT)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "GEX_STAFF_ONLY"
    assert _post(client, ANNUAL, {"period": "2098", "value": 1.0, "source": "x"},
                 None).status_code == 401


def test_a_derived_level_with_no_derivation_is_refused(client):
    r = _post(client, ANNUAL, {"period": "2014", "value": 1.0, "source": "x", "kind": "DERIVED"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "OBSERVATION_REFUSED"
    assert "how it was derived" in r.json()["detail"]["message"]


def test_a_period_that_does_not_match_the_frequency_is_refused_by_the_database(client):
    r = _post(client, MONTHLY, {"period": "2024", "value": 1.0, "source": "x"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "OBSERVATION_REFUSED"


def test_a_second_original_for_one_period_is_refused(client):
    body = {"period": "2000", "value": 1.0, "source": "x"}
    assert _post(client, ANNUAL, body).status_code == 422


def test_an_unregistered_index_cannot_be_written_to(client):
    r = _post(client, "NOT_REGISTERED", {"period": "2000", "value": 1.0, "source": "x"})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "NO_SUCH_INDEX"


def test_a_refused_write_still_lets_the_next_one_through(client):
    """Written deliberately as a behaviour check AND nothing more.

    A trigger refusal aborts the PostgreSQL transaction, so the route rolls back before raising.
    That rollback cannot be proved from the outside here: `fuelref_connection` opens a fresh
    connection per request and closes it in a finally, so a poisoned transaction never reaches the
    next request. Dropping the rollback leaves this test green -- measured, 3 Dec 2026. The source
    check below is what actually pins it; this one only pins that a refusal is not sticky.
    """
    assert _post(client, MONTHLY, {"period": "2024", "value": 1.0, "source": "x"}).status_code == 422
    r = _post(client, MONTHLY, {"period": "2024-02", "value": 100.0, "source": "TEST"})
    assert r.status_code == 201, r.text


def test_the_route_rolls_back_before_it_raises_on_a_database_refusal():
    """The behaviour test above cannot see this, so read the source. A route that raises on an
    aborted transaction without rolling back leaves the connection unusable for anything the
    request still has to do on it."""
    import ast
    import inspect

    from app.api.v1 import routes_cost_index

    src = inspect.getsource(routes_cost_index.record_observation)
    tree = ast.parse(inspect.cleandoc(src))
    handlers = [h for node in ast.walk(tree) if isinstance(node, ast.Try) for h in node.handlers]
    broad = [h for h in handlers
             if isinstance(h.type, ast.Name) and h.type.id == "Exception"]
    assert broad, "the database's own refusals must be caught"
    for h in broad:
        calls = [n for n in ast.walk(ast.Module(body=h.body, type_ignores=[]))
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
        assert any(c.func.attr == "rollback" for c in calls), \
            "catch Exception without rollback(): the transaction stays aborted"


def test_the_body_cannot_name_who_recorded_the_row(client):
    """The actor is the token's user. An extra field is refused by the model, which is the only
    thing standing between a caller and attributing an observation to someone else."""
    r = _post(client, ANNUAL, {"period": "2015", "value": 1.0, "source": "x",
                               "recorded_by": "someone_else"})
    assert r.status_code == 422
    obs = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()["observations"]
    assert not any(o["period"] == "2015" for o in obs)


def test_there_is_no_route_that_edits_or_deletes_an_observation():
    from app.api.v1 import routes_cost_index
    methods = {m for route in routes_cost_index.router.routes for m in route.methods}
    assert methods <= {"POST"}, methods


def test_the_console_is_still_get_only():
    from app.api.v1 import routes_gex_console
    methods = {m for route in routes_gex_console.router.routes for m in route.methods}
    assert methods <= {"GET", "HEAD"}, methods


# ── the calibration behind a forward, on screen (R6, 4 Dec 2026) ────────────────────────────────

def _record_calibration(pg_store, *, standing="BASIS", sha=None, window=("2000", "2011"), n=12):
    """One calibration of the fixture index, through the module the application uses."""
    from app.core import index_calibration as ical
    from pg_support import connect_dsn
    conn = connect_dsn(pg_store)
    cur = conn.cursor()
    cur.execute("SET app.current_company_id = 'PLATFORM_ADMIN'")

    class _Shim:
        """The shim's contract: `?` placeholders and rows that read like mappings.

        `connect_dsn` already yields dict rows, so they are passed through -- zipping the
        column names over a dict would zip them over its KEYS and hand back the names.
        """
        def execute(self, sql, params=()):
            cur.execute(sql.replace("?", "%s"), params)
            raw = cur.fetchall() if cur.description else []
            cols = [c.name for c in (cur.description or [])]
            rows = [r if isinstance(r, dict) else dict(zip(cols, r)) for r in raw]
            return type("R", (), {"fetchall": lambda _s=None: rows})()

    answer = {
        "model": "Gabillon two-factor",
        "forward": [{"year": 2012, "p05": 1.0, "expected": 2.0, "p95": 3.0}],
        "calibration": {
            "observations": n, "method": "Kalman ML", "loglik": -12.25,
            "params": {"kappa": 1.92, "sigma_L": 0.063, "mu_L": 0.0357, "sigma_S": 0.002},
            "standard_errors": {"kappa": 0.713, "sigma_L": 0.011, "mu_L": 0.008,
                                "sigma_S": None},
            "parameters_on_a_bound": ["sigma_S"] if standing == "BASIS" else ["sigma_L"],
            "bounds": {"kappa": [0.01, 10.0]}, "fixed": {"lambda_S": 0.0},
            "observed_log_growth_per_year": 0.0334, "filtered_long_term_level": 822.0,
            "series_sha256": sha or ("a" * 64), "engine_version": "pf_engine TEST",
        },
    }
    try:
        out = ical.record(_Shim(), index_code=ANNUAL, response=answer,
                          window_first=window[0], window_last=window[1],
                          produced_keys=[f"index_forward_{ANNUAL}_2012"], horizon_years=1,
                          last_observed=111.0, actor="TEST", standing=standing)
        conn.commit()
        return out["calibration_id"]
    finally:
        conn.close()


def test_a_selected_index_carries_the_calibrations_recorded_for_it(client, pg_store):
    cal_id = _record_calibration(pg_store)
    d = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()
    hit = next(c for c in d["calibrations"] if c["calibration_id"] == cal_id)
    assert hit["window_first"] == "2000" and hit["window_last"] == "2011"
    assert hit["observations"] == 12 and hit["loglik"] == -12.25
    assert hit["series_sha256"] == "a" * 64, "the series hash is what pins the window"
    assert hit["engine"] == "pf_engine TEST" and hit["standing"] == "BASIS"


def test_the_fit_arrives_as_objects_not_as_text(client, pg_store):
    """A dict put through the console's scalar normaliser comes out a Python repr, which no
    screen can read. The JSONB columns must bypass it."""
    _record_calibration(pg_store, sha="b" * 64)
    d = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()
    c = d["calibrations"][0]
    assert isinstance(c["params"], dict) and isinstance(c["standard_errors"], dict)
    assert isinstance(c["on_a_bound"], list) and isinstance(c["produced_keys"], list)
    assert c["params"]["kappa"] == 1.92


def test_each_calibration_says_which_forward_drivers_the_data_pins_down(client, pg_store):
    """The reading a person approving a forward most needs. It comes from the one authority
    (index_calibration.identified); the screen computes nothing."""
    _record_calibration(pg_store, sha="c" * 64, standing="SENSITIVITY")
    d = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()
    sens = next(c for c in d["calibrations"] if c["standing"] == "SENSITIVITY")
    idf = sens["identified"]
    assert idf["parameters"]["sigma_L"]["on_a_bound"] is True
    assert idf["parameters"]["sigma_L"]["identified"] is False
    assert idf["drivers_unidentified"] == ["sigma_L"]
    assert idf["all_drivers_identified"] is False
    assert "not a band" in idf["note"]


def test_the_list_without_an_index_carries_no_calibration(client, pg_store):
    """Reading every index is a list, not a fit: nothing is loaded until one is selected."""
    _record_calibration(pg_store, sha="d" * 64)
    assert _get(client, "/api/v1/gex-console/cost-indices").json()["calibrations"] == []


def test_a_tenant_cannot_read_the_calibrations(client, pg_store):
    _record_calibration(pg_store, sha="e" * 64)
    r = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}", payload=TENANT)
    assert r.status_code == 403


def test_the_console_does_not_write_a_calibration(client):
    """Recording one is the propose script's act against the PF engine's answer. Nothing on a
    GET route, and no screen, calibrates or approves."""
    import ast
    import inspect

    from app.api.v1 import routes_gex_console as mod
    src = inspect.getsource(mod)
    writes = {"INSERT INTO index_calibration", "UPDATE index_calibration",
              "DELETE FROM index_calibration"}
    assert not any(w in src for w in writes)
    tree = ast.parse(src)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "record"]
    assert not calls, "the console must not call index_calibration.record"


# ── the forward row a person approves carries its fit (R6) ──────────────────────────────────────

def test_a_forward_row_carries_the_calibration_that_produced_it(client, pg_store):
    from app.api.v1.routes_gex_console import _with_calibration
    key = f"index_forward_{ANNUAL}_2012"
    cal_id = _record_calibration(pg_store, sha="1" * 64)
    # The registry row itself is not needed: what is under test is the attachment, and
    # `_reference` hands these fields in from reference_parameter unchanged.
    row = _with_calibration(
        [{"parameter_key": key, "source_name": "Gabillon two-factor, no citation."}])[0]
    assert row["calibration"]["calibration_id"] == cal_id
    assert row["calibration"]["found_by"] == "PRODUCED_KEYS"
    assert row["calibration"]["observations"] == 12
    assert "identified" in row["calibration"]


def test_a_cited_row_names_the_exact_run_that_produced_its_numbers(client, pg_store):
    """The row's own source is authoritative: a later re-calibration whose rows nobody
    approved must not be offered as the basis of numbers it did not produce."""
    from app.api.v1.routes_gex_console import _with_calibration
    from app.core import index_calibration as ical
    key = f"index_forward_{ANNUAL}_2012"
    first = _record_calibration(pg_store, sha="2" * 64)
    later = _record_calibration(pg_store, sha="3" * 64)
    assert first != later
    src = f"{ical.cite(first)} Gabillon two-factor, 2000-2011."
    row = _with_calibration([{"parameter_key": key, "source_name": src}])[0]
    assert row["calibration"]["calibration_id"] == first
    assert row["calibration"]["found_by"] == "CITED"


def test_a_row_with_no_calibration_on_record_says_so(client, pg_store):
    """Rows proposed before 4 Dec 2026 state their fit in prose only. Null, not a guess."""
    from app.api.v1.routes_gex_console import _with_calibration
    row = _with_calibration([{"parameter_key": "cepci_forward_2030",
                              "source_name": "Gabillon on 1990-2024."}])[0]
    assert row["calibration"] is None


# ── the estimation window, as a decision on screen (R4, migration 138, 4 Dec 2026) ──────────

def _propose_window(pg_store, *, deflator=None, base=2000, low=2000, high=2000,
                    state="proposed", actor="TEST_WINDOW"):
    """A window row for the fixture index, written through `propose` so its checks run."""
    from app.core import reference_registry as reg
    from app.core.reference_catalog import index_window_key
    from pg_support import connect_dsn
    conn = connect_dsn(pg_store)
    cur = conn.cursor()
    cur.execute("SET app.current_company_id = 'PLATFORM_ADMIN'")

    class _Shim:
        def execute(self, sql, params=()):
            cur.execute(sql.replace("?", "%s"), params)
            raw = cur.fetchall() if cur.description else []
            cols = [c.name for c in (cur.description or [])]
            rows = [r if isinstance(r, dict) else dict(zip(cols, r)) for r in raw]
            return type("R", (), {"fetchall": lambda _s=None: rows,
                                  "fetchone": lambda _s=None: rows[0] if rows else None})()

    try:
        key = index_window_key(ANNUAL, deflator)
        row = reg.propose(_Shim(), {
            "parameter_key": key, "pathway": "ANY", "region": "ANY",
            "value_low": float(low), "value_base": float(base), "value_high": float(high),
            "unit": "-", "source_class": "gex_assumption",
            "source_name": "TEST window", "note": "TEST"}, actor=actor)
        if state == "approved":
            cur.execute("UPDATE reference_parameter SET state = 'approved', approved_by = "
                        "'A PERSON', approved_at = now() WHERE ref_id = %s", (row["ref_id"],))
        conn.commit()
        return key
    finally:
        conn.close()


def test_the_index_list_carries_no_window_policy_until_an_index_is_selected(client):
    """The policy is one index's, and reading it opens a connection: not done for a list."""
    d = _get(client, "/api/v1/gex-console/cost-indices").json()
    assert d["window_policy"] is None


def test_a_selected_index_with_no_window_proposed_says_so_rather_than_nothing(client):
    d = _get(client, f"/api/v1/gex-console/cost-indices?code={MONTHLY}").json()
    assert d["window_policy"]["state"] == "NOT_PROPOSED"


def test_the_screen_shows_every_candidate_window_awaiting_a_person(client, pg_store):
    _propose_window(pg_store, base=2000, low=2000, high=2002)
    d = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()
    policy = d["window_policy"]
    assert policy["state"] == "AWAITING_APPROVAL"
    mine = [p for p in policy["proposed"] if p["proposed_by"] == "TEST_WINDOW"]
    assert mine and mine[0]["terms"] == "NOMINAL"
    assert mine[0]["windows_examined"] == [2000, 2002]


def test_a_calibration_row_states_the_terms_it_was_fitted_in(client, pg_store):
    """Without this the screen shows two fits of one index with no way to tell them apart."""
    _record_calibration(pg_store, sha="7" * 64)
    d = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()
    assert d["calibrations"], "no calibration on record for the fixture index"
    row = d["calibrations"][0]
    assert row["terms"] == "NOMINAL"
    assert row["deflator_code"] is None and row["deflator_sha256"] is None


def test_the_notes_say_the_window_is_approved_not_coded_and_that_a_real_fit_needs_more(client):
    notes = " ".join(_get(client, "/api/v1/gex-console/cost-indices").json()["notes"])
    assert "index_window_<CODE>" in notes and "exactly one" in notes
    assert "constant money" in notes and "inflation view" in notes


def test_a_window_policy_that_cannot_be_read_answers_503_and_never_an_empty_policy(client,
                                                                                  monkeypatch):
    """"No window is approved" and "the registry could not be reached" are different facts, and
    only one of them means a script should refuse to fit. A swallowed error would make the screen
    where the window is chosen state the wrong one."""
    from app.core import index_calibration as ical

    def boom(*_a, **_k):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(ical, "window_policy", boom)
    r = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "WINDOW_POLICY_UNREADABLE"


# ── whether a level prices a run (4 Dec 2026) ───────────────────────────────────────────────────
# JML accepted the CEPCI's DERIVED 2025 level. Acceptance authorises USE and does not make a level
# published, so the screen has to distinguish three states, and "could not look" must not read as
# "nothing accepted".

def _accept_level(pg_store, year, value, *, state="proposed", actor="TEST_ACCEPT"):
    """An `index_level_<CODE>_<YEAR>` row for the fixture index, through `propose`."""
    from app.core import reference_registry as reg
    from app.core.reference_catalog import index_level_key
    from pg_support import connect_dsn
    conn = connect_dsn(pg_store)
    cur = conn.cursor()
    cur.execute("SET app.current_company_id = 'PLATFORM_ADMIN'")

    class _Shim:
        def execute(self, sql, params=()):
            cur.execute(sql.replace("?", "%s"), params)
            raw = cur.fetchall() if cur.description else []
            cols = [c.name for c in (cur.description or [])]
            rows = [r if isinstance(r, dict) else dict(zip(cols, r)) for r in raw]
            return type("R", (), {"fetchall": lambda _s=None: rows,
                                  "fetchone": lambda _s=None: rows[0] if rows else None})()

    try:
        row = reg.propose(_Shim(), {
            "parameter_key": index_level_key(ANNUAL, year), "pathway": "ANY", "region": "ANY",
            "value_low": value, "value_base": value, "value_high": value,
            "unit": "-", "source_class": "gex_assumption",
            "source_name": "TEST acceptance", "note": "TEST"}, actor=actor)
        if state == "approved":
            cur.execute("UPDATE reference_parameter SET state = 'approved', approved_by = "
                        "'A PERSON', approved_at = now() WHERE ref_id = %s", (row["ref_id"],))
        conn.commit()
        return row["ref_id"]
    finally:
        conn.close()


def _obs_by_period(client):
    d = _get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()
    return {o["period"]: o for o in d["observations"]}


def test_a_published_level_carries_no_acceptance(client):
    assert _obs_by_period(client)["2011"]["acceptance"] is None


def test_a_derived_level_nobody_proposed_accepting_reads_as_none_not_missing(client):
    """null is the answer "no row exists", which is why an unreadable record must 503 instead."""
    row = _obs_by_period(client)["2012"]
    assert row["kind"] == "DERIVED" and row["acceptance"] is None


def test_a_proposed_acceptance_is_shown_as_proposed(client, pg_store):
    derived = _obs_by_period(client)["2012"]
    ref = _accept_level(pg_store, 2012, float(derived["value"]))
    row = _obs_by_period(client)["2012"]
    assert row["acceptance"]["state"] == "proposed"
    assert row["acceptance"]["ref_id"] == ref
    assert row["acceptance"]["approved_by"] is None


def test_an_approved_acceptance_names_the_person_and_belongs_to_its_year_alone(client, pg_store):
    """`uq_refparam_one_approved` allows one approved row per key, so this approves ONCE -- and
    `pg_store` is module-scoped, which is why no later test approves 2012 again."""
    derived = _obs_by_period(client)["2012"]
    _accept_level(pg_store, 2012, float(derived["value"]), state="approved")
    by_period = _obs_by_period(client)
    row = by_period["2012"]
    assert row["acceptance"]["state"] == "approved"
    assert row["acceptance"]["approved_by"] == "A PERSON"
    assert row["kind"] == "DERIVED", "acceptance is not publication"
    assert all(o["acceptance"] is None for p, o in by_period.items() if p != "2012"), (
        "an acceptance leaked to a year it does not name")


def test_the_notes_say_a_derived_level_prices_nothing_until_a_person_approves_it(client):
    notes = " ".join(_get(client, f"/api/v1/gex-console/cost-indices?code={ANNUAL}").json()["notes"])
    assert "index_level_<CODE>_<YEAR>" in notes
    assert "does not make the level published" in notes


def test_a_sibling_indexs_acceptance_is_not_this_indexs(client, pg_store):
    """`_level_acceptances` filters with a prefix LIKE, so the PARSE has to decide ownership.
    An index whose code BEGINS with this one's would otherwise donate its acceptances, and a
    person would read "accepted" against a year nobody accepted."""
    from app.core import reference_registry as reg
    from app.core.reference_catalog import index_level_key
    from pg_support import connect_dsn
    sibling = f"{ANNUAL}_SIBLING"
    conn = connect_dsn(pg_store)
    cur = conn.cursor()
    cur.execute("SET app.current_company_id = 'PLATFORM_ADMIN'")

    class _Shim:
        def execute(self, sql, params=()):
            cur.execute(sql.replace("?", "%s"), params)
            raw = cur.fetchall() if cur.description else []
            cols = [c.name for c in (cur.description or [])]
            rows = [r if isinstance(r, dict) else dict(zip(cols, r)) for r in raw]
            return type("R", (), {"fetchall": lambda _s=None: rows,
                                  "fetchone": lambda _s=None: rows[0] if rows else None})()

    try:
        cur.execute(
            "INSERT INTO cost_index (index_code, label, publisher, licence, basis, region, "
            "frequency, proposed_by) VALUES (%s, 'TEST sibling', 'TEST', 'TEST', '2020 = 100', "
            "'US', 'ANNUAL', 'TEST') ON CONFLICT (index_code) DO NOTHING", (sibling,))
        cur.execute(
            "INSERT INTO cost_index_observation (index_code, period, value, kind, source, note, "
            "recorded_by) VALUES (%s, '2012', 500.0, 'DERIVED', 'TEST', 'derived', 'TEST')",
            (sibling,))
        row = reg.propose(_Shim(), {
            "parameter_key": index_level_key(sibling, 2012), "pathway": "ANY", "region": "ANY",
            "value_low": 500.0, "value_base": 500.0, "value_high": 500.0,
            "unit": "-", "source_class": "gex_assumption",
            "source_name": "TEST sibling acceptance", "note": "TEST"}, actor="TEST_SIBLING")
        cur.execute("UPDATE reference_parameter SET state = 'approved', approved_by = 'A PERSON', "
                    "approved_at = now() WHERE ref_id = %s", (row["ref_id"],))
        conn.commit()
    finally:
        conn.close()

    mine = _obs_by_period(client)["2012"]["acceptance"]
    assert mine is None or mine["parameter_key"] == index_level_key(ANNUAL, 2012), (
        f"{ANNUAL} 2012 shows {mine}, which belongs to {sibling}")
    theirs = {o["period"]: o for o in _get(
        client, f"/api/v1/gex-console/cost-indices?code={sibling}").json()["observations"]}
    assert theirs["2012"]["acceptance"]["state"] == "approved"
