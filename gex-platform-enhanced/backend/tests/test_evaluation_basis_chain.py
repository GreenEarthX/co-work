"""The evaluation basis on the cost basis and the TEA (India demo v4, D1 step 2, JML 29 Nov 2026). Offline.

A cost basis saved under the owner's basis carries its currency and the basis's rate; a TEA run prices in that
currency, refuses a cost basis the basis no longer matches, and converts nothing. Before, the TEA engine applied the
USD->EUR benchmark to a USD run too (0.924 on every correlated cost).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app.core import calculation_chain as cc
from app.core.plant_builder import EQUIPMENT_CATALOG
from test_calculation_chain import CONFIG, RESULT, STATED, STATED_TEA, TERMS, _base, _cb

CAT = {i.id: i for i in EQUIPMENT_CATALOG}


def cb_record(configuration: dict) -> dict:
    return cc.cost_basis_record(project_id="p", owner_tenant="owner_co", configuration=configuration, result=RESULT,
                                product=cc.product_output(configuration, CAT), catalogue_hash="c" * 64,
                                previous=None, saved_by="eng", saved_by_function="ENGINEERING")

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from tea_engine import integrity                      # noqa: E402
from tea_engine.compute import run_tea                # noqa: E402
from tea_engine.models import TEAComputeRequest       # noqa: E402

USD = {"currency": "USD", "rate": 0.10, "rate_basis": "nominal", "source": "pack", "version": 1}
OWN = {"molecule": "E_METHANOL", "capacity_factor": 0.6, "power_price_eur_mwh": 0.0, "water_price_eur_m3": 2.0,
       "contingency_pct": 0.0, "project_life_years": 20, "labour_count": 1, "labour_cost_eur_year": 60_000,
       "equipment": [],
       "own_lines": [{"line_ref": "M-03", "kind": "AGGREGATE", "installed_cost_eur": 1_000_000, "quantity": 1}]}


# ── saving a cost basis under the basis ──

def test_without_a_basis_nothing_changes_and_the_cost_basis_is_eur():
    assert cc.apply_evaluation_basis(dict(CONFIG), None) == CONFIG
    assert cc.cost_basis_currency({"configuration": CONFIG}) == "EUR"


def test_the_basis_sets_the_currency_and_replaces_an_unstated_default_rate():
    cfg = cc.apply_evaluation_basis({**OWN, "wacc_pct": 0.09}, USD, rate_stated=False)    # the form's 9 % default
    assert (cfg["currency"], cfg["wacc_pct"]) == ("USD", 0.10)


@pytest.mark.parametrize("change, code", [({"wacc_pct": 0.08}, "RATE_CONFLICT"),
                                          ({"currency": "EUR", "wacc_pct": 0.10}, "CURRENCY_CONFLICT")])
def test_a_stated_rate_or_currency_that_differs_is_refused_not_overwritten(change, code):
    with pytest.raises(cc.ChainError) as e:
        cc.apply_evaluation_basis({**OWN, **change}, USD)
    assert e.value.code == code


def test_eur_catalogue_prices_never_enter_a_usd_cost_basis():
    with pytest.raises(cc.ChainError) as e:
        cc.apply_evaluation_basis({**CONFIG, "wacc_pct": 0.10}, USD)                        # catalogue equipment
    assert e.value.code == "CATALOGUE_CURRENCY"
    lines = OWN["own_lines"] + [{"line_ref": "C-1", "kind": "CATALOGUE", "catalogue_id": "SITE_PREP"}]
    with pytest.raises(cc.ChainError):
        cc.apply_evaluation_basis({**OWN, "own_lines": lines, "wacc_pct": 0.10}, USD)
    assert cc.apply_evaluation_basis({**OWN, "wacc_pct": 0.10}, USD)["currency"] == "USD"  # own lines only


# ── running the TEA ──

def test_a_cost_basis_the_basis_no_longer_matches_is_refused_before_a_run():
    old = {"version_number": 1, "configuration": {**CONFIG}}                                # EUR at 8 %
    with pytest.raises(cc.ChainError) as e:
        cc.check_evaluation_basis(old, USD)
    assert e.value.code == "BASIS_CHANGED"
    cc.check_evaluation_basis(old, None)                                                    # no basis: as before
    cc.check_evaluation_basis({"version_number": 2, "configuration": {**OWN, "currency": "USD", "wacc_pct": 0.10}},
                              USD)


def test_the_run_prices_in_the_cost_basis_currency_only_when_it_states_one():
    assert "base_currency" not in cc.tea_request(cb_record(CONFIG), fuel_id="E_METHANOL", pathway_id="p",
                                                 stated=STATED_TEA)
    body = cc.tea_request(cb_record({**CONFIG, "currency": "USD"}), fuel_id="E_METHANOL", pathway_id="p",
                          stated=STATED_TEA)
    assert body["base_currency"] == "USD"


class _Registry:
    ROW = {"ref_id": "9d0a6afe-40ee-490f-9e85-769302c501e7", "parameter_key": "co2_feedstock_price", "region": "DE",
           "pathway": "ANY", "state": "approved", "value_base": 208.0, "unit": "EUR/t"}

    def row(self, ref_id):
        return self.ROW if ref_id == self.ROW["ref_id"] else None

    def in_force(self, key, region, pathway="ANY"):
        return self.ROW


def test_a_usd_cost_basis_cannot_cite_a_eur_registry_price():
    src = f"registry row {_Registry.ROW['ref_id']}"
    assert cc.cite_registry("co2", src, 208.0, "t", _Registry(), "EUR") == src
    with pytest.raises(cc.ChainError) as e:
        cc.cite_registry("co2", src, 208.0, "t", _Registry(), "USD")
    assert e.value.code == "REGISTRY_CURRENCY_MISMATCH"


# ── the TEA engine converts nothing in a USD run ──

def test_a_usd_run_has_no_fx_even_when_the_eur_benchmark_is_sent():
    assert integrity.fx_benchmark("USD", 0.924) == 1.0
    assert integrity.usd_to_base_rate("USD", None, 0.924) == 1.0
    assert integrity.fx_benchmark("EUR", 0.95) == 0.95                                     # EUR keeps its benchmark
    with pytest.raises(ValueError):
        integrity.usd_to_base_rate("USD", 1.02, 0.924)                                     # no override applies
    with pytest.raises(ValueError):
        integrity.fx_benchmark("INR")                                                       # never a silent 1.0


def _run(ccy):
    body = cc.tea_request(cb_record({**CONFIG, **({"currency": ccy} if ccy else {})}), fuel_id="E_METHANOL",
                          pathway_id="p", stated=STATED_TEA)
    return run_tea(TEAComputeRequest(**{"project_id": "p", **body, "fx_benchmark_usd_to_eur": 0.924}))


def test_the_same_quote_lines_in_usd_give_the_same_numbers_labelled_usd():
    eur, usd = _run(None), _run("USD")
    assert (eur.cost_basis["currency"], usd.cost_basis["currency"]) == ("EUR", "USD")
    assert usd.lcop == pytest.approx(eur.lcop)
    assert usd.breakdown["capital_costs"]["fixed_capital"] == pytest.approx(eur.breakdown["capital_costs"]["fixed_capital"])
    assert usd.breakdown["exchange_rate"] == 1.0
    assert "No conversion" in usd.cost_basis["note"]


def test_a_usd_plausibility_flag_names_its_currency_and_the_comparison_rate():
    usd = integrity.plausibility_flags(1e9, 10.0, 100.0, currency="USD", usd_to_eur=0.924)
    assert len(usd) == 2 and all("USD/" in f and "compared in EUR at 0.924 EUR/USD" in f for f in usd)
    eur = integrity.plausibility_flags(1e9, 10.0, 100.0)
    assert len(eur) == 2 and all("EUR/" in f and "compared in" not in f for f in eur)


# ── step 3: one currency through financing and returns (alembic 135) ──

def _usd_chain():
    cb = {**_cb(), "configuration": {**CONFIG, "currency": "USD"}}
    base = _base(cb)
    base["tea_inputs"] = {**base["tea_inputs"], "analysis": {"cost_basis": {"currency": "USD"}}}
    fin = cc.financing_record(project_id="p", owner_tenant="owner_co", base_case=base, terms=TERMS, previous=None,
                              saved_by="cfo")
    return cb, base, fin


def test_a_run_that_recorded_no_currency_is_legacy_eur():
    assert cc.run_currency(_base(_cb())) == "EUR"
    assert cc.run_currency({"tea_inputs": {"analysis": {"cost_basis": {"currency": "USD"}}}}) == "USD"


def test_a_financing_case_records_its_runs_currency_and_old_hashes_hold():
    cb, base, fin = _usd_chain()
    assert fin["currency"] == "USD"
    legacy = {k: v for k, v in fin.items() if k != "currency"}                 # a case saved before 135
    assert cc._financing_hash(legacy) == cc.sha256({k: legacy.get(k) for k in (
        "project_id", "version_number", "tea_claim_id", "tea_cost_basis_hash", "fci_eur", "debt_eur",
        "interest_rate", "debt_tenor_years", "grant_eur", "terms", "supersedes_version_id", "case_id",
        "status", "limitations", "funding_plan", "uses_total_eur")})
    assert cc._financing_hash(fin) != cc._financing_hash(legacy)


def test_returns_inputs_carry_the_chain_currency_and_say_it():
    cb, base, fin = _usd_chain()
    out = cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, stated=STATED, project_capex_eur=None,
                            approved_gearing=None)
    assert out["currency"] == "USD"
    details = " ".join(str(c.get("detail", "")) for c in out["checks"])
    assert "USD 300,000,000" in details and "EUR " not in details
    assert {c["check"]: c["result"] for c in out["checks"]}["TEA: Cost basis and TEA in one currency"] == "PASS"


@pytest.mark.parametrize("which", ["financing", "run"])
def test_a_chain_that_mixes_currencies_is_refused(which):
    cb, base, fin = _usd_chain()
    if which == "financing":
        fin = {**fin, "currency": "EUR"}
    else:
        base = _base(cb)                                                         # a run that recorded EUR
    with pytest.raises(cc.ChainError) as e:
        cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, stated=STATED, project_capex_eur=None,
                          approved_gearing=None)
    assert e.value.code in ("CURRENCY_MISMATCH", "CHECKS_FAILED")


def test_a_returns_version_states_its_currency():
    from app.core import returns_cases as rc
    assert rc.currency_of({"input_versions": {"chain": {"currency": "USD"}}}) == "USD"
    assert rc.currency_of({"input_versions": None}) == "EUR"


# ── step 4: the engine is told the currency and the owner's rate ──

def test_returns_inputs_send_the_basis_currency_and_rate_to_the_engine():
    cb, base, fin = _usd_chain()
    cb = {**cb, "configuration": {**cb["configuration"], "wacc_pct": 0.10}}
    out = cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, stated=STATED, project_capex_eur=None,
                            approved_gearing=None, evaluation_basis=USD)
    assert (out["inputs"]["currency"], out["inputs"]["discount_rate"]) == ("USD", 0.10)
    legacy = cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, stated=STATED, project_capex_eur=None,
                               approved_gearing=None)
    assert "discount_rate" not in legacy["inputs"] and "currency" not in legacy["inputs"]


def test_returns_refuse_a_cost_basis_off_the_basis_and_a_typed_rate():
    cb, base, fin = _usd_chain()                                     # CONFIG discounts at 8 %
    with pytest.raises(cc.ChainError) as e:
        cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, stated=STATED, project_capex_eur=None,
                          approved_gearing=None, evaluation_basis=USD)
    assert e.value.code == "BASIS_CHANGED"
    cb = {**cb, "configuration": {**cb["configuration"], "wacc_pct": 0.10}}
    with pytest.raises(cc.ChainError) as e:
        cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, project_capex_eur=None, approved_gearing=None,
                          stated={**STATED, "discount_rate": {"value": 0.08, "source": "me"}}, evaluation_basis=USD)
    assert e.value.code == "CHAIN_CONFLICT"


# ── step 7: the workbook speaks the project's currency; its keys do not change ──

def test_the_workbook_labels_the_projects_currency_and_still_parses():
    import io

    from openpyxl import load_workbook

    from app.core import cost_workbook as cw
    data = cw.template(CAT, project_id="p", currency="USD")
    texts = {str(c.value) for ws in load_workbook(io.BytesIO(data)).worksheets for row in ws.iter_rows()
             for c in row if isinstance(c.value, str)}
    assert "Installed cost, whole line (USD)" in texts and "USD/MWh" in texts
    # Still EUR, truthfully: GEX's catalogue is priced in EUR (refused in a USD cost basis), and the external
    # metric codes are list keys, not labels.
    truthful = {"Unit price (EUR)", "CAPEX_EUR", "FCI_EUR", "OPEX_EUR_PER_YEAR", "LCOP_EUR_PER_KG"}
    assert not [t for t in texts if "EUR" in t and t not in truthful]
    assert "power_price_eur_mwh" in texts                                               # keys unchanged
    assert cw.parse(data, catalogue=CAT, project_id="p")["provided"] is False          # it still reads
    eur = {str(c.value) for ws in load_workbook(io.BytesIO(cw.template(CAT, project_id="p"))).worksheets
           for row in ws.iter_rows() for c in row if isinstance(c.value, str)}
    assert "Installed cost, whole line (EUR)" in eur                                    # a EUR project as before
