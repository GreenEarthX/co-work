"""A TEA run in INR (JML, 10 Dec 2026: Hydreen's Indian projects, in rupees as their IM states them).

An INR run is priced ONLY from the plant's own quoted lines (quote mode), which are already in rupees, so nothing is
converted. No USD->INR rate is approved, so:
  - canonical mode, which prices OpenPyTEA's USD correlations, is refused by name rather than priced at an invented rate;
  - the EUR plausibility bands are NOT compared, and the cost basis note says so;
  - an FX override is refused, since there is nothing to convert.
Offline: no database.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app.core import calculation_chain as cc
from test_calculation_chain import CONFIG, STATED_TEA
from test_evaluation_basis_chain import cb_record     # the same quote-mode cost basis the USD tests price

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tea_engine import integrity                      # noqa: E402
from tea_engine.compute import run_tea                # noqa: E402
from tea_engine.models import TEAComputeRequest       # noqa: E402


def _run(ccy, **extra):
    body = cc.tea_request(cb_record({**CONFIG, **({"currency": ccy} if ccy else {})}), fuel_id="E_METHANOL",
                          pathway_id="p", stated=STATED_TEA)
    return run_tea(TEAComputeRequest(**{"project_id": "p", **body, "fx_benchmark_usd_to_eur": 0.924, **extra}))


def test_the_same_quote_lines_in_inr_give_the_same_numbers_labelled_inr():
    eur, inr = _run(None), _run("INR")
    assert inr.cost_basis["currency"] == "INR"
    assert inr.lcop == pytest.approx(eur.lcop)
    assert inr.breakdown["capital_costs"]["fixed_capital"] == pytest.approx(eur.breakdown["capital_costs"]["fixed_capital"])
    assert inr.breakdown["exchange_rate"] == 1.0
    assert "Nothing is converted" in inr.cost_basis["note"] and "NOT compared" in inr.cost_basis["note"]
    assert inr.cost_basis["fx"]["rate"] is None and inr.cost_basis["fx"]["pair"] is None


def test_an_fx_override_on_an_inr_run_is_refused():
    with pytest.raises(ValueError, match="converts nothing"):
        _run("INR", fx_usd_to_eur=0.92)


def test_no_usd_rate_is_invented_for_inr():
    assert "INR" not in integrity.USD_TO_BASE
    assert integrity.quote_only("inr") and not integrity.quote_only("USD") and not integrity.quote_only(None)
    with pytest.raises(ValueError, match="quote mode"):
        integrity.usd_to_base_rate("INR")            # the canonical path's call: refused by name
    with pytest.raises(ValueError, match="quote mode"):
        integrity.fx_benchmark("INR", 0.924)         # a supplied EUR benchmark does not price a rupee run


def test_the_eur_plausibility_bands_are_not_compared_for_inr():
    # absurd values that a EUR or USD run would flag twice
    assert integrity.plausibility_flags(1e12, 10.0, 1e6, currency="INR", usd_to_eur=0.924) == []
    assert len(integrity.plausibility_flags(1e12, 10.0, 1e6, currency="USD", usd_to_eur=0.924)) == 2


def test_the_fx_record_of_an_inr_run_states_that_nothing_was_converted():
    fx = integrity.fx_meta("INR")
    assert (fx["rate"], fx["pair"]) == (None, None) and "no conversion" in fx["source"]
    with pytest.raises(ValueError, match="converts nothing"):
        integrity.fx_meta("INR", override=90.0)


def test_the_platform_offers_exactly_the_currencies_the_engine_can_price():
    from app.api.v1.routes_tea import SUPPORTED_CURRENCIES
    assert SUPPORTED_CURRENCIES == set(integrity.USD_TO_BASE) | set(integrity.QUOTE_ONLY_CURRENCIES)
