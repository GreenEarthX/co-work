"""A financing case states the currency its amounts are in (India demo v4, D1 step 3, JML 29 Nov 2026).

Revision ID: 135
Revises: 134

`financing_case_version` holds `fci_eur`, `debt_eur`, `grant_eur` and `uses_total_eur`: amounts in the currency of the
TEA run the case cites. Before D1 every run was EUR, so the names were literal. Now a run prices in its cost basis's
currency (134 + core/calculation_chain.apply_evaluation_basis), so the case records it. NULL = a case saved before
this column, which was EUR; the `_eur` names stay as stored names (D1, option A).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "135"
down_revision: Union[str, None] = "134"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("financing_case_version", sa.Column("currency", sa.Text(), nullable=True))
    op.create_check_constraint("financing_case_version_currency_iso", "financing_case_version",
                               "currency IS NULL OR currency ~ '^[A-Z]{3}$'")


def downgrade() -> None:
    op.drop_constraint("financing_case_version_currency_iso", "financing_case_version", type_="check")
    op.drop_column("financing_case_version", "currency")
