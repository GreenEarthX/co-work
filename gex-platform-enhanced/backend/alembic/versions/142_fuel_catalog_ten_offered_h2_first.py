"""
142 — the fuel catalogue offers the ten molecules the landing page names, hydrogen first (14 Dec 2026).
=========================================================================================================
The landing page and FAQ state ten molecules: H2, NH3, e-NH3, e-MeOH, e-CH4, SAF, HVO, e-Naphtha,
e-Gasoline, e-LG. The catalogue rows (seeded by scripts/migrate_fuel_reference_slice.py after 041)
offered eight: H2 and NH3 were `offered = 0`, status `legacy_operational`, sorted last. The public
viability check reads `offered_molecule_payload()`, so it showed eight molecules without hydrogen.

This migration sets H2 and NH3 to offered / active_catalog and sets sort_order to the landing-page
order. No other column changes. Rows that do not exist are left alone (UPDATE, not INSERT).
JSON seed gex_fuel_catalog.json carries the same change (version 2026-12-14).

Bio-based fuels shown in the online plant builder are NOT added here: the list is to be confirmed.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "142"
down_revision: Union[str, None] = "141"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ORDER = ["H2", "NH3", "E_NH3", "E_METHANOL", "E_METHANE",
         "SAF", "HVO", "E_NAPHTHA", "E_GASOLINE", "E_LG"]
# order before this migration (gex_fuel_catalog.json 2026-04-07)
PREVIOUS = ["E_METHANE", "E_METHANOL", "E_NH3", "HVO", "SAF",
            "E_GASOLINE", "E_LG", "E_NAPHTHA", "H2", "NH3"]


def _admin(conn) -> None:
    # fuel_catalog has FORCE ROW LEVEL SECURITY; writes need the platform-admin context (041).
    conn.execute(sa.text("SELECT set_config('app.current_company_id', 'PLATFORM_ADMIN', true)"))


def _apply(order, offered_ids, status_for_h2_nh3: str) -> None:
    conn = op.get_bind()
    _admin(conn)
    for i, fuel_id in enumerate(order, start=1):
        conn.execute(sa.text("UPDATE fuel_catalog SET sort_order = :i WHERE fuel_id = :f"),
                     {"i": i, "f": fuel_id})
    conn.execute(sa.text(
        "UPDATE fuel_catalog SET offered = :o, status = :s WHERE fuel_id IN ('H2', 'NH3')"),
        {"o": 1 if offered_ids else 0, "s": status_for_h2_nh3})


def upgrade() -> None:
    _apply(ORDER, True, "active_catalog")


def downgrade() -> None:
    _apply(PREVIOUS, False, "legacy_operational")
