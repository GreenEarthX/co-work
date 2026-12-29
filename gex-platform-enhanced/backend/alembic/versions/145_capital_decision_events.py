"""Capital decision events: what an institution decided (GEX v5 Phase 2; JML).

Revision ID: 145
Revises: 144
Create Date: 2026-12-16

Steps 4-6 of the eligibility ladder. GEX records them and never computes them.
  4 CONDITIONAL_APPROVAL      one person
  5 BINDING_COMMITMENT        two people (JML, 15 Dec)
  6 AVAILABLE_FOR_DRAWDOWN    two people

Append-only: the facts never change, only the lifecycle. Read by the deciding
institution, the project's owner and GEX. Written by the institution (with access
to the project) or GEX. No row is seeded.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "145"
down_revision: Union[str, None] = "144"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ME = "current_setting('app.current_company_id', true)"
ADMIN = f"{ME} = 'PLATFORM_ADMIN'"
MINE = f"(institution_id = {ME} AND app_company_has_project_access(project_id, {ME}))"
LIFECYCLE = ("state", "confirmed_by", "confirmed_at", "ended_by", "ended_at", "end_reason")
FACTS = ("event_id", "project_id", "institution_id", "instrument", "step", "decided_at",
         "recorded_at", "recorded_by", "evidence_sha256", "conditions", "notes")


def upgrade() -> None:
    op.create_table(
        "capital_decision_event",
        sa.Column("event_id", sa.Text(), primary_key=True),
        sa.Column("project_id", sa.Text(), sa.ForeignKey("projects.project_id"), nullable=False),
        sa.Column("institution_id", sa.Text(), nullable=False),
        sa.Column("instrument", sa.Text(), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("decided_at", sa.Text(), nullable=False),
        sa.Column("recorded_at", sa.Text(), nullable=False),
        sa.Column("recorded_by", sa.Text(), nullable=False),
        sa.Column("evidence_sha256", sa.Text(), nullable=False),
        sa.Column("conditions", sa.Text()),
        sa.Column("notes", sa.Text()),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("confirmed_by", sa.Text()),
        sa.Column("confirmed_at", sa.Text()),
        sa.Column("ended_by", sa.Text()),
        sa.Column("ended_at", sa.Text()),
        sa.Column("end_reason", sa.Text()),
        sa.CheckConstraint("step IN (4, 5, 6)", name="ck_capital_event_step"),
        sa.CheckConstraint("evidence_sha256 ~ '^[0-9a-f]{64}$'", name="ck_capital_event_sha"),
        sa.CheckConstraint(
            "CASE WHEN step = 4 THEN state IN ('recorded', 'withdrawn') AND confirmed_by IS NULL "
            "ELSE state IN ('awaiting_confirmation', 'confirmed', 'withdrawn') END",
            name="ck_capital_event_state"),
        sa.CheckConstraint("confirmed_by IS NULL OR confirmed_by <> recorded_by",
                           name="ck_capital_event_second_person"),
        sa.CheckConstraint("state <> 'confirmed' OR confirmed_by IS NOT NULL",
                           name="ck_capital_event_confirmed"),
    )
    conn = op.get_bind()
    conn.execute(sa.text(
        "CREATE UNIQUE INDEX uq_capital_event_live ON capital_decision_event "
        "(project_id, institution_id, instrument, step) WHERE state <> 'withdrawn'"))
    changed = " OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in FACTS)
    conn.execute(sa.text(f"""
        CREATE FUNCTION capital_decision_event_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'INSERT' THEN
            IF NEW.state NOT IN ('recorded', 'awaiting_confirmation') THEN
              RAISE EXCEPTION 'a decision event cannot be inserted as %', NEW.state;
            END IF;
            RETURN NEW;
          END IF;
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'capital_decision_event is append-only';
          END IF;
          IF {changed} THEN
            RAISE EXCEPTION 'capital_decision_event facts are immutable';
          END IF;
          IF OLD.state = 'awaiting_confirmation' AND NEW.state IN ('confirmed', 'withdrawn') THEN
            RETURN NEW;
          END IF;
          IF OLD.state IN ('recorded', 'confirmed') AND NEW.state = 'withdrawn'
             AND NEW.confirmed_by IS NOT DISTINCT FROM OLD.confirmed_by THEN
            RETURN NEW;
          END IF;
          RAISE EXCEPTION 'illegal capital_decision_event transition % -> %', OLD.state, NEW.state;
        END $$
    """))
    conn.execute(sa.text(
        "CREATE TRIGGER capital_decision_event_guard BEFORE INSERT OR UPDATE OR DELETE "
        "ON capital_decision_event FOR EACH ROW EXECUTE FUNCTION capital_decision_event_guard()"))
    conn.execute(sa.text("ALTER TABLE capital_decision_event ENABLE ROW LEVEL SECURITY"))
    conn.execute(sa.text("ALTER TABLE capital_decision_event FORCE ROW LEVEL SECURITY"))
    conn.execute(sa.text(
        f"CREATE POLICY capital_event_read ON capital_decision_event FOR SELECT USING "
        f"({ADMIN} OR institution_id = {ME} OR app_company_owns_project(project_id, {ME}))"))
    conn.execute(sa.text(
        f"CREATE POLICY capital_event_insert ON capital_decision_event FOR INSERT "
        f"WITH CHECK ({ADMIN} OR {MINE})"))
    conn.execute(sa.text(
        f"CREATE POLICY capital_event_update ON capital_decision_event FOR UPDATE "
        f"USING ({ADMIN} OR {MINE}) WITH CHECK ({ADMIN} OR {MINE})"))
    conn.execute(sa.text("REVOKE ALL ON capital_decision_event FROM gex_app"))
    conn.execute(sa.text("GRANT SELECT, INSERT ON capital_decision_event TO gex_app"))
    conn.execute(sa.text(
        f"GRANT UPDATE ({', '.join(LIFECYCLE)}) ON capital_decision_event TO gex_app"))


def downgrade() -> None:
    op.drop_table("capital_decision_event")
    op.get_bind().execute(sa.text("DROP FUNCTION IF EXISTS capital_decision_event_guard()"))
