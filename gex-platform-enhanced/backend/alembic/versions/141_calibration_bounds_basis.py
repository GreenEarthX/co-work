"""
141 — a calibration records the admissible region it was fitted in (6 Dec 2026).
===================================================================================================
The engine's `BOUNDS` were five intervals in a source file, written as a guard against a
degenerate optimum ("without them the likelihood runs to a degenerate corner"). 140's parameter
envelope changed what they are. On the CEPCI's 63 points BOTH edges of the widened 2030 band are
produced by parameter vectors sitting on three declared bounds at once — kappa on its 0.05 floor,
rho at -0.95, mu_L at its 15% ceiling — so the WIDTH of that band is set by the bounds and not by
the series. `funding.index_exposure` prices construction at the top of it. Five undocumented
constants were therefore setting a capital figure.

They are now reference rows, one per endpoint (`index_bound_GABILLON2F_KAPPA_min`), approved on
the staff console by a named person, and the engine takes them per request. This migration
records which region a calibration was actually fitted in:

    bounds_basis   APPROVED | ENGINE_DEFAULT — whether the set came from approved reference rows
                   or from the engine's own declared defaults
    bounds_used    jsonb — the endpoints as applied, so the fit can be reproduced without knowing
                   what was approved on the day

Both nullable with NO DEFAULT. Every calibration already on record was run before the bounds
could be sent at all, and stamping those rows 'ENGINE_DEFAULT' would be a retrospective claim
about a choice nobody was offered — the same reason 140 left `band_basis` NULL. A NULL here reads
"not recorded", and `index_calibration.record` has always stored the engine's `bounds` inside
`fit_json`, so the numbers are recoverable for those rows even though the basis is not.

A CHECK ties them, for the reason 140's does: a basis with no endpoints on record is a governance
claim a reader cannot verify.

WHY NOT FAIL CLOSED, as the estimation window does. `require_window` refuses a calibration with
no approved window because the window IS which points are sent — without it there is no fit to
have. The bounds have a working engine default, six calibrations are already on record under it,
and three callers that calibrate (the window-preview screen and the two propose scripts) would
stop answering the moment the rows existed and before anybody could approve one. So the run is
still produced and says which region produced it. See `app/core/index_bounds.py`.

Nothing gates on this column. It is evidence for the person approving a forward, like the rest of
the calibration record.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "141"
down_revision: Union[str, None] = "140"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CAL = "index_calibration"


def _q(sql: str):
    return op.get_bind().execute(sa.text(sql))


def upgrade() -> None:
    _q(f"ALTER TABLE {CAL} ADD COLUMN bounds_basis TEXT "
       f"CHECK (bounds_basis IN ('APPROVED', 'ENGINE_DEFAULT'))")
    _q(f"ALTER TABLE {CAL} ADD COLUMN bounds_used jsonb")
    _q(f"""
        ALTER TABLE {CAL} ADD CONSTRAINT {CAL}_bounds_basis_has_bounds CHECK (
            bounds_basis IS NULL OR bounds_used IS NOT NULL)""")

    held = {r[0] for r in _q("SELECT privilege_type FROM information_schema.role_table_grants "
                             f"WHERE grantee = 'gex_app' AND table_name = '{CAL}'")}
    if held != {"SELECT", "INSERT"}:
        raise RuntimeError(f"gex_app must still hold exactly SELECT, INSERT on {CAL}; "
                           f"holds {sorted(held)}")


def downgrade() -> None:
    n = _q(f"SELECT count(*) FROM {CAL} WHERE bounds_basis = 'APPROVED'").scalar()
    if n:
        raise RuntimeError(
            f"{n} calibration(s) record an APPROVED admissible region; dropping these columns "
            f"would leave the forward rows they produced with no record of which bounds set their "
            f"band width. Remove them deliberately as the superuser first if that is really meant.")
    _q(f"ALTER TABLE {CAL} DROP CONSTRAINT IF EXISTS {CAL}_bounds_basis_has_bounds")
    _q(f"ALTER TABLE {CAL} DROP COLUMN IF EXISTS bounds_used")
    _q(f"ALTER TABLE {CAL} DROP COLUMN IF EXISTS bounds_basis")
