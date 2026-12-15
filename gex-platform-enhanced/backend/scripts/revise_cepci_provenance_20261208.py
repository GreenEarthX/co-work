"""
Bring the recorded CEPCI provenance into line with the load file (JML, 8 Dec 2026).
===================================================================================================
`data/reference/cepci_annual.csv` said "JML 2026-12-03 (CEPCI published annual average)" on all 63
rows. On 8 Dec that was corrected to the spans the v0.2 calibration package's own history_snapshot
distinguishes -- Vatavuk 2002 (1963-2000, a secondary compilation), DTU / prior workbook
(2001-2010, a working copy), Towering Skills (2011-2023, a REPUBLISHER), JML 2026-12-03 (2024,
PUBLISHED and the anchor of the TEA deflator). The CEPCI is published by Chemical Engineering and
none of those three is the publisher, which is a licence fact as much as a provenance one.

`cost_index_observation` is APPEND-ONLY, so the record did not follow: the loader skips a period it
already holds, and nothing rewrites a row. This script writes the correction the way the table is
designed to take one -- **a new observation per period whose `revision_of` names the row it
supersedes**, carrying the SAME value, the SAME kind and the SAME note, and only the new `source`.
`cost_index.observations()` then reports the old row `in_force: false, superseded_by: <new>`, so
a figure computed on the old provenance can still be explained.

WHAT THIS DOES NOT DO
---------------------
* It does not change a LEVEL or a KIND. It refuses outright if the file and the record disagree on
  either -- that is a different act, needing a different decision, and it must not ride along with
  a provenance correction.
* It approves nothing. No reference row is touched. `cost_index.state` stays `proposed`.

ONE CONSEQUENCE, STATED PLAINLY
-------------------------------
`routes_tea._cost_index_history` sends `source` AND `obs_id` per year, and
`openpytea_runner._hashed_request` dumps the request whole -- so both are inside
`cost_basis_hash`. Measured 8 Dec: each of them moves the hash on its own. After this runs, a
re-run of any TEA run will therefore report a DIFFERENT `cost_basis_hash` from one computed before
it, exactly as the 3 Dec level restatements did. That is the designed behaviour ("a different
escalation basis must never price a basis silently"), and no STORED run is restated: nothing
recomputes a hash and compares it with a stored one (`calculation_chain.py` compares two stored
values). Capital figures do not move -- no level changes.

Idempotent: a period whose in-force row already carries the file's source is left alone. Re-running
it cannot stack revisions.

    cd backend && set -a && source .env && set +a
    ./venv/bin/python scripts/revise_cepci_provenance_20261208.py [--execute]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import cepci_history as hist  # noqa: E402
from app.core import cost_index as ci  # noqa: E402

CODE = "CEPCI"
ACTOR = "CEPCI_PROVENANCE_REVISION_20261208 (Claude, on JML's instruction of 8 Dec)"
NOTE_PREFIX = ("provenance corrected 2026-12-08 (JML): source restated, level and kind unchanged. "
               "Revises ")


def main(execute: bool) -> int:
    from app.core.db_backend import fuelref_connection

    h = hist.read()
    f = {r["year"]: r for r in h["rows"]}
    print(f"{h['source_file']} sha256 {h['sha256'][:12]}: {h['observations']} rows "
          f"{h['first_year']}-{h['last_year']}")

    conn = fuelref_connection(company_id="PLATFORM_ADMIN")   # curating GEX-held reference data
    try:
        if ci.index(conn, CODE) is None:
            print(f"ERROR: {CODE} is not registered in cost_index. Run migration 136 first.")
            return 2

        live = ci.in_force(conn, CODE)
        if not live:
            print(f"ERROR: no {CODE} observations are recorded. Run "
                  "load_cost_index_observations_20261203.py first; this script revises, it does "
                  "not load.")
            return 2

        # A provenance correction must not carry a level or a kind change with it.
        mismatch = []
        for period, row in sorted(live.items()):
            year = int(period)
            if year not in f:
                mismatch.append(f"  {period}: recorded but absent from the file")
                continue
            if float(row["value"]) != float(f[year]["value"]):
                mismatch.append(f"  {period}: value file {f[year]['value']} vs "
                                f"recorded {float(row['value'])}")
            if row["kind"] != f[year]["kind"]:
                mismatch.append(f"  {period}: kind file {f[year]['kind']} vs "
                                f"recorded {row['kind']}")
        if mismatch:
            print("\nREFUSED: the file and the record do not agree on a level or a kind.")
            print("\n".join(mismatch))
            print("\nThat is not a provenance correction and must not be written as one. "
                  "Reconcile it deliberately first (a level correction is also a revision, "
                  "but it is a different decision and needs its own).")
            return 3

        planned, already, absent = [], [], []
        for year in sorted(f):
            period = str(year)
            row = live.get(period)
            if row is None:
                absent.append(period)
                continue
            if (row["source"] or "") == f[year]["source"]:
                already.append(period)
                continue
            planned.append((period, row, f[year]["source"]))

        print(f"\n  in force: {len(live)}   already correct: {len(already)}   "
              f"to revise: {len(planned)}   in the file but not recorded: {len(absent) or 0}")
        if absent:
            print(f"  NOT written (this script only revises what is recorded): {', '.join(absent)}")

        if not planned:
            print("\nNothing to do: every recorded period already carries the file's source.")
            return 0

        spans: dict[str, list[int]] = {}
        for period, _row, new in planned:
            spans.setdefault(new, []).append(int(period))
        print()
        for new, years in sorted(spans.items(), key=lambda kv: min(kv[1])):
            print(f"  {min(years)}-{max(years)}  ({len(years):2d} rows)  ->  {new[:76]}")

        print(f"\n{'WRITING' if execute else 'DRY RUN, nothing written'}: "
              f"{len(planned)} revision row(s) as {ACTOR.split(' (')[0]}")
        written = 0
        for period, row, new in planned:
            note = f"{NOTE_PREFIX}{row['obs_id']}."
            if row.get("note"):
                note = f"{note} Carried forward: {row['note']}"
            obs = {"index_code": CODE, "period": period, "value": float(row["value"]),
                   "kind": row["kind"], "source": new, "revision_of": row["obs_id"],
                   "published_at": row.get("published_at"), "note": note}
            if execute:
                ci.record(conn, obs, actor=ACTOR)
            written += 1

        if not execute:
            print(f"\nWould write {written}. Re-run with --execute.")
            return 0

        conn.commit()
        after = ci.in_force(conn, CODE)
        every = ci.observations(conn, CODE)
        wrong = [p for p, r in sorted(after.items())
                 if int(p) in f and (r["source"] or "") != f[int(p)]["source"]]
        print(f"\nwrote {written}. in force now {len(after)} period(s) over "
              f"{len(every)} observation(s) ({len(every) - len(after)} superseded).")
        print(f"provenance still disagreeing with the file: {wrong or 'none'}")
        levels_moved = [p for p, r in sorted(after.items())
                        if int(p) in f and float(r["value"]) != float(f[int(p)]["value"])]
        kinds_moved = [p for p, r in sorted(after.items())
                       if int(p) in f and r["kind"] != f[int(p)]["kind"]]
        print(f"levels moved: {levels_moved or 'none'}   kinds moved: {kinds_moved or 'none'}")
        print("\nNOTE: `cost_basis_hash` now differs from a run computed before this, because the "
              "bridge sends `source` and `obs_id` and both are inside the hash. No stored run is "
              "restated and no capital figure moves -- no level changed.")
        return 0 if not wrong and not levels_moved and not kinds_moved else 4
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main("--execute" in sys.argv))
