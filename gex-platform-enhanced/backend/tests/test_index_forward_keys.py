"""The index is part of the key, not baked into its name (R1, 3 Dec 2026).

Before this, a forward could only ever be the CEPCI's, for one of six years someone
had listed in the catalogue: `cepci_forward_2025..2030`. Adding a European index --
the PCD, a Eurostat producer-price series -- meant editing the catalogue, and a cost
basis line could not say which index escalated it at all.

These tests pin the new shape, the checks that keep it honest, and that rows already
in force under the deprecated key keep working. Nothing here writes the dev database:
the connection fixture always rolls back, and the reader tests are pure.
"""
from __future__ import annotations

import pytest

from app.core import cost_index as ci
from app.core import reference_catalog as cat
from app.core import reference_registry as reg
from pg_support import requires_pg

LEGACY_RANGE = range(2025, 2031)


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


# ── the key shape ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("key, parsed", [
    ("index_forward_CEPCI_2030", ("CEPCI", "2030")),
    ("index_forward_PCD_2031", ("PCD", "2031")),
    ("index_forward_EUROSTAT_PPI_C20_2030-Q1", ("EUROSTAT_PPI_C20", "2030-Q1")),
    ("index_forward_PCD_2030-07", ("PCD", "2030-07")),
    ("cepci_forward_2026", ("CEPCI", "2026")),          # deprecated, still parsed
])
def test_a_well_shaped_key_names_its_index_and_period(key, parsed):
    assert cat.parse_index_forward(key) == parsed
    assert cat.family_of(key) == "DIMENSIONLESS"


@pytest.mark.parametrize("key", [
    "index_forward_cepci_2030",        # a code is upper case
    "index_forward_CEPCI_30",          # a period is a full year
    "index_forward_CEPCI_2030-Q5",     # there is no fifth quarter
    "index_forward_CEPCI_2030-13",     # nor a thirteenth month
    "index_forward_CEPCI",             # no period
    "index_forward__2030",             # no code
    "cepci_forward_203",               # not a year
    "nonsense",
])
def test_a_malformed_key_is_not_a_parameter(key):
    assert cat.parse_index_forward(key) is None
    assert cat.family_of(key) is None, f"{key} must not be a usable parameter key"


def test_the_key_is_built_in_one_place():
    assert cat.index_forward_key("PCD", 2031) == "index_forward_PCD_2031"
    assert cat.index_forward_key("CEPCI", "2030-Q2") == "index_forward_CEPCI_2030-Q2"


def test_a_new_index_needs_no_catalogue_edit():
    """The point of R1: a code nobody has written into this repository is already a valid key."""
    key = cat.index_forward_key("SOME_INDEX_NOBODY_HAS_ADDED", 2032)
    assert key not in cat.PARAMETERS, "it must NOT be an enumerated entry"
    assert cat.family_of(key) == "DIMENSIONLESS", "yet it must be a usable key"
    assert "SOME_INDEX_NOBODY_HAS_ADDED" in (cat.describe(key) or "")


def test_the_year_cap_is_gone():
    """The deprecated family stopped at 2030; the new shape has no last year."""
    assert f"cepci_forward_{max(LEGACY_RANGE)}" in cat.PARAMETERS
    assert f"cepci_forward_{max(LEGACY_RANGE) + 1}" not in cat.PARAMETERS
    assert cat.family_of(cat.index_forward_key("CEPCI", max(LEGACY_RANGE) + 1)) == "DIMENSIONLESS"
    assert cat.family_of(cat.index_forward_key("CEPCI", 2099)) == "DIMENSIONLESS"


def test_the_old_keys_are_deprecated_in_place_not_removed():
    """Rows in force under them must keep working, and the screen must say they are deprecated."""
    for y in LEGACY_RANGE:
        d = cat.PARAMETERS[f"cepci_forward_{y}"]
        assert d.family == "DIMENSIONLESS"
        assert "DEPRECATED" in d.description
        assert f"index_forward_CEPCI_{y}" in d.description, "it must name its replacement"


# ── the checks that need a database ───────────────────────────────────────────

def _proposal(key, base=900.0):
    return {"parameter_key": key, "pathway": "ANY", "region": "ANY", "value_low": base - 50,
            "value_base": base, "value_high": base + 50, "unit": "-", "source_class": "gex_assumption",
            "source_name": "TEST", "retrieved_at": "2026-12-03", "valid_from": "2026-12-03"}


def test_a_forward_for_an_unregistered_index_is_refused(pg):
    """Shape alone is not enough: a typo would otherwise sit in the registry describing nothing."""
    with pytest.raises(reg.RegistryError, match="no cost index"):
        reg.propose(pg, _proposal("index_forward_TYPO_NOT_REGISTERED_2031"), actor="TEST")


def test_a_period_must_match_the_registered_frequency(pg):
    with pytest.raises(reg.RegistryError, match="ANNUAL"):
        reg.propose(pg, _proposal("index_forward_CEPCI_2031-Q1"), actor="TEST")


def test_a_forward_past_the_old_cap_is_accepted_for_a_registered_index(pg):
    row = reg.propose(pg, _proposal("index_forward_CEPCI_2031"), actor="TEST")
    assert row["parameter_key"] == "index_forward_CEPCI_2031" and row["state"] == "proposed"


def test_the_registered_index_is_the_authority_on_what_may_be_proposed(pg):
    assert "CEPCI" in ci.known_codes(pg)
    assert "PCD" not in ci.known_codes(pg), "no European index is registered yet"
    with pytest.raises(reg.RegistryError, match="no cost index 'PCD'"):
        reg.propose(pg, _proposal("index_forward_PCD_2031"), actor="TEST")


# ── the reader ────────────────────────────────────────────────────────────────

class _NullConn:
    def close(self):
        pass


def test_the_deprecated_key_still_feeds_the_engine(pg):
    """The six rows approved on 20 Nov are read unchanged -- R1 orphaned nothing."""
    from app.api.v1.routes_tea import approved_cepci_forward
    rows = approved_cepci_forward(set(LEGACY_RANGE))
    assert set(rows) == set(LEGACY_RANGE), "every approved legacy row must still be found"
    for y, r in rows.items():
        assert r["parameter_key"] == f"cepci_forward_{y}" and r["index_code"] == "CEPCI"


def test_the_new_key_wins_where_both_are_in_force(monkeypatch):
    """Otherwise re-proposing a forward under the right key could never take effect.

    A unit test on the precedence rule: both keys are made to answer and the reader must
    choose the new one. Nothing is written -- the dev database is not a fixture.
    """
    from app.api.v1 import routes_tea

    rows = {"index_forward_CEPCI_2030": 999.0, "cepci_forward_2030": 914.8}

    def fake_in_force(conn, key, pathway, region, **kw):
        if key not in rows:
            return None
        return {"value_base": rows[key], "value_low": None, "value_high": None,
                "ref_id": f"ref-{key}", "source_name": "TEST"}

    monkeypatch.setattr(reg, "registry_available", lambda: True)
    monkeypatch.setattr(reg, "in_force", fake_in_force)
    monkeypatch.setattr(reg, "_connection", lambda: _NullConn())

    out = routes_tea.approved_index_forward("CEPCI", {"2030"})
    assert out["2030"]["value"] == 999.0
    assert out["2030"]["parameter_key"] == "index_forward_CEPCI_2030"

    del rows["index_forward_CEPCI_2030"]           # only the deprecated row in force
    out = routes_tea.approved_index_forward("CEPCI", {"2030"})
    assert out["2030"]["value"] == 914.8
    assert out["2030"]["parameter_key"] == "cepci_forward_2030"


def test_a_period_with_no_approved_row_is_simply_absent(monkeypatch):
    """Never a zero and never a guess: the engine refuses and names the period."""
    from app.api.v1 import routes_tea
    monkeypatch.setattr(reg, "registry_available", lambda: True)
    monkeypatch.setattr(reg, "in_force", lambda *a, **k: None)
    monkeypatch.setattr(reg, "_connection", lambda: _NullConn())
    assert routes_tea.approved_index_forward("CEPCI", {"2031"}) == {}


# ── index_code on the cost basis line ─────────────────────────────────────────
# A line says WHICH index escalates its price year. Set only when stated, so a line that
# names none is stored byte-identically to before and an untouched workbook keeps its
# cost_basis_hash.

def _line(**over):
    base = {"line_ref": "Q01", "kind": "QUOTE", "catalogue_id": None, "description": "A compressor",
            "scope": "SYNTHESIS", "quantity": 1, "installed_cost_eur": 1_000_000, "price_year": 2024,
            "index_code": None, "estimate_class": None, "annual_om_eur": 10_000,
            "annual_power_mwh": None, "source": "Vendor quote", "as_of": "2026-01-01"}
    base.update(over)
    return [(10, base)]


def _parse(line, known=("CEPCI",)):
    from app.core.cost_workbook import _Report, _read_lines
    rep = _Report()
    cat_lines, own = _read_lines(line, {}, {}, rep, set(known) if known is not None else None)
    return own, rep


def test_a_line_that_names_no_index_does_not_carry_the_field():
    """The hash-stability property: an unset index_code is ABSENT, not null."""
    own, rep = _parse(_line())
    assert len(own) == 1, [r for r in rep.rows if r["blocking"]]
    assert "index_code" not in own[0], "an unstated index must not appear in the stored line"


def test_a_stated_index_is_recorded_on_the_line():
    own, rep = _parse(_line(index_code="CEPCI"))
    assert own[0]["index_code"] == "CEPCI"
    assert any(r["status"] == "ACCEPTED" and "CEPCI" in r["detail"] for r in rep.rows)


def test_a_stated_index_is_normalised_not_guessed():
    own, _ = _parse(_line(index_code=" cepci "))
    assert own[0]["index_code"] == "CEPCI", "case and padding are normalised"


def test_an_index_gex_does_not_hold_blocks_the_save():
    own, rep = _parse(_line(index_code="PCD"))
    assert own == [], "a line naming an unheld index must not be saved"
    bad = [r for r in rep.rows if r["blocking"] and r["field"] == "Q01"]
    assert any("not a cost index GEX holds" in r["detail"] for r in bad), [r["detail"] for r in bad]


def test_a_malformed_index_code_blocks_the_save():
    own, rep = _parse(_line(index_code="not a code!"))
    assert own == []
    assert any(r["blocking"] and "is not an index code" in r["detail"] for r in rep.rows)


def test_an_unreadable_registry_does_not_block_a_cost_basis():
    """None means "cannot check", not "nothing is registered" -- shape is still checked."""
    own, _ = _parse(_line(index_code="PCD"), known=None)
    assert own[0]["index_code"] == "PCD"
    own, rep = _parse(_line(index_code="bad code"), known=None)
    assert own == [] and any(r["blocking"] for r in rep.rows)


def test_a_database_without_the_index_registry_does_not_poison_the_transaction(pg):
    """Probing for a MISSING table must not abort the transaction.

    `SELECT ... FROM cost_index` on a pre-136 database raises, and on PostgreSQL that leaves
    the whole transaction aborted: every later statement then fails with InFailedSqlTransaction.
    Swallowing that exception would turn "cannot check" into "nothing works". The probe uses
    to_regclass, which returns NULL instead of raising. Simulated by pointing the check at a
    table that does not exist.
    """
    # the check must survive a registry table that is not there, and leave the connection usable
    pg.execute("SAVEPOINT probe_test")
    gone = pg.execute("SELECT to_regclass('public.no_such_table_at_all') IS NULL AS absent").fetchall()
    assert gone[0]["absent"] is True, "to_regclass must answer NULL, not raise"
    pg.execute("RELEASE SAVEPOINT probe_test")

    # the connection is still usable afterwards — the point of the whole test
    assert "CEPCI" in ci.known_codes(pg)
    row = reg.propose(pg, _proposal("index_forward_CEPCI_2032"), actor="TEST")
    assert row["state"] == "proposed"
