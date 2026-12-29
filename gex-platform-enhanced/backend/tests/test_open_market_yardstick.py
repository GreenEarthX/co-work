"""The open-market yardstick holds no number: a figure is an APPROVED registry row or nothing."""
import ast
import pathlib

import pytest

from app.core import open_market_yardstick as oy
from app.core import reference_registry as reg
from app.core.reference_catalog import PARAMETERS, UNIT_FAMILIES, MONETARY_FAMILIES

SRC = pathlib.Path(oy.__file__)


def test_the_nine_metrics_are_catalogued_with_a_known_family():
    assert len(oy.METRICS) == 9
    for k in oy.METRICS:
        assert PARAMETERS[k].family in UNIT_FAMILIES


def test_the_module_holds_no_numeric_literal_but_the_prefix_free_ones():
    """A number typed here is a figure nobody proposed, approved or sourced."""
    tree = ast.parse(SRC.read_text())
    nums = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)
            and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)]
    assert nums == [], nums


def test_the_label_is_fixed_and_never_says_peers():
    assert oy.LABEL == "Open market numbers, compiled by GEX"
    assert "peer" not in (oy.LABEL + oy.MARKER).lower()


def test_an_unknown_metric_is_refused():
    with pytest.raises(reg.RegistryError):
        oy.read("open_market_nonsense", conn=object())


class _Conn:
    def close(self):
        pass


def test_no_row_reads_not_recorded_never_a_default(monkeypatch):
    monkeypatch.setattr(reg, "resolve", lambda *a, **k: None)
    r = oy.read("open_market_min_dscr", "NH3", "DE", conn=_Conn())
    assert r["recorded"] is False and "value_base" not in r


def test_a_row_carries_value_unit_date_source_and_approver(monkeypatch):
    row = {"value_low": 1.1, "value_base": 1.48, "value_high": 1.9, "unit": "-",
           "currency": None, "price_base_date": None, "source_class": "public_source",
           "source_name": "X", "source_url": "https://x", "approved_by": "u2", "ref_id": "r",
           "note": None, "matched_pathway": "ANY", "matched_region": "ANY"}
    monkeypatch.setattr(reg, "resolve", lambda *a, **k: dict(row))
    r = oy.read("open_market_min_dscr", conn=_Conn())
    assert r["recorded"] and r["value_base"] == 1.48 and r["approved_by"] == "u2"
    assert r["label"] == oy.LABEL


def test_a_per_annual_tonne_unit_passes_the_monetary_rule():
    from app.core.reference_registry import validate_proposal
    row = validate_proposal({
        "parameter_key": "open_market_fixed_capital_per_annual_tonne", "pathway": "NH3",
        "unit": "USD/(t/yr)", "currency": "USD", "price_base_date": "2026-01-01",
        "value_base": 1.0, "source_class": "public_source", "source_name": "test"})
    assert row["unit"] == "USD/(t/yr)"
    assert "COST_PER_ANNUAL_MASS" in MONETARY_FAMILIES
    with pytest.raises(reg.RegistryError):            # money needs its currency and date
        validate_proposal({"parameter_key": "open_market_fixed_capital_per_annual_tonne",
                           "unit": "USD/(t/yr)", "value_base": 1.0,
                           "source_class": "public_source", "source_name": "t"})
