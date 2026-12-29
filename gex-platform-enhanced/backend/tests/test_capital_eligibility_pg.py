"""
Capital eligibility ladder and counterparty decisions (Phase 2: alembic 145,
capital_eligibility, capital_decisions, routes_capital). Throwaway database.
The gate engine is stubbed: its snapshot is the input under test.
"""
from __future__ import annotations

import asyncio

import pytest

from pg_support import connect_dsn

OWNER, BANK, RIVAL, OTHER = "test_ce_owner", "test_ce_bank", "test_ce_rival", "test_ce_other"
PID = "proj_TEST_ce_one"
SHA = "a" * 64
EQUITY = "PROJECT_EQUITY"

SNAPSHOT = {
    "current_state": "BUILDABLE", "financing_model": "PROJECT_FINANCE", "financing_waived_gates": [],
    "gate_evaluations": [{"gate_id": "G4_OFFTAKE_BANKABLE", "is_complete": True},
                         {"gate_id": "G6_IE_SIGNOFF", "is_complete": False}],
    "offtake": {"level": "O4", "coverage_pct": 70}, "epc": {"level": "E4"},
    "capital_unlocks": [{"capital_type": EQUITY, "gating_gates": ["G4_OFFTAKE_BANKABLE"],
                         "financing_applicable": True}],
}


@pytest.fixture(scope="module")
def seeded(pg_store):
    conn = connect_dsn(pg_store)
    cur = conn.cursor()
    cur.execute("SET app.current_company_id = 'PLATFORM_ADMIN'")
    for company, kind in ((OWNER, "PRODUCER"), (BANK, "THIRD_PARTY"), (RIVAL, "THIRD_PARTY"),
                          (OTHER, "PRODUCER")):
        cur.execute("INSERT INTO tenants (company_id, company_name, company_type) VALUES (%s, %s, %s) "
                    "ON CONFLICT DO NOTHING", (company, f"TEST {company}", kind))
    cur.execute("INSERT INTO projects (project_id, project_name, owner_tenant_id, molecule) "
                "VALUES (%s, %s, %s, 'e-Methanol') ON CONFLICT DO NOTHING", (PID, PID, OWNER))
    cur.execute("INSERT INTO project_access (project_id, company_id, actor_type, access_role, granted_by) "
                "VALUES (%s, %s, 'BANK', 'STAKEHOLDER', 'TEST') ON CONFLICT DO NOTHING", (PID, BANK))
    conn.commit()
    conn.close()
    return pg_store


def _as(company, fn, *args, **kwargs):
    from app.core.db_backend import fuelref_connection

    conn = fuelref_connection(company_id=company)
    try:
        out = fn(conn, *args, **kwargs)
        conn.commit()
        return out
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _rule(condition, value, instrument=EQUITY):
    from app.core import capital_policy as cp

    row = _as(BANK, cp.propose, level="BANK", institution_id=BANK, instrument=instrument,
              condition=condition, value=value, source_name="TEST", actor="u_one")
    _as(BANK, cp.approve, row["rule_id"], "u_two")


def _ladder(snapshot=SNAPSHOT, supports=True, instrument=EQUITY, events=()):
    from app.core import capital_eligibility as ce

    return _as(OWNER, ce.evaluate, snapshot=snapshot, supports_judgement=supports, institution_id=BANK,
               instrument=instrument, project_id=PID, events=list(events))


def test_without_rules_only_step_1_answers(seeded):
    out = _ladder(instrument="GRANTS_TA", snapshot={**SNAPSHOT, "capital_unlocks": [
        {"capital_type": "GRANTS_TA", "gating_gates": ["G4_OFFTAKE_BANKABLE"], "financing_applicable": True}]})
    assert out["step_1_potential_eligibility"] is True and out["gate_basis"] == "GEX gate map"
    assert out["step_2_engagement_ready"] == "NO_APPROVED_POLICY"
    assert out["step_3_due_diligence_ready"] == "NO_APPROVED_POLICY"


def test_no_mapped_gate_is_not_eligibility(seeded):
    assert _ladder(instrument="SEED_VC_ANGEL")["step_1_potential_eligibility"] is False


def test_a_stale_or_missing_result_is_never_judged(seeded):
    for out in (_ladder(supports=False), _ladder(snapshot=None)):
        assert out["step_1_potential_eligibility"] == "NOT_ASSESSABLE"
        assert out["step_3_due_diligence_ready"] == "NOT_ASSESSABLE"


def test_the_ladder_climbs_and_the_dscr_floor_cannot_be_judged(seeded):
    _rule("offtake_coverage_min", 0.6)
    _rule("maturity_min", "BUILDABLE")
    out = _ladder()
    assert out["step_2_engagement_ready"] is True                      # equity needs no debt cover
    assert out["step_3_due_diligence_ready"] == "NO_APPROVED_POLICY"
    short = _ladder(snapshot={**SNAPSHOT, "offtake": {"level": "O4", "coverage_pct": 50}})
    assert short["step_2_engagement_ready"] is False
    assert any("below 60%" in b for b in short["blocking_conditions"])


def test_each_funding_type_asks_only_for_what_fits_it(seeded):
    from app.core import capital_eligibility as ce
    from app.core import capital_policy as cp

    assert set(ce.STEP_2_REQUIRED) == set(cp.INSTRUMENTS)

    def ladder(instrument):
        return _ladder(instrument=instrument, snapshot={**SNAPSHOT, "capital_unlocks": [
            {"capital_type": instrument, "gating_gates": ["G4_OFFTAKE_BANKABLE"], "financing_applicable": True}]})

    _rule("maturity_min", "BUILDABLE", instrument="STRATEGIC_EQUITY")
    assert ladder("STRATEGIC_EQUITY")["step_2_engagement_ready"] is True
    # Debt cannot be answered without a debt cover floor, and with one it cannot be judged.
    for condition, value in (("maturity_min", "BUILDABLE"), ("offtake_coverage_min", 0.6)):
        _rule(condition, value, instrument="REFINANCE_BONDS_INFRA")
    out = ladder("REFINANCE_BONDS_INFRA")
    assert out["step_2_engagement_ready"] == "NO_APPROVED_POLICY"
    assert any("dscr_min" in b for b in out["blocking_conditions"])
    _rule("dscr_min", 1.3, instrument="REFINANCE_BONDS_INFRA")
    assert ladder("REFINANCE_BONDS_INFRA")["step_2_engagement_ready"] == "NOT_ASSESSABLE"
    # A condition the type does not require still counts when a bank has set it.
    _rule("offtake_coverage_min", 0.9, instrument="STRATEGIC_EQUITY")
    assert ladder("STRATEGIC_EQUITY")["step_2_engagement_ready"] is False
    # Step 3: early money needs no contract level, so it follows step 2 ...
    _rule("maturity_min", "BUILDABLE", instrument="SEED_VC_ANGEL")
    assert ladder("SEED_VC_ANGEL")["step_3_due_diligence_ready"] is True
    assert ladder("GRANTS_TA")["step_3_due_diligence_ready"] == "NO_APPROVED_POLICY"
    # ... unless somebody set one.
    _rule("epc_ladder_min", "E6", instrument="SEED_VC_ANGEL")
    assert ladder("SEED_VC_ANGEL")["step_3_due_diligence_ready"] is False
    # Construction money needs both: one of them is not enough.
    for condition, value in (("maturity_min", "BUILDABLE"), ("offtake_coverage_min", 0.6),
                             ("offtake_ladder_min", "O1")):
        _rule(condition, value)
    assert ladder(EQUITY)["step_2_engagement_ready"] is True
    assert ladder(EQUITY)["step_3_due_diligence_ready"] == "NO_APPROVED_POLICY"


def test_a_banks_required_gates_replace_the_gex_map(seeded):
    _rule("required_gates", "G4_OFFTAKE_BANKABLE,G6_IE_SIGNOFF", instrument="DFI_MEZZ_GUARANTEES")
    out = _ladder(instrument="DFI_MEZZ_GUARANTEES")
    assert out["step_1_potential_eligibility"] is False and out["gate_basis"] == "Bank policy"
    assert "gate G6_IE_SIGNOFF is not earned" in out["blocking_conditions"]


def _record(company, step, instrument=EQUITY, institution=BANK, actor="b_one"):
    from app.core import capital_decisions as cd

    return _as(company, cd.record, project_id=PID, institution_id=institution, instrument=instrument,
               step=step, decided_at="2026-01-10", evidence_sha256=SHA, actor=actor)


def test_commitment_needs_two_people_and_drawdown_needs_commitment(seeded):
    from app.core import capital_decisions as cd
    from app.core import capital_policy as cp

    assert _record(BANK, 4)["state"] == "recorded"
    with pytest.raises(cp.PolicyError, match="confirmed binding commitment"):
        _record(BANK, 6)
    five = _record(BANK, 5)
    assert five["state"] == "awaiting_confirmation" and not five["in_effect"]
    with pytest.raises(cp.PolicyError, match="second person"):
        _as(BANK, cd.confirm, five["event_id"], "b_one")
    assert _as(BANK, cd.confirm, five["event_id"], "b_two")["in_effect"]
    assert _record(BANK, 6)["state"] == "awaiting_confirmation"
    with pytest.raises(cp.PolicyError, match="already recorded"):
        _record(BANK, 5)
    events = _as(OWNER, cd.events_for, PID)
    assert _ladder(events=events)["step_5_binding_commitment"]["step_name"] == "BINDING_COMMITMENT"
    for stranger in (RIVAL, OTHER):
        assert not _as(stranger, cd.events_for, PID), stranger


def test_the_database_refuses_another_companys_write_and_any_edit(seeded):
    from app.core import capital_decisions as cd

    with pytest.raises(Exception, match="row-level security"):
        _record(RIVAL, 4, instrument="GRANTS_TA", institution=BANK)
    with pytest.raises(Exception, match="row-level security"):
        _record(OWNER, 4, instrument="GRANTS_TA")
    row = _record(BANK, 4, instrument="STRATEGIC_EQUITY")
    for sql in ("UPDATE capital_decision_event SET step = 5 WHERE event_id = ?",
                "DELETE FROM capital_decision_event WHERE event_id = ?"):
        with pytest.raises(Exception, match="permission denied"):
            _as(BANK, lambda c, s=sql: c.execute(s, (row["event_id"],)))
    assert _as(BANK, cd.withdraw, row["event_id"], "b_one", "typed in error")["state"] == "withdrawn"
    assert _record(BANK, 4, instrument="STRATEGIC_EQUITY")["in_effect"]


# ── The routes: who reads, who writes ───────────────────────────────────────

class _Request:
    def __init__(self, company, function=None, service=None, admin=False, user="u_route"):
        self.payload = {"company_id": company, "business_function": function, "service_type": service,
                        "is_platform_admin": admin, "user_id": user}


@pytest.fixture()
def routes(seeded, monkeypatch):
    from app.api.v1 import routes_capital as rt
    from app.core import pre_fid_access, readiness

    monkeypatch.setattr(rt, "payload_from_request", lambda r: r.payload)
    monkeypatch.setattr(pre_fid_access, "resolve", lambda r, p: pre_fid_access.Access(
        project_id=p, project_name=p, owner_tenant=OWNER,
        basis="owner" if r.payload["company_id"] == OWNER else "none", sections=(),
        tenant=r.payload["company_id"], user_id="u_route"))

    async def current(pid):
        return SNAPSHOT, "2026-12-01", {"status": "CURRENT", "supports_judgement": True}

    monkeypatch.setattr(readiness, "current", current)
    return rt


def _read(rt, request):
    return asyncio.run(rt.eligibility(PID, request))


def test_who_reads_the_ladder(routes):
    from fastapi import HTTPException

    owner = _read(routes, _Request(OWNER, "FINANCE_TREASURY"))
    assert {"GEX", BANK} <= {l["institution_id"] for l in owner["ladders"]}
    bank = _read(routes, _Request(BANK, service="BANK"))
    assert {l["institution_id"] for l in bank["ladders"]} == {BANK}
    for outsider in (_Request(OWNER, "ENGINEERING"), _Request(RIVAL, service="BANK"),
                     _Request(OTHER, "EXECUTIVE")):
        with pytest.raises(HTTPException) as e:
            _read(routes, outsider)
        assert e.value.status_code == 403


def test_who_records_a_decision(routes):
    from fastapi import HTTPException

    body = routes.DecisionInput(institution_id=BANK, instrument="DEBT_DRAWDOWN", step=4,
                                decided_at="2026-02-01", evidence_sha256=SHA)
    for outsider in (_Request(OWNER, "EXECUTIVE"), _Request(RIVAL, "EXECUTIVE", "BANK")):
        with pytest.raises(HTTPException) as e:
            routes.record_decision(PID, body, outsider)
        assert e.value.status_code == 403
    done = routes.record_decision(PID, body, _Request(BANK, "EXECUTIVE", "BANK", user="b_route"))
    assert done["recorded_by"] == "b_route"
    admin = routes.record_decision(PID, body.model_copy(update={"instrument": "REFINANCE_BONDS_INFRA"}),
                                   _Request("greenearthx", admin=True, user="gex_one"))
    assert admin["state"] == "recorded"


# ── The rule routes ─────────────────────────────────────────────────────────

def test_a_bank_proposes_and_a_colleague_approves_through_the_routes(routes):
    from fastapi import HTTPException

    body = routes.RuleInput(instrument="GRANTS_TA", condition="maturity_min", value="buildable",
                            source_name="term sheet", project_id=PID)
    for outsider in (_Request(OWNER, "EXECUTIVE"), _Request(BANK, "ENGINEERING", "BANK")):
        with pytest.raises(HTTPException) as e:
            routes.propose_rule(body, outsider)
        assert e.value.status_code == 403
    row = routes.propose_rule(body, _Request(BANK, "EXECUTIVE", "BANK", user="r_one"))
    assert (row["level"], row["institution_id"], row["state"]) == ("BANK_PROJECT", BANK, "proposed")
    with pytest.raises(HTTPException) as e:
        routes.approve_rule(row["rule_id"], _Request(BANK, "EXECUTIVE", "BANK", user="r_one"))
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:                 # another bank cannot even see it
        routes.approve_rule(row["rule_id"], _Request(RIVAL, "EXECUTIVE", "BANK", user="r_x"))
    assert e.value.status_code == 404
    ok = routes.approve_rule(row["rule_id"], _Request(BANK, "EXECUTIVE", "BANK", user="r_two"))
    assert ok["state"] == "approved"


def test_an_owner_enters_a_non_client_banks_rule_and_only_the_owner_lists_it(routes):
    from fastapi import HTTPException

    body = routes.EnteredRuleInput(institution_id="Route Bank SA", project_id=PID, instrument="GRANTS_TA",
                                   condition="dscr_min", value="1.2", source_name="letter")
    with pytest.raises(HTTPException) as e:
        routes.enter_rule(body, _Request(OWNER, "ENGINEERING"))
    assert e.value.status_code == 403
    routes.enter_rule(body, _Request(OWNER, "FINANCE_TREASURY", user="o_one"))

    def banks(request, project=PID):
        return {r["institution_id"] for r in routes.list_rules(request, project)["rules"]}

    assert "Route Bank SA" in banks(_Request(OWNER, "EXECUTIVE"))
    assert "Route Bank SA" not in banks(_Request(BANK, "EXECUTIVE", "BANK"))
    assert "Route Bank SA" not in banks(_Request("greenearthx", admin=True))
    with pytest.raises(HTTPException) as e:
        routes.list_rules(_Request(OTHER, "EXECUTIVE"), PID)
    assert e.value.status_code == 403


def test_gex_staff_propose_only_defaults(routes):
    from fastapi import HTTPException

    body = routes.RuleInput(instrument="GRANTS_TA", condition="epc_ladder_min", value="E1", source_name="x")
    row = routes.propose_rule(body, _Request("greenearthx", admin=True, user="gex_one"))
    assert (row["level"], row["institution_id"]) == ("GEX_DEFAULT", "GEX")
    with pytest.raises(HTTPException) as e:
        routes.propose_rule(body.model_copy(update={"project_id": PID}),
                            _Request("greenearthx", admin=True, user="gex_one"))
    assert e.value.status_code == 422
