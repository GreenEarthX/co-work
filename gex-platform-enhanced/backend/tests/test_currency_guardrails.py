"""D1 guardrails (India demo v4, JML 29 Nov 2026). Offline.

1. No new `_eur` name. The stored names stay (option A: they mean "in the record's currency"); a new one would add
   a unit label that is wrong for every non-EUR record. The frozen list may only shrink.
2. An amount never leaves without its currency: the shapes the chain, the returns and the market return carry
   `currency` on the amount's own dict or an enclosing one (tests/currency_guard.amounts_without_currency).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from app.core import calculation_chain as cc
from app.core import market_engine as me
from app.core import returns_cases as rc
from currency_guard import amounts_without_currency, eur_names, is_amount_key

ALLOW = Path(__file__).parent / "fixtures" / "eur_names_allowlist.json"
ENGINE = Path(__file__).resolve().parents[3] / "gex_pf_engine" / "backend"


def test_no_new_eur_name_and_the_frozen_list_only_shrinks():
    allowed = set(json.loads(ALLOW.read_text())["names"])
    found = eur_names()
    assert not (found - allowed), ("New *_eur* names (state the currency on the record instead, D1): "
                                   f"{sorted(found - allowed)}")
    assert not (allowed - found), f"Renamed or removed: take them off {ALLOW.name}: {sorted(allowed - found)}"


def test_the_walker_finds_an_unlabelled_amount_and_nothing_else():
    assert amounts_without_currency({"fci_eur": 1.0}) == ["$.fci_eur"]
    assert amounts_without_currency({"rows": [{"price_eur_kg": 1.2}]}) == ["$.rows[0].price_eur_kg"]
    assert amounts_without_currency({"currency": "USD", "x": {"fci_eur": 1.0, "rows": [{"npv": -1}]}}) == []
    for key in ("interest_rate", "price_year", "debt_tenor_years", "cost_basis_hash", "tea_claim_id", "capex_pct"):
        assert not is_amount_key(key), key
    for key in ("capex_eur", "npv_unlevered_eur", "unit_price", "total_amount", "revenue_y1_eur", "cfads_eur"):
        assert is_amount_key(key), key


def _engine_result(**kw):
    if str(ENGINE) not in sys.path:
        sys.path.insert(0, str(ENGINE))
    from pf_engine.core.returns import compute_returns
    return compute_returns(fci_eur=1000.0, operating_years=10, revenue_y1_eur=400.0, opex_y1_eur=150.0,
                           tax_rate=0.25, depreciation_years=10, cost_of_equity=0.12, debt_eur=600.0,
                           interest_rate=0.08, debt_tenor_years=8, **kw)


@pytest.mark.parametrize("chain_ccy", ["USD", None])
@pytest.mark.parametrize("full", [True, False])
def test_a_returns_version_as_any_reader_sees_it_carries_its_currency(chain_ccy, full):
    version = {"version_id": "v1", "case_id": "p:base", "project_id": "p", "case_name": "Base case",
               "version_number": 1, "scenario": "BASE", "valuation_boundary": "FULL_PROJECT",
               "inputs": {"fci_eur": 1000.0, **({"currency": chain_ccy} if chain_ccy else {})},
               "results": _engine_result(**({"currency": chain_ccy} if chain_ccy else {})),
               "input_versions": {"chain": {"currency": chain_ccy} if chain_ccy else {"checks": []}},
               "provenance": {}, "governance": {}, "sensitivities": None, "published_at": "2026-11-29"}
    shown = rc.disclose(version, full=full, devex_sections=("SUMMARY", "FUNDING"))
    assert shown["currency"] == (chain_ccy or "EUR")
    assert amounts_without_currency(shown) == []


def test_chain_outputs_carry_their_currency():
    from test_evaluation_basis_chain import STATED, _usd_chain
    cb, base, fin = _usd_chain()
    out = cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, stated=STATED, project_capex_eur=None,
                            approved_gearing=None)
    assert amounts_without_currency(out) == []
    for kind, record in (("cost_basis", cb), ("tea_run", base), ("financing", fin)):
        labelled = cc.with_currency(kind, record)
        assert labelled["currency"] == "USD" and amounts_without_currency(labelled) == []
    legacy = {k: v for k, v in fin.items() if k != "currency"}
    assert cc.with_currency("financing", legacy)["currency"] == "EUR"


def test_the_returns_seed_says_its_currency():
    from test_evaluation_basis_chain import _usd_chain
    cb, base, fin = _usd_chain()
    seed = cc.returns_seed([{**base, "created_at": "2026-11-29"}], [{**fin, "saved_at": "2026-11-29"}], [cb])
    assert seed["currency"] == "USD" and amounts_without_currency(seed) == []


def test_what_an_anonymous_member_sees_includes_the_currency():
    assert "currency" in me.OFFER_LISTING_FIELDS and "currency" in me.RFQ_LISTING_FIELDS
