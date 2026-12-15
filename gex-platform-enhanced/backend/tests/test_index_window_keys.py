"""The estimation window as a key shape (R4, 4 Dec 2026). No database.

The catalogue is closed so that two quantities never share a key. `index_window_*` is the second
family admitted by SHAPE rather than by name, and the shape is what keeps that guarantee: the
index code is in the key, and so is the deflator when there is one, so two rows can only collide
if they are the same decision.

These are pure: whether a code names a real index is `reference_registry._check_index_window`'s
question, tested against a database in `test_index_window_policy_pg.py`.
"""
from __future__ import annotations

import pytest

from app.core import reference_catalog as cat


def test_a_nominal_window_key_parses_to_its_index_and_no_deflator():
    key = cat.index_window_key("CEPCI")
    assert key == "index_window_CEPCI"
    assert cat.parse_index_window(key) == ("CEPCI", None)
    assert cat.family_of(key) == "DIMENSIONLESS"
    assert "NOMINAL" in (cat.describe(key) or "")


def test_a_real_window_key_carries_the_deflator_it_is_fitted_against():
    key = cat.index_window_key("CEPCI", "US_GDPDEF")
    assert key == "index_window_CEPCI_real_US_GDPDEF"
    assert cat.parse_index_window(key) == ("CEPCI", "US_GDPDEF")
    assert cat.family_of(key) == "DIMENSIONLESS"
    described = cat.describe(key) or ""
    assert "REAL" in described and "US_GDPDEF" in described


@pytest.mark.parametrize("code, deflator", [
    ("CEPCI", "US_PIDEF_NRFI"),              # both codes carry underscores
    ("EU_PPI_C28", "DE_PPI_C28"),             # and the index's has more than the deflator's
    ("A", None),                              # one letter is not a code (min length 2)
])
def test_the_split_is_unambiguous_however_many_underscores_the_codes_carry(code, deflator):
    """`_real_` is lowercase and a code is not, so there is exactly one place to split.

    This is the whole reason the separator is a lowercase word: `index_window_CEPCI_US_GDPDEF`
    would be ambiguous between ('CEPCI', 'US_GDPDEF') and ('CEPCI_US', 'GDPDEF').
    """
    key = cat.index_window_key(code, deflator)
    parsed = cat.parse_index_window(key)
    if code == "A":
        assert parsed is None, "a one-character code is not a key"
        return
    assert parsed == (code, deflator)


@pytest.mark.parametrize("key", [
    "index_window_",                      # no code
    "index_window_cepci",                 # lower case is not a code
    "index_window_CEPCI_real_",           # real, naming nothing
    "index_window_CEPCI_real_us_gdpdef",  # nor is the deflator
    "index_windows_CEPCI",
    "window_CEPCI",
])
def test_a_misshapen_window_key_is_not_a_usable_parameter_key(key):
    assert cat.parse_index_window(key) is None
    assert cat.family_of(key) is None, f"{key} must not validate as a parameter"


def test_an_uppercase_separator_is_read_as_part_of_the_index_code_not_as_real_terms():
    """`_REAL_` is NOT the separator, and the result is a nominal key for an index nobody has.

    Worth pinning rather than hiding: the catalogue cannot tell a typo from a new index -- codes
    are opaque to it. What refuses `index_window_CEPCI_REAL_US_GDPDEF` is the database check
    (`reference_registry._check_index_window`), because no such index is registered.
    """
    assert cat.parse_index_window("index_window_CEPCI_REAL_US_GDPDEF") == (
        "CEPCI_REAL_US_GDPDEF", None)


def test_a_window_key_is_not_a_forward_key_and_the_other_way_round():
    """Two shape families in one catalogue: neither may swallow the other's keys."""
    assert cat.parse_index_forward("index_window_CEPCI") is None
    assert cat.parse_index_window("index_forward_CEPCI_2030") is None


def test_the_window_family_is_not_a_hole_in_the_closed_catalogue():
    """An unregistered index still yields a USABLE key -- the code is checked against the
    database, not here -- but the catalogue must not accept an arbitrary name."""
    assert cat.family_of("index_window_SOME_INDEX_NOBODY_HAS_ADDED") == "DIMENSIONLESS"
    assert cat.family_of("estimation_window_cepci") is None
    assert cat.family_of("index_window") is None
