"""The GreenMesh attribute chain, read-only (core/attribute_chain.py; India demo v4 Phase 4, D4: JML 30 Nov 2026).

What it must never do: show an attribute as recorded when GreenMesh holds no record for it, show a premium as earned,
show a reference premium figure in another currency, or carry a fuel name in code. Offline: no database.
"""
from __future__ import annotations

import ast
from pathlib import Path

from app.core import attribute_chain as ac

CATALOGUE = [{"fuel_id": "FUEL_A", "label": "Fuel A", "legacy_aliases_json": '["fa", "intermediate"]'},
             {"fuel_id": "FUEL_B", "label": "Fuel B", "legacy_aliases_json": "[]"}]
NO_CUSTODY = {"periods": 0, "closed_periods": 0, "lots": 0, "lot_kg": 0.0, "allocated_kg": 0.0, "ppas": 0,
              "facility_profiles": 0, "generation_readings": 0, "inputs_by_type": {}}


def _parent(custody=None, boundary=None):
    return {"role": "PARENT", "custody": custody or dict(NO_CUSTODY), "tokens": [], "contracts": [],
            "project": {"project_id": "p_parent", "project_name": "Parent", "molecule": "FUEL_A"},
            "run": {"claim_id": "CLM-1", "tea_inputs": {"request": {"quote_plant": {"variable_opex": {
                "electricity": {"unit": "MWh/day", "price": 0.0, "consumption": 120.0}}}}}},
            "cost_basis": {"version_number": 1, "configuration": {"capacity_factor": 0.5, "plant_boundary": boundary or {
                "scope.power_infrastructure": {"value": "INCLUDED"}}}, "result": {"product": {"nameplate_t_per_year": 100}}}}


def _sub(custody=None, tokens=None, contracts=None):
    return {"role": "SUBPROJECT", "custody": custody or dict(NO_CUSTODY), "tokens": tokens or [],
            "contracts": contracts or [],
            "project": {"project_id": "p_sub", "project_name": "Sub", "molecule": "FUEL_B"},
            "transfer_in": {"version_number": 1, "streams": [
                {"stream": "intermediate", "quantity": 50.0, "unit": "t/yr"},
                {"stream": "electricity", "quantity": 700.0, "unit": "MWh/yr"}]},
            "run": {"claim_id": "CLM-2", "tea_inputs": {"feedstock_balance": [
                {"feedstock": "intermediate", "purchased": False, "on_site_t_per_year": 50.0, "required_t_per_year": 45},
                {"feedstock": "carbon_input", "purchased": True, "purchased_t_per_year": 900.0, "required_t_per_year": 880}]}},
            "cost_basis": {"version_number": 1, "configuration": {"capacity_factor": 0.5, "plant_boundary": {
                "boundary.carbon_input": {"value": "PURCHASED"}, "boundary.intermediate": {"value": "INTERNAL_TRANSFER"}}},
                "result": {"product": {"nameplate_t_per_year": 400}}}}


PREMIUMS = [{"pathway": "FUEL_A", "currency": "EUR", "state": "proposed"},
            {"pathway": "FUEL_B", "currency": "EUR", "state": "proposed"},
            {"pathway": "FUEL_C", "currency": "EUR", "state": "approved"}]


def _chain(parent=None, sub=None, premium_rows=PREMIUMS, currency="USD"):
    return ac.assemble(project={"project_id": "p_sub"}, segments=[parent or _parent(), sub or _sub()], evidence=[],
                       premium_rows=premium_rows, rules=[], currency=currency, catalogue=CATALOGUE)


def _links(d, role):
    return next(s for s in d["segments"] if s["role"] == role)["links"]


def test_before_production_nothing_is_recorded_certified_or_earned():
    d = _chain()
    assert d["stage"] == "BEFORE_PRODUCTION"
    assert "no attribute record" in d["statement"] and "no premium is earned" in d["statement"]
    states = {l["attribute"]["state"] for s in d["segments"] for l in s["links"]}
    assert "RECORDED" not in states and "VERIFIED" not in states
    assert d["premium"]["status"] == "PENDING" and d["premium"]["applied"] == {"value": 0, "currency": "USD"}
    assert d["mass_balance"]["lots"] == 0 and "nothing to balance" in d["mass_balance"]["label"]


def test_a_reference_premium_in_another_currency_is_counted_never_shown_as_a_figure():
    p = _chain()["premium"]
    assert p["reference"] == {"proposed": 2, "in_force": 0, "currencies": ["EUR"], "label": p["reference"]["label"]}
    assert "no figure is shown" in p["reference"]["label"]
    assert "EUR" not in p["reference"]["label"]            # the label names no other currency (the film shows none)
    assert not any(k in p["reference"] for k in ("value", "value_base", "value_low", "value_high"))


def test_an_approved_premium_is_counted_in_force_and_still_earns_nothing():
    p = _chain(premium_rows=[{"pathway": "FUEL_B", "currency": "USD", "state": "approved"}])["premium"]
    assert (p["reference"]["in_force"], p["reference"]["currencies"]) == (1, [])
    assert p["applied"]["value"] == 0


def test_the_planned_chain_follows_the_records_in_flow_order():
    d = _chain()
    parent, sub = _links(d, "PARENT"), _links(d, "SUBPROJECT")
    assert [(l["kind"], l["stream"], (l.get("origin") or {}).get("code")) for l in parent] == [
        ("INPUT", "electricity", "ON_SITE"), ("PRODUCT", "FUEL_A", None)]
    assert parent[1]["planned"]["value"] == 50.0 and parent[1]["label"] == "Fuel A"
    assert [(l["stream"], (l.get("origin") or {}).get("code")) for l in sub] == [
        ("electricity", "INTERNAL_TRANSFER"), ("intermediate", "INTERNAL_TRANSFER"),
        ("carbon_input", "PURCHASED"), ("FUEL_B", None)]
    assert sub[1]["label"] == "Fuel A"                  # named by the catalogue's alias, not by code
    assert sub[0]["planned"] == {"value": 700.0, "unit": "MWh/yr", "source": "internal transfer v1"}


def test_on_site_power_without_a_ppa_says_it_cannot_be_checked():
    power = _links(_chain(), "PARENT")[0]
    assert power["attribute"]["state"] == "NOT_RECORDED"
    assert "PPAs only" in power["attribute"]["detail"] and "cannot be" in power["attribute"]["detail"]


def test_a_transfer_is_not_a_token_and_records_nothing():
    a = _links(_chain(), "SUBPROJECT")[1]["attribute"]
    assert a["state"] == "NOT_RECORDED" and "not a token" in a["detail"]


def test_a_purchased_input_with_no_consignment_is_not_identified_and_with_one_is_recorded():
    assert _links(_chain(), "SUBPROJECT")[2]["attribute"]["state"] == "NOT_IDENTIFIED"
    held = dict(NO_CUSTODY, inputs_by_type={"CARBON_INPUT": 3})
    a = _links(_chain(sub=_sub(custody=held)), "SUBPROJECT")[2]["attribute"]
    assert a["state"] == "RECORDED" and a["detail"].startswith("3 consignment")


def test_a_token_is_not_an_attribute_record():
    d = _chain(sub=_sub(tokens=[{"verification_state": "UNVERIFIED"}],
                        contracts=[{"contract_ref": "T-1", "kind": "trade", "trade_status": "confirmed"}]))
    product = _links(d, "SUBPROJECT")[-1]
    assert product["attribute"]["state"] == "NOT_RECORDED" and "a token is not an attribute record" in \
        product["attribute"]["detail"]
    assert product["tokens"] == {"UNVERIFIED": 1} and product["confirmed_trades"] == ["T-1"]


def test_recorded_lots_change_the_stage_and_the_product_link():
    held = dict(NO_CUSTODY, periods=1, lots=2, lot_kg=5000.0, allocated_kg=1000.0)
    d = _chain(sub=_sub(custody=held))
    assert d["stage"] == "RECORDING" and d["mass_balance"]["lots"] == 2
    assert _links(d, "SUBPROJECT")[-1]["attribute"]["state"] == "RECORDED"
    assert d["premium"]["applied"]["value"] == 0                      # lots alone earn no premium


def test_a_segment_this_reader_may_not_read_is_withheld():
    d = ac.assemble(project={"project_id": "p_parent"}, segments=[_parent(), {"project_id": "p_sub", "role":
                    "SUBPROJECT", "withheld": True}], evidence=[], premium_rows=[], rules=[], currency="USD")
    sub = d["segments"][1]
    assert sub["withheld"] is True and "links" not in sub


def test_only_the_certification_evidence_is_listed_with_its_reviewer_note():
    d = ac.assemble(project={"project_id": "p_sub"}, segments=[_sub()], premium_rows=[], rules=[], currency="USD",
                    evidence=[{"project_id": "p_sub", "evidence_key": "ghg_methodology_memo", "status": "REJECTED",
                               "verified_by": None, "notes": "FINDING CR-01"},
                              {"project_id": "p_sub", "evidence_key": "take_or_pay_floor", "status": "SUBMITTED"}])
    assert d["evidence"] == [{"project_id": "p_sub", "key": "ghg_methodology_memo", "label": "GHG methodology memo",
                              "status": "REJECTED", "verified": False, "note": "FINDING CR-01"}]


def test_the_module_names_no_fuel():
    """Fuel-neutral (plan v0.2 §2.3): no catalogue code or alias in any string the module carries."""
    names = {"h2", "hydrogen", "methanol", "e_methanol", "e-methanol", "nh3", "ammonia", "saf", "e_nh3", "hvo",
             "e_methane", "co2"}
    tree = ast.parse(Path(ac.__file__).read_text())
    words = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            words |= {w.strip(".,:;()'\"").lower() for w in node.value.split()}
    assert not names & words, names & words


def test_power_from_outside_the_plant_reads_as_purchased_and_names_the_grid_rules():
    grid = _parent(boundary={"scope.power_infrastructure": {"value": "EXCLUDED"}})
    power = _links(_chain(parent=grid), "PARENT")[0]
    assert power["origin"]["code"] == "PURCHASED"
    assert power["attribute"]["state"] == "NOT_IDENTIFIED" and "grid rules" in power["attribute"]["detail"]
    with_ppa = _parent(custody=dict(NO_CUSTODY, ppas=1), boundary={"scope.power_infrastructure": {"value": "EXCLUDED"}})
    assert _links(_chain(parent=with_ppa), "PARENT")[0]["attribute"]["state"] == "RECORDED"


def test_an_unanswered_power_scope_still_says_not_stated():
    open_ = _parent(boundary={"boundary.co2": {"value": "NOT_USED"}})
    assert _links(_chain(parent=open_), "PARENT")[0]["origin"]["code"] == "NOT_STATED"
