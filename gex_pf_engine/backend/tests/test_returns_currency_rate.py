"""
A stated currency and a stated evaluation rate (GEX D1/D2, 29 Nov 2026).

Before: every amount was EUR by name, and the unlevered NPV used the WACC derived from the capital stack, while the
platform's TEA discounted at the owner's rate: one project, two rates. Now the caller may state the currency (echoed,
never converted) and the owner's rate (unlevered NPV and IRR comparison). A caller that states neither gets exactly
the previous result.
"""
import pytest

from pf_engine.core.returns import compute_returns, npv

BASE = dict(fci_eur=1000.0, operating_years=10, revenue_y1_eur=400.0, opex_y1_eur=150.0,
            tax_rate=0.25, depreciation_years=10, cost_of_equity=0.12, debt_eur=600.0, interest_rate=0.08,
            debt_tenor_years=8)


def test_stating_nothing_changes_nothing():
    r = compute_returns(**BASE)
    assert r["currency"] is None and r["evaluation_rate"]["basis"] == "DERIVED"
    flows = r["flows"]
    assert r["npv_unlevered_eur"] == pytest.approx(npv(r["hurdle"]["project_hurdle"], flows["unlevered"],
                                                       flows["first_period"]))
    assert r["hurdle_test"]["unlevered"]["hurdle"] == r["hurdle"]["project_hurdle"]


def test_a_stated_rate_discounts_the_project_and_the_wacc_stays_reported():
    base, stated = compute_returns(**BASE), compute_returns(**BASE, discount_rate=0.10)
    f = stated["flows"]
    assert stated["evaluation_rate"] == {**stated["evaluation_rate"], "rate": 0.10, "basis": "STATED"}
    assert stated["npv_unlevered_eur"] == pytest.approx(npv(0.10, f["unlevered"], f["first_period"]))
    assert stated["hurdle_test"]["unlevered"]["hurdle"] == 0.10
    assert stated["hurdle"] == base["hurdle"]                                  # derived WACC unchanged, reported
    assert stated["hurdle"]["project_hurdle"] != 0.10
    assert stated["unlevered_irr"] == base["unlevered_irr"]                   # the rate moves no cash flow


def test_the_downside_cases_use_the_same_stated_rate():
    stated = compute_returns(**BASE, discount_rate=0.10)
    row = next(r for r in stated["downside"]["rows"] if r["id"] == "REVENUE_MINUS_10")
    direct = compute_returns(**{**BASE, "revenue_y1_eur": 400.0 * 0.90}, discount_rate=0.10, _compare=False,
                             _downside=False, _fixed_hurdle=stated["hurdle"])
    assert row["npv_unlevered_eur"] == pytest.approx(direct["npv_unlevered_eur"])


def test_a_stated_currency_is_echoed_and_never_converted():
    eur, usd = compute_returns(**BASE), compute_returns(**BASE, currency="USD")
    assert usd["currency"] == "USD" and "Nothing is converted" in usd["currency_note"]
    assert usd["npv_unlevered_eur"] == eur["npv_unlevered_eur"] and usd["fci_eur"] == eur["fci_eur"]


@pytest.mark.parametrize("bad", [{"currency": "usd"}, {"currency": "US$"}, {"discount_rate": 10}, {"discount_rate": -0.1}])
def test_a_malformed_currency_or_rate_is_refused(bad):
    with pytest.raises(ValueError):
        compute_returns(**BASE, **bad)


def test_the_routes_carry_both(service_client):
    r = service_client.post("/api/v1/model/returns/calculate", json={**BASE, "currency": "USD", "discount_rate": 0.10})
    assert r.status_code == 200, r.text
    out = r.json()["returns"]
    assert out["currency"] == "USD" and out["evaluation_rate"]["rate"] == 0.10
    m = service_client.post("/api/v1/model/returns/flow-metrics", json={"flows": [-100, 60, 60], "rate": 0.1,
                                                                 "currency": "USD"})
    assert m.status_code == 200 and m.json()["currency"] == "USD"


def test_the_cash_profile_is_the_engines_own_at_the_npv_rate():
    from pf_engine.core.returns import cash_profile, payback_years
    r = compute_returns(**BASE, discount_rate=0.10)
    cp, f = r["cash_profile"], r["flows"]
    assert cp["rate"] == 0.10 and cp["periods"][0] == f["first_period"]
    assert cp["cumulative_discounted"][-1] == pytest.approx(r["npv_unlevered_eur"])
    assert cp["cumulative"][-1] == pytest.approx(sum(f["unlevered"]))
    low = min(cp["cumulative"])
    assert cp["peak_requirement"] == {"value": -low, "period": cp["periods"][cp["cumulative"].index(low)]}
    # a project that never pays back reports None, never a number
    never = cash_profile([-100.0, 10.0, 10.0], 0, 0.10)
    assert never["payback_discounted_years"] is None and never["payback_undiscounted_years"] is None
    paid = cash_profile([-100.0, 60.0, 60.0], 0, 0.10)
    assert paid["payback_undiscounted_years"] == pytest.approx(payback_years([-100.0, 60.0, 60.0]))
    assert paid["payback_discounted_years"] > paid["payback_undiscounted_years"]
