"""
139 — an approval can be taken back by the person who gave it (JML, 4 Dec 2026).
===================================================================================================
Found by approving the estimation window. `index_window_<CODE>[_real_<DEFLATOR>]` rows are declared
mutually exclusive, and `index_calibration.window_policy` refuses to answer when two are approved
at once — correctly, since nothing may choose between them. What was missing is the way back:
JML approved four of the five CEPCI rows, `reject` refuses anything but a `proposed` row, and
`approve` supersedes only within one key, so four different keys held four approved rows and no
action in the platform could clear any of them. The console's own conflict message said
"supersede all but one on the staff console" and named an action that did not exist.

A withdrawal is NOT a rejection and not a supersession, and conflating it with either would lose
the fact that matters: this row WAS in force, between two stated times, and a named person took it
back for a stated reason. A run priced while it stood is not invalidated by the withdrawal.

**Who may withdraw: the person who approved it (JML's decision, 4 Dec 2026).** Approval refuses the
proposer as approver, so a different rule might be expected here — but a withdrawal removes a value
from force rather than putting one into force, and requiring a second administrator would mean
nobody could undo their own mis-click without finding a colleague. That is enforced BY THE DATABASE
below, not only by the application: it is the same reason `tokens_capacity_guard` lives in a
trigger. A reason is required; a withdrawal with no reason records nothing worth reading.

`uq_refparam_one_approved` is partial on `state = 'approved'`, so a withdrawn row frees its slot,
and `in_force` reads `state IN ('approved', 'superseded')`, so a withdrawn row drops out of every
reader with no change to any of them.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "139"
down_revision: Union[str, None] = "138"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

T = "reference_parameter"

# The trigger's immutability list, unchanged from 061 — the three new columns are deliberately
# NOT in it, because a withdrawal is exactly what writes them.
_IMMUTABLE = [
    "ref_id", "parameter_key", "pathway", "region", "value_low", "value_base", "value_high",
    "unit", "currency", "price_base_date", "source_class", "source_name", "source_url",
    "retrieved_at", "valid_from", "proposed_by", "proposed_at", "note", "policy_party",
    "policy_context", "policy_reference",
]


def _q(sql: str):
    return op.get_bind().execute(sa.text(sql))


def _guard(with_withdrawal: bool) -> str:
    """The state-machine trigger. Written out whole in both directions so the downgrade
    restores 061's function exactly rather than patching text."""
    immutable = " OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in _IMMUTABLE)
    withdrawal = """
          -- An approved row may be WITHDRAWN by the person who approved it, with a reason.
          -- The approval itself is kept: the row records that it stood, and who ended that.
          IF OLD.state = 'approved' AND NEW.state = 'withdrawn'
             AND NEW.approved_by IS NOT DISTINCT FROM OLD.approved_by
             AND NEW.approved_at IS NOT DISTINCT FROM OLD.approved_at
             AND NEW.rejected_by IS NULL AND NEW.rejected_at IS NULL THEN
            IF NEW.withdrawn_by IS NULL OR NEW.withdrawn_at IS NULL
               OR NEW.withdrawal_reason IS NULL OR btrim(NEW.withdrawal_reason) = '' THEN
              RAISE EXCEPTION 'a withdrawal must record who withdrew it, when, and why';
            END IF;
            IF NEW.withdrawn_by IS DISTINCT FROM OLD.approved_by THEN
              RAISE EXCEPTION 'only the approver (%) may withdraw this row; % tried',
                OLD.approved_by, NEW.withdrawn_by;
            END IF;
            RETURN NEW;
          END IF;
""" if with_withdrawal else ""
    return f"""
    CREATE OR REPLACE FUNCTION reference_parameter_guard() RETURNS trigger AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'reference_parameter is append-only: reject a row, never delete it';
          END IF;
          IF {immutable} THEN
            RAISE EXCEPTION 'reference_parameter value columns are immutable: propose a new row';
          END IF;
          IF OLD.state = 'proposed' AND NEW.state IN ('approved', 'rejected') THEN
            RETURN NEW;
          END IF;
          IF OLD.state = 'approved' AND NEW.state = 'superseded'
             AND NEW.approved_by IS NOT DISTINCT FROM OLD.approved_by
             AND NEW.approved_at IS NOT DISTINCT FROM OLD.approved_at
             AND NEW.supersedes_ref_id IS NOT DISTINCT FROM OLD.supersedes_ref_id
             AND NEW.rejected_by IS NULL AND NEW.rejected_at IS NULL THEN
            RETURN NEW;
          END IF;
{withdrawal}
          RAISE EXCEPTION 'illegal reference_parameter transition % -> %', OLD.state, NEW.state;
        END
    $$ LANGUAGE plpgsql;
    """


def upgrade() -> None:
    _q(f"ALTER TABLE {T} ADD COLUMN withdrawn_by TEXT")
    _q(f"ALTER TABLE {T} ADD COLUMN withdrawn_at TEXT")
    _q(f"ALTER TABLE {T} ADD COLUMN withdrawal_reason TEXT")

    _q(f"ALTER TABLE {T} DROP CONSTRAINT ck_refparam_state")
    _q(f"ALTER TABLE {T} ADD CONSTRAINT ck_refparam_state CHECK (state IN "
       f"('proposed', 'approved', 'rejected', 'superseded', 'withdrawn'))")
    # Recorded or not withdrawn: a bare state change says nothing a reader can act on.
    _q(f"""
        ALTER TABLE {T} ADD CONSTRAINT ck_refparam_withdrawal_recorded CHECK (
            state <> 'withdrawn'
         OR (withdrawn_by IS NOT NULL AND withdrawn_at IS NOT NULL
             AND withdrawal_reason IS NOT NULL AND btrim(withdrawal_reason) <> ''))""")
    # The three columns belong to a withdrawal and to nothing else.
    _q(f"""
        ALTER TABLE {T} ADD CONSTRAINT ck_refparam_withdrawal_columns CHECK (
            state = 'withdrawn'
         OR (withdrawn_by IS NULL AND withdrawn_at IS NULL AND withdrawal_reason IS NULL))""")

    _q(_guard(with_withdrawal=True))

    _q(f"GRANT UPDATE (withdrawn_by, withdrawn_at, withdrawal_reason) ON {T} TO gex_app")
    held = {r[0] for r in _q(
        "SELECT column_name FROM information_schema.column_privileges WHERE grantee = 'gex_app' "
        f"AND table_name = '{T}' AND privilege_type = 'UPDATE'")}
    missing = {"withdrawn_by", "withdrawn_at", "withdrawal_reason"} - held
    if missing:
        raise RuntimeError(f"gex_app cannot write a withdrawal: missing UPDATE on {sorted(missing)}")
    # And still holds nothing on the value columns -- a withdrawal must not become a rewrite.
    if held & {"value_base", "value_low", "value_high", "source_name", "parameter_key"}:
        raise RuntimeError(f"gex_app holds UPDATE on a value column: {sorted(held)}")


def downgrade() -> None:
    n = _q(f"SELECT count(*) FROM {T} WHERE state = 'withdrawn'").scalar()
    if n:
        raise RuntimeError(
            f"{n} withdrawn row(s) on record; dropping this state would make each of them "
            f"violate ck_refparam_state and lose who took it back and why. Decide what those "
            f"rows should be first.")
    _q(_guard(with_withdrawal=False))
    _q(f"REVOKE UPDATE (withdrawn_by, withdrawn_at, withdrawal_reason) ON {T} FROM gex_app")
    _q(f"ALTER TABLE {T} DROP CONSTRAINT IF EXISTS ck_refparam_withdrawal_columns")
    _q(f"ALTER TABLE {T} DROP CONSTRAINT IF EXISTS ck_refparam_withdrawal_recorded")
    _q(f"ALTER TABLE {T} DROP CONSTRAINT ck_refparam_state")
    _q(f"ALTER TABLE {T} ADD CONSTRAINT ck_refparam_state CHECK (state IN "
       f"('proposed', 'approved', 'rejected', 'superseded'))")
    _q(f"ALTER TABLE {T} DROP COLUMN IF EXISTS withdrawal_reason")
    _q(f"ALTER TABLE {T} DROP COLUMN IF EXISTS withdrawn_at")
    _q(f"ALTER TABLE {T} DROP COLUMN IF EXISTS withdrawn_by")
