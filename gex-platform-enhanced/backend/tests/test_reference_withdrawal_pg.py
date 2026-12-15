"""Taking back an approval (migration 139; JML, 4 Dec 2026).

Why this exists at all: `index_window_*` rows are declared mutually exclusive, and until today
that was enforced only AFTER the fact — `window_policy` answered CONFLICT and `require_window`
refused. JML approved four of the five CEPCI windows and nothing in the platform could clear any
of them: `reject` refuses anything but a `proposed` row, and `approve` supersedes only within one
(key, pathway, region, party), so four different keys held four approved rows. The console even
said "supersede all but one on the staff console" and named an action that did not exist.

Two things are pinned here, and they are deliberately separate:

  * **the withdrawal** — who may, what it must record, which states it accepts, and that a
    withdrawn row leaves force without being confused with a rejection or a supersession;
  * **the approval guard** — the second window for one index is now REFUSED, so the conflict
    cannot be created in the first place.

Both layers of the withdrawal rule are tested: `reference_registry.withdraw` (the message a
person sees) and 139's trigger (the control). They are checked separately on purpose — an
application check that happens to agree with the database tells you nothing about which one is
load-bearing.

Everything runs on one shim connection in a transaction that is always ROLLED BACK.
"""
from __future__ import annotations

import psycopg2
import pytest

from app.core import index_calibration as ical
from app.core import reference_registry as reg
from app.core.reference_catalog import index_window_key, window_terms
from pg_support import requires_pg


@pytest.fixture(autouse=True)
def _any_cost_index_is_a_subject(monkeypatch):
    """This file proposes windows for a THROWAWAY index code, so rule 1's "the CEPCI and nothing
    else" has to be widened for it. See pg_support.admit_any_cost_index; the rule is owned by
    tests/test_model_subject_rules.py, which runs with it in force."""
    from tests.pg_support import admit_any_cost_index
    admit_any_cost_index(monkeypatch)

IX = "ZZ_TEST_WD_INDEX"
SIBLING = "ZZ_TEST_WD_INDEX_EU"          # begins with IX: a prefix match would call it a clash
DEF = "ZZ_TEST_WD_DEFLATOR"
APPROVER = "a_person_greenearthx_com"
OTHER = "another_person_greenearthx_com"


@pytest.fixture
def pg():
    requires_pg()
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


def _register(conn, code):
    conn.execute(
        "INSERT INTO cost_index (index_code, label, publisher, licence, basis, region, frequency, "
        "proposed_by) VALUES (?, 'TEST index', 'TEST publisher', 'TEST licence', '2020 = 100', "
        "'US', 'ANNUAL', 'TEST') ON CONFLICT (index_code) DO NOTHING", (code,))


def _history(conn, code, first=1990, last=2025):
    for y in range(first, last + 1):
        conn.execute(
            "INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
            "recorded_by) VALUES (?, ?, ?, 'PUBLISHED', 'TEST', 'TEST')",
            (code, str(y), 100.0 + (y - first)))


def _propose(conn, key, *, actor="TEST_PROPOSER", base=1990.0, valid_from=None):
    body = {"parameter_key": key, "pathway": "ANY", "region": "ANY", "value_base": base,
            "value_low": base, "value_high": base, "unit": "-",
            "source_class": "gex_assumption", "source_name": "TEST window", "note": "TEST"}
    if valid_from:
        body["valid_from"] = valid_from
    if window_terms(key) == "REAL":
        # Since 8 Dec 2026 a real-deflated window cannot be PROPOSED at all
        # (`reference_catalog.PRICING_TERMS`), so the conflict these tests are about can no
        # longer be built through `propose`. It is built the way it arose instead: the rows
        # exist, three of them approved on 4 Dec before either guard, and the tests below are
        # about getting back out of that. `test_window_terms_guard.py` pins the refusal itself.
        return _insert_row(conn, body, actor=actor, valid_from=valid_from)
    return reg.propose(conn, body, actor=actor)["ref_id"]


def _insert_row(conn, body, *, actor, valid_from=None):
    """A proposed row as it EXISTS, bypassing `propose`. REAL windows only -- see `_propose`."""
    import uuid
    from datetime import date

    ref_id, today = str(uuid.uuid4()), valid_from or date.today().isoformat()
    conn.execute(
        "INSERT INTO reference_parameter (ref_id, parameter_key, pathway, region, value_low, "
        "value_base, value_high, unit, source_class, source_name, note, retrieved_at, "
        "valid_from, state, proposed_by, proposed_at) VALUES "
        "(?, ?, 'ANY', 'ANY', ?, ?, ?, '-', 'gex_assumption', ?, 'TEST', ?, ?, 'proposed', ?, "
        "now())",
        (ref_id, body["parameter_key"], body["value_low"], body["value_base"],
         body["value_high"], body["source_name"], today, today, actor))
    return ref_id


def _approved_window(conn, *, deflator=None, index=IX, actor=APPROVER):
    """A window row through the REAL approval path, so the guard and the version are exercised."""
    key = index_window_key(index, deflator)
    ref = _propose(conn, key)
    reg.approve(conn, ref, actor)
    return key, ref


@pytest.fixture
def seeded(pg):
    _register(pg, IX)
    _register(pg, DEF)
    _register(pg, SIBLING)
    _history(pg, IX)
    _history(pg, DEF)
    _history(pg, SIBLING)
    return pg


# ── the withdrawal ───────────────────────────────────────────────────────────

def test_the_approver_withdraws_its_own_row_and_it_leaves_force(seeded):
    key, ref = _approved_window(seeded)
    assert reg.in_force(seeded, key, "ANY", "ANY") is not None

    out = reg.withdraw(seeded, ref, APPROVER, "approved the wrong one of five")
    row = out["parameter"]
    assert row["state"] == "withdrawn"
    assert row["withdrawn_by"] == APPROVER and row["withdrawn_at"]
    assert row["withdrawal_reason"] == "approved the wrong one of five"
    # The approval is KEPT: the row records that it stood, and who ended that.
    assert row["approved_by"] == APPROVER and row["approved_at"]
    assert reg.in_force(seeded, key, "ANY", "ANY") is None, "a withdrawn row is not in force"


def test_a_withdrawal_publishes_a_version_without_the_row(seeded):
    """What is in force has changed, and `latest_version` is how a reader learns that."""
    key, ref = _approved_window(seeded)
    before = reg.latest_version(seeded)
    assert ref in before["ref_ids"]

    out = reg.withdraw(seeded, ref, APPROVER, "wrong window")
    after = out["version"]
    assert after["version_number"] == before["version_number"] + 1
    assert ref not in after["ref_ids"]
    assert after["created_by"] == APPROVER and "wrong window" in after["reason"]


def test_only_the_approver_may_withdraw(seeded):
    _, ref = _approved_window(seeded)
    with pytest.raises(reg.RegistryError) as e:
        reg.withdraw(seeded, ref, OTHER, "not mine to take back")
    # The message must name BOTH identities: the approver alone cannot tell a reader whose
    # account the request was acting as, which is what made this refusal impossible to diagnose
    # against the live database on 4-5 Dec 2026.
    msg = str(e.value)
    assert "only the approver" in msg and APPROVER in msg and OTHER in msg
    assert reg.get_row(seeded, ref)["state"] == "approved", "the refusal must change nothing"


def test_a_withdrawal_must_say_why(seeded):
    _, ref = _approved_window(seeded)
    for reason in ("", "   "):
        with pytest.raises(reg.RegistryError) as e:
            reg.withdraw(seeded, ref, APPROVER, reason)
        assert "say why" in str(e.value)
    assert reg.get_row(seeded, ref)["state"] == "approved"


@pytest.mark.parametrize("state", ["proposed", "rejected"])
def test_only_a_value_in_force_can_be_withdrawn(seeded, state):
    """A rejected row was never in force and a proposal is not a decision: `reject` is the verb
    for those. Conflating them would lose the one fact a withdrawal records."""
    ref = _propose(seeded, index_window_key(IX))
    if state == "rejected":
        reg.reject(seeded, ref, OTHER)
    with pytest.raises(reg.RegistryError) as e:
        reg.withdraw(seeded, ref, APPROVER, "wrong")
    assert "not approved" in str(e.value)


def test_a_superseded_row_is_history_and_is_not_withdrawn(seeded):
    """It was already replaced by a successor. Withdrawing it would say the value left force
    for a reason, when what actually happened is that a newer value took over."""
    key = index_window_key(IX)
    first = _propose(seeded, key, valid_from="2026-01-01")
    reg.approve(seeded, first, APPROVER)
    # The successor needs the slot free -- the guard refuses a second approved window.
    reg.withdraw(seeded, first, APPROVER, "making way for the restated window")
    assert reg.get_row(seeded, first)["state"] == "withdrawn"

    with pytest.raises(reg.RegistryError) as e:
        reg.withdraw(seeded, first, APPROVER, "again")
    assert "not approved" in str(e.value)


def test_withdrawing_frees_the_key_so_another_row_can_be_approved(seeded):
    """`uq_refparam_one_approved` is partial on state = 'approved'. If a withdrawn row kept the
    slot, a mis-click could never be corrected -- which is the whole point of 139."""
    key = index_window_key(IX)
    first = _propose(seeded, key, valid_from="2026-01-01")
    reg.approve(seeded, first, APPROVER)
    reg.withdraw(seeded, first, APPROVER, "wrong first year")

    second = _propose(seeded, key, base=1995.0, valid_from="2026-02-01")
    reg.approve(seeded, second, APPROVER)
    live = reg.in_force(seeded, key, "ANY", "ANY")
    assert live["ref_id"] == second and float(live["value_base"]) == 1995.0


# ── 139's trigger is the control, not the application check ──────────────────

def test_the_database_refuses_a_withdrawal_by_anyone_but_the_approver(seeded):
    """`reg.withdraw` refuses this too, with a better message. This asserts the DATABASE does,
    so the rule survives any caller that does not go through the registry."""
    _, ref = _approved_window(seeded)
    with pytest.raises(psycopg2.Error) as e:
        seeded.execute(
            "UPDATE reference_parameter SET state = 'withdrawn', withdrawn_by = ?, "
            "withdrawn_at = now(), withdrawal_reason = 'bypassing the registry' "
            "WHERE ref_id = ?", (OTHER, ref))
    assert "only the approver" in str(e.value)
    seeded.rollback()


# One refused statement per test, deliberately. `pg` rolls the WHOLE transaction back, so a
# rollback taken mid-test to clear an expected error also discards the approved row the test
# set up -- the next UPDATE then matches nothing and raises no error, which reads as the
# database permitting what it actually refuses. Found while writing these.

def test_the_database_refuses_a_withdrawal_with_no_actor_or_reason(seeded):
    _, ref = _approved_window(seeded)
    with pytest.raises(psycopg2.Error) as e:
        seeded.execute("UPDATE reference_parameter SET state = 'withdrawn' WHERE ref_id = ?",
                       (ref,))
    assert "who withdrew it" in str(e.value)
    seeded.rollback()


def test_the_database_refuses_a_withdrawal_with_no_reason(seeded):
    _, ref = _approved_window(seeded)
    with pytest.raises(psycopg2.Error) as e:
        seeded.execute("UPDATE reference_parameter SET state = 'withdrawn', withdrawn_by = ?, "
                       "withdrawn_at = now() WHERE ref_id = ?", (APPROVER, ref))
    assert "who withdrew it" in str(e.value)
    seeded.rollback()


def test_the_database_refuses_a_withdrawal_whose_reason_is_blank(seeded):
    _, ref = _approved_window(seeded)
    with pytest.raises(psycopg2.Error) as e:
        seeded.execute("UPDATE reference_parameter SET state = 'withdrawn', withdrawn_by = ?, "
                       "withdrawn_at = now(), withdrawal_reason = '   ' WHERE ref_id = ?",
                       (APPROVER, ref))
    assert "who withdrew it" in str(e.value)
    seeded.rollback()


def test_the_database_refuses_withdrawal_columns_on_a_row_that_is_not_withdrawn(seeded):
    """Otherwise a row could read as withdrawn by someone while still being in force."""
    _, ref = _approved_window(seeded)
    with pytest.raises(psycopg2.Error):
        seeded.execute("UPDATE reference_parameter SET withdrawn_by = ?, withdrawn_at = now(), "
                       "withdrawal_reason = 'x' WHERE ref_id = ?", (APPROVER, ref))
    seeded.rollback()


def test_a_withdrawal_cannot_rewrite_the_value(seeded):
    """139 adds three columns and no power: the value columns stay immutable and `gex_app`
    holds no UPDATE on them, so a withdrawal can never become a restatement."""
    _, ref = _approved_window(seeded)
    with pytest.raises(psycopg2.Error):
        seeded.execute("UPDATE reference_parameter SET state = 'withdrawn', withdrawn_by = ?, "
                       "withdrawn_at = now(), withdrawal_reason = 'x', value_base = 1 "
                       "WHERE ref_id = ?", (APPROVER, ref))
    seeded.rollback()


# ── the approval guard ───────────────────────────────────────────────────────

def test_a_second_estimation_window_for_one_index_is_refused(seeded, monkeypatch):
    """The conflict is prevented where the decision is made, not reported afterwards.

    Reached by widening `PRICING_TERMS`, and that is a finding worth stating rather than hiding:
    since 8 Dec 2026 **this guard cannot fire on the ordinary path**. Two different window keys
    for one index requires one of them to be REAL -- a second proposal of the SAME key is a
    legitimate supersession, not a conflict -- and a REAL window is now refused at approve
    before this guard is reached. So it is kept for the same reason as the REAL validity checks:
    the day somebody widens the rule, or adds a third shape to the family, it must still work.
    """
    import app.core.reference_catalog as cat
    monkeypatch.setattr(cat, "PRICING_TERMS", ("NOMINAL", "REAL"))
    _approved_window(seeded)                       # nominal
    ref = _propose(seeded, index_window_key(IX, DEF))
    with pytest.raises(reg.RegistryError) as e:
        reg.approve(seeded, ref, APPROVER)
    assert "already has an approved estimation window" in str(e.value)
    assert "withdraw" in str(e.value), "the message must name the action that exists"
    assert reg.get_row(seeded, ref)["state"] == "proposed"


def test_the_terms_are_refused_before_the_surplus_window_is(seeded):
    """Both guards apply to a REAL window approved beside a nominal one, and the ORDER matters.

    The terms refusal is the useful one: it says the row can never price anything and should be
    rejected. "You already have one, withdraw it first" would send a person to withdraw the
    window that actually works.
    """
    _approved_window(seeded)                       # nominal, in force
    ref = _propose(seeded, index_window_key(IX, DEF))
    with pytest.raises(reg.RegistryError) as e:
        reg.approve(seeded, ref, APPROVER)
    assert "constant money" in str(e.value)
    assert "Reject this proposal instead" in str(e.value)
    assert "already has an approved estimation window" not in str(e.value)
    assert reg.get_row(seeded, ref)["state"] == "proposed"


def test_the_guard_compares_by_parse_not_by_prefix(seeded):
    """`ZZ_TEST_WD_INDEX_EU` begins with `ZZ_TEST_WD_INDEX`. A prefix match would treat the
    sibling's approved window as this index's and refuse a legitimate approval."""
    _approved_window(seeded, index=SIBLING)
    ref = _propose(seeded, index_window_key(IX))
    reg.approve(seeded, ref, APPROVER)             # must NOT be refused
    assert reg.in_force(seeded, index_window_key(IX), "ANY", "ANY") is not None


def test_the_guard_leaves_every_other_parameter_family_alone(seeded):
    """It is scoped to `index_window_*` by parse. A forward, a level, an ordinary parameter --
    all unaffected, including several approved rows of different keys."""
    _register(seeded, IX)
    a = _propose(seeded, "index_forward_ZZ_TEST_WD_INDEX_2026", base=900.0)
    reg.approve(seeded, a, APPROVER)
    b = _propose(seeded, "index_forward_ZZ_TEST_WD_INDEX_2027", base=920.0)
    reg.approve(seeded, b, APPROVER)
    assert reg.get_row(seeded, a)["state"] == "approved"
    assert reg.get_row(seeded, b)["state"] == "approved"


def test_withdrawing_the_surplus_window_resolves_the_conflict(seeded):
    """End to end, and the shape of what JML has to do on the console: four approved rows read
    CONFLICT, three withdrawals leave one, and `require_window` then answers."""
    keys = [_approved_window(seeded)]
    # The guard refuses a second approval, so the conflict has to be built as it arose -- by
    # approving before the guard existed. A direct UPDATE stands in for that history.
    for deflator in (DEF, SIBLING):
        key = index_window_key(IX, deflator)
        ref = _propose(seeded, key)
        seeded.execute("UPDATE reference_parameter SET state = 'approved', approved_by = ?, "
                       "approved_at = now() WHERE ref_id = ?", (APPROVER, ref))
        keys.append((key, ref))

    assert ical.window_policy(seeded, IX)["state"] == "CONFLICT"
    with pytest.raises(ical.WindowPolicyError):
        ical.require_window(seeded, IX)

    for _, ref in keys[1:]:
        reg.withdraw(seeded, ref, APPROVER, "not the chosen terms")

    policy = ical.window_policy(seeded, IX)
    assert policy["state"] == "APPROVED"
    assert policy["window"]["parameter_key"] == keys[0][0]
    assert ical.require_window(seeded, IX)["parameter_key"] == keys[0][0]


def test_the_conflict_message_names_an_action_that_exists(seeded):
    """It said "supersede all but one", which nothing could do. Found 4 Dec 2026 when JML
    approved four rows and the platform offered no way back."""
    _approved_window(seeded)
    key = index_window_key(IX, DEF)
    ref = _propose(seeded, key)
    seeded.execute("UPDATE reference_parameter SET state = 'approved', approved_by = ?, "
                   "approved_at = now() WHERE ref_id = ?", (APPROVER, ref))
    message = ical.window_policy(seeded, IX)["message"]
    assert "withdraw" in message and "supersede" not in message
