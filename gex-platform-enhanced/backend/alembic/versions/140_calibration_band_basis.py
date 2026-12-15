"""
140 — a calibration records the band it produced, and on what basis (6 Dec 2026).
===================================================================================================
`p_forward`'s band answers "given these five parameters, where will the index be?" It is
conditional on the parameters being exactly right, and on 63 annual points they are not: an
independent governance review (6 Dec 2026) objected that a single-parameter sensitivity which
freezes the other four cannot bound the forecast error, because the parameters compensate on a
refit. Measured, the objection holds — pin sigma_S twenty times high and kappa falls from 1.92 to
0.23 to pay for it, at a cost of 0.136 in log-likelihood, well inside the 95% region.

`pricing/gabillon/history.parameter_envelope` now computes the widened band: for every parameter
vector inside the 95% profile-likelihood region, that vector's own band, reported as the lowest
5th and the highest 95th percentile. On the CEPCI record 2030 goes from 770.5–1187.1 to
661.3–1317.1 — minus 16.5%, plus 11.0%. `funding.index_exposure` prices construction AT the 95th
percentile, so the conditional band understated capital exposure by 11%.

This migration records that. Two columns, both nullable, because every calibration already on
record was run before the envelope existed and a NULL here means "not computed", never "nil":

    band_basis      CONDITIONAL | PARAMETER_ENVELOPE — which band `forward` was proposed from
    forward_envelope  jsonb — the envelope table, with which parameter set each edge and whether
                      it sat on a declared bound

WHY THE SECOND COLUMN AND NOT A WIDER `forward`. `forward` holds a LIST and readers index it; a
dict appended to it would break them silently. And the two are different kinds of claim — one is
the model's answer, the other is how little the data pins that answer down — so they are not one
field.

WHY `band_basis` IS SEPARATE FROM THE PRESENCE OF `forward_envelope`. A calibration may compute
the envelope and still have its rows proposed from the conditional band; the registry row's band
and the calibration's own view of it must be distinguishable, or "why is value_high 1317?" has no
answer on record. The column states which band the proposed rows carry.

Nothing gates on either. They are evidence for the person approving the forward — as the rest of
the calibration record is — not a gate.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "140"
down_revision: Union[str, None] = "139"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CAL = "index_calibration"


def _q(sql: str):
    return op.get_bind().execute(sa.text(sql))


def upgrade() -> None:
    # NO DEFAULT. Every existing row predates the envelope, and stamping them 'CONDITIONAL' would
    # assert that someone chose that band when in fact nobody was offered the choice.
    _q(f"ALTER TABLE {CAL} ADD COLUMN band_basis TEXT "
       f"CHECK (band_basis IN ('CONDITIONAL', 'PARAMETER_ENVELOPE'))")
    _q(f"ALTER TABLE {CAL} ADD COLUMN forward_envelope jsonb")
    # An envelope band with no envelope recorded is a claim with nothing behind it.
    _q(f"""
        ALTER TABLE {CAL} ADD CONSTRAINT {CAL}_envelope_band_has_an_envelope CHECK (
            band_basis IS DISTINCT FROM 'PARAMETER_ENVELOPE' OR forward_envelope IS NOT NULL)""")

    held = {r[0] for r in _q("SELECT privilege_type FROM information_schema.role_table_grants "
                             f"WHERE grantee = 'gex_app' AND table_name = '{CAL}'")}
    if held != {"SELECT", "INSERT"}:
        raise RuntimeError(f"gex_app must still hold exactly SELECT, INSERT on {CAL}; "
                           f"holds {sorted(held)}")


def downgrade() -> None:
    n = _q(f"SELECT count(*) FROM {CAL} WHERE band_basis = 'PARAMETER_ENVELOPE'").scalar()
    if n:
        raise RuntimeError(
            f"{n} calibration(s) record a PARAMETER_ENVELOPE band; dropping these columns would "
            f"leave the forward rows they produced carrying a widened band with nothing on record "
            f"saying so. Remove them deliberately as the superuser first if that is really meant.")
    _q(f"ALTER TABLE {CAL} DROP CONSTRAINT IF EXISTS {CAL}_envelope_band_has_an_envelope")
    _q(f"ALTER TABLE {CAL} DROP COLUMN IF EXISTS forward_envelope")
    _q(f"ALTER TABLE {CAL} DROP COLUMN IF EXISTS band_basis")
