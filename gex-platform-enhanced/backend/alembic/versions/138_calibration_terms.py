"""
138 — a calibration records whether it was fitted in nominal or real terms (R4, 4 Dec 2026).
===================================================================================================
R4's objection: "do not fit on 1963–2025 nominal". Measured on the record, the objection is right
about the symptom and points at the wrong cure. The CEPCI's NOMINAL escalation moves with the
window — 3.40 %/yr on 1963–2025 against 2.37 %/yr on 1990–2025, about 8.5 % on the 2030 forward —
but against a deflator most of that spread is an inflation regime, not plant costs:

    terms                                     1963-25   1980-25   1990-25   2000-25   spread
    nominal                                     3.40%     2.56%     2.37%     2.94%    1.02pp
    real vs GDP implicit price deflator        -0.02%    -0.11%     0.13%     0.61%    0.72pp
    real vs nonresidential fixed investment     1.17%     1.45%     1.69%     1.99%    0.82pp
    real vs nonresidential structures          -1.23%    -1.18%    -1.39%    -1.14%    0.25pp
    real vs equipment                           2.22%     2.56%     2.92%     3.01%    0.80pp

So the window matters most in nominal terms and least against structures. Whether to fit in real
terms, against which deflator, and over which window, is one judgement with three parts — and it
is a judgement, so it is an approved reference row (`index_window_<CODE>[_real_<DEFLATOR>]`,
`reference_catalog`), not a constant in this tree.

What this migration adds is the OTHER half: once a fit may be real, a calibration row must say
which it was, or the record cannot tell two fits of the same index apart. `terms` is NOMINAL or
REAL; a REAL row names its deflator and carries the hash of the DEFLATOR series it divided by,
for the same reason `series_sha256` exists — a restated deflator level moves the fit while leaving
the window's first and last year identical.

`series_sha256` stays the hash of the series as FITTED (deflated, for a real run), so
`index_calibration_one_per_input` keeps working unchanged: the same index deflated two ways is two
different series and therefore two different calibrations.

Nothing gates on `terms`. Which terms the production forward is fitted in is decided by approving
one `index_window_*` row and no other, and `index_calibration.window_policy` refuses to answer
when two are approved at once.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "138"
down_revision: Union[str, None] = "137"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CAL = "index_calibration"


def _q(sql: str):
    return op.get_bind().execute(sa.text(sql))


def upgrade() -> None:
    # Existing rows are nominal fits -- the only kind that existed before today -- so the default
    # states a fact about them rather than filling a gap.
    _q(f"ALTER TABLE {CAL} ADD COLUMN terms TEXT NOT NULL DEFAULT 'NOMINAL' "
       f"CHECK (terms IN ('NOMINAL', 'REAL'))")
    _q(f"ALTER TABLE {CAL} ADD COLUMN deflator_code TEXT REFERENCES cost_index(index_code)")
    _q(f"ALTER TABLE {CAL} ADD COLUMN deflator_sha256 TEXT "
       f"CHECK (deflator_sha256 ~ '^[0-9a-f]{{64}}$')")
    # The three move together or the row says nothing reliable: a REAL fit without its deflator is
    # unreproducible, and a NOMINAL fit carrying one is a contradiction.
    _q(f"""
        ALTER TABLE {CAL} ADD CONSTRAINT {CAL}_terms_name_their_deflator CHECK (
            (terms = 'NOMINAL' AND deflator_code IS NULL AND deflator_sha256 IS NULL)
         OR (terms = 'REAL'    AND deflator_code IS NOT NULL AND deflator_sha256 IS NOT NULL))""")
    # An index is not its own deflator.
    _q(f"ALTER TABLE {CAL} ADD CONSTRAINT {CAL}_deflator_is_another_index "
       f"CHECK (deflator_code IS NULL OR deflator_code <> index_code)")

    held = {r[0] for r in _q("SELECT privilege_type FROM information_schema.role_table_grants "
                             f"WHERE grantee = 'gex_app' AND table_name = '{CAL}'")}
    if held != {"SELECT", "INSERT"}:
        raise RuntimeError(f"gex_app must still hold exactly SELECT, INSERT on {CAL}; "
                           f"holds {sorted(held)}")


def downgrade() -> None:
    n = _q(f"SELECT count(*) FROM {CAL} WHERE terms = 'REAL'").scalar()
    if n:
        raise RuntimeError(f"{n} real-terms calibration(s) recorded; dropping these columns would "
                           f"silently relabel them as nominal fits. Remove them deliberately as "
                           f"the superuser first if that is really meant.")
    _q(f"ALTER TABLE {CAL} DROP CONSTRAINT IF EXISTS {CAL}_deflator_is_another_index")
    _q(f"ALTER TABLE {CAL} DROP CONSTRAINT IF EXISTS {CAL}_terms_name_their_deflator")
    _q(f"ALTER TABLE {CAL} DROP COLUMN IF EXISTS deflator_sha256")
    _q(f"ALTER TABLE {CAL} DROP COLUMN IF EXISTS deflator_code")
    _q(f"ALTER TABLE {CAL} DROP COLUMN IF EXISTS terms")
