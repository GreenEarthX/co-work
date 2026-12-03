"""A reviewer is a firm with an identity, hired by any party (JML, 24 Nov 2026).

Revision ID: 130
Revises: 129
Create Date: 2026-11-25

JML: "Give Foxwell and users a proper identity. The company can be hired by any company, Bank,
Insurer, Certifier, etc." and, the same day, "Owner may hire; labelled".

  · reviewer_firm   one row per reviewing company (a registered tenant): what kind of firm it is,
                    the reviewer roles it offers (abac.REVIEWER_GATES), a one-line description and
                    whether it is a TEST fixture. An appointment's role must be one the firm offers.
                    GEX staff register a firm (PLATFORM_ADMIN); every signed-in tenant reads them,
                    because knowing who checks the evidence is the point.

The instructing party is recorded with each appointment (event ledger); the owner may now
instruct, and the appointment says "instructed by the owner" wherever it is shown.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "130"
down_revision: Union[str, None] = "129"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CURRENT = "current_setting('app.current_company_id'::text, true)"
ADMIN = f"({CURRENT} = 'PLATFORM_ADMIN'::text)"
T = "reviewer_firm"
ROLES = ("CERTIFIER", "INDEPENDENT_ENGINEER", "LENDERS_ADVISER", "INSURER", "GRANT_ASSESSOR",
         "SEED_INVESTOR_ADVISER", "STRATEGIC_INVESTOR_ADVISER")
KINDS = ("ENGINEERING", "CERTIFICATION", "LEGAL_AND_FINANCIAL_ADVISORY", "INSURANCE", "INVESTMENT_ADVISORY")


def _q(sql: str):
    return op.get_bind().execute(sa.text(sql))


def upgrade() -> None:
    roles = ", ".join(f"'{r}'" for r in ROLES)
    kinds = ", ".join(f"'{k}'" for k in KINDS)
    _q(f"""
        CREATE TABLE {T} (
            company_id     TEXT PRIMARY KEY REFERENCES tenants(company_id),
            firm_kind      TEXT NOT NULL CHECK (firm_kind IN ({kinds})),
            services       TEXT[] NOT NULL CHECK (cardinality(services) > 0 AND services <@ ARRAY[{roles}]::text[]),
            description    TEXT NOT NULL CHECK (length(trim(description)) > 0),
            is_test        BOOLEAN NOT NULL,
            registered_by  TEXT NOT NULL,
            registered_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    _q(f"ALTER TABLE {T} ENABLE ROW LEVEL SECURITY")
    _q(f"ALTER TABLE {T} FORCE ROW LEVEL SECURITY")
    _q(f"CREATE POLICY {T}_read ON {T} FOR SELECT USING (true)")
    _q(f"CREATE POLICY {T}_admin_insert ON {T} FOR INSERT WITH CHECK {ADMIN}")
    _q(f"CREATE POLICY {T}_admin_update ON {T} FOR UPDATE USING {ADMIN} WITH CHECK {ADMIN}")
    _q(f"REVOKE ALL ON {T} FROM gex_app")
    _q(f"GRANT SELECT, INSERT, UPDATE ON {T} TO gex_app")
    granted = {r[0] for r in _q("SELECT privilege_type FROM information_schema.role_table_grants "
                                f"WHERE grantee = 'gex_app' AND table_name = '{T}'")}
    if granted != {"SELECT", "INSERT", "UPDATE"}:
        raise RuntimeError(f"gex_app must hold exactly SELECT, INSERT, UPDATE on {T}; holds {sorted(granted)}")


def downgrade() -> None:
    n = _q(f"SELECT count(*) FROM {T}").scalar()
    if n:
        raise RuntimeError(f"{n} reviewer firm(s) registered; refusing to drop them. Dump the table first.")
    _q(f"DROP TABLE {T}")
