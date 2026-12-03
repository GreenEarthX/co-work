"""
Re-propose every approved reference row that no person approved (F2 and its class, 26 Nov 2026).
=================================================================================================
Since 19 Nov 2026 a person approves reference values on the GEX staff console and no script
approves. Thirteen rows in force on 26 Nov had been approved by something else:

  MIGRATION_061  eight seed rows of the registry (electrolyser capex and specific energy use,
                 grey and RFNBO hydrogen prices, solar PPA, output degradation, stack life,
                 stack replacement)
  MIGRATION_072  tea_fx_usd_to_eur 0.924 (F2): the constant tea_engine/integrity.py used before
                 the registry, cited by every chain TEA run as its FX benchmark
  MIGRATION_073  tea_lcop_plausible_band, tea_mc_default_rel_std, tea_mc_max_rel_std
  "JML (instruction in session, 2026-11-18; applied by Claude)"  co2_feedstock_price DE - already
                 re-proposed on 19 Nov (scripts/repropose_co2_for_jml_approval_20261119.py);
                 a row with a proposal pending is skipped, never proposed twice

For each, this script proposes a row with the IDENTICAL values, source, URL, dates and policy
fields, valid from 26 Nov 2026, so a person checks it and approves it on the console with their
own account; that approval supersedes the old row (the registry's lifecycle). The old rows and
their history stay as they are. It proposes only; it can approve nothing.

After an approval, runs priced later cite the new row; older runs' inputs check reads "row … is now
superseded" - correct, not an error.

    cd backend && set -a && source .env && set +a
    ./venv/bin/python scripts/repropose_for_person_approval_20261126.py [--execute]

Idempotent (a pending proposal is never duplicated). After an Alembic rebuild, re-run it: the
migrations seed the migration-approved rows again. A dump restore already carries the proposals.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import reference_registry as reg  # noqa: E402

PROPOSER = "PERSON_APPROVAL_REPROPOSAL_20261126 (Claude, on JML's instruction of 26 Nov: a person approves)"
VALID_FROM = "2026-11-26"
COPIED = ("parameter_key", "pathway", "region", "value_low", "value_base", "value_high", "unit", "currency",
          "price_base_date", "source_class", "source_name", "source_url", "retrieved_at",
          "policy_party", "policy_reference")


def not_by_a_person(conn) -> list[dict]:
    """Rows in state approved whose approver is not an account."""
    rows = conn.execute(
        "SELECT r.* FROM reference_parameter r LEFT JOIN auth_users u ON u.user_id = r.approved_by "
        "WHERE r.state = 'approved' AND u.user_id IS NULL ORDER BY r.parameter_key, r.region").fetchall()
    return [dict(r) for r in rows]


def pending(conn, row: dict):
    return conn.execute("SELECT ref_id FROM reference_parameter WHERE parameter_key = ? AND pathway = ? AND "
                        "region = ? AND state = 'proposed'",
                        (row["parameter_key"], row["pathway"], row["region"])).fetchone()


def proposal_from(row: dict) -> dict:
    p = {k: row.get(k) for k in COPIED}
    ctx = row.get("policy_context")
    p["policy_context"] = json.loads(ctx) if isinstance(ctx, str) and ctx else ctx
    for k in ("price_base_date", "retrieved_at"):
        if p.get(k) is not None:
            p[k] = str(p[k])[:10]
    p["valid_from"] = VALID_FROM
    p["note"] = (f"Re-proposed 26 Nov 2026 with the identical values and source of row {str(row['ref_id'])[:8]}, "
                 f"which {row['approved_by']} approved: no person ever approved it. A person checks it against its "
                 "source and approves it here. " + (row.get("note") or ""))
    return p


def main(execute: bool) -> int:
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")   # curating GEX-held reference data
    try:
        rows = not_by_a_person(conn)
        todo = []
        for r in rows:
            label = f"{r['parameter_key']} {r['pathway']}/{r['region']} (approved by {r['approved_by']})"
            p = pending(conn, r)
            if p:
                print(f"skip   {label}: a proposal is already pending ({str(p['ref_id'])[:8]})")
                continue
            proposal = proposal_from(r)
            reg.validate_proposal(proposal)
            todo.append((label, proposal))
            print(f"{'write' if execute else 'would'}  {label}: {proposal['value_low']}/{proposal['value_base']}/"
                  f"{proposal['value_high']} {proposal['unit']}")
        if not execute:
            print(f"DRY RUN — {len(todo)} valid proposal(s); nothing written. Add --execute.")
            return 0
        for _, proposal in todo:
            reg.propose(conn, proposal, actor=PROPOSER)
        conn.commit()
        print(f"proposed {len(todo)} row(s), awaiting a person's approval on the GEX staff console (Reference values)")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main("--execute" in sys.argv))
