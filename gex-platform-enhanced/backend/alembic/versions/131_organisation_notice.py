"""A notice shown with an organisation's name wherever GEX shows it (India demo E6, 27 Nov 2026).

Revision ID: 131
Revises: 130
Create Date: 2026-11-27

The demo has a bank account that represents a real institution for illustration only. Its name
must carry "Illustrative — not affiliated with or endorsed by …" on every screen that shows it.

  · organisation_notice   one row per company that needs one: the notice text, who set it, when.
                          Every signed-in tenant reads it (it exists to be seen); only GEX staff
                          (PLATFORM_ADMIN) write it. A separate table, not a tenants column:
                          tenants carries no row security and the runtime holds full DML on it,
                          so a column there could be cleared by any code path.

The notice is display text. It grants and withholds nothing.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "131"
down_revision: Union[str, None] = "130"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CURRENT = "current_setting('app.current_company_id'::text, true)"
ADMIN = f"({CURRENT} = 'PLATFORM_ADMIN'::text)"
T = "organisation_notice"


def _q(sql: str):
    return op.get_bind().execute(sa.text(sql))


def upgrade() -> None:
    _q(f"""
        CREATE TABLE {T} (
            company_id  TEXT PRIMARY KEY REFERENCES tenants(company_id),
            notice      TEXT NOT NULL CHECK (length(trim(notice)) > 0 AND length(notice) <= 200),
            set_by      TEXT NOT NULL CHECK (length(trim(set_by)) > 0),
            set_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    _q(f"ALTER TABLE {T} ENABLE ROW LEVEL SECURITY")
    _q(f"ALTER TABLE {T} FORCE ROW LEVEL SECURITY")
    _q(f"CREATE POLICY {T}_read ON {T} FOR SELECT USING (true)")
    _q(f"CREATE POLICY {T}_admin_insert ON {T} FOR INSERT WITH CHECK {ADMIN}")
    _q(f"CREATE POLICY {T}_admin_update ON {T} FOR UPDATE USING {ADMIN} WITH CHECK {ADMIN}")
    _q(f"CREATE POLICY {T}_admin_delete ON {T} FOR DELETE USING {ADMIN}")
    _q(f"REVOKE ALL ON {T} FROM gex_app")
    _q(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {T} TO gex_app")
    granted = {r[0] for r in _q("SELECT privilege_type FROM information_schema.role_table_grants "
                                f"WHERE grantee = 'gex_app' AND table_name = '{T}'")}
    if granted != {"SELECT", "INSERT", "UPDATE", "DELETE"}:
        raise RuntimeError(f"gex_app must hold exactly SELECT, INSERT, UPDATE, DELETE on {T}; holds {sorted(granted)}")


def downgrade() -> None:
    n = _q(f"SELECT count(*) FROM {T}").scalar()
    if n:
        raise RuntimeError(f"{n} organisation notice(s) set; refusing to drop them. Remove them first.")
    _q(f"DROP TABLE {T}")
