"""The estimation window and its terms, as a decision on record (R4, migration 138, 4 Dec 2026).

What these pin, in order:

  * `reference_registry._check_index_window` — a window may only name registered indices, at one
    frequency, starting in a year both series actually hold, and leaving the engine enough points;
  * migration 138's constraints — a REAL calibration names its deflator and the hash of the
    divisor, a NOMINAL one names neither, and no index is its own deflator;
  * `index_calibration.window_policy` — the four states, and that it NEVER picks between two
    approved rows;
  * `require_window` — the refusal a script relies on, so no script chooses a window itself.

Everything runs on one shim connection inside a transaction that is always ROLLED BACK, so the
dev database is not written.
"""
from __future__ import annotations

import psycopg2
import pytest

from app.core import index_calibration as ical
from app.core import reference_registry as reg
from app.core.reference_catalog import index_window_key
from pg_support import requires_pg


@pytest.fixture(autouse=True)
def _any_cost_index_is_a_subject(monkeypatch):
    """This file fits THROWAWAY index codes, so rule 1's "the CEPCI and nothing else" has to be
    widened for it. See pg_support.admit_any_cost_index; the rule is owned by
    tests/test_model_subject_rules.py, which runs with it in force."""
    from tests.pg_support import admit_any_cost_index
    admit_any_cost_index(monkeypatch)

IX = "ZZ_TEST_WIN_INDEX"
DEF = "ZZ_TEST_WIN_DEFLATOR"
SHA = "b" * 64
DSHA = "c" * 64
KEYS = ["index_forward_ZZ_TEST_WIN_INDEX_2026"]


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


def _register(conn, code, frequency="ANNUAL"):
    conn.execute(
        "INSERT INTO cost_index (index_code, label, publisher, licence, basis, region, frequency, "
        "proposed_by) VALUES (?, 'TEST index', 'TEST publisher', 'TEST licence', '2020 = 100', "
        "'US', ?, 'TEST') ON CONFLICT (index_code) DO NOTHING", (code, frequency))
    return code


def _history(conn, code, first=1990, last=2025, period=str):
    for y in range(first, last + 1):
        conn.execute(
            "INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
            "recorded_by) VALUES (?, ?, ?, 'PUBLISHED', 'TEST', 'TEST')",
            (code, period(y), 100.0 + (y - first)))


def _window(conn, *, deflator=None, base=1990, low=None, high=None, state="proposed",
            actor="TEST_WINDOW"):
    """Write a window row directly in the state wanted.

    `propose` for a NOMINAL row, so the checks under test actually run; a plain UPDATE for the
    approved ones, because approving goes through a version and a person, which is not what
    these tests are about.

    A REAL row is INSERTED, because since 8 Dec 2026 one cannot be proposed at all
    (`reference_catalog.PRICING_TERMS`). That is not a way round the guard -- it is the state
    these tests are about. Three real-deflated rows were approved on 4 Dec and are still in
    force on the live registry, and `window_policy` has to keep reporting them or nothing drives
    their withdrawal. `test_window_terms_guard.py` pins that a new one is refused.
    """
    key = index_window_key(IX, deflator)
    if deflator is not None:
        return key, _insert_window_row(conn, key, base, low, high, state, actor)
    row = reg.propose(conn, {
        "parameter_key": key, "pathway": "ANY", "region": "ANY",
        "value_low": float(low if low is not None else base),
        "value_base": float(base),
        "value_high": float(high if high is not None else base),
        "unit": "-", "source_class": "gex_assumption",
        "source_name": "TEST window", "note": "TEST"}, actor=actor)
    if state == "approved":
        conn.execute("UPDATE reference_parameter SET state = 'approved', approved_by = ?, "
                     "approved_at = now() WHERE ref_id = ?", ("A PERSON", row["ref_id"]))
    return key, row["ref_id"]


def _insert_window_row(conn, key, base, low, high, state, actor):
    """A row as it EXISTS, bypassing propose. Only used for REAL windows -- see `_window`."""
    import uuid
    from datetime import date

    ref_id, today = str(uuid.uuid4()), date.today().isoformat()
    approved = state == "approved"
    conn.execute(
        "INSERT INTO reference_parameter (ref_id, parameter_key, pathway, region, value_low, "
        "value_base, value_high, unit, source_class, source_name, note, retrieved_at, "
        "valid_from, state, proposed_by, proposed_at, approved_by, approved_at) VALUES "
        "(?, ?, 'ANY', 'ANY', ?, ?, ?, '-', 'gex_assumption', 'TEST window', 'TEST', ?, ?, ?, "
        "?, now(), ?, ?)",
        (ref_id, key, float(low if low is not None else base), float(base),
         float(high if high is not None else base), today, today, state, actor,
         "A PERSON" if approved else None, today if approved else None))
    return ref_id


# ── what a window row may say ────────────────────────────────────────────────

def test_a_window_may_only_name_a_registered_index(pg):
    with pytest.raises(reg.RegistryError) as e:
        reg.propose(pg, {"parameter_key": "index_window_ZZ_TEST_NO_SUCH_INDEX",
                         "pathway": "ANY", "region": "ANY", "value_base": 1990.0, "unit": "-",
                         "source_class": "gex_assumption", "source_name": "TEST"}, actor="TEST")
    assert "no cost index" in str(e.value)


@pytest.fixture
def real_terms_admitted(monkeypatch):
    """Widen PRICING_TERMS for the duration of one test.

    The three checks below guard a REAL window, which since 8 Dec 2026 cannot be proposed at all,
    so they are no longer reachable on the ordinary path. They are KEPT in `_check_index_window`
    for the day somebody builds the inflation view and widens the rule -- and a check nobody
    exercises is a check that has stopped working without telling anyone. These tests reach them
    the only honest way: by widening the rule.
    """
    import app.core.reference_catalog as cat
    monkeypatch.setattr(cat, "PRICING_TERMS", ("NOMINAL", "REAL"))


def test_a_real_window_may_only_name_a_registered_deflator(pg, real_terms_admitted):
    _register(pg, IX)
    _history(pg, IX)
    with pytest.raises(reg.RegistryError) as e:
        reg.propose(pg, {"parameter_key": index_window_key(IX, "ZZ_TEST_NO_SUCH_DEFLATOR"),
                         "pathway": "ANY", "region": "ANY", "value_base": 1990.0, "unit": "-",
                         "source_class": "gex_assumption", "source_name": "TEST"}, actor="TEST")
    assert "nothing deflates" in str(e.value)


def test_a_real_window_is_refused_whatever_else_is_wrong_with_it(pg):
    """With the rule as it stands, the terms are the refusal -- and they are the FIRST one, so
    an unregistered deflator does not even get looked up."""
    _register(pg, IX)
    _history(pg, IX)
    with pytest.raises(reg.RegistryError) as e:
        reg.propose(pg, {"parameter_key": index_window_key(IX, "ZZ_TEST_NO_SUCH_DEFLATOR"),
                         "pathway": "ANY", "region": "ANY", "value_base": 1990.0, "unit": "-",
                         "source_class": "gex_assumption", "source_name": "TEST"}, actor="TEST")
    assert "constant money" in str(e.value)
    assert "nothing deflates" not in str(e.value)


def test_an_index_is_not_its_own_deflator(pg):
    """Still reachable with the rule as it stands: this check is taken BEFORE the terms, because
    `index_window_X_real_X` is a malformed key rather than a study in other terms."""
    _register(pg, IX)
    _history(pg, IX)
    with pytest.raises(reg.RegistryError) as e:
        reg.propose(pg, {"parameter_key": index_window_key(IX, IX), "pathway": "ANY",
                         "region": "ANY", "value_base": 1990.0, "unit": "-",
                         "source_class": "gex_assumption", "source_name": "TEST"}, actor="TEST")
    assert "its own deflator" in str(e.value)


def test_a_real_window_needs_both_series_at_one_frequency(pg, real_terms_admitted):
    """Deflating an annual index by a monthly one needs a collapse rule nobody has stated, and
    `cost_index.annual_series` refuses to guess one. So this must not be proposable."""
    _register(pg, IX)
    _history(pg, IX)
    _register(pg, DEF, frequency="MONTHLY")
    _history(pg, DEF, first=1990, last=2025, period=lambda y: f"{y}-06")
    with pytest.raises(reg.RegistryError) as e:
        reg.propose(pg, {"parameter_key": index_window_key(IX, DEF), "pathway": "ANY",
                         "region": "ANY", "value_base": 1990.0, "unit": "-",
                         "source_class": "gex_assumption", "source_name": "TEST"}, actor="TEST")
    assert "at one frequency" in str(e.value)


def test_a_non_annual_index_has_no_window_to_approve_yet(pg):
    code = _register(pg, "ZZ_TEST_WIN_MONTHLY", frequency="MONTHLY")
    _history(pg, code, period=lambda y: f"{y}-06")
    with pytest.raises(reg.RegistryError) as e:
        reg.propose(pg, {"parameter_key": index_window_key(code), "pathway": "ANY",
                         "region": "ANY", "value_base": 1990.0, "unit": "-",
                         "source_class": "gex_assumption", "source_name": "TEST"}, actor="TEST")
    assert "annual points" in str(e.value)


def test_a_window_may_only_start_in_a_year_the_record_holds(pg):
    _register(pg, IX)
    _history(pg, IX, first=1990, last=2025)
    with pytest.raises(reg.RegistryError) as e:
        _window(pg, base=1963)
    assert "does not hold" in str(e.value)


def test_a_real_window_may_only_start_in_a_year_the_deflator_holds_too(pg, real_terms_admitted):
    """A fit cannot be reproduced over a year the divisor is missing."""
    _register(pg, IX)
    _history(pg, IX, first=1990, last=2025)
    _register(pg, DEF)
    _history(pg, DEF, first=2000, last=2025)
    with pytest.raises(reg.RegistryError) as e:
        reg.propose(pg, {"parameter_key": index_window_key(IX, DEF), "pathway": "ANY",
                         "region": "ANY", "value_base": 1990.0, "unit": "-",
                         "source_class": "gex_assumption", "source_name": "TEST"}, actor="TEST")
    assert DEF in str(e.value) and "does not hold" in str(e.value)


def test_a_window_is_a_year_not_a_fraction_of_one(pg):
    _register(pg, IX)
    _history(pg, IX)
    with pytest.raises(reg.RegistryError) as e:
        reg.propose(pg, {"parameter_key": index_window_key(IX), "pathway": "ANY",
                         "region": "ANY", "value_base": 1990.5, "unit": "-",
                         "source_class": "gex_assumption", "source_name": "TEST"}, actor="TEST")
    assert "is a YEAR" in str(e.value)


def test_a_window_that_leaves_the_engine_too_few_points_is_refused(pg):
    """The PF engine's `IndexForwardRequest` requires ten annual points. A window that leaves
    fewer cannot be fitted, so it must not reach the registry either."""
    _register(pg, IX)
    _history(pg, IX, first=1990, last=2025)
    with pytest.raises(reg.RegistryError) as e:
        _window(pg, base=2020, low=1990, high=2020)
    assert "at least 10" in str(e.value)


def test_a_well_formed_window_is_proposed_and_carries_the_range_examined(pg):
    _register(pg, IX)
    _history(pg, IX, first=1990, last=2025)
    key, ref_id = _window(pg, base=1990, low=1990, high=2010)
    row = reg.get_row(pg, ref_id)
    assert row["parameter_key"] == key and row["state"] == "proposed"
    assert (row["value_low"], row["value_base"], row["value_high"]) == (1990.0, 1990.0, 2010.0)


# ── migration 138: a calibration says which terms it was fitted in ───────────

def _answer():
    return {"model": "Gabillon two-factor", "forward": [{"year": 2026, "expected": 1.0}],
            "calibration": {
                "observations": 36, "method": "Kalman ML", "loglik": -1.0,
                "params": {"kappa": 1.0, "sigma_L": 0.05, "mu_L": 0.02},
                "standard_errors": {"kappa": 0.1, "sigma_L": 0.01, "mu_L": 0.005},
                "parameters_on_a_bound": [], "bounds": {}, "fixed": {"lambda_S": 0.0},
                "series_sha256": SHA, "engine_version": "pf_engine 0.0.0-test"}}


def _record(conn, **over):
    kw = dict(index_code=IX, response=_answer(), window_first="1990", window_last="2025",
              produced_keys=KEYS, horizon_years=5, last_observed=135.0, actor="TEST")
    kw.update(over)
    return ical.record(conn, **kw)


def test_a_calibration_is_nominal_unless_it_says_otherwise(pg):
    _register(pg, IX)
    _history(pg, IX)
    cal = ical.get(pg, _record(pg)["calibration_id"])
    assert cal["terms"] == "NOMINAL"
    assert cal["deflator_code"] is None and cal["deflator_sha256"] is None


def test_a_real_calibration_records_its_deflator_and_the_hash_of_the_divisor(pg):
    _register(pg, IX)
    _history(pg, IX)
    _register(pg, DEF)
    _history(pg, DEF)
    cal = ical.get(pg, _record(pg, terms="REAL", deflator_code=DEF,
                               deflator_sha256=DSHA)["calibration_id"])
    assert (cal["terms"], cal["deflator_code"], cal["deflator_sha256"]) == ("REAL", DEF, DSHA)


@pytest.mark.parametrize("kw, expect", [
    ({"terms": "REAL"}, "must name its deflator"),
    ({"terms": "REAL", "deflator_code": DEF}, "must name its deflator"),
    ({"terms": "NOMINAL", "deflator_code": DEF, "deflator_sha256": DSHA}, "has no deflator"),
    ({"terms": "real"}, "NOMINAL or REAL"),
])
def test_a_calibration_whose_terms_and_deflator_disagree_is_not_recorded(pg, kw, expect):
    """Refused by the module before the database sees it: a real fit without its divisor cannot
    be reproduced, and a nominal one carrying a divisor is a contradiction."""
    _register(pg, IX)
    _history(pg, IX)
    _register(pg, DEF)
    with pytest.raises(ical.CalibrationError) as e:
        _record(pg, **kw)
    assert expect in str(e.value)


def test_the_database_itself_refuses_the_same_contradiction(pg):
    """The module's refusal is the readable layer; this is the one that holds for any writer."""
    _register(pg, IX)
    _history(pg, IX)
    with pytest.raises(psycopg2.errors.CheckViolation):
        pg.execute(
            "INSERT INTO index_calibration (index_code, window_first, window_last, observations, "
            "series_sha256, model, method, loglik, params, standard_errors, on_a_bound, bounds, "
            "fixed, engine, horizon_years, produced_keys, forward, recorded_by, terms) "
            "VALUES (?, '1990', '2025', 36, ?, 'm', 'ml', -1, '{}', '{}', '[]', '{}', '{}', "
            "'e', 5, '[]', '[]', 'TEST', 'REAL')", (IX, SHA))


def test_the_same_series_at_the_same_horizon_is_one_calibration_found_not_re_recorded(pg):
    """`index_calibration_one_per_input` makes a re-run an error, which is why a script that may
    be re-run asks `find_by_input` first instead of inserting and failing."""
    _register(pg, IX)
    _history(pg, IX)
    first = _record(pg)["calibration_id"]
    found = ical.find_by_input(pg, IX, SHA, 5)
    assert found and found["calibration_id"] == first
    assert ical.find_by_input(pg, IX, SHA, 4) is None, "a different horizon is a different run"
    with pytest.raises(psycopg2.errors.UniqueViolation):
        _record(pg)


# ── the policy: reported, never guessed ──────────────────────────────────────

def test_an_index_with_no_proposal_has_no_window_and_says_so(pg):
    _register(pg, IX)
    policy = ical.window_policy(pg, IX)
    assert policy["state"] == "NOT_PROPOSED" and policy["proposed"] == []


def test_proposed_windows_are_awaiting_a_person(pg):
    _register(pg, IX)
    _history(pg, IX)
    _register(pg, DEF)
    _history(pg, DEF)
    _window(pg, base=1990)
    _window(pg, deflator=DEF, base=1990)
    policy = ical.window_policy(pg, IX)
    assert policy["state"] == "AWAITING_APPROVAL"
    assert {p["terms"] for p in policy["proposed"]} == {"NOMINAL", "REAL"}
    assert "no script does" in policy["message"]


def test_one_approved_window_is_the_decision_and_carries_its_terms(pg):
    _register(pg, IX)
    _history(pg, IX)
    _register(pg, DEF)
    _history(pg, DEF)
    _window(pg, deflator=DEF, base=1990, low=1990, high=2010, state="approved")
    policy = ical.window_policy(pg, IX)
    assert policy["state"] == "APPROVED"
    w = policy["window"]
    assert (w["terms"], w["deflator_code"], w["window_first"]) == ("REAL", DEF, 1990)
    assert w["windows_examined"] == [1990, 2010]
    assert w["decided_by"] == "A PERSON"
    assert ical.require_window(pg, IX)["window_first"] == 1990


def test_two_approved_windows_are_a_conflict_and_nothing_chooses_between_them(pg):
    """The failure this exists to prevent: an index quietly fitted one of two approved ways,
    depending on which row a reader happened to find first."""
    _register(pg, IX)
    _history(pg, IX)
    _register(pg, DEF)
    _history(pg, DEF)
    _window(pg, base=1990, state="approved")
    _window(pg, deflator=DEF, base=1990, state="approved")
    policy = ical.window_policy(pg, IX)
    assert policy["state"] == "CONFLICT"
    assert len(policy["approved"]) == 2
    assert "One index is fitted one way" in policy["message"]
    with pytest.raises(ical.WindowPolicyError):
        ical.require_window(pg, IX)


@pytest.mark.parametrize("state", ["NOT_PROPOSED", "AWAITING_APPROVAL"])
def test_require_window_refuses_anything_but_an_approved_row(pg, state):
    """What makes the governance real: a script cannot fall back to a default window."""
    _register(pg, IX)
    _history(pg, IX)
    if state == "AWAITING_APPROVAL":
        _window(pg, base=1990)
    with pytest.raises(ical.WindowPolicyError) as e:
        ical.require_window(pg, IX)
    assert IX in str(e.value)


def test_a_sibling_index_whose_code_begins_with_this_one_is_not_read_as_its_window(pg):
    """The query is a prefix LIKE, so the parse is what decides. Without it, approving
    `index_window_ZZ_TEST_WIN_INDEX_TWO` would silently become this index's policy."""
    _register(pg, IX)
    _history(pg, IX)
    sibling = _register(pg, f"{IX}_TWO")
    _history(pg, sibling)
    reg.propose(pg, {"parameter_key": index_window_key(sibling), "pathway": "ANY",
                     "region": "ANY", "value_base": 1990.0, "value_low": 1990.0,
                     "value_high": 1990.0, "unit": "-", "source_class": "gex_assumption",
                     "source_name": "TEST sibling"}, actor="TEST_WINDOW")
    assert ical.window_policy(pg, IX)["state"] == "NOT_PROPOSED"
    assert ical.window_policy(pg, sibling)["state"] == "AWAITING_APPROVAL"
