"""The calculation chain's rules (core/calculation_chain.py, JML 2026-11-18). Offline, no database."""
from __future__ import annotations

import pytest

from app.core import calculation_chain as cc
from app.core.plant_builder import EQUIPMENT_CATALOG

CAT = {i.id: i for i in EQUIPMENT_CATALOG}
CONFIG = {"molecule": "E_METHANOL", "capacity_factor": 0.6, "power_price_eur_mwh": 55.0, "water_price_eur_m3": 2.5,
          "contingency_pct": 0.1, "wacc_pct": 0.08, "project_life_years": 25, "labour_count": 45,
          "labour_cost_eur_year": 65_000,
          "equipment": [{"equipment_id": "PEM_ELEC_120MW", "quantity": 1},
                        {"equipment_id": "MEOH_SYNTH_50KT", "quantity": 1},
                        {"equipment_id": "SITE_PREP", "quantity": 1}]}
LINES = [{"equipment_id": "PEM_ELEC_120MW", "quantity": 1, "installed_cost_eur": 87_750_000, "annual_output_tonnes": 11_680},
         {"equipment_id": "MEOH_SYNTH_50KT", "quantity": 1, "installed_cost_eur": 38_640_000, "annual_output_tonnes": 50_000},
         {"equipment_id": "SITE_PREP", "quantity": 1, "installed_cost_eur": 15_000_000, "annual_output_tonnes": 0}]
RESULT = {"capex": {"total_capex_eur": 126_400_000},
          "opex": {"total_annual_opex_eur": 40_000_000, "annual_om_eur": 2_000_000, "annual_insurance_eur": 600_000},
          "output": {"annual_output_tonnes": 67_520, "total_annual_power_mwh": 630_720, "total_annual_water_m3": 0},
          "equipment_lines": LINES}
STATED_TEA = {"process_type": {"value": "Fluids", "basis": "liquid/gas process"},
              "loc_factor": {"value": 1.0, "basis": "local installed prices"},
              "feedstocks": {"hydrogen": {"on_site_t_per_year": 11_680, "basis": "electrolyser"},
                             "co2": {"on_site_t_per_year": 50_000, "basis": "capture unit"}}}
OWNER = "owner_co"


def _cb():
    product = cc.product_output(CONFIG, CAT)
    return {**cc.cost_basis_record(project_id="p", owner_tenant=OWNER, configuration=CONFIG, result=RESULT,
                                   product=product, catalogue_hash="c" * 64, previous=None, saved_by="eng",
                                   saved_by_function="ENGINEERING"), "saved_at": "2026-11-18"}


def _tea_inputs(cb, balance=None):
    return {"calculation_boundary": {"basis": "QUOTE_LINES"},
            "openpytea_config": {"equipment": [{"name": f"{l['equipment_id']} x{l['quantity']}",
                                                "purchased_cost": l["installed_cost_eur"]} for l in LINES]},
            "feedstock_balance": balance if balance is not None else [
                {"feedstock": "hydrogen", "status": "COVERED", "required_t_per_year": 5625.0,
                 "on_site_t_per_year": 11680.0, "on_site_basis": "electrolyser"}],
            "defaults_used": [{"name": "openpytea.osbl_factor", "value": 0.3, "basis": "default"}],
            "request": {"plant_process_type": "Fluids", "quote_plant": {"loc_factor": 1.0, "loc_factor_basis": "local",
                        "on_site_supply": {"hydrogen": {"t_per_year": 11680, "basis": "electrolyser"}},
                        "variable_opex": {}}}}


def _base(cb, **kw):
    return {"claim_id": "CLM-1", "state": "verified", "cost_basis_version_id": cb["version_id"],
            "cost_basis_sha256": cb["content_sha256"], "cost_basis_hash": "h" * 64, "capex_eur": 300e6,
            "opex_eur_per_year": 30e6, "nameplate_capacity": 50000.0, "run_by": "eng", "review_basis": "INDEPENDENT",
            "tea_inputs": _tea_inputs(cb), **kw}


TERMS = {"debt_eur": {"value": 180e6, "source": "term sheet draft"},
         "interest_rate": {"value": 0.06, "source": "indicative"},
         "debt_tenor_years": {"value": 15, "source": "indicative"}}


def test_product_output_counts_only_the_product_lines():
    p = cc.product_output(CONFIG, CAT)
    assert p["nameplate_t_per_year"] == 50000.0
    assert p["product_lines"] == ["MEOH_SYNTH_50KT"]      # the electrolyser makes H2, not methanol
    assert p["basis"] == "LITERAL_CAPACITY_NO_RUN_TIME"


def test_no_product_line_is_refused():
    with pytest.raises(cc.ChainError) as e:
        cc.product_output({**CONFIG, "equipment": [{"equipment_id": "PEM_ELEC_120MW"}]}, CAT)
    assert e.value.code == "NO_PRODUCT_LINE"


def test_cost_basis_hash_covers_configuration_and_result():
    a = _cb()
    b = cc.cost_basis_record(project_id="p", owner_tenant=OWNER, configuration={**CONFIG, "capacity_factor": 0.7},
                             result=RESULT, product=cc.product_output(CONFIG, CAT), catalogue_hash="c" * 64,
                             previous=None, saved_by="eng", saved_by_function="ENGINEERING")
    assert a["content_sha256"] != b["content_sha256"]
    nxt = cc.cost_basis_record(project_id="p", owner_tenant=OWNER, configuration=CONFIG, result=RESULT,
                               product=a["result"]["product"], catalogue_hash="c" * 64, previous=a, saved_by="eng",
                               saved_by_function="ENGINEERING")
    assert nxt["version_number"] == 2 and nxt["supersedes_version_id"] == a["version_id"]


def test_tea_request_prices_the_cost_basis_lines_in_quote_mode():
    r = cc.tea_request(_cb(), fuel_id="E_METHANOL", pathway_id="p:cb", stated=STATED_TEA)
    q = r["quote_plant"]
    assert [e["installed_cost"] for e in q["equipment"]] == [l["installed_cost_eur"] for l in LINES]
    assert q["contingency"] == 0.1 and q["operators_hired"] == 45
    assert q["operator_hourly_rate"] * 1960 == pytest.approx(65_000)
    # per-day at full rate: OpenPyTEA multiplies by 365 x utilisation, so the annual power is recovered
    assert q["variable_opex"]["electricity"]["consumption"] * 365 * 0.6 == pytest.approx(630_720)
    assert q["variable_opex"]["electricity"]["unit"] == "MWh/day" and "water" not in q["variable_opex"]
    assert set(q["on_site_supply"]) == {"hydrogen", "co2"} and r["plant_process_type"] == "Fluids"
    assert r["nameplate_capacity"] == 50000.0


@pytest.mark.parametrize("missing", ["process_type", "loc_factor"])
def test_tea_inputs_that_would_default_must_be_stated(missing):
    stated = {k: v for k, v in STATED_TEA.items() if k != missing}
    with pytest.raises(cc.ChainError) as e:
        cc.tea_request(_cb(), fuel_id="E_METHANOL", pathway_id="p", stated=stated)
    assert e.value.code == "TEA_INPUT_REQUIRED"


def test_a_feedstock_may_be_partly_on_site_and_partly_bought():
    stated = {**STATED_TEA, "feedstocks": {"co2": {"on_site_t_per_year": 50_000, "basis": "capture",
                                                   "price_eur_per_unit": 0.05, "unit": "kg/day",
                                                   "consumption_per_day": 32_500, "source": "supplier quote"}}}
    q = cc.tea_request(_cb(), fuel_id="E_METHANOL", pathway_id="p", stated=stated)["quote_plant"]
    assert "co2" in q["on_site_supply"] and q["variable_opex"]["co2"]["unit"] == "kg/day"


def test_differences_are_reported_and_physical_checks_are_judged():
    cb = _cb()
    checks = {c["check"]: c for c in cc.cost_basis_vs_tea(cb, _base(cb))}
    assert checks["TEA priced from this saved cost basis"]["result"] == "PASS"
    assert checks["TEA priced the cost basis's own lines (quote mode)"]["result"] == "PASS"
    assert checks["Every cost basis line priced in the TEA, at its installed cost"]["result"] == "PASS"
    assert checks["Feedstock balance: hydrogen"]["result"] == "PASS"
    capex = checks["CAPEX: Cost Basis vs TEA fixed capital"]
    assert capex["result"] == "REPORTED" and capex["difference"] == 300e6 - 126.4e6
    assert checks["Cost Basis screen output"]["result"] == "REPORTED"


def test_a_generic_train_a_missing_line_or_a_feedstock_shortfall_fails():
    cb = _cb()
    generic = _base(cb, tea_inputs=None)
    assert "TEA priced the cost basis's own lines (quote mode)" in cc.failed(cc.cost_basis_vs_tea(cb, generic))
    ti = _tea_inputs(cb)
    ti["openpytea_config"]["equipment"] = ti["openpytea_config"]["equipment"][:2]
    assert "Every cost basis line priced in the TEA, at its installed cost" in cc.failed(
        cc.cost_basis_vs_tea(cb, _base(cb, tea_inputs=ti)))
    short = _tea_inputs(cb, [{"feedstock": "co2", "status": "SHORTFALL", "required_t_per_year": 61875.0,
                              "on_site_t_per_year": 50000.0, "shortfall_t_per_year": 11875.0}])
    assert "Feedstock balance: co2" in cc.failed(cc.cost_basis_vs_tea(cb, _base(cb, tea_inputs=short)))


@pytest.mark.parametrize("reviewer,expected", [
    ({"user_id": "cfo", "company_id": OWNER, "business_function": "EXECUTIVE"}, "OWNER_INTERNAL"),
    ({"user_id": "ie", "company_id": "ie_co", "business_function": "ENGINEERING"}, "INDEPENDENT"),
])
def test_review_standing(reviewer, expected):
    assert cc.review_standing(reviewer=reviewer, run_by="eng", cost_basis_saved_by="eng", owner_tenant=OWNER,
                              appointed_ie=expected == "INDEPENDENT") == expected


@pytest.mark.parametrize("reviewer,code", [
    ({"user_id": "eng", "company_id": OWNER, "business_function": "EXECUTIVE"}, "SELF_REVIEW"),
    ({"user_id": "x", "company_id": OWNER, "business_function": "COMMERCIAL"}, "NOT_A_REVIEWER"),
    ({"user_id": "bank", "company_id": "bank_co", "business_function": "FINANCE_TREASURY"}, "NOT_A_REVIEWER"),
    ({"user_id": "ie", "company_id": OWNER, "business_function": "ENGINEERING"}, "NOT_A_REVIEWER"),
])
def test_review_refusals(reviewer, code):
    with pytest.raises(cc.ChainError) as e:
        cc.review_standing(reviewer=reviewer, run_by="eng", cost_basis_saved_by="eng", owner_tenant=OWNER,
                           appointed_ie=reviewer["user_id"] == "ie")
    assert e.value.code == code


def test_financing_needs_a_reviewed_base_case_and_sources():
    cb = _cb()
    with pytest.raises(cc.ChainError) as e:
        cc.financing_record(project_id="p", owner_tenant=OWNER, base_case=_base(cb, state="submitted"),
                            terms=TERMS, previous=None, saved_by="cfo")
    assert e.value.code == "TEA_NOT_REVIEWED"
    with pytest.raises(cc.ChainError) as e:
        cc.financing_record(project_id="p", owner_tenant=OWNER, base_case=_base(cb),
                            terms={**TERMS, "interest_rate": {"value": 0.06, "source": " "}}, previous=None,
                            saved_by="cfo")
    assert e.value.code == "SOURCE_REQUIRED"
    with pytest.raises(cc.ChainError) as e:
        cc.financing_record(project_id="p", owner_tenant=OWNER, base_case=_base(cb),
                            terms={**TERMS, "debt_eur": {"value": 301e6, "source": "x"}}, previous=None, saved_by="cfo")
    assert e.value.code == "DEBT_EXCEEDS_FCI"
    with pytest.raises(cc.ChainError) as e:
        cc.financing_record(project_id="p", owner_tenant=OWNER, base_case=_base(cb, tea_inputs=None), terms=TERMS,
                            previous=None, saved_by="cfo")
    assert e.value.code == "TEA_NOT_FROM_QUOTE_MODE"
    fin = cc.financing_record(project_id="p", owner_tenant=OWNER, base_case=_base(cb), terms=TERMS, previous=None,
                              saved_by="cfo")
    assert fin["fci_eur"] == 300e6 and fin["terms"]["debt_eur"]["verification_status"] == "ASSUMPTION"


def _fin(cb):
    return cc.financing_record(project_id="p", owner_tenant=OWNER, base_case=_base(cb), terms=TERMS, previous=None,
                               saved_by="cfo")


STATED = {"product_price_eur_t": {"value": 1200, "source": "registry market_spot_price"},
          "tax_rate": {"value": 0.25, "source": "owner"}, "depreciation_years": {"value": 20, "source": "owner"},
          "cost_of_equity": {"value": 0.12, "source": "owner"}}


def test_returns_inputs_come_from_the_chain():
    cb = _cb()
    out = cc.returns_inputs(cost_basis=cb, base_case=_base(cb), financing=_fin(cb), stated=STATED,
                            project_capex_eur=250e6, approved_gearing={"value": 0.65, "ref_id": "R", "source": "OIES"})
    i = out["inputs"]
    assert i["fci_eur"] == 300e6 and i["opex_y1_eur"] == 30e6 and i["operating_years"] == 25
    assert i["debt_eur"] == 180e6 and i["revenue_y1_eur"] == 1200 * 50000 * 0.6
    checks = {c["check"]: c["result"] for c in out["checks"]}
    assert checks["FCI = reviewed TEA CAPEX"] == "PASS"
    assert checks["Project record CAPEX vs reviewed TEA CAPEX"] == "REPORTED"
    assert {s for s in out["source_versions"]} == {"cost_basis", "tea_base_case", "financing_case"}
    names = {a["name"] for a in out["remaining_assumptions"]}
    assert {"product_price_eur_t", "tax_rate", "financing.debt_eur", "cost_basis.capacity_factor"} <= names


def test_a_chain_figure_cannot_be_stated():
    cb = _cb()
    with pytest.raises(cc.ChainError) as e:
        cc.returns_inputs(cost_basis=cb, base_case=_base(cb), financing=_fin(cb),
                          stated={**STATED, "fci_eur": {"value": 250e6, "source": "record"}},
                          project_capex_eur=None, approved_gearing=None)
    assert e.value.code == "CHAIN_CONFLICT"


def test_a_broken_link_is_refused():
    cb = _cb()
    fin = _fin(cb)
    with pytest.raises(cc.ChainError) as e:
        cc.returns_inputs(cost_basis=cb, base_case=_base(cb, claim_id="CLM-OTHER"), financing=fin, stated=STATED,
                          project_capex_eur=None, approved_gearing=None)
    assert e.value.code == "CHAIN_BROKEN"
    with pytest.raises(cc.ChainError) as e:
        cc.returns_inputs(cost_basis=cb, base_case=_base(cb, cost_basis_version_id="other"), financing=fin,
                          stated=STATED, project_capex_eur=None, approved_gearing=None)
    assert e.value.code == "CHAIN_BROKEN"


def test_only_an_independent_review_publishes():
    cb = _cb()
    with pytest.raises(cc.ChainError) as e:
        cc.returns_inputs(cost_basis=cb, base_case=_base(cb, review_basis="OWNER_INTERNAL"), financing=_fin(cb),
                          stated=STATED, project_capex_eur=None, approved_gearing=None)
    assert e.value.code == "REVIEW_NOT_INDEPENDENT"


def test_a_failed_check_blocks_publication():
    cb = _cb()
    short = _tea_inputs(cb, [{"feedstock": "co2", "status": "NOT_COVERED", "required_t_per_year": 1.0}])
    base = _base(cb, tea_inputs=short)
    fin = cc.financing_record(project_id="p", owner_tenant=OWNER, base_case=base, terms=TERMS, previous=None,
                              saved_by="cfo")
    with pytest.raises(cc.ChainError) as e:
        cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, stated=STATED,
                          project_capex_eur=None, approved_gearing=None)
    assert e.value.code == "CHECKS_FAILED"


def test_tea_defaults_are_listed_and_the_previous_version_is_reconciled():
    cb = _cb()
    prev = {"version_id": "v1", "version_number": 1, "content_sha256": "c5de", "withdrawal": {"reason": "boundary"},
            "inputs": {"fci_eur": 175e6, "opex_y1_eur": 52e6, "operating_years": 25}, "results": {"unlevered_irr": -0.1}}
    out = cc.returns_inputs(cost_basis=cb, base_case=_base(cb), financing=_fin(cb), stated=STATED,
                            project_capex_eur=None, approved_gearing=None, previous=prev)
    names = {a["name"] for a in out["remaining_assumptions"]}
    assert {"tea.openpytea.osbl_factor", "tea.loc_factor", "tea.on_site.hydrogen"} <= names
    r = out["reconciliation_vs_previous"]
    assert r["previous_withdrawn"] and r["previous_withdrawal_reason"] == "boundary"
    assert {row["item"] for row in r["inputs_changed"]} >= {"fci_eur", "opex_y1_eur"}


def test_every_tea_request_field_is_accepted_by_the_platform_route():
    """The chain's TEA body must pass the platform route's no-extras rule (it caught plant_process_type)."""
    from app.api.v1.routes_tea import ComputeRequest
    ComputeRequest(**cc.tea_request(_cb(), fuel_id="E_METHANOL", pathway_id="p", stated=STATED_TEA))


def test_a_test_accounts_review_is_test_and_unlocks_nothing():
    ie = {"user_id": "test_ie", "company_id": "foxwell_test", "business_function": "ENGINEERING"}
    assert cc.review_standing(reviewer=ie, run_by="eng", cost_basis_saved_by="eng", owner_tenant=OWNER,
                              appointed_ie=True, test_account=True) == "TEST"
    assert cc.review_standing(reviewer=ie, run_by="eng", cost_basis_saved_by="eng", owner_tenant=OWNER,
                              appointed_ie=True) == "INDEPENDENT"
    cb = _cb()
    base = _base(cb, review_basis="TEST")
    with pytest.raises(cc.ChainError) as e:
        cc.promotion_record(draft={"status": "DRAFT", "limitations": [], "terms": TERMS, "project_id": "p",
                                   "owner_tenant_id": OWNER, "case_id": "c1", "version_id": "d1"},
                            base_case=base, previous={"version_number": 1, "version_id": "d1"}, saved_by="cfo")
    assert e.value.code == "REVIEW_NOT_INDEPENDENT"
    fin = cc.financing_record(project_id="p", owner_tenant=OWNER, base_case={**base, "review_basis": "INDEPENDENT"},
                              terms=TERMS, previous=None, saved_by="cfo")
    with pytest.raises(cc.ChainError) as e:
        cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, stated={}, project_capex_eur=None,
                          approved_gearing=None)
    assert e.value.code == "REVIEW_NOT_INDEPENDENT"


def _cb_with_categories():
    lines = [{**l, "category": CAT[l["equipment_id"]].category} for l in LINES]
    result = {**RESULT, "equipment_lines": lines}
    return {**cc.cost_basis_record(project_id="p", owner_tenant=OWNER, configuration=CONFIG, result=result,
                                   product=cc.product_output(CONFIG, CAT), catalogue_hash="c" * 64, previous=None,
                                   saved_by="eng", saved_by_function="ENGINEERING"), "saved_at": "2026-11-19"}


def test_osbl_priced_by_the_lines_sets_openpyteas_factor_to_zero_and_says_why():
    cb = _cb_with_categories()                                  # SITE_PREP is INFRASTRUCTURE: OSBL
    assert cc.osbl_kind(cb["result"]["equipment_lines"][2]) == "INFRASTRUCTURE"
    assert cc.osbl_kind(cb["result"]["equipment_lines"][0]) is None          # the electrolyser is ISBL
    q = cc.tea_request(cb, fuel_id="E_METHANOL", pathway_id="p:cb", stated=STATED_TEA)["quote_plant"]
    assert q["osbl_factor"] == 0.0 and "SITE_PREP" in q["osbl_factor_basis"]


def test_a_tea_that_added_the_osbl_factor_on_top_of_osbl_lines_fails():
    cb = _cb_with_categories()
    ti = _tea_inputs(cb)                                       # a run with no stated OSBL factor (as v2 was)
    check = cc.osbl_check(cb, ti)
    assert check["result"] == "FAIL" and "on top" in check["detail"]
    ti["request"]["quote_plant"]["osbl_factor"] = 0.0
    assert cc.osbl_check(cb, ti)["result"] == "REPORTED"


def test_feed_units_are_isbl_and_without_osbl_lines_the_default_applies():
    assert cc.osbl_kind({"equipment_id": "CO2_CAPTURE_50KT", "category": "UTILITIES"}) is None
    assert cc.osbl_kind({"equipment_id": "WATER_TREATMENT_500M3", "category": "UTILITIES"}) == "UTILITIES"
    cb = _cb()                                                 # no categories: no OSBL line recognised
    assert cc.osbl_rule(cb) is None
    assert "osbl_factor" not in cc.tea_request(cb, fuel_id="E_METHANOL", pathway_id="p", stated=STATED_TEA)["quote_plant"]


# ── Who reads the chain (JML, 23 Nov 2026: the client's, not GEX staff's) ─────────

@pytest.mark.parametrize("basis,appointed,allowed", [
    ("owner", False, True),
    ("platform_admin", False, False),      # GEX staff: R0P opens gates and evidence, not the chain
    ("shared", False, False),              # a shared reader reads the returns version instead
    ("none", True, True),                  # the independent engineer appointed on the project
])
def test_who_reads_the_chain(basis, appointed, allowed):
    from app.api.v1.routes_calculation_chain import chain_read_allowed
    assert chain_read_allowed(basis, appointed) is allowed


def test_every_chain_read_route_uses_the_one_check():
    import ast, inspect
    from app.api.v1 import routes_calculation_chain as m
    tree = ast.parse(inspect.getsource(m))
    gets = [f for f in tree.body if isinstance(f, ast.FunctionDef) and any(
        isinstance(d, ast.Call) and getattr(d.func, "attr", "") == "get"
        and getattr(d.func.value, "id", "") == "chain_router" for d in f.decorator_list)]
    assert gets, "no GET routes found on chain_router"
    # The one route that is NOT a chain read: the TEA run a returns version cites, for that
    # version's readers (JML, 26 Nov 2026, Q7 a). It has its own, narrower check.
    cited = {"returns_tea_report": "tea_report_allowed"}
    # The TEA results screen (Phase 2, 29 Nov 2026): the chain's check first, and for a reader it refuses, the cited
    # rule — never its own decision.
    both = {"tea_results"}
    for f in gets:
        calls = {n.func.id for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        if f.name in both:
            assert {"_chain_reader", "tea_report_allowed"} <= calls, f"{f.name} must use both checks"
            continue
        need = cited.get(f.name, "_chain_reader")
        assert need in calls, f"{f.name} reads the chain without {need}"
        if f.name in cited:
            assert "_chain_reader" not in calls


@pytest.mark.parametrize("chain_reader,readable,cites,allowed", [
    (True, False, False, True),      # owner: any run
    (False, True, True, True),       # active RETURNS share (or appointed engineer) on a version that cites a run
    (False, True, False, False),     # the version cites no run
    (False, False, True, False),     # no share on that version, or it is withdrawn
])
def test_who_reads_the_tea_run_a_returns_version_cites(chain_reader, readable, cites, allowed):
    from app.api.v1.routes_calculation_chain import tea_report_allowed
    assert tea_report_allowed(chain_reader, readable, cites) is allowed


# ── E3 (India demo, 27 Nov 2026): stated D&E factor and fixed-OPEX components ──────────────

def test_a_stated_de_factor_and_fixed_opex_reach_the_engine_with_their_bases():
    stated = {**STATED_TEA, "de_factor": {"value": 0, "basis": "engineering is line 9"},
              "fixed_opex": {"rent_of_land_costs": {"value": 0, "basis": "owned site"},
                             "RnD_costs": {"value": 0, "basis": "no R&D charge"}}}
    q = cc.tea_request(_cb(), fuel_id="E_METHANOL", pathway_id="p", stated=stated)["quote_plant"]
    assert (q["de_factor"], q["de_factor_basis"]) == (0.0, "engineering is line 9")
    assert q["fixed_opex_basis"] == {"rent_of_land_costs": "owned site", "RnD_costs": "no R&D charge"}
    assert q["fixed_opex_components"]["RnD_costs"] == 0.0
    _repo_on_path()
    from tea_engine.models import TEAComputeRequest          # the engine accepts every field sent
    TEAComputeRequest(**{"project_id": "p", **cc.tea_request(_cb(), fuel_id="E_METHANOL", pathway_id="p",
                                                             stated=stated)})


@pytest.mark.parametrize("extra, code", [
    ({"de_factor": {"value": 0}}, "TEA_INPUT_REQUIRED"),
    ({"de_factor": {"value": 3, "basis": "x"}}, "TEA_INPUT_INVALID"),
    ({"fixed_opex": {"maintenance_costs": {"value": 0, "basis": "x"}}}, "TEA_INPUT_INVALID"),
    ({"fixed_opex": {"rent_of_land_costs": {"value": 0}}}, "TEA_INPUT_REQUIRED"),
    ({"fixed_opex": {"rent_of_land_costs": {"value": -1, "basis": "x"}}}, "TEA_INPUT_INVALID"),
])
def test_a_stated_e3_input_needs_a_basis_a_valid_value_and_a_stateable_name(extra, code):
    with pytest.raises(cc.ChainError) as e:
        cc.tea_request(_cb(), fuel_id="E_METHANOL", pathway_id="p", stated={**STATED_TEA, **extra})
    assert e.value.code == code


def test_nothing_stated_sends_none_of_the_e3_fields():
    q = cc.tea_request(_cb(), fuel_id="E_METHANOL", pathway_id="p", stated=STATED_TEA)["quote_plant"]
    assert not {"de_factor", "de_factor_basis", "fixed_opex_basis"} & set(q)


def _repo_on_path():
    import sys
    from pathlib import Path
    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.insert(0, root)


def test_the_stateable_components_are_openpyteas_own_names():
    _repo_on_path()
    from tea_engine.models.tea import FIXED_OPEX_COMPONENT_KEYS
    assert set(cc.FIXED_OPEX_STATEABLE) <= set(FIXED_OPEX_COMPONENT_KEYS)
    assert not {"maintenance_costs", "taxes_insurance_costs"} & set(cc.FIXED_OPEX_STATEABLE)


def test_a_value_the_engine_lists_as_stated_is_labelled_stated_not_a_default():
    base = {"tea_inputs": {"request": {"quote_plant": {"loc_factor": 1.0}}, "defaults_used": [
        {"name": "quote.de_factor", "value": 0.0, "basis": "STATED: engineering is line 9"},
        {"name": "openpytea.supervision", "value": 0.25, "basis": "x operating labour"}]}}
    rows = {r["name"]: r["verification_status"] for r in cc.tea_stated_assumptions(base)}
    assert rows["tea.quote.de_factor"] == "STATED"
    assert rows["tea.openpytea.supervision"] == "OPENPYTEA_DEFAULT"


# ── India demo, JML 27 Nov 2026: a TEST review counts only in a TEST world; "not checked" is reported ──

def test_a_test_review_publishes_only_on_a_test_project_and_says_so():
    cb = _cb()
    base = _base(cb, review_basis="TEST")
    fin = cc.financing_record(project_id="p", owner_tenant=OWNER, base_case=base, terms=TERMS, previous=None,
                              saved_by="cfo")
    with pytest.raises(cc.ChainError) as e:                     # a real project: unchanged, refused
        cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, stated=STATED, project_capex_eur=None,
                          approved_gearing=None)
    assert e.value.code == "REVIEW_NOT_INDEPENDENT"
    out = cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, stated=STATED, project_capex_eur=None,
                            approved_gearing=None, test_world=True)
    first = out["checks"][0]
    assert first["check"] == "Review basis" and first["result"] == "REPORTED" and first["test_fixture"]
    assert "Not an independent review" in first["detail"]
    owner_review = _base(cb, review_basis="OWNER_INTERNAL")      # a TEST world opens nothing else
    with pytest.raises(cc.ChainError):
        cc.returns_inputs(cost_basis=cb, base_case=owner_review, financing=fin, stated=STATED,
                          project_capex_eur=None, approved_gearing=None, test_world=True)


def test_financing_standing_and_seed_follow_the_same_rule():
    cb = _cb()
    base = _base(cb, review_basis="TEST")
    fin = {**cc.financing_record(project_id="p", owner_tenant=OWNER, base_case=base, terms=TERMS, previous=None,
                                 saved_by="cfo"), "saved_at": "2026-11-27"}
    assert cc.financing_standing(fin, [base], [fin])["standing"] == "NOT_ELIGIBLE"
    st = cc.financing_standing(fin, [base], [fin], test_world=True)
    assert st["standing"] == "ELIGIBLE" and st["test_fixture"] and "TEST" in st["reasons"][0]
    assert not cc.returns_seed([base], [fin], [cb])["publishable"]
    assert cc.returns_seed([base], [fin], [cb], test_world=True)["publishable"]
    assert [l["code"] for l in cc.draft_limitations(base, TERMS)] == ["TEA_NOT_INDEPENDENTLY_REVIEWED"]
    assert cc.draft_limitations(base, TERMS, test_world=True) == []


def test_a_test_world_needs_every_account_of_the_owner_to_be_a_fixture(monkeypatch):
    from app.core import reviewer_authority as ra
    rows = {"demo_co": [{"activated_by": "TEST_FIXTURE_INDIA_DEMO"}, {"activated_by": "TEST_FIXTURE_INDIA_DEMO"}],
            "mixed_co": [{"activated_by": "TEST_FIXTURE_INDIA_DEMO"}, {"activated_by": "SEED_GRANDFATHERED"}],
            "real_co": [{"activated_by": None}], "empty_co": []}
    monkeypatch.setattr(ra, "_rows", lambda sql, params: rows[params["c"]])
    assert ra.is_test_company("demo_co")
    assert not ra.is_test_company("mixed_co") and not ra.is_test_company("real_co")
    assert not ra.is_test_company("empty_co") and not ra.is_test_company(None)


def test_a_product_with_no_process_function_is_reported_not_checked():
    cb = _cb()
    ti = _tea_inputs(cb, [{"detail": "No process function for H2: the feedstock balance is not checked.",
                           "status": "UNKNOWN_MOLECULE", "feedstock": None}])
    checks = {c["check"]: c for c in cc.cost_basis_vs_tea(cb, _base(cb, tea_inputs=ti))}
    fb = checks["Feedstock balance"]
    assert fb["result"] == "REPORTED" and fb["not_checked"] and "Not checked" in fb["detail"]
    assert "Feedstock balance" not in cc.failed(list(checks.values()))
    worse = _tea_inputs(cb, [{"feedstock": "co2", "status": "SOMETHING_ELSE"}])     # any other status still fails
    assert "Feedstock balance: co2" in cc.failed(cc.cost_basis_vs_tea(cb, _base(cb, tea_inputs=worse)))


# ── the record-CAPEX check in words and currency-safe (found recording the India film, 30 Nov 2026) ──

def test_a_missing_project_capex_reads_in_words_not_raw_keys():
    cb = _cb()
    out = cc.returns_inputs(cost_basis=cb, base_case=_base(cb), financing=_fin(cb), stated=STATED,
                            project_capex_eur=None, approved_gearing={"value": 0.65, "ref_id": "R", "source": "OIES"})
    c = next(c for c in out["checks"] if c["check"] == "Project record CAPEX vs reviewed TEA CAPEX")
    assert c["result"] == "MISSING"
    assert c["detail"] == "project record: not stated; reviewed TEA: EUR 300,000,000"
    assert "_eur" not in c["detail"]


def test_a_eur_project_capex_is_not_compared_with_a_usd_chain():
    import copy
    cb = copy.deepcopy(_cb())
    cb["configuration"]["currency"] = "USD"
    base = copy.deepcopy(_base(cb))
    base.setdefault("tea_inputs", {}).setdefault("request", {})["base_currency"] = "USD"
    fin = {**_fin(cb), "currency": "USD"}
    out = cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin, stated=STATED,
                            project_capex_eur=250e6, approved_gearing={"value": 0.65, "ref_id": "R", "source": "OIES"})
    c = next(c for c in out["checks"] if c["check"] == "Project record CAPEX vs reviewed TEA CAPEX")
    assert c["result"] == "REPORTED" and "difference" not in c
    assert c["detail"] == "Not compared: the project record states CapEx in EUR, this chain is in USD."


# ── OSBL with a whole-plant total and a boundary that excludes a scope (Hydreen Punjab 1, 10 Dec 2026) ──

def _whole_plant(boundary: dict) -> dict:
    return {"version_number": 2, "configuration": {"plant_boundary": {k: {"value": v} for k, v in boundary.items()}},
            "result": {"equipment_lines": [{"equipment_id": "HYD-01", "kind": "AGGREGATE", "scope": "WHOLE_PLANT",
                                            "installed_cost_eur": 7.72e7}]}}


@pytest.mark.parametrize("power", ["EXCLUDED", "NOT_APPLICABLE"])
def test_a_whole_plant_total_with_a_scope_outside_the_boundary_adds_no_osbl_factor(power):
    rule = cc.osbl_rule(_whole_plant({"scope.power_infrastructure": power, "scope.site_civil": "INCLUDED",
                                      "scope.storage_logistics": "INCLUDED"}))
    assert rule["factor"] == 0.0
    assert "site civil, storage logistics INCLUDED" in rule["basis"] and "power infrastructure outside" in rule["basis"]


@pytest.mark.parametrize("answer", ["UNKNOWN", None])
def test_an_open_scope_keeps_openpyteas_default(answer):
    b = {"scope.power_infrastructure": "INCLUDED", "scope.site_civil": answer, "scope.storage_logistics": "INCLUDED"}
    assert cc.osbl_rule(_whole_plant({k: v for k, v in b.items() if v is not None})) is None


def test_all_three_included_still_reads_as_inside_the_total():
    rule = cc.osbl_rule(_whole_plant({k: "INCLUDED" for k in cc.OSBL_BOUNDARY_SCOPES}))
    assert rule["factor"] == 0.0 and "outside" not in rule["basis"]
