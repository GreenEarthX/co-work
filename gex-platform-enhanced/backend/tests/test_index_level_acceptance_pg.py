"""A DERIVED level a person accepts (JML, 4 Dec 2026). PostgreSQL; always rolled back.

JML accepted the CEPCI's 2025 provenance. `kind` does not move -- the publisher still has not
printed a level -- so acceptance is a separate, approvable fact, and these pin what it may and
may not say:

  * `reference_registry._check_index_level` refuses a row that restates the level, names a year
    the record does not hold, or accepts a PUBLISHED level (which needs no permission);
  * `cost_index.accepted_years` reads only APPROVED rows, and only this index's;
  * `cost_index.priced_series` sends every published level plus the accepted derived ones, with
    `kind` untouched and the approving row named.

Everything runs on one shim connection inside a transaction that is always ROLLED BACK.
"""
from __future__ import annotations

import pytest

from app.core import cost_index as ci
from app.core import reference_registry as reg
from app.core.reference_catalog import index_level_key
from pg_support import requires_pg

IX = "ZZ_TEST_LEVEL_INDEX"
OTHER = "ZZ_TEST_LEVEL_INDEX_SIBLING"       # its code BEGINS with IX's: a prefix LIKE matches it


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


def _observe(conn, code, year, value, kind="PUBLISHED", revision_of=None):
    rows = conn.execute(
        "INSERT INTO cost_index_observation (index_code, period, value, kind, source, note, "
        "revision_of, recorded_by) VALUES (?, ?, ?, ?, 'TEST', ?, ?, 'TEST') RETURNING obs_id",
        (code, str(year), value, kind, "derived in a test" if kind == "DERIVED" else None,
         revision_of)).fetchall()
    return str(rows[0]["obs_id"])


def _history(conn, code, first=2015, last=2024):
    for y in range(first, last + 1):
        _observe(conn, code, y, 100.0 + (y - first))


def _accept(conn, code, year, value, *, state="proposed", actor="TEST_ACCEPT"):
    row = reg.propose(conn, {
        "parameter_key": index_level_key(code, year), "pathway": "ANY", "region": "ANY",
        "value_low": value, "value_base": value, "value_high": value,
        "unit": "-", "source_class": "gex_assumption",
        "source_name": "TEST acceptance", "note": "TEST"}, actor=actor)
    if state == "approved":
        # Approving properly goes through a version and a person; that is not what these pin.
        conn.execute("UPDATE reference_parameter SET state = 'approved', approved_by = ?, "
                     "approved_at = now() WHERE ref_id = ?", ("A PERSON", row["ref_id"]))
    return row["ref_id"]


# ── what the registry refuses ────────────────────────────────────────────────────────────────
def test_a_derived_level_may_be_accepted_at_the_value_on_record(pg):
    _register(pg, IX)
    _history(pg, IX)
    _observe(pg, IX, 2025, 813.1, kind="DERIVED")
    ref = _accept(pg, IX, 2025, 813.1)
    assert ref


def test_a_row_that_restates_the_level_is_refused(pg):
    """The dangerous case: an "acceptance" that quietly changes the number. A restatement is an
    observation citing the one it revises, recorded by whoever can show the publication."""
    _register(pg, IX)
    _history(pg, IX)
    _observe(pg, IX, 2025, 813.1, kind="DERIVED")
    with pytest.raises(reg.RegistryError) as exc:
        _accept(pg, IX, 2025, 815.0)
    assert "cannot restate" in str(exc.value)
    assert "revision_of" in str(exc.value)


def test_accepting_a_published_level_is_refused(pg):
    """A publication does not need GEX's permission to be used, and a row implying it does would
    be a lie about where the authority sits."""
    _register(pg, IX)
    _history(pg, IX)
    _observe(pg, IX, 2025, 820.0, kind="PUBLISHED")
    with pytest.raises(reg.RegistryError) as exc:
        _accept(pg, IX, 2025, 820.0)
    assert "needs no acceptance" in str(exc.value)


def test_accepting_a_year_the_record_does_not_hold_is_refused(pg):
    _register(pg, IX)
    _history(pg, IX)
    with pytest.raises(reg.RegistryError) as exc:
        _accept(pg, IX, 2031, 900.0)
    assert "nothing to accept" in str(exc.value)


def test_accepting_a_level_of_an_unregistered_index_is_refused(pg):
    with pytest.raises(reg.RegistryError) as exc:
        _accept(pg, "ZZ_TEST_LEVEL_NOT_REGISTERED", 2025, 100.0)
    assert "no cost index" in str(exc.value)


def test_a_non_annual_index_has_no_year_to_accept(pg):
    _register(pg, IX, frequency="MONTHLY")
    _observe(pg, IX, "2025-01", 100.0, kind="DERIVED")
    with pytest.raises(reg.RegistryError) as exc:
        _accept(pg, IX, 2025, 100.0)
    assert "annual index only" in str(exc.value)


def test_the_level_compared_is_the_one_in_force_not_the_one_revised(pg):
    """A revision follows: accepting the superseded value must fail and the current one pass."""
    _register(pg, IX)
    _history(pg, IX)
    first = _observe(pg, IX, 2025, 810.0, kind="DERIVED")
    _observe(pg, IX, 2025, 813.1, kind="DERIVED", revision_of=first)
    with pytest.raises(reg.RegistryError):
        _accept(pg, IX, 2025, 810.0)
    assert _accept(pg, IX, 2025, 813.1)


# ── what the readers do with it ──────────────────────────────────────────────────────────────
def test_a_proposed_acceptance_authorises_nothing(pg):
    _register(pg, IX)
    _history(pg, IX)
    _observe(pg, IX, 2025, 813.1, kind="DERIVED")
    _accept(pg, IX, 2025, 813.1, state="proposed")
    assert ci.accepted_years(pg, IX) == {}
    years = [r["year"] for r in ci.priced_series(pg, IX, accepted=ci.accepted_years(pg, IX))]
    assert 2025 not in years, "a proposed row must not price anything"


def test_an_approved_acceptance_lets_that_year_price_and_names_the_row(pg):
    _register(pg, IX)
    _history(pg, IX)
    _observe(pg, IX, 2025, 813.1, kind="DERIVED")
    ref = _accept(pg, IX, 2025, 813.1, state="approved")
    assert ci.accepted_years(pg, IX) == {2025: ref}
    rows = {r["year"]: r for r in ci.priced_series(pg, IX, accepted=ci.accepted_years(pg, IX))}
    assert rows[2025]["value"] == 813.1
    assert rows[2025]["kind"] == "DERIVED", "acceptance must not relabel it as published"
    assert rows[2025]["accepted_ref"] == ref
    assert "accepted_ref" not in rows[2024], "a published level carries no acceptance"


def test_one_accepted_year_does_not_carry_its_neighbours(pg):
    _register(pg, IX)
    _history(pg, IX)
    _observe(pg, IX, 2025, 813.1, kind="DERIVED")
    _observe(pg, IX, 2026, 830.0, kind="DERIVED")
    _accept(pg, IX, 2025, 813.1, state="approved")
    years = [r["year"] for r in ci.priced_series(pg, IX, accepted=ci.accepted_years(pg, IX))]
    assert 2025 in years and 2026 not in years


def test_a_siblings_acceptance_is_not_this_indexs(pg):
    """`accepted_years` filters with a prefix LIKE, so the PARSE has to decide ownership: an index
    whose code begins with this one's would otherwise donate its acceptances."""
    _register(pg, IX)
    _register(pg, OTHER)
    _history(pg, IX)
    _observe(pg, OTHER, 2025, 500.0, kind="DERIVED")
    _accept(pg, OTHER, 2025, 500.0, state="approved")
    assert list(ci.accepted_years(pg, OTHER)) == [2025]
    assert ci.accepted_years(pg, IX) == {}, "IX holds no acceptance of its own"


def test_priced_series_without_acceptances_is_the_published_series(pg):
    """The answer before acceptances existed, which is also the answer when the registry cannot
    be read: every derived year withheld."""
    _register(pg, IX)
    _history(pg, IX)
    _observe(pg, IX, 2025, 813.1, kind="DERIVED")
    priced = [r["year"] for r in ci.priced_series(pg, IX)]
    published = [r["year"] for r in ci.published_series(pg, IX)]
    assert priced == published
    assert 2025 not in priced
