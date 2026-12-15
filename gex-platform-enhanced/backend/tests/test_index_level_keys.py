"""Accepting a DERIVED level, as a key shape (JML, 4 Dec 2026). No database.

`index_level_<CODE>_<YEAR>` is the THIRD family the closed catalogue admits by shape. The shape
has to keep the catalogue's guarantee that two quantities never share a key, and it has to keep
the three families apart: a forward is a forecast, a window is a choice of history, and a level
is an authorisation to use one recorded number.

Whether the code names a real index, whether that year is in the record, and whether its level is
DERIVED are `reference_registry._check_index_level`'s questions, tested against a database in
`test_index_level_acceptance_pg.py`.
"""
from __future__ import annotations

import pytest

from app.core import reference_catalog as cat


def test_a_level_key_parses_to_its_index_and_year():
    key = cat.index_level_key("CEPCI", 2025)
    assert key == "index_level_CEPCI_2025"
    assert cat.parse_index_level(key) == ("CEPCI", "2025")
    assert cat.family_of(key) == "DIMENSIONLESS"


def test_the_description_says_it_does_not_make_the_level_published():
    """The whole risk of this family is being read as "2025 is now published". It is not."""
    described = cat.describe(cat.index_level_key("CEPCI", 2025)) or ""
    assert "DERIVED" in described
    assert "does not make it published" in described
    assert "forecast" in described, "it must distinguish itself from a forward"


def test_an_index_code_carrying_underscores_still_splits_at_the_year():
    assert cat.parse_index_level("index_level_US_PIDEF_STRUCT_2024") == ("US_PIDEF_STRUCT", "2024")


@pytest.mark.parametrize("key", [
    "index_level_",                    # no code
    "index_level_CEPCI",               # no year
    "index_level_cepci_2025",          # lower case is not a code
    "index_level_CEPCI_25",            # not a four-digit year
    "index_level_CEPCI_2025-Q1",       # a quarter is not a year: this family is annual
    "index_levels_CEPCI_2025",
    "level_CEPCI_2025",
])
def test_a_misshapen_level_key_is_not_a_usable_parameter_key(key):
    assert cat.parse_index_level(key) is None
    assert cat.family_of(key) is None, f"{key} must not validate as a parameter"


def test_the_three_index_families_never_swallow_each_other():
    assert cat.parse_index_level("index_forward_CEPCI_2030") is None
    assert cat.parse_index_level("index_window_CEPCI") is None
    assert cat.parse_index_forward("index_level_CEPCI_2025") is None
    assert cat.parse_index_window("index_level_CEPCI_2025") is None


def test_a_level_key_is_not_a_hole_in_the_closed_catalogue():
    assert cat.family_of("index_level_SOME_INDEX_NOBODY_HAS_2025") == "DIMENSIONLESS"
    assert cat.family_of("accepted_level_CEPCI_2025") is None
    assert cat.family_of("index_level") is None
