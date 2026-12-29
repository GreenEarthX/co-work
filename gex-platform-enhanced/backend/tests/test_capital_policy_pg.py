"""
Capital eligibility policy rules (alembic 144, app/core/capital_policy.py; JML 15 Dec 2026).

Runs in the throwaway database (conftest.pg_store). What matters most is who can
read what: a bank's terms and a user-entered rule are commercial, so those checks
read through row-level security, not through the module's own filters.
"""
from __future__ import annotations

import uuid

import pytest

from pg_support import connect_dsn

OWNER, OWNER2 = "test_cp_owner", "test_cp_owner2"
BANK, RIVAL = "test_cp_bank", "test_cp_rival"
P1, P2, P3 = "proj_TEST_cp_one", "proj_TEST_cp_two", "proj_TEST_cp_three"
SENIOR = "SENIOR_DEBT_COMMITMENT"


@pytest.fixture(scope="module")
def seeded(pg_store):
    conn = connect_dsn(pg_store)
    cur = conn.cursor()
    cur.execute("SET app.current_company_id = 'PLATFORM_ADMIN'")
    for company, kind in ((OWNER, "PRODUCER"), (OWNER2, "PRODUCER"), (BANK, "THIRD_PARTY"),
                          (RIVAL, "THIRD_PARTY")):
        cur.execute("INSERT INTO tenants (company_id, company_name, company_type) VALUES (%s, %s, %s) "
                    "ON CONFLICT DO NOTHING", (company, f"TEST {company}", kind))
    for pid, owner in ((P1, OWNER), (P2, OWNER), (P3, OWNER2)):
        cur.execute("INSERT INTO projects (project_id, project_name, owner_tenant_id, molecule) "
                    "VALUES (%s, %s, %s, 'e-Methanol') ON CONFLICT DO NOTHING", (pid, pid, owner))
    # The bank serves OWNER's two projects, not OWNER2's.
    for pid in (P1, P2):
        cur.execute("INSERT INTO project_access (project_id, company_id, actor_type, access_role, "
                    "granted_by) VALUES (%s, %s, 'BANK', 'STAKEHOLDER', 'TEST') "
                    "ON CONFLICT DO NOTHING", (pid, BANK))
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


def _ids(company, institution):
    def read(conn):
        return {dict(r)["rule_id"] for r in conn.execute(
            "SELECT rule_id FROM capital_policy_rule WHERE institution_id = ?",
            (institution,)).fetchall()}
    return _as(company, read)


def _approved(company, level, institution, condition, value, *, project_id=None,
              instrument="PROJECT_EQUITY"):
    from app.core import capital_policy as cp

    row = _as(company, cp.propose, level=level, institution_id=institution, instrument=instrument,
              condition=condition, value=value, source_name="TEST source", actor="u_one",
              project_id=project_id)
    return _as(company, cp.approve, row["rule_id"], "u_two")


def _resolve(company, institution, condition, project_id=None, instrument="PROJECT_EQUITY"):
    from app.core import capital_policy as cp

    return _as(company, cp.resolve, institution_id=institution, instrument=instrument,
               condition=condition, project_id=project_id)


def test_nothing_recorded_is_no_approved_policy(seeded):
    out = _resolve(OWNER, BANK, "dscr_min", P1)
    assert out["outcome"] == "NO_APPROVED_POLICY" and out["value"] is None


def test_project_terms_beat_bank_policy_beat_gex_default(seeded):
    cond = "maturity_min"
    _approved("PLATFORM_ADMIN", "GEX_DEFAULT", "GEX", cond, "buildable")
    assert _resolve(OWNER, BANK, cond, P1)["label"] == "Default bank rules - GEX"
    _approved(BANK, "BANK", BANK, cond, "FINANCEABLE")
    assert _resolve(OWNER, BANK, cond, P1)["value"] == "FINANCEABLE"
    _approved(BANK, "BANK_PROJECT", BANK, cond, "OPERATIONAL", project_id=P1)
    assert _resolve(OWNER, BANK, cond, P1)["value"] == "OPERATIONAL"
    # The override is for one client project: the owner's other project keeps the bank policy.
    assert _resolve(OWNER, BANK, cond, P2)["value"] == "FINANCEABLE"
    # An owner the bank does not serve sees only the GEX default.
    assert _resolve(OWNER2, BANK, cond, P3)["value"] == "BUILDABLE"


def test_a_banks_rules_are_not_readable_by_others(seeded):
    cond = "financing_model"
    policy = _approved(BANK, "BANK", BANK, cond, "PROJECT_FINANCE")["rule_id"]
    terms = _approved(BANK, "BANK_PROJECT", BANK, cond, "ANY", project_id=P1)["rule_id"]
    assert {policy, terms} <= _ids(BANK, BANK)
    assert {policy, terms} <= _ids(OWNER, BANK)
    for stranger in (OWNER2, RIVAL, "PLATFORM_ADMIN", None):
        assert not {policy, terms} & _ids(stranger, BANK), stranger


def test_a_user_entered_rule_is_that_projects_owner_only(seeded):
    from app.core import capital_policy as cp

    def enter(value):
        return _as(OWNER, cp.enter, institution_id="Unlisted Bank AG", project_id=P1,
                   instrument="PROJECT_EQUITY", condition="epc_ladder_min", value=value,
                   source_name="term sheet", actor="u_owner")

    first = enter("e3")
    assert first["state"] == "entered" and first["approved_by"] is None
    out = _resolve(OWNER, "unlisted bank ag", "epc_ladder_min", P1)
    assert out["value"] == "E3" and out["label"] == "Entered by project owner (not confirmed by the bank)"
    assert _resolve(OWNER, "Unlisted Bank AG", "epc_ladder_min", P2)["outcome"] == "NO_APPROVED_POLICY"
    for stranger in (OWNER2, BANK, RIVAL, "PLATFORM_ADMIN"):
        assert not _ids(stranger, "Unlisted Bank AG"), stranger

    second = enter("E5")
    assert second["supersedes_rule_id"] == first["rule_id"]
    assert _resolve(OWNER, "Unlisted Bank AG", "epc_ladder_min", P1)["value"] == "E5"


def test_an_owner_cannot_enter_rules_for_a_registered_bank(seeded):
    from app.core import capital_policy as cp

    for name in (BANK, f"test {BANK}"):
        with pytest.raises(cp.PolicyError, match="registered GEX client"):
            _as(OWNER, cp.enter, institution_id=name, project_id=P1, instrument="PROJECT_EQUITY",
                condition="dscr_min", value=1.2, source_name="x", actor="u_owner")


@pytest.mark.parametrize("company,level,institution,project", [
    (RIVAL, "BANK", BANK, None),                 # another bank's policy
    (OWNER, "BANK", BANK, None),                 # a client writing its bank's policy
    (OWNER, "GEX_DEFAULT", "GEX", None),         # a tenant writing GEX's default
    (BANK, "BANK_PROJECT", BANK, P3),            # terms for a project the bank does not serve
])
def test_row_level_security_refuses_the_write(seeded, company, level, institution, project):
    from app.core import capital_policy as cp

    with pytest.raises(Exception, match="row-level security"):
        _as(company, cp.propose, level=level, institution_id=institution, instrument="GRANTS_TA",
            condition="dscr_min", value=1.2, source_name="x", actor="u_one", project_id=project)


def test_an_owner_cannot_enter_on_another_companys_project(seeded):
    from app.core import capital_policy as cp

    with pytest.raises(Exception, match="row-level security"):
        _as(OWNER2, cp.enter, institution_id="Unlisted Bank AG", project_id=P1,
            instrument="GRANTS_TA", condition="dscr_min", value=1.2, source_name="x", actor="u")


def test_the_proposer_cannot_approve_and_only_the_approver_withdraws(seeded):
    from app.core import capital_policy as cp

    row = _as(BANK, cp.propose, level="BANK", institution_id=BANK, instrument="SEED_VC_ANGEL",
              condition="offtake_ladder_min", value="O4", source_name="x", actor="u_one")
    assert _resolve(BANK, BANK, "offtake_ladder_min", instrument="SEED_VC_ANGEL")["outcome"] \
        == "NO_APPROVED_POLICY"
    with pytest.raises(cp.PolicyError, match="proposer"):
        _as(BANK, cp.approve, row["rule_id"], "u_one")
    _as(BANK, cp.approve, row["rule_id"], "u_two")
    with pytest.raises(cp.PolicyError, match="approver"):
        _as(BANK, cp.withdraw, row["rule_id"], "u_one", "changed")
    assert _as(BANK, cp.withdraw, row["rule_id"], "u_two", "changed")["state"] == "withdrawn"
    assert _resolve(BANK, BANK, "offtake_ladder_min", instrument="SEED_VC_ANGEL")["outcome"] \
        == "NO_APPROVED_POLICY"


@pytest.mark.parametrize("sql", [
    "UPDATE capital_policy_rule SET value = '0.1' WHERE rule_id = ?",
    "DELETE FROM capital_policy_rule WHERE rule_id = ?",
])
def test_the_runtime_cannot_edit_or_delete_a_rule(seeded, sql):
    rule = _approved(BANK, "BANK", BANK, "dscr_min", 1.3,
                     instrument="GRANTS_TA" if "UPDATE" in sql else "STRATEGIC_EQUITY")

    def run(conn):
        conn.execute(sql, (rule["rule_id"],))

    with pytest.raises(Exception, match="permission denied"):
        _as(BANK, run)


def test_the_database_refuses_an_approved_row_inserted_directly(seeded):
    def insert(conn):
        conn.execute(
            "INSERT INTO capital_policy_rule (rule_id, level, institution_id, instrument, condition, "
            "value, source_name, state, proposed_by, proposed_at, approved_by, approved_at) VALUES "
            "(?, 'BANK', ?, 'GRANTS_TA', 'epc_ladder_min', 'E1', 'x', 'approved', 'a', 'now', 'b', 'now')",
            (str(uuid.uuid4()), BANK))

    with pytest.raises(Exception, match="starts as proposed or entered"):
        _as(BANK, insert)


def test_the_senior_debt_floor_is_the_decision_test_row_not_a_second_copy(seeded):
    from app.core import capital_policy as cp
    from app.core import reference_registry as reg

    with pytest.raises(cp.PolicyError, match="dscr_floor_p90"):
        _as("PLATFORM_ADMIN", cp.propose, level="GEX_DEFAULT", institution_id="GEX",
            instrument=SENIOR, condition="dscr_min", value=1.25, source_name="x", actor="u_one")

    row = _as("PLATFORM_ADMIN", reg.propose, {
        "parameter_key": "dscr_floor_p90", "unit": "-", "value_base": 1.17,
        "source_class": "gex_assumption", "source_name": "TEST floor", "policy_party": "GEX",
        "valid_from": "2026-01-01"}, "u_one")
    _as("PLATFORM_ADMIN", reg.approve, row["ref_id"], "u_two")
    out = _resolve(OWNER, "Unlisted Bank AG", "dscr_min", P1, instrument=SENIOR)
    assert (out["value"], out["level"], out["rule_id"]) == ("1.17", "GEX_DEFAULT", row["ref_id"])
    _approved(BANK, "BANK", BANK, "dscr_min", 1.4, instrument=SENIOR)
    assert _resolve(OWNER, BANK, "dscr_min", P1, instrument=SENIOR)["value"] == "1.4"


@pytest.mark.parametrize("instrument,condition,value,message", [
    ("SENIOR_DEBT", "dscr_min", 1.2, "instrument must be one of"),
    ("GRANTS_TA", "equity_ratio_min", 0.3, "the list is closed"),
    ("GRANTS_TA", "required_gates", "G4_OFFTAKE_BANKABLE,G99", "gate ids"),
    ("GRANTS_TA", "required_gates", "", "gate ids"),
    ("GRANTS_TA", "offtake_coverage_min", 60, "at most 1"),
    ("GRANTS_TA", "dscr_min", "nan", "above 0"),
    ("GRANTS_TA", "maturity_min", "BANKABLE", "must be one of"),
    ("GRANTS_TA", "offtake_ladder_min", "O8", "must be one of"),
])
def test_a_value_the_evaluator_could_not_read_is_refused(seeded, instrument, condition, value, message):
    from app.core import capital_policy as cp

    with pytest.raises(cp.PolicyError, match=message):
        _as(BANK, cp.propose, level="BANK", institution_id=BANK, instrument=instrument,
            condition=condition, value=value, source_name="x", actor="u_one")


def test_gate_lists_are_stored_in_gate_order(seeded):
    rule = _approved(BANK, "BANK", BANK, "required_gates", "G8_AUDIT_GRADE_MODEL, G6_IE_SIGNOFF",
                     instrument="DFI_MEZZ_GUARANTEES")
    assert rule["value"] == "G6_IE_SIGNOFF,G8_AUDIT_GRADE_MODEL"


def test_every_value_the_screen_offers_is_one_the_rules_accept():
    from app.api.v1.routes_capital import _choices
    from app.core import capital_policy as cp

    choices = _choices()
    assert set(choices) == set(cp.CONDITIONS)
    for condition, options in choices.items():
        for option in options:
            assert cp.CONDITIONS[condition](option["value"]) == option["value"], (condition, option)
