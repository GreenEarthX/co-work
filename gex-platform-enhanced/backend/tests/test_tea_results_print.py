"""TEA run report additions (JML, 26 Nov 2026; docs/TEA_RESULTS_SCREEN_BRIEF.md, Phase B).

B1  escalation per line as applied (TEA engine) and over construction as a DISCLOSURE (Q2, Q3)
B2  the Gabillon reference states its floor and whether it is circular; forward curve only (Q6)
R   NPV, IRR and tax reach the report from the financing view, never the hurdle or its test
    (no verdict); the appointed engineer reads returns; a RETURNS share opens the cited run (Q7 a)

No database: real OpenPyTEA for B1's engine part, pure functions for the rest.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.core import tea_escalation as te                  # noqa: E402
from app.core import tea_market_reference as tmr           # noqa: E402


# ── B1: per line, as the engine applied it ─────────────────────────────────────

@pytest.fixture
def quote_run(monkeypatch):
    pytest.importorskip("openpytea")
    monkeypatch.setenv("TEA_STUB", "0")
    from tea_engine.compute import run_tea
    from tea_engine.models import TEAComputeRequest
    quotes = [{"name": "Unit A", "installed_cost": 10_000_000, "cost_year": 2021, "source": "quote QA"},
              {"name": "Unit B", "installed_cost": 5_000_000, "source": "catalogue, no year"}]
    req = TEAComputeRequest(project_id="p", pathway_id="p:q", fuel_id="E_METHANOL", nameplate_capacity=50_000,
                            nameplate_unit="t_per_year", cost_base_year=2024,
                            assumptions={"capacity_factor": 0.9, "discount_rate_pct": 8, "project_life_years": 25},
                            quote_plant={"equipment": quotes, "loc_factor": 1.0, "loc_factor_basis": "local",
                                         "contingency": 0.10, "operators_hired": 10, "operator_hourly_rate": 30,
                                         "variable_opex": {"electricity": {"consumption": 2400, "unit": "MWh/day",
                                                                           "price": 55, "source": "basis"}}})
    return run_tea(req)


def test_every_line_reproduces_to_one_euro_from_its_own_record(quote_run):
    esc = quote_run.breakdown["escalation"]
    assert len(esc["lines"]) == 2
    for line in esc["lines"]:
        assert abs(line["stated_amount"] * line["factor"] - line["amount"]) <= 1.0
        assert line["factor"] == pytest.approx(line["index_cost_base"]["value"] / line["index_price_year"]["value"])


def test_a_line_with_no_price_year_says_so_and_is_not_escalated(quote_run):
    a, b = quote_run.breakdown["escalation"]["lines"]
    assert a["price_year_stated"] is True and a["price_year"] == 2021 and a["factor"] > 1
    assert b["price_year_stated"] is False and b["factor"] == 1.0 and b["amount"] == b["stated_amount"]


def test_the_index_series_is_the_one_in_force(quote_run):
    series = quote_run.breakdown["escalation"]["series"]
    years = [s["year"] for s in series]
    assert years == sorted(years) and years[0] <= 2021 and years[-1] == 2024
    assert all(s["kind"] == "PUBLISHED" for s in series)


# ── B1: over construction, a disclosure ────────────────────────────────────────

def _bd(fixed=100.0, wc=15.0):
    years = [{"year": 0, "capital": 30.0, "production_kg": 0}, {"year": 1, "capital": 60.0, "production_kg": 0},
             {"year": 2, "capital": 10.0 + wc, "production_kg": 5.0}, {"year": 3, "capital": 0.0, "production_kg": 9.0}]
    return {"years": years, "capital_costs": {"fixed_capital": fixed, "working_capital": wc},
            "escalation": {"cost_base_year": 2026, "lines": [{"name": "x"}],
                           "series": [{"year": 2024, "value": 800.0, "kind": "PUBLISHED"},
                                      {"year": 2026, "value": 834.6, "kind": "FORWARD", "ref_id": "r26"}]}}


ROWS = {2027: {"value": 853.3, "ref_id": "r27", "low": 1, "high": 2},
        2028: {"value": 872.9, "ref_id": "r28"}, 2029: {"value": 893.4, "ref_id": "r29"}}


def test_no_construction_start_gives_none_with_its_reason():
    out = te.construction(_bd(), None, None, ROWS)
    assert out["construction"] is None and "FID target date" in out["reason"]


def test_construction_years_take_the_approved_rows_and_working_capital_is_not_escalated():
    c = te.construction(_bd(), "2027-03-31", "2029-06-30", ROWS)["construction"]
    assert [r["calendar_year"] for r in c["years"]] == [2027, 2028, 2029]
    assert [r["index"]["ref_id"] for r in c["years"]] == ["r27", "r28", "r29"]
    assert [round(r["capital_cost_base"], 6) for r in c["years"]] == [30.0, 60.0, 10.0]
    assert c["fixed_capital_escalated"] == pytest.approx(30 * 853.3 / 834.6 + 60 * 872.9 / 834.6 + 10 * 893.4 / 834.6)
    assert c["working_capital_not_escalated"] == 15.0
    assert c["cod_year"] == 2029 and c["forecast_cod_matches"] is True
    assert "Disclosure only" in c["note"]


def test_a_year_with_no_approved_row_is_named_never_filled():
    out = te.construction(_bd(), "2027-03-31", None, {2027: ROWS[2027]})
    assert out["construction"] is None
    # R1 (3 Dec 2026): the row to approve is named under the key that admits any index.
    # `cepci_forward_<year>` is still read as a fallback but must not be the key a refusal asks for.
    assert "index_forward_CEPCI_2028" in out["reason"] and "index_forward_CEPCI_2029" in out["reason"]


def test_a_run_before_the_record_existed_gives_none():
    bd = _bd()
    bd.pop("escalation")
    assert te.construction(bd, "2027-03-31", None, ROWS)["construction"] is None


# ── B2: the Gabillon reference ─────────────────────────────────────────────────

BD = {"currency": "EUR", "years": [{"year": 0, "production_kg": 0, "discount_factor": 1.0, "by_product_revenue": 0},
                                   {"year": 1, "production_kg": 5e6, "discount_factor": 0.9, "by_product_revenue": 0}]}
PARAMS = {"molecule": "M", "calibration_status": "SEED", "params": {"n_observations": 0}}


def _deck(floor):
    return {"spot_eur_t": 800.0, "capex_floor_eur_t": floor,
            "annual_prices": [{"price_eur_t": 810.0, "price_real_eur_t": 800.0}]}


def test_the_floor_states_its_source_and_a_seeded_floor_is_not_circular():
    r = tmr.build(BD, 3.2872, "M", PARAMS, _deck(600), "€/t")
    assert r["circular"] is False and "seeded" in r["floor_source"]
    assert r["entered_price"] is None and r["by_products"] == []


def test_a_floor_equal_to_the_run_s_own_cost_is_flagged_circular():
    r = tmr.build(BD, 3.2872, "M", PARAMS, _deck(3287.2), "€/t")
    assert r["circular"] is True and "not independent" in r["circular_reason"]


def test_a_stated_selling_price_is_carried_with_its_source():
    r = tmr.build(BD, 3.2872, "M", PARAMS, _deck(600), "€/t", {"eur_t": 1200, "source": "cost basis v2"})
    assert r["entered_price"] == {"price": 1.2, "unit": "EUR/kg", "source": "cost basis v2"}


def test_forward_curve_only_no_percentile_cone():
    r = tmr.build(BD, 3.2872, "M", PARAMS, _deck(600), "€/t")
    assert all(set(y) <= {"year", "operating_year", "price_real", "price_nominal"} for y in r["years"])


# ── Returns on the report: stored figures, no hurdle, no verdict ───────────────

def test_the_financing_view_carries_npv_irr_and_tax_but_never_the_hurdle():
    from app.api.v1.routes_returns_cases import PUBLISHED_FIGURES
    assert {"npv_unlevered_eur", "npv_levered_eur", "unlevered_irr", "levered_irr", "schedule"} <= set(PUBLISHED_FIGURES)
    assert not {"hurdle", "hurdle_test"} & set(PUBLISHED_FIGURES)


def test_the_appointed_engineer_reads_every_published_version(monkeypatch):
    from app.api.v1 import routes_returns_cases as rr
    from app.api.v1 import routes_calculation_chain as chain
    from app.core.pre_fid_access import Access
    monkeypatch.setattr(chain, "_appointed_ie", lambda u, p: u == "ie_1")
    monkeypatch.setattr(rr, "_returns_shares", lambda access: (set(), set()))
    access = Access(project_id="p", project_name="", owner_tenant="t", basis="none", sections=(),
                    tenant="bank", user_id="ie_1")
    assert rr._readable(access, {"user_id": "ie_1"})({"version_id": "v", "case_id": "c"}) is True
    import dataclasses
    other = dataclasses.replace(access, user_id="someone")
    assert rr._readable(other, {"user_id": "someone"})({"version_id": "v", "case_id": "c"}) is False
