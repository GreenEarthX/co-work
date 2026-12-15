"""The admissible region in force, and what a calibration records about it (141, 6 Dec 2026).

On one shim connection inside a transaction that is always ROLLED BACK, so the dev database is
not written. Nothing here calls the PF engine: the engine's answer is a fixture, because what is
under test is the record and the policy, not the fit.

The one state that matters most is PARTIAL. A region half approved is not used at all — mixing
three approved endpoints with seven engine defaults would price a run in a region nobody chose
and let it be recorded as APPROVED.
"""
from __future__ import annotations

import json

import psycopg2
import pytest

from app.core import index_bounds as ib
from app.core import index_calibration as ical
from app.core import reference_catalog as cat
from pg_support import requires_pg


@pytest.fixture(autouse=True)
def _any_cost_index_is_a_subject(monkeypatch):
    """This file fits THROWAWAY index codes, so rule 1's "the CEPCI and nothing else" has to be
    widened for it. See pg_support.admit_any_cost_index; the rule is owned by
    tests/test_model_subject_rules.py, which runs with it in force."""
    from tests.pg_support import admit_any_cost_index
    admit_any_cost_index(monkeypatch)

# The POLICY tests run on LBW, the reduced model, and that is deliberate: GABILLON2F's ten
# endpoints are PROPOSED in the live database, and a test that moved them out of the way to get a
# clean baseline would be editing somebody's decision to make an assertion convenient. LBW has no
# rows, so these tests own the whole set. One test below reads GABILLON2F's real state and
# asserts nothing has approved it.
MODEL = "LBW"
LIVE_MODEL = "GABILLON2F"
PARAMS = cat.CALIBRATION_MODELS[MODEL][1]
PROBE = "ZZ_TEST_BOUNDS_INDEX"
SHA = "b" * 64


@pytest.fixture
def pg():
    requires_pg()
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


def _unit(key):
    return "fraction/yr" if cat.family_of(key) == "RATE_PER_YEAR" else "-"


def _put(conn, param, side, value, state="approved", by="TEST_APPROVER"):
    key = cat.index_bound_key(MODEL, param, side)
    conn.execute(
        "INSERT INTO reference_parameter (ref_id, parameter_key, pathway, region, value_low, "
        "value_base, value_high, unit, source_class, source_name, retrieved_at, valid_from, "
        "state, proposed_by, proposed_at, approved_by, approved_at) "
        "VALUES (gen_random_uuid(), ?, 'ANY', 'ANY', ?, ?, ?, ?, 'gex_assumption', 'TEST', "
        "'2026-12-06', '2026-12-06', ?, 'TEST_PROPOSER', now(), ?, now())",
        (key, value, value, value, _unit(key), state, by if state == "approved" else None))
    return key


def test_the_live_model_s_endpoints_are_proposed_and_nothing_has_approved_them(pg):
    """The state on 6 Dec 2026: the whole set proposed by a script, awaiting a person. No script
    approves, so if this ever reads APPROVED, somebody clicked — or something did it that
    should not have."""
    pol = ib.bounds_policy(pg, LIVE_MODEL)
    expected = 2 * len(cat.CALIBRATION_MODELS[LIVE_MODEL][1])
    if pol["state"] == "AWAITING_APPROVAL":
        assert len(pol["proposed"]) == expected
        assert pol["approved"] == []
    else:
        # A person has decided since. Then the set must be whole or the region is not used.
        assert pol["state"] in ("APPROVED", "PARTIAL", "CONFLICT"), pol["state"]
        for r in pol["approved"]:
            assert r["decided_by"], f"{r['parameter_key']} is approved by nobody"


def test_nothing_proposed_is_not_proposed(pg):
    pol = ib.bounds_policy(pg, MODEL)
    assert pol["state"] == "NOT_PROPOSED"
    assert "declared defaults apply" in pol["message"]
    assert ib.bounds_for_engine(pg, MODEL)[1] == "ENGINE_DEFAULT"


def test_a_partial_set_is_not_used_and_says_which_are_missing(pg):
    _put(pg, "ALPHA", "min", 0.05)
    _put(pg, "ALPHA", "max", 5.0)
    pol = ib.bounds_policy(pg, MODEL)
    assert pol["state"] == "PARTIAL"
    assert "H1_min" in pol["message"] and "H2_max" in pol["message"]
    bounds, basis, _ = ib.bounds_for_engine(pg, MODEL)
    # The whole point: two approved endpoints do NOT become a region.
    assert bounds is None and basis == "ENGINE_DEFAULT"


def test_the_whole_set_approved_is_the_region_sent_to_the_engine(pg):
    values = {"ALPHA": (0.1, 4.0), "H1": (0.003, 0.4), "H2": (-0.4, 0.4)}
    for param, (lo, hi) in values.items():
        _put(pg, param, "min", lo)
        _put(pg, param, "max", hi)
    pol = ib.bounds_policy(pg, MODEL)
    assert pol["state"] == "APPROVED", pol.get("message")
    bounds, basis, _ = ib.bounds_for_engine(pg, MODEL)
    assert basis == "APPROVED"
    # The engine's own parameter names, not the registry's. A silent .lower() would send "h1".
    got = {b["parameter"]: (b["low"], b["high"]) for b in bounds}
    assert got == {ib.ENGINE_NAMES[MODEL][p]: v for p, v in values.items()}
    assert all(k in ("alpha", "H1", "H2") for k in got)


def test_two_approved_rows_under_one_key_cannot_exist(pg):
    """The DATABASE refuses it (`uq_refparam_one_approved`), which is why the policy's CONFLICT
    branch is defence and not a state anybody will see for this family.

    Measured here rather than assumed: the window's CONFLICT is two DIFFERENT keys (nominal
    against real) and that constraint does not touch it, so the two families are not alike and
    the difference is worth pinning.
    """
    _put(pg, "ALPHA", "min", 0.05)
    with pytest.raises(psycopg2.errors.UniqueViolation):
        _put(pg, "ALPHA", "min", 0.20)


def test_the_conflict_branch_still_refuses_to_pick_if_it_is_ever_reached(pg):
    """Unreachable through the database today. Kept because a future migration touching that
    unique constraint must not silently turn two regions into a chosen one."""
    pol = ib.bounds_policy.__wrapped__ if hasattr(ib.bounds_policy, "__wrapped__") \
        else ib.bounds_policy
    rows = [{"parameter": "ALPHA", "side": "min", "state": "approved", "value": 0.05,
             "parameter_key": "index_bound_LBW_ALPHA_min", "decided_by": "A"},
            {"parameter": "ALPHA", "side": "min", "state": "approved", "value": 0.20,
             "parameter_key": "index_bound_LBW_ALPHA_min", "decided_by": "B"}]

    class _Conn:
        def execute(self, *_a, **_k):
            return self

        def fetchall(self):
            return []

    import unittest.mock as mock
    with mock.patch.object(ib, "_rows", return_value=rows):
        out = pol(_Conn(), MODEL)
    assert out["state"] == "CONFLICT"
    assert "ALPHA_min" in out["message"]


def test_an_inverted_approved_pair_raises_rather_than_being_sent(pg):
    """An interval cannot be empty. If one ever gets approved anyway, the read path refuses: the
    engine would reject it, and a 422 from a pricing call is a worse place to find out."""
    for param in PARAMS:
        lo, hi = (5.0, 0.05) if param == "ALPHA" else (-0.9, 0.9)
        _put(pg, param, "min", lo)
        _put(pg, param, "max", hi)
    with pytest.raises(ib.BoundsError, match="not an interval"):
        ib.bounds_for_engine(pg, MODEL)


def test_a_model_the_catalogue_does_not_declare_is_a_404(pg):
    with pytest.raises(ib.BoundsError) as exc:
        ib.bounds_policy(pg, "NOT_A_MODEL")
    assert exc.value.status == 404


def test_a_sibling_model_code_is_not_this_model_s_policy(pg):
    """`LIKE 'index_bound_GABILLON2F%'` would also match a model whose code began with this
    one's. The parse decides, and it only admits declared codes."""
    conn = pg
    for param in PARAMS:
        _put(conn, param, "min", 0.01)
        _put(conn, param, "max", 9.0)
    # a well-formed key for another (undeclared) model, inserted directly
    conn.execute(
        "INSERT INTO reference_parameter (ref_id, parameter_key, pathway, region, value_base, "
        "unit, source_class, source_name, retrieved_at, valid_from, state, proposed_by, "
        "proposed_at, approved_by, approved_at) VALUES (gen_random_uuid(), "
        "'index_bound_LBW_EU_ALPHA_min', 'ANY', 'ANY', 0.5, '-', 'gex_assumption', 'TEST', "
        "'2026-12-06', '2026-12-06', 'approved', 'TEST', now(), 'TEST', now())")
    pol = ib.bounds_policy(conn, MODEL)
    assert pol["state"] == "APPROVED"
    assert all(r["parameter_key"].startswith(f"index_bound_{MODEL}_") for r in pol["approved"])
    assert not any("EU" in r["parameter_key"] for r in pol["approved"])


# ── what a calibration records (141) ────────────────────────────────────────────────────────────

def _response(supplied: bool | None = None) -> dict:
    cal = {"observations": 21, "loglik": 1.5, "params": {"kappa": 1.0},
           "standard_errors": {"kappa": 0.1}, "parameters_on_a_bound": [],
           "bounds": {"kappa": [0.05, 5.0]}, "fixed": {"lambda_S": 0.0},
           "series_sha256": SHA, "method": "TEST ML", "engine_version": "test"}
    if supplied is not None:
        cal["bounds_supplied_by_caller"] = supplied
    return {"model": "TEST", "calibration": cal, "forward": []}


def _register(conn):
    conn.execute(
        "INSERT INTO cost_index (index_code, label, publisher, licence, basis, region, frequency, "
        "proposed_by) VALUES (?, 'TEST', 'TEST', 'TEST', '2020 = 100', 'EU', 'ANNUAL', 'TEST') "
        "ON CONFLICT (index_code) DO NOTHING", (PROBE,))
    for i, year in enumerate(range(2000, 2021)):
        conn.execute(
            "INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
            "recorded_by) VALUES (?, ?, ?, 'PUBLISHED', 'TEST', 'TEST') ON CONFLICT DO NOTHING",
            (PROBE, str(year), 100.0 + i))


def _record(conn, **over):
    kw = dict(index_code=PROBE, response=_response(), window_first="2000", window_last="2020",
              produced_keys=[f"index_forward_{PROBE}_2026"], horizon_years=5, last_observed=120.0,
              actor="TEST")
    kw.update(over)
    return ical.record(conn, **kw)


def test_a_calibration_may_record_no_basis_at_all(pg):
    """Every row on record before today is in that position and must not be relabelled: NULL
    reads "not recorded", never "the engine's defaults were chosen"."""
    _register(pg)
    cid = _record(pg)["calibration_id"]
    row = ical.get(pg, cid)
    assert row["bounds_basis"] is None
    assert row["bounds_used"] is None
    # ... and the endpoints are still recoverable from the fit itself
    assert row["bounds"] == {"kappa": [0.05, 5.0]}


def test_the_region_is_stored_when_the_basis_is(pg):
    _register(pg)
    cid = _record(pg, response=_response(supplied=True), bounds_basis="APPROVED")["calibration_id"]
    row = ical.get(pg, cid)
    assert row["bounds_basis"] == "APPROVED"
    assert row["bounds_used"] == {"kappa": [0.05, 5.0]}      # jsonb, read back as a dict


def test_an_unknown_basis_is_refused(pg):
    _register(pg)
    with pytest.raises(ical.CalibrationError, match="APPROVED or ENGINE_DEFAULT"):
        _record(pg, bounds_basis="MAYBE")


def test_an_approved_basis_the_engine_never_received_is_refused(pg):
    """The engine states a FACT (it received no bounds); the platform states the governance
    claim. A fit made in the engine's own region must not be recorded as approved."""
    _register(pg)
    with pytest.raises(ical.CalibrationError, match="received no bounds"):
        _record(pg, response=_response(supplied=False), bounds_basis="APPROVED")


def test_a_default_basis_against_a_caller_s_own_bounds_is_refused(pg):
    _register(pg)
    with pytest.raises(ical.CalibrationError, match="record what was actually applied"):
        _record(pg, response=_response(supplied=True), bounds_basis="ENGINE_DEFAULT")


def test_an_engine_that_says_nothing_about_bounds_is_taken_at_its_word(pg):
    """An older engine does not report the field. That is not a contradiction, and refusing it
    would make this column impossible to populate during a rolling deploy."""
    _register(pg)
    cid = _record(pg, bounds_basis="ENGINE_DEFAULT")["calibration_id"]
    assert ical.get(pg, cid)["bounds_basis"] == "ENGINE_DEFAULT"


def test_the_database_refuses_a_basis_with_no_region_recorded(pg):
    """141's CHECK, not the module's: a governance claim with nothing behind it is refused
    however it is written."""
    _register(pg)
    with pytest.raises(psycopg2.errors.CheckViolation):
        pg.execute(
            "INSERT INTO index_calibration (index_code, window_first, window_last, observations, "
            "series_sha256, model, method, loglik, params, standard_errors, on_a_bound, bounds, "
            "fixed, horizon_years, produced_keys, forward, engine, recorded_by, bounds_basis) "
            "VALUES (?, '2000', '2020', 21, ?, 'TEST', 'TEST', 1.0, '{}', '{}', '[]', '{}', '{}', "
            "5, ?, '[]', 'test', 'TEST', 'APPROVED')",
            (PROBE, SHA, json.dumps([f"index_forward_{PROBE}_2026"])))


def test_an_engine_name_missing_from_the_mapping_is_refused_not_guessed(pg, monkeypatch):
    """A model declared in the catalogue with no engine parameter name cannot be sent. Guessing
    by case would rename a parameter the day an engine used another convention."""
    for param in PARAMS:
        _put(pg, param, "min", 0.01)
        _put(pg, param, "max", 9.0)
    monkeypatch.setitem(ib.ENGINE_NAMES, MODEL, {"ALPHA": "alpha"})
    with pytest.raises(ib.BoundsError, match="no engine parameter name"):
        ib.bounds_for_engine(pg, MODEL)
