"""Capital eligibility policy rules (GEX v5 Phase 1; JML, 15 Dec 2026).

Revision ID: 144
Revises: 143
Create Date: 2026-12-15

One row per threshold per instrument per institution. A table of its own, not
`reference_parameter`, for two reasons: that table is readable by every tenant,
and a bank's terms are not; and its value column is numeric, while a gate list or
a maturity state is not.

Four levels (app/core/capital_policy.py):
  BANK_PROJECT   the bank, for one client project
  BANK           the bank, for all its clients
  PROJECT_OWNER  the project's own user, for a bank that is not a GEX client
  GEX_DEFAULT    GEX's default rules

Who reads what is row-level security, not the application:
  GEX_DEFAULT    everyone
  BANK           the bank, and owners of projects that granted the bank access
  BANK_PROJECT   the bank, and that project's owner
  PROJECT_OWNER  that project's owner, nobody else (GEX staff included)

Values are immutable; only the lifecycle moves. No row is seeded.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "144"
down_revision: Union[str, None] = "143"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ME = "current_setting('app.current_company_id', true)"
ADMIN = f"{ME} = 'PLATFORM_ADMIN'"

BANK_ROW = f"(level = 'BANK' AND institution_id = {ME})"
BANK_PROJECT_ROW = (f"(level = 'BANK_PROJECT' AND institution_id = {ME} "
                    f"AND app_company_has_project_access(project_id, {ME}))")
OWNER_ROW = f"(level = 'PROJECT_OWNER' AND app_company_owns_project(project_id, {ME}))"
GEX_ROW = f"(level = 'GEX_DEFAULT' AND {ADMIN})"
WRITE = f"{GEX_ROW} OR {BANK_ROW} OR {BANK_PROJECT_ROW} OR {OWNER_ROW}"

READ = (f"level = 'GEX_DEFAULT' "
        f"OR (level IN ('BANK', 'BANK_PROJECT') AND institution_id = {ME}) "
        f"OR (level = 'BANK_PROJECT' AND app_company_owns_project(project_id, {ME})) "
        f"OR (level = 'BANK' AND app_bank_serves_company(institution_id, {ME})) "
        f"OR {OWNER_ROW}")

LIFECYCLE = ("state", "supersedes_rule_id", "approved_by", "approved_at",
             "ended_by", "ended_at", "end_reason")
VALUE_COLS = ("rule_id", "level", "institution_id", "project_id", "instrument", "condition",
              "value", "source_name", "note", "proposed_by", "proposed_at")


def upgrade() -> None:
    op.create_table(
        "capital_policy_rule",
        sa.Column("rule_id", sa.Text(), primary_key=True),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("institution_id", sa.Text(), nullable=False),
        sa.Column("project_id", sa.Text(), sa.ForeignKey("projects.project_id")),
        sa.Column("instrument", sa.Text(), nullable=False),
        sa.Column("condition", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("source_name", sa.Text(), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("supersedes_rule_id", sa.Text(), sa.ForeignKey("capital_policy_rule.rule_id")),
        sa.Column("proposed_by", sa.Text(), nullable=False),
        sa.Column("proposed_at", sa.Text(), nullable=False),
        sa.Column("approved_by", sa.Text()),
        sa.Column("approved_at", sa.Text()),
        sa.Column("ended_by", sa.Text()),
        sa.Column("ended_at", sa.Text()),
        sa.Column("end_reason", sa.Text()),
        sa.CheckConstraint("level IN ('BANK_PROJECT', 'BANK', 'PROJECT_OWNER', 'GEX_DEFAULT')",
                           name="ck_capital_policy_level"),
        sa.CheckConstraint("(level IN ('BANK_PROJECT', 'PROJECT_OWNER')) = (project_id IS NOT NULL)",
                           name="ck_capital_policy_project"),
        sa.CheckConstraint("(level = 'GEX_DEFAULT') = (institution_id = 'GEX')",
                           name="ck_capital_policy_gex"),
        # A user-entered row is never proposed or approved, and only it is 'entered'.
        sa.CheckConstraint(
            "CASE WHEN level = 'PROJECT_OWNER' "
            "THEN state IN ('entered', 'superseded', 'withdrawn') AND approved_by IS NULL "
            "ELSE state IN ('proposed', 'approved', 'rejected', 'superseded', 'withdrawn') END",
            name="ck_capital_policy_state"),
        sa.CheckConstraint("approved_by IS NULL OR approved_by <> proposed_by",
                           name="ck_capital_policy_second_person"),
        sa.CheckConstraint(
            "state <> 'approved' OR (approved_by IS NOT NULL AND approved_at IS NOT NULL)",
            name="ck_capital_policy_approval_recorded"),
    )
    conn = op.get_bind()
    conn.execute(sa.text(
        "CREATE UNIQUE INDEX uq_capital_policy_live ON capital_policy_rule "
        "(level, institution_id, COALESCE(project_id, ''), instrument, condition) "
        "WHERE state IN ('approved', 'entered')"))

    # A bank's institution-wide policy is shown to the owners of projects that
    # granted that bank access. SECURITY DEFINER, as the other company helpers.
    conn.execute(sa.text("""
        CREATE FUNCTION app_bank_serves_company(p_bank text, p_company_id text)
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path TO 'public', 'pg_temp' AS $$
            SELECT EXISTS (
                SELECT 1 FROM project_access a JOIN projects p ON p.project_id = a.project_id
                WHERE a.company_id = p_bank AND p.owner_tenant_id = p_company_id
            )
        $$
    """))

    changed = " OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in VALUE_COLS)
    conn.execute(sa.text(f"""
        CREATE FUNCTION capital_policy_rule_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'INSERT' THEN
            IF NEW.state NOT IN ('proposed', 'entered') THEN
              RAISE EXCEPTION 'a capital policy rule starts as proposed or entered, not %', NEW.state;
            END IF;
            RETURN NEW;
          END IF;
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'capital_policy_rule is append-only: withdraw a rule, never delete it';
          END IF;
          IF {changed} THEN
            RAISE EXCEPTION 'capital_policy_rule values are immutable: propose a new row';
          END IF;
          IF OLD.state = 'proposed' AND NEW.state IN ('approved', 'rejected') THEN
            RETURN NEW;
          END IF;
          IF OLD.state IN ('approved', 'entered') AND NEW.state IN ('superseded', 'withdrawn')
             AND NEW.approved_by IS NOT DISTINCT FROM OLD.approved_by
             AND NEW.approved_at IS NOT DISTINCT FROM OLD.approved_at THEN
            RETURN NEW;
          END IF;
          RAISE EXCEPTION 'illegal capital_policy_rule transition % -> %', OLD.state, NEW.state;
        END $$
    """))
    conn.execute(sa.text(
        "CREATE TRIGGER capital_policy_rule_guard BEFORE INSERT OR UPDATE OR DELETE "
        "ON capital_policy_rule FOR EACH ROW EXECUTE FUNCTION capital_policy_rule_guard()"))

    conn.execute(sa.text("ALTER TABLE capital_policy_rule ENABLE ROW LEVEL SECURITY"))
    conn.execute(sa.text("ALTER TABLE capital_policy_rule FORCE ROW LEVEL SECURITY"))
    conn.execute(sa.text(
        f"CREATE POLICY capital_policy_read ON capital_policy_rule FOR SELECT USING ({READ})"))
    conn.execute(sa.text(
        f"CREATE POLICY capital_policy_insert ON capital_policy_rule FOR INSERT WITH CHECK ({WRITE})"))
    conn.execute(sa.text(
        f"CREATE POLICY capital_policy_update ON capital_policy_rule FOR UPDATE "
        f"USING ({WRITE}) WITH CHECK ({WRITE})"))
    conn.execute(sa.text("REVOKE ALL ON capital_policy_rule FROM gex_app"))
    conn.execute(sa.text("GRANT SELECT, INSERT ON capital_policy_rule TO gex_app"))
    conn.execute(sa.text(
        f"GRANT UPDATE ({', '.join(LIFECYCLE)}) ON capital_policy_rule TO gex_app"))


def downgrade() -> None:
    conn = op.get_bind()
    op.drop_table("capital_policy_rule")
    conn.execute(sa.text("DROP FUNCTION IF EXISTS capital_policy_rule_guard()"))
    conn.execute(sa.text("DROP FUNCTION IF EXISTS app_bank_serves_company(text, text)"))
