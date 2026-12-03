"""
Load the CEPCI annual history into the cost index record (R2, 3 Dec 2026).
===================================================================================================
Migration 136 creates `cost_index` / `cost_index_observation` and registers the CEPCI itself. This
script loads the observations from `data/reference/cepci_annual.csv` -- the 63 annual values JML
supplied on 3 Dec 2026, 1963-2025 -- through `app.core.cost_index`.

Each row keeps its own `kind`: PUBLISHED where the publisher stated a level, DERIVED where only a
rate of change was published (2025). A DERIVED observation carries its derivation in `note`; the
database refuses one that does not.

Idempotent. An observation already recorded for a period is left alone and reported; the table is
append-only, so re-running cannot rewrite history. A value that has genuinely been revised is a new
row with `revision_of` -- that is a deliberate act, not something this loader does.

**Re-run after an Alembic rebuild.** A dump restore already carries the rows.

    cd backend && set -a && source .env && set +a
    ./venv/bin/python scripts/load_cost_index_observations_20261203.py [--execute]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import cepci_history as hist  # noqa: E402
from app.core import cost_index as ci  # noqa: E402

CODE = "CEPCI"
ACTOR = "COST_INDEX_LOAD_20261203 (Claude, on JML's instruction of 3 Dec)"


def main(execute: bool) -> int:
    from app.core.db_backend import fuelref_connection
    h = hist.read()
    print(f"{h['source_file']} sha256 {h['sha256'][:12]}: {h['observations']} observations "
          f"{h['first_year']}-{h['last_year']}")

    conn = fuelref_connection(company_id="PLATFORM_ADMIN")   # curating GEX-held reference data
    try:
        ix = ci.index(conn, CODE)
        if ix is None:
            print(f"ERROR: {CODE} is not registered in cost_index. Run migration 136 first.")
            return 2
        print(f"  index {CODE}: {ix['label']} ({ix['frequency']}, basis {ix['basis']}, "
              f"state {ix['state']})")

        have = ci.in_force(conn, CODE)
        print(f"  already recorded: {len(have)} period(s)")
        written = skipped = 0
        for row in h["rows"]:
            period = str(row["year"])
            if period in have:
                skipped += 1
                continue
            note = row["note"] or None
            if row["kind"] == "DERIVED" and not note:
                print(f"  ERROR: {period} is DERIVED with no note; the record requires one")
                return 3
            obs = {"index_code": CODE, "period": period, "value": row["value"],
                   "kind": row["kind"], "source": row["source"], "note": note}
            if execute:
                ci.record(conn, obs, actor=ACTOR)
            written += 1

        print(f"  {'wrote' if execute else 'would write'} {written}, left {skipped} already recorded")
        if execute:
            conn.commit()
            after = ci.in_force(conn, CODE)
            pub = ci.published_series(conn, CODE)
            print(f"\nrecorded: {len(after)} period(s) in force, {len(pub)} of them PUBLISHED")
            derived = [p for p, r in sorted(after.items()) if r["kind"] == "DERIVED"]
            print(f"DERIVED, not published levels: {derived or 'none'}")
            print(f"{CODE} is state {ix['state']}. NOTE: approving a cost_index row is NOT yet an "
                  "action on the GEX staff console (the console approves reference_parameter rows). "
                  "Nothing gates on an index's state today -- cost_workbook accepts a code from a "
                  "registered index whatever its state. Building that action is the next step; until "
                  "then the state field records intent, not a completed approval.")
        else:
            print("\nDRY RUN -- nothing written. Add --execute.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main("--execute" in sys.argv))
