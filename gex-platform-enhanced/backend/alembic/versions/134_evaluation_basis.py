"""A project's evaluation basis: the currency and the one rate its figures are stated in (JML, 29 Nov 2026).

Revision ID: 134
Revises: 133

India demo v4, decisions D1 and D2 (`demo/india_h2_meoh/AUDIT_V4.md`). The TEA discounted at the cost basis's
`wacc_pct` (10 %) while the returns tested against a WACC the PF engine derives from the capital stack (7.9 %), and
the currency was fixed in code. Now the owner states ONE basis per project, as a `project_dataset` row of kind
`evaluation_basis`, payload {currency, rate, rate_basis, source, version, stated_by}; the chain reads it.

- Written by the OWNER (and GEX), unlike every other kind, which GEX alone writes. Which function may state it is
  the application's rule (core/evaluation_basis.py: the owner's CEO or CFO).
- Read by the OWNER and GEX only: a discount rate is commercial (the rule since 112: project access is not
  ownership). Readers with a share see the rate inside the run or version they may read.
- Versioned: a trigger numbers each statement and copies it, with who wrote it, into
  `evaluation_basis_history`, which is append-only for every role (only the trigger writes it).
- The payload is checked by the database too: ISO currency code, rate in [0, 1), nominal or real, a source.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "134"
down_revision: Union[str, None] = "133"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CURRENT = "current_setting('app.current_company_id'::text, true)"
ADMIN = f"({CURRENT} = 'PLATFORM_ADMIN'::text)"
SEES = f"app_company_can_see_capacity(project_id, {CURRENT})"
OWNS = f"app_company_owns_project(project_id, {CURRENT})"
BUYER_LIST_READERS = f"({OWNS} OR app_company_is_mandated_lender(project_id, {CURRENT}))"
OLD_READ = (f"({ADMIN} OR (kind <> 'demand_buyers' AND {SEES}) "                          # 113's rule
            f"OR (kind = 'demand_buyers' AND {BUYER_LIST_READERS}))")
NEW_READ = (f"({ADMIN} OR (kind NOT IN ('demand_buyers', 'evaluation_basis') AND {SEES}) "
            f"OR (kind = 'demand_buyers' AND {BUYER_LIST_READERS}) "
            f"OR (kind = 'evaluation_basis' AND {OWNS}))")
OLD_KINDS = ("deal_inputs", "task_router_inputs", "structuring_context", "drawdown_layer", "adjacency_profile",
             "bankers_snapshot", "capital_stack", "cert_readiness", "cert_45v", "offtake_quality",
             "insurance_schedule", "transfer_readiness", "ic_pack_config", "ic_pack_readiness", "demand_buyers",
             "spend_wave", "drawdown_tranches", "drawdown_milestones", "term_sheet", "project_timeline",
             "plant_builder_preset")
PAYLOAD_OK = """(kind <> 'evaluation_basis' OR (
      payload->>'currency' ~ '^[A-Z]{3}$'
  AND jsonb_typeof(payload->'rate') = 'number' AND (payload->>'rate')::numeric >= 0 AND (payload->>'rate')::numeric < 1
  AND payload->>'rate_basis' IN ('nominal', 'real')
  AND length(btrim(coalesce(payload->>'source', ''))) > 0))"""


def _q(sql: str):
    return op.get_bind().execute(sa.text(sql))


def _kinds(kinds) -> None:
    _q("ALTER TABLE project_dataset DROP CONSTRAINT project_dataset_kind_check")
    listed = ", ".join(f"'{k}'" for k in kinds)
    _q(f"ALTER TABLE project_dataset ADD CONSTRAINT project_dataset_kind_check CHECK (kind IN ({listed}))")


def _read(rule: str) -> None:
    _q("DROP POLICY project_dataset_read ON project_dataset")
    _q(f"CREATE POLICY project_dataset_read ON project_dataset FOR SELECT USING {rule}")


def upgrade() -> None:
    _kinds(OLD_KINDS + ("evaluation_basis",))
    _q(f"ALTER TABLE project_dataset ADD CONSTRAINT project_dataset_evaluation_basis_payload CHECK {PAYLOAD_OK}")
    _read(NEW_READ)
    # The owner states its own basis; every other kind stays GEX's (the admin policies are unchanged).
    _q(f"CREATE POLICY project_dataset_evaluation_basis_insert ON project_dataset FOR INSERT "
       f"WITH CHECK (kind = 'evaluation_basis' AND {OWNS})")
    _q(f"CREATE POLICY project_dataset_evaluation_basis_update ON project_dataset FOR UPDATE "
       f"USING (kind = 'evaluation_basis' AND {OWNS}) WITH CHECK (kind = 'evaluation_basis' AND {OWNS})")

    _q("""CREATE TABLE evaluation_basis_history (
            project_id   text NOT NULL REFERENCES projects(project_id),
            version      integer NOT NULL CHECK (version >= 1),
            payload      jsonb NOT NULL,
            source       text NOT NULL,
            written_by_company text,
            written_at   timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (project_id, version))""")
    _q("ALTER TABLE evaluation_basis_history ENABLE ROW LEVEL SECURITY")
    _q("ALTER TABLE evaluation_basis_history FORCE ROW LEVEL SECURITY")
    _q(f"CREATE POLICY evaluation_basis_history_read ON evaluation_basis_history FOR SELECT USING ({ADMIN} OR {OWNS})")
    # Only the trigger writes the history (031's default privileges handed gex_app full DML: revoke, 056's lesson).
    _q("REVOKE ALL ON evaluation_basis_history FROM gex_app")
    _q("GRANT SELECT ON evaluation_basis_history TO gex_app")

    # Two triggers: BEFORE numbers the statement, AFTER copies it. An upsert (INSERT … ON CONFLICT DO UPDATE)
    # fires BEFORE INSERT even when it ends as an update, so copying in BEFORE recorded a phantom version.
    _q("""CREATE OR REPLACE FUNCTION app_evaluation_basis_number() RETURNS trigger
          LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
          DECLARE v integer;
          BEGIN
            IF NEW.kind <> 'evaluation_basis' THEN RETURN NEW; END IF;
            SELECT coalesce(max(version), 0) + 1 INTO v FROM evaluation_basis_history WHERE project_id = NEW.project_id;
            NEW.payload := NEW.payload || jsonb_build_object('version', v);
            RETURN NEW;
          END $$""")
    _q("""CREATE OR REPLACE FUNCTION app_evaluation_basis_record() RETURNS trigger
          LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
          BEGIN
            IF NEW.kind <> 'evaluation_basis' THEN RETURN NULL; END IF;
            INSERT INTO evaluation_basis_history (project_id, version, payload, source, written_by_company)
            VALUES (NEW.project_id, (NEW.payload->>'version')::integer, NEW.payload, NEW.source,
                    current_setting('app.current_company_id', true));
            RETURN NULL;
          END $$""")
    for fn in ("app_evaluation_basis_number", "app_evaluation_basis_record"):
        _q(f"REVOKE ALL ON FUNCTION {fn}() FROM PUBLIC")
    _q("CREATE TRIGGER project_dataset_evaluation_basis_number BEFORE INSERT OR UPDATE ON project_dataset "
       "FOR EACH ROW EXECUTE FUNCTION app_evaluation_basis_number()")
    _q("CREATE TRIGGER project_dataset_evaluation_basis_record AFTER INSERT OR UPDATE ON project_dataset "
       "FOR EACH ROW EXECUTE FUNCTION app_evaluation_basis_record()")

    bind = op.get_bind()
    grants = bind.execute(sa.text(
        "SELECT string_agg(privilege_type, ',' ORDER BY privilege_type) FROM information_schema.role_table_grants "
        "WHERE grantee = 'gex_app' AND table_name = 'evaluation_basis_history'")).scalar()
    assert grants == "SELECT", f"gex_app must only read evaluation_basis_history, holds: {grants}"
    forced = bind.execute(sa.text("SELECT relforcerowsecurity FROM pg_class WHERE relname = 'evaluation_basis_history'"
                                  )).scalar()
    assert forced, "evaluation_basis_history must be under FORCED RLS"
    qual = bind.execute(sa.text(
        "SELECT qual FROM pg_policies WHERE tablename = 'project_dataset' AND policyname = 'project_dataset_read'"
    )).scalar()
    assert "evaluation_basis" in qual, f"project_dataset read policy does not restrict evaluation_basis: {qual}"


def downgrade() -> None:
    _q("DROP TRIGGER IF EXISTS project_dataset_evaluation_basis_record ON project_dataset")
    _q("DROP TRIGGER IF EXISTS project_dataset_evaluation_basis_number ON project_dataset")
    _q("DROP FUNCTION IF EXISTS app_evaluation_basis_record()")
    _q("DROP FUNCTION IF EXISTS app_evaluation_basis_number()")
    _q("DROP TABLE IF EXISTS evaluation_basis_history")
    _q("DROP POLICY IF EXISTS project_dataset_evaluation_basis_update ON project_dataset")
    _q("DROP POLICY IF EXISTS project_dataset_evaluation_basis_insert ON project_dataset")
    _read(OLD_READ)
    _q("DELETE FROM project_dataset WHERE kind = 'evaluation_basis'")
    _q("ALTER TABLE project_dataset DROP CONSTRAINT IF EXISTS project_dataset_evaluation_basis_payload")
    _kinds(OLD_KINDS)
