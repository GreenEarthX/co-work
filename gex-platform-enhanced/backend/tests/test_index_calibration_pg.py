"""The calibration behind a forward is a record (R6, migration 137, 4 Dec 2026).

What these pin, in order:

  * the DATABASE's rules — append-only, the series hash's shape, the ten-point
    floor, one row per (index, series, horizon), and the guard that refuses a
    window claiming more points than the record holds;
  * `app/core/index_calibration.py`'s refusals — a calibration that cannot state
    what it was fitted on is not recorded at all, rather than recorded with a
    default substituted for the missing field;
  * the two links between a calibration and the rows it produced, and which one
    answered (`found_by`).

Everything runs on one shim connection inside a transaction that is always ROLLED
BACK, so the dev database is not written. Nothing here calls the PF engine: the
engine's answer is a fixture, because what is under test is the record, not the fit.
"""
from __future__ import annotations

import json

import psycopg2
import pytest

from app.core import index_calibration as ical
from pg_support import requires_pg


@pytest.fixture(autouse=True)
def _any_cost_index_is_a_subject(monkeypatch):
    """This file fits THROWAWAY index codes, so rule 1's "the CEPCI and nothing else" has to be
    widened for it. See pg_support.admit_any_cost_index; the rule is owned by
    tests/test_model_subject_rules.py, which runs with it in force."""
    from tests.pg_support import admit_any_cost_index
    admit_any_cost_index(monkeypatch)

PROBE = "ZZ_TEST_CAL_INDEX"
KEYS = ["index_forward_ZZ_TEST_CAL_INDEX_2026", "index_forward_ZZ_TEST_CAL_INDEX_2027"]
SHA = "a" * 64


@pytest.fixture
def pg():
    """One shim connection as PLATFORM_ADMIN, always rolled back."""
    requires_pg()
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


def _register(conn, code=PROBE, frequency="ANNUAL"):
    conn.execute(
        "INSERT INTO cost_index (index_code, label, publisher, licence, basis, region, frequency, "
        "proposed_by) VALUES (?, 'TEST index', 'TEST publisher', 'TEST licence', '2020 = 100', "
        "'EU', ?, 'TEST') ON CONFLICT (index_code) DO NOTHING", (code, frequency))
    return code


def _history(conn, code, first=2000, last=2020, kind="PUBLISHED"):
    """Annual observations, so the guard has something to count.

    A DERIVED level must say how it was derived -- migration 136's rule, not this
    test's -- so the note is not decoration.
    """
    note = "TEST: derived from a stated rate of change" if kind == "DERIVED" else None
    for y in range(first, last + 1):
        conn.execute(
            "INSERT INTO cost_index_observation (index_code, period, value, kind, source, note, "
            "recorded_by) VALUES (?, ?, ?, ?, 'TEST', ?, 'TEST')",
            (code, str(y), 100.0 + (y - first), kind, note))
    return last - first + 1


def _engine_answer(**over) -> dict:
    """The shape `POST /pf/index/forward` returns. Overridable field by field."""
    cal = {
        "observations": 21, "method": "Kalman ML (exact Van Loan)", "loglik": -42.5,
        "params": {"kappa": 1.92, "sigma_S": 0.002, "sigma_L": 0.063, "rho": -0.30,
                   "mu_L": 0.0357},
        "standard_errors": {"kappa": 0.713, "sigma_S": None, "sigma_L": 0.011, "rho": 108.15,
                            "mu_L": 0.0080},
        "parameters_on_a_bound": ["sigma_S"],
        "bounds": {"kappa": [0.01, 10.0], "sigma_S": [0.002, 2.0]},
        "fixed": {"lambda_S": 0.0},
        "observed_log_growth_per_year": 0.0334,
        "filtered_long_term_level": 822.0,
        "series_sha256": SHA,
        "engine_version": "pf_engine 0.0.0-test",
    }
    cal.update(over.pop("calibration", {}))
    out = {"model": "Gabillon two-factor", "calibration": cal,
           "forward": [{"year": 2026, "p05": 1.0, "expected": 2.0, "p95": 3.0}]}
    out.update(over)
    return out


def _record(conn, **over):
    kw = dict(index_code=PROBE, response=_engine_answer(), window_first="2000",
              window_last="2020", produced_keys=KEYS, horizon_years=2, last_observed=120.0,
              actor="TEST", standing="BASIS")
    kw.update(over)
    return ical.record(conn, **kw)


# ── the database's rules ──────────────────────────────────────────────────────

def test_gex_app_may_read_and_append_a_calibration_and_nothing_else(pg):
    """An UPDATE grant here would make a recorded computation editable."""
    held = {r["privilege_type"] for r in pg.execute(
        "SELECT privilege_type FROM information_schema.role_table_grants "
        "WHERE grantee = 'gex_app' AND table_name = 'index_calibration'").fetchall()}
    assert held == {"SELECT", "INSERT"}, f"gex_app holds {sorted(held)}"


def test_the_table_forces_row_level_security(pg):
    row = pg.execute("SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                     "WHERE relname = 'index_calibration'").fetchall()[0]
    assert row["relrowsecurity"] and row["relforcerowsecurity"]


@pytest.mark.parametrize("sql", [
    "UPDATE index_calibration SET loglik = 0 WHERE calibration_id = %s",
    "DELETE FROM index_calibration WHERE calibration_id = %s",
])
def test_the_runtime_role_cannot_edit_or_remove_a_calibration(pg, sql):
    """The grant refuses before the trigger is reached, which is the stronger of the
    two layers: `gex_app` holds no UPDATE or DELETE here at all."""
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    cal_id = _record(conn)["calibration_id"]
    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        conn.execute(sql.replace("%s", "?"), (cal_id,))


@pytest.mark.parametrize("sql", [
    "UPDATE index_calibration SET loglik = 0 WHERE calibration_id = %s",
    "DELETE FROM index_calibration WHERE calibration_id = %s",
])
def test_not_even_the_owner_can_edit_or_remove_a_calibration(sql):
    """The trigger is the layer that holds when the privilege does not.

    A calibration is a historical fact about what was computed on a day from a stated
    input; a correction is a new run. Tampering is attempted as the superuser --
    `gex_user`, which DOES hold the privilege -- and rolled back, so the dev database
    is not written either way.
    """
    requires_pg()
    from pg_support import pg_bypassrls_connect
    raw = pg_bypassrls_connect()
    if raw is None:
        pytest.skip("ALEMBIC_DATABASE_URL is not exported")
    try:
        cur = raw.cursor()
        cur.execute("SET app.current_company_id = 'PLATFORM_ADMIN'")
        cur.execute("SELECT calibration_id FROM index_calibration LIMIT 1")
        row = cur.fetchone()
        if row is None:
            pytest.skip("no calibration on record to attempt")
        with pytest.raises(psycopg2.errors.RaiseException):
            cur.execute(sql, (row[0],))
    finally:
        raw.rollback()                       # nothing attempted here survives
        raw.close()


def test_the_same_series_and_horizon_is_one_calibration_not_two(pg):
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    _record(conn)
    with pytest.raises(psycopg2.errors.UniqueViolation):
        _record(conn)


def test_the_same_series_at_another_horizon_is_a_different_calibration(pg):
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    _record(conn, horizon_years=2)
    _record(conn, horizon_years=5)           # a different question of the same fit
    assert len(ical.for_index(conn, PROBE)) == 2


@pytest.mark.parametrize("field,value,error", [
    ("series_sha256", "not-a-hash", psycopg2.errors.CheckViolation),
    ("observations", 9, psycopg2.errors.CheckViolation),
])
def test_the_record_refuses_a_calibration_it_cannot_identify(pg, field, value, error):
    """Nine points cannot identify this model, and a series nobody can hash is not a series."""
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    with pytest.raises(error):
        _record(conn, response=_engine_answer(calibration={field: value}))


def test_a_window_that_runs_backwards_is_refused(pg):
    """Refused by the guard, which fires first: a backwards window holds no points at
    all, so it cannot hold the ten the model needs. The ordering CHECK behind it is the
    backstop for a window the guard would otherwise wave through, which is why both exist.
    """
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    with pytest.raises((psycopg2.errors.RaiseException, psycopg2.errors.CheckViolation)):
        _record(conn, window_first="2020", window_last="2000")


def test_a_horizon_beyond_the_engines_own_limit_is_refused(pg):
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    with pytest.raises(psycopg2.errors.CheckViolation):
        _record(conn, horizon_years=16)      # IndexForwardRequest allows 1..15


def test_a_window_claiming_more_points_than_the_record_holds_is_refused(pg):
    """The guard that makes the window checkable: 21 observations recorded, 30 claimed."""
    conn = pg
    _register(conn)
    _history(conn, PROBE)                    # 2000..2020 = 21
    with pytest.raises(psycopg2.errors.RaiseException) as exc:
        _record(conn, response=_engine_answer(calibration={"observations": 30}))
    assert "the record holds 21" in str(exc.value)


def test_a_derived_level_counts_toward_the_window(pg):
    """CEPCI 2025 is DERIVED and the fit legitimately uses it; the forward says so.

    The guard exists to refuse a calibration fitted on numbers nobody can find, not
    to require that every level be published.
    """
    conn = pg
    _register(conn)
    _history(conn, PROBE, 2000, 2019)        # 20 published
    _history(conn, PROBE, 2020, 2020, kind="DERIVED")
    _record(conn, response=_engine_answer(calibration={"observations": 21}))
    assert ical.for_index(conn, PROBE)[0]["observations"] == 21


def test_a_revised_observation_is_not_counted_twice(pg):
    conn = pg
    _register(conn)
    _history(conn, PROBE, 2000, 2010)        # 11
    obs = conn.execute("SELECT obs_id FROM cost_index_observation WHERE index_code = ? "
                       "AND period = '2005'", (PROBE,)).fetchall()[0]["obs_id"]
    conn.execute(
        "INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
        "revision_of, recorded_by) VALUES (?, '2005', 105.5, 'PUBLISHED', 'TEST', ?, 'TEST')",
        (PROBE, obs))
    with pytest.raises(psycopg2.errors.RaiseException):
        _record(conn, window_first="2000", window_last="2010",
                response=_engine_answer(calibration={"observations": 12}))


# ── the module's refusals ─────────────────────────────────────────────────────

@pytest.mark.parametrize("missing", ["series_sha256", "standard_errors", "loglik",
                                     "parameters_on_a_bound", "observations", "method"])
def test_a_calibration_missing_what_it_exists_to_state_is_not_recorded(pg, missing):
    """No default is substituted. A fit with no standard errors cannot answer "why
    this number?", so it is refused rather than stored looking complete."""
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    with pytest.raises(ical.CalibrationError) as exc:
        _record(conn, response=_engine_answer(calibration={missing: None}))
    assert missing in str(exc.value)


def test_a_calibration_must_name_the_keys_it_was_run_to_produce(pg):
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    with pytest.raises(ical.CalibrationError):
        _record(conn, produced_keys=[])


def test_standing_is_basis_or_sensitivity_and_nothing_else(pg):
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    with pytest.raises(ical.CalibrationError):
        _record(conn, standing="PREFERRED")


def test_the_engines_answer_is_stored_as_given(pg):
    """Round-trip, field for field: the record recomputes nothing."""
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    answer = _engine_answer()
    cal_id = _record(conn, response=answer)["calibration_id"]
    got = ical.get(conn, cal_id)
    src = answer["calibration"]
    assert got["params"] == src["params"]
    assert got["standard_errors"] == src["standard_errors"]
    assert got["on_a_bound"] == src["parameters_on_a_bound"]
    assert got["bounds"] == src["bounds"] and got["fixed"] == src["fixed"]
    assert got["loglik"] == src["loglik"] and got["series_sha256"] == src["series_sha256"]
    assert got["engine"] == src["engine_version"] and got["model"] == answer["model"]
    assert got["filtered_level"] == src["filtered_long_term_level"]
    assert got["forward"] == answer["forward"]
    assert got["produced_keys"] == sorted(KEYS)


# ── finding the calibration behind a row ─────────────────────────────────────

def test_a_citation_round_trips(pg):
    cal_id = "123e4567-e89b-12d3-a456-426614174000"
    assert ical.citation_in(ical.cite(cal_id)) == cal_id
    assert ical.citation_in("Gabillon two-factor, 1963-2025.") is None
    assert ical.citation_in(None) is None


def test_the_rows_own_citation_is_authoritative(pg):
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    first = _record(conn)["calibration_id"]
    later = _record(conn, response=_engine_answer(calibration={"series_sha256": "b" * 64}),
                    )["calibration_id"]
    assert first != later

    hit = ical.for_key(conn, KEYS[0], source_name=ical.cite(first) + " Gabillon, 2000-2020.")
    assert hit["calibration_id"] == first, "the cited run, not the newest"
    assert hit["found_by"] == "CITED"


def test_without_a_citation_the_keys_find_the_latest_basis_run(pg):
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    _record(conn)
    hit = ical.for_key(conn, KEYS[0], source_name="Gabillon two-factor, no citation.")
    assert hit["found_by"] == "PRODUCED_KEYS", "the answer says it was not the row's own citation"


def test_a_sensitivity_run_is_never_the_answer_to_a_row(pg):
    """It was run to inform the choice and is quoted beside it. A row's numbers
    never come from it, so it must not be offered as their basis."""
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    _record(conn, standing="SENSITIVITY")
    assert ical.for_key(conn, KEYS[0]) is None

    basis = _record(conn, response=_engine_answer(calibration={"series_sha256": "c" * 64}),
                    standing="BASIS")["calibration_id"]
    assert ical.for_key(conn, KEYS[0])["calibration_id"] == basis


def test_an_unknown_key_has_no_calibration(pg):
    assert ical.for_key(pg, "index_forward_ZZ_NOT_A_CODE_2099") is None


def test_the_sensitivities_are_listed_apart_from_the_basis(pg):
    conn = pg
    _register(conn)
    _history(conn, PROBE)
    _record(conn, standing="BASIS")
    sens = _record(conn, window_first="2010", standing="SENSITIVITY",
                   response=_engine_answer(calibration={
                       "series_sha256": "d" * 64,
                       "observations": 11}))["calibration_id"]   # 2010..2020 holds 11
    got = ical.sensitivities(conn, PROBE)
    assert [c["calibration_id"] for c in got] == [sens]
    assert len(ical.for_index(conn, PROBE)) == 2, "for_index shows both"


# ── reading the fit ──────────────────────────────────────────────────────────

def test_a_driver_on_a_bound_or_without_a_standard_error_is_not_identified():
    """The one reading a person approving a forward most needs, and least likely to
    work out of a prose paragraph."""
    cal = _row_from(_engine_answer())
    out = ical.identified(cal)
    assert out["parameters"]["sigma_S"]["on_a_bound"] is True
    assert out["parameters"]["sigma_S"]["identified"] is False
    assert out["parameters"]["kappa"]["identified"] is True
    # sigma_S is not a forward driver, so this fit still identifies all three
    assert out["drivers_unidentified"] == [] and out["all_drivers_identified"] is True


def test_a_fit_whose_forward_driver_sits_on_a_bound_says_so():
    """The 1990-2024 fit's shape: sigma_L pinned, so the band it gives is not a band."""
    cal = _row_from(_engine_answer(calibration={
        "parameters_on_a_bound": ["sigma_S", "sigma_L"],
        "standard_errors": {"kappa": None, "sigma_S": None, "sigma_L": None, "rho": None,
                            "mu_L": 0.008}}))
    out = ical.identified(cal)
    assert out["drivers_unidentified"] == ["kappa", "sigma_L"]
    assert out["all_drivers_identified"] is False
    assert "not a band" in out["note"]


def _row_from(answer: dict) -> dict:
    """The stored shape, from an engine answer, without touching the database."""
    cal = answer["calibration"]
    return {"params": cal["params"], "standard_errors": cal["standard_errors"],
            "on_a_bound": cal["parameters_on_a_bound"]}


# ── migration 140: which band the rows carry, and the envelope behind it (6 Dec 2026) ─────────

def _with_envelope(**over) -> dict:
    """`/pf/index/forward` answering with `parameter_envelope: true`. Figures are the real ones
    measured on the CEPCI record, so the fixture reads like what it stands for."""
    out = _engine_answer(**over)
    out["forward_parameter_envelope"] = {
        "basis": "PARAMETER_ENVELOPE",
        "region": "one-parameter profile likelihood, chi2(1) at 95%",
        "candidates_tested": 59, "candidates_admitted": 46,
        "edges_on_declared_bounds": ["kappa", "mu_L", "rho"],
        "reading": "the width is set by the DECLARED BOUNDS, not by the series",
        "caveat": "NOT a 95% predictive interval with the parameters integrated out",
        "forward": [{"year": 2026, "expected": 2.0, "p05": 1.0, "p95": 3.0,
                     "p05_envelope": 0.8, "p95_envelope": 3.4,
                     "expected_low": 1.9, "expected_high": 2.1,
                     "p05_set_by": {"parameter": "sigma_L", "value": 0.4636,
                                    "on_a_bound": ["kappa", "rho", "mu_L"]},
                     "p95_set_by": {"parameter": "mu_L", "value": 0.15,
                                    "on_a_bound": ["kappa", "rho", "mu_L"]},
                     "widening_low_pct": 25.0, "widening_high_pct": 13.3}],
    }
    return out


def test_a_calibration_recorded_before_the_envelope_existed_keeps_a_null_band_basis(pg):
    """NULL means the question was never put.

    Every calibration on record predates 6 Dec 2026, and a DEFAULT of 'CONDITIONAL' would assert
    that someone chose that band when nobody was offered the choice. 140 adds no default for
    exactly this reason.
    """
    _register(pg)
    _history(pg, PROBE)
    cal = ical.get(pg, _record(pg)["calibration_id"])
    assert cal["band_basis"] is None
    assert cal["forward_envelope"] is None


def test_an_envelope_band_cannot_be_claimed_without_the_envelope(pg):
    """The refusal that keeps `value_high` checkable.

    `funding.index_exposure` prices construction at a forward row's high value. A row carrying the
    widened band with no envelope on record is a capital figure the approver cannot verify.
    """
    with pytest.raises(ical.CalibrationError) as exc:
        _record(pg, band_basis="PARAMETER_ENVELOPE")
    assert "returned none" in str(exc.value)


def test_an_unknown_band_basis_is_refused(pg):
    with pytest.raises(ical.CalibrationError):
        _record(pg, band_basis="WIDE")


def test_the_envelope_is_stored_as_jsonb_and_read_back_as_a_dict(pg):
    """`_plain` stringifies anything it cannot read as a number, so a dict that bypasses the jsonb
    column comes back as a Python repr no screen can parse (the same trap 137's columns hit)."""
    _register(pg)
    _history(pg, PROBE)
    cal_id = _record(pg, response=_with_envelope(),
                     band_basis="PARAMETER_ENVELOPE")["calibration_id"]
    cal = ical.get(pg, cal_id)
    assert cal["band_basis"] == "PARAMETER_ENVELOPE"
    env = cal["forward_envelope"]
    assert isinstance(env, dict), f"stored as {type(env).__name__}, not jsonb"
    assert env["forward"][0]["p95_envelope"] == 3.4
    assert env["edges_on_declared_bounds"] == ["kappa", "mu_L", "rho"]
    assert env["forward"][0]["p05_set_by"]["on_a_bound"] == ["kappa", "rho", "mu_L"]


def test_the_envelope_is_kept_even_when_the_rows_carry_the_conditional_band(pg):
    """Computing the envelope and proposing from the conditional band is a legitimate combination,
    and the evidence is worth keeping either way. `band_basis` states the choice; the envelope's
    presence does not."""
    _register(pg)
    _history(pg, PROBE)
    cal = ical.get(pg, _record(pg, response=_with_envelope(),
                               band_basis="CONDITIONAL")["calibration_id"])
    assert cal["band_basis"] == "CONDITIONAL"
    assert cal["forward_envelope"] is not None


def test_the_database_itself_refuses_an_envelope_band_with_no_envelope(pg):
    """Not only the module: 140's CHECK, so a writer that bypasses `record` is refused too."""
    _register(pg)
    _history(pg, PROBE)
    with pytest.raises(psycopg2.errors.CheckViolation):
        pg.execute(
            "INSERT INTO index_calibration (index_code, window_first, window_last, observations, "
            "series_sha256, model, method, loglik, params, standard_errors, on_a_bound, bounds, "
            "fixed, engine, horizon_years, produced_keys, forward, recorded_by, standing, "
            "band_basis) "
            "VALUES (?, '2000', '2020', 21, ?, 'm', 'ml', -1.0, '{}', '{}', '[]', '{}', '{}', "
            "'test', 2, ?, '[]', 'TEST', 'BASIS', 'PARAMETER_ENVELOPE')",
            (PROBE, SHA, json.dumps(KEYS)))


def test_an_envelope_arriving_as_a_json_string_is_decoded_on_read():
    """No database: a unit test of the reader.

    psycopg2 decodes a jsonb column itself, so `_row`'s decode of `forward_envelope` never fires
    on the live path and removing it is invisible there. It still matters, for the same reason the
    sibling columns are in that list: a store or shim that hands back the raw text would otherwise
    leak a JSON string to a caller expecting a dict. Tested where it can be tested.
    """
    got = ical._row({"forward_envelope": '{"basis": "PARAMETER_ENVELOPE", "forward": []}'})
    assert got["forward_envelope"]["basis"] == "PARAMETER_ENVELOPE"
