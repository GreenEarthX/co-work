"""A reader's review of a published returns version: its decision and conditions (India demo E4, 27 Nov 2026).

Revision ID: 132
Revises: 131
Create Date: 2026-11-27

A bank (or any reader the owner shared a version with) could read a published case but record nothing
against it. Now:

  · returns_case_review   one row per review: the version it is about, who reviewed it (user and company,
                          from the token), the decision, its conditions or questions, a note. The decision is
                          CONDITIONS, QUESTIONS or DECLINED. There is deliberately no "approved": a review on
                          GEX records a reader's position on a stated basis, not a credit approval or a
                          financing commitment.
                          INSERT-only for every role (trigger). FORCED RLS: the reviewing company reads its own
                          reviews, the project's owner reads all of them, GEX staff read; another lender reads
                          none of them. A company never reviews its own project (check).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "132"
down_revision: Union[str, None] = "131"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CURRENT = "current_setting('app.current_company_id'::text, true)"
ADMIN = f"({CURRENT} = 'PLATFORM_ADMIN'::text)"
T = "returns_case_review"
DECISIONS = ("CONDITIONS", "QUESTIONS", "DECLINED")


def _q(sql: str):
    return op.get_bind().execute(sa.text(sql))


def upgrade() -> None:
    decisions = ", ".join(f"'{d}'" for d in DECISIONS)
    _q(f"""
        CREATE TABLE {T} (
            review_id           TEXT PRIMARY KEY,
            version_id          TEXT NOT NULL REFERENCES returns_case_version(version_id),
            project_id          TEXT NOT NULL REFERENCES projects(project_id),
            owner_tenant_id     TEXT NOT NULL,
            reviewer_user_id    TEXT NOT NULL CHECK (length(trim(reviewer_user_id)) > 0),
            reviewer_company_id TEXT NOT NULL REFERENCES tenants(company_id),
            decision            TEXT NOT NULL CHECK (decision IN ({decisions})),
            conditions          JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(conditions) = 'array'),
            note                TEXT,
            reviewed_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK (reviewer_company_id <> owner_tenant_id),
            CHECK (decision = 'DECLINED' OR jsonb_array_length(conditions) > 0),
            CHECK (decision <> 'DECLINED' OR length(trim(coalesce(note, ''))) > 0)
        )""")
    _q(f"CREATE INDEX idx_{T}_project ON {T}(project_id)")
    _q(f"CREATE INDEX idx_{T}_version ON {T}(version_id)")
    _q(f"""
        CREATE FUNCTION {T}_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'a returns-case review is a record and cannot be changed or removed';
        END $$""")
    _q(f"CREATE TRIGGER {T}_immutable BEFORE UPDATE OR DELETE ON {T} FOR EACH ROW EXECUTE FUNCTION {T}_immutable()")
    _q(f"ALTER TABLE {T} ENABLE ROW LEVEL SECURITY")
    _q(f"ALTER TABLE {T} FORCE ROW LEVEL SECURITY")
    _q(f"CREATE POLICY {T}_read ON {T} FOR SELECT USING ({ADMIN} OR reviewer_company_id = {CURRENT} "
       f"OR app_company_owns_project(project_id, {CURRENT}))")
    _q(f"CREATE POLICY {T}_reviewer_insert ON {T} FOR INSERT WITH CHECK (reviewer_company_id = {CURRENT} "
       f"AND NOT app_company_owns_project(project_id, {CURRENT}))")
    _q(f"REVOKE ALL ON {T} FROM gex_app")
    _q(f"GRANT SELECT, INSERT ON {T} TO gex_app")
    granted = {r[0] for r in _q("SELECT privilege_type FROM information_schema.role_table_grants "
                                f"WHERE grantee = 'gex_app' AND table_name = '{T}'")}
    if granted != {"SELECT", "INSERT"}:
        raise RuntimeError(f"gex_app must hold exactly SELECT, INSERT on {T}; holds {sorted(granted)}")


def downgrade() -> None:
    n = _q(f"SELECT count(*) FROM {T}").scalar()
    if n:
        raise RuntimeError(f"{n} returns-case review(s) exist; refusing to drop them. Dump the table first.")
    _q(f"DROP TABLE {T}")
    _q(f"DROP FUNCTION {T}_immutable()")
