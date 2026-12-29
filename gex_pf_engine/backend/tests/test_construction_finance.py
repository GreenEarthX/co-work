"""Quarterly construction finance (GEX, 21 Dec 2026): IDC, fees, funding order, reserve.

The arithmetic is the Capital Bridge workbook's, now in the engine. The parity test runs the engine on
the inputs of the platform's master workbook (docs/Workbook-integration-GEX-spreadsheet/) and compares
every quarter with the figures cached in that file; it skips when the workbook is not in this checkout.
"""
from pathlib import Path

import pytest

from pf_engine.core.construction_finance import ConstructionFinanceError, construction_finance
from pf_engine.core.timebase import annualise, calendar_year, quarter_in_year

BASE = dict(quarters=12, fid_quarter=4, cod_quarter=10,
            uses=[{"name": "plant", "amount": 600.0, "start_quarter": 4, "duration_quarters": 6},
                  {"name": "devex", "amount": 60.0, "start_quarter": 1, "duration_quarters": 3}],
            tranches=[{"name": "senior", "commitment": 300.0, "rate": 0.08, "upfront_fee": 0.02, "commitment_fee": 0.01},
                      {"name": "dfi", "commitment": 100.0, "rate": 0.04, "upfront_fee": 0.01, "commitment_fee": 0.005}],
            grant_total=20.0, equity_first_ratio=0.35, dsra=15.0, working_capital=5.0, currency="EUR", start_year=2027)


def run(**kw):
    return construction_finance(**{**BASE, **kw})


def test_sources_equal_uses_every_quarter():
    r = run()
    assert r["check"] < 1e-9
    assert r["totals"]["total_sources"] == pytest.approx(r["totals"]["total_uses"])


def test_no_debt_before_fid_and_equity_pays_it_all():
    r = run()
    pre = [x for x in r["rows"] if x["quarter"] < 4]
    assert all(x["debt_drawn"] == 0 and x["idc"] == 0 and x["commitment_fees"] == 0 for x in pre)
    assert all(x["equity"] == pytest.approx(x["base_uses"] - x["grants"]) for x in pre)


def test_idc_is_interest_on_the_opening_balance_and_stops_at_cod():
    r = run()
    for x, prev in zip(r["rows"][1:], r["rows"]):
        opening = prev["closing_balances"]
        expect = (opening["senior"] * .08 + opening["dfi"] * .04) / 4 if 4 <= x["quarter"] < 10 else 0.0
        assert x["idc"] == pytest.approx(expect)
    assert all(x["idc"] == 0 for x in r["rows"] if x["quarter"] >= 10)
    assert r["totals"]["idc"] > 0


def test_fees_upfront_at_fid_commitment_on_undrawn():
    r = run()
    fid = r["rows"][3]
    assert fid["upfront_fees"] == pytest.approx(300 * .02 + 100 * .01)
    assert sum(x["upfront_fees"] for x in r["rows"]) == pytest.approx(fid["upfront_fees"])
    assert fid["commitment_fees"] == pytest.approx((300 * .01 + 100 * .005) / 4)          # nothing drawn yet


def test_equity_first_then_debt_up_to_commitment_and_shortfall_is_named():
    r = run()
    t = r["totals"]
    assert t["debt_drawn"] <= r["debt_commitment"] + 1e-9
    big = run(uses=[{"name": "plant", "amount": 2000.0, "start_quarter": 4, "duration_quarters": 6}])
    assert big["totals"]["debt_drawn"] == pytest.approx(400.0) and big["totals"]["sponsor_shortfall"] > 0
    assert big["check"] < 1e-9


def test_reserve_and_working_capital_are_equity_in_the_quarter_before_cod():
    r = run()
    q9 = r["rows"][8]
    assert q9["dsra"] == 15.0 and q9["working_capital"] == 5.0 and q9["reserve_equity"] == 20.0
    assert sum(x["dsra"] for x in r["rows"]) == 15.0


def test_inflation_is_a_visible_line_and_changes_the_total():
    flat, esc = run(), run(construction_inflation=0.05)
    assert flat["totals"]["escalation"] == 0 and esc["totals"]["escalation"] > 0
    assert esc["totals"]["base_uses"] == pytest.approx(flat["totals"]["base_uses"] + esc["totals"]["escalation"])


def test_balances_at_cod_equal_debt_drawn():
    r = run()
    assert sum(r["balances_at_cod"].values()) == pytest.approx(r["totals"]["debt_drawn"])


@pytest.mark.parametrize("kw,why", [
    (dict(fid_quarter=10), "fid not before cod"),
    (dict(cod_quarter=14), "cod past the horizon"),
    (dict(uses=[]), "no uses"),
    (dict(equity_first_ratio=1.5), "ratio"),
    (dict(tranches=[{"name": "a", "commitment": 10, "rate": None}]), "blank rate is not zero"),
    (dict(tranches=[{"name": "a", "commitment": 10, "rate": .05}, {"name": "a", "commitment": 10, "rate": .05}]), "duplicate"),
    (dict(grant_total=10_000.0), "grant above uses"),
    (dict(uses=[{"name": "x", "amount": 10, "start_quarter": 10, "duration_quarters": 9}]), "runs past horizon"),
])
def test_refusals(kw, why):
    with pytest.raises(ConstructionFinanceError):
        run(**kw)


def test_timebase():
    assert calendar_year(2027, 1) == 2027 and calendar_year(2027, 5) == 2028 and quarter_in_year(6) == 2
    a = annualise(run()["rows"], "base_uses", 2027)
    assert sum(a.values()) == pytest.approx(run()["totals"]["base_uses"])
    assert set(run()["annual"]["idc"]) <= {2027, 2028, 2029}


def test_parity_with_the_master_workbook():
    openpyxl = pytest.importorskip("openpyxl")
    f = Path(__file__).resolve().parents[3] / "gex-platform-enhanced/docs/Workbook-integration-GEX-spreadsheet/GEX_Master_Inception_to_COD_Workbook.xlsx"
    if not f.exists():
        pytest.skip("master workbook not in this checkout")
    wb = openpyxl.load_workbook(f, data_only=True)
    name = lambda n: wb[wb.defined_names[n].attr_text.split("!")[0]][wb.defined_names[n].attr_text.split("!")[1].replace("$", "")].value  # noqa: E731
    p = wb["Packages"]
    uses = [{"name": p.cell(r, 1).value, "amount": p.cell(r, 4).value, "start_quarter": p.cell(r, 6).value,
             "duration_quarters": p.cell(r, 7).value} for r in range(5, 19)]
    uses += [{"name": p.cell(r, 1).value, "amount": p.cell(r, 8).value, "start_quarter": p.cell(r, 6).value,
              "duration_quarters": p.cell(r, 7).value} for r in range(30, 39)]
    tr = [{"name": t, "commitment": name(c), "rate": name(f"{t}_r"), "upfront_fee": name(f"{t}_up"), "commitment_fee": name(f"{t}_cf")}
          for t, c in (("DFI", "DFI_C"), ("SEN", "SEN_C"), ("ECA", "ECA_C"))]
    q = wb["Quarterly"]
    lab = {q.cell(r, 1).value: r for r in range(1, q.max_row + 1)}
    r = construction_finance(quarters=24, fid_quarter=name("FIDQ"), cod_quarter=name("CODQ"), uses=uses, tranches=tr,
                             grant_total=name("GrantTotal"), equity_first_ratio=name("EqFirst"),
                             construction_inflation=name("ConsInfl"), dsra=q.cell(lab["DSRA funded at COD-1"], 3).value,
                             working_capital=q.cell(lab["Working capital funded at COD-1"], 3).value)
    pairs = {"Interest during construction": "idc", "Commitment fees (on undrawn)": "commitment_fees",
             "Upfront fees (at FID)": "upfront_fees", "TOTAL USES": "total_uses", "DEBT DRAWN": "debt_drawn",
             "Grants (pro rata to base uses)": "grants", "TOTAL EQUITY (sponsor and seed)": "total_equity"}
    for label, key in pairs.items():
        for x in r["rows"]:
            assert x[key] == pytest.approx(q.cell(lab[label], 3 + x["quarter"]).value, abs=1e-6), (label, x["quarter"])


def test_the_route_answers_and_refuses(service_client):
    body = {**BASE, "uses": BASE["uses"], "tranches": BASE["tranches"]}
    r = service_client.post("/api/v1/model/construction/finance", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["check"] < 1e-9 and r.json()["currency"] == "EUR"
    bad = service_client.post("/api/v1/model/construction/finance", json={**body, "fid_quarter": 10})
    assert bad.status_code == 422 and "fid_quarter" in bad.text
    blank = {**body, "tranches": [{"name": "a", "commitment": 10, "rate": float("nan")}]}
    assert service_client.post("/api/v1/model/construction/finance", json={**body, "equity_first_ratio": 2}).status_code == 422
