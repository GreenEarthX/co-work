"""
Propose the acceptance of the CEPCI's DERIVED 2025 level (JML, 2026-12-04).
==========================================================================
JML, 4 Dec 2026: "Accept the CEPCI 2025 provenance, allow the input revision. accept the
1963-2025 historical as true."

The record holds CEPCI 2025 at **813.1** with kind **DERIVED**. The publisher stated a CHANGE
(+1.6% on 2024) and did not print a level, so 800.3 x 1.016 is GEX's arithmetic. That is a fact
about provenance and it does not become a publication because somebody accepts the number -- so
this script does NOT rewrite `kind`, and nothing in this tree should. `cost_index_observation`
is append-only; a level the publisher later prints is a new observation citing this one.

What acceptance settles is a DIFFERENT question: whether the year may be USED. Until now the
bridge sent PUBLISHED levels only (`routes_tea._cost_index_history`), so 2025 priced nothing and
a quote dated in 2025 was refused by name. An approved `index_level_CEPCI_2025` row lifts that
for exactly that year, and the run records what it priced on (`escalation.accepted_derived`).

The three RESTATEMENTS JML also allowed -- 1987 324.0 -> 323.8, 2003 402.0 -> 401.7, 2024
800.0 -> 800.3, all openpytea's rounding of the same publication -- need nothing here. They are
PUBLISHED levels in the record already and already price every run; the engine reports them as
`escalation.history.restated` and they move `cost_basis_hash`, which is the point.

    cd backend && set -a && source .env && set +a
    ./venv/bin/python scripts/propose_index_level_cepci_2025_20261204.py [--execute]

It PROPOSES only. A person approves it on the GEX staff console ("Reference values awaiting
approval"), with their own account; the server refuses the proposer as approver. No script
approves -- that rule cost the 26 Nov re-proposal of thirteen rows (F2), and this is exactly the
kind of row it exists for: the value is beyond the publisher's own statement.

Idempotent. Re-run it after an Alembic rebuild, then approve on screen.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import cepci_history as hist      # noqa: E402
from app.core import cost_index as ci           # noqa: E402
from app.core import reference_catalog as cat    # noqa: E402
from app.core import reference_registry as reg   # noqa: E402

PROPOSER = "INDEX_LEVEL_ACCEPT_20261204"
YEAR = 2025


def _proposal(level: float, obs_id: str, note_from_record: str) -> dict:
    return {
        "parameter_key": cat.index_level_key(hist.INDEX_CODE, YEAR),
        "pathway": "ANY", "region": "ANY",
        # A level is not a range: low = base = high. The registry refuses any of the three that
        # differs from the level in the record -- this row accepts, it does not restate.
        "value_low": level, "value_base": level, "value_high": level,
        "unit": "-", "source_class": "gex_assumption",
        "source_name": (
            f"Acceptance of the DERIVED {hist.INDEX_CODE} {YEAR} level {level} (observation "
            f"{obs_id}), decided by JML on 4 Dec 2026: \"Accept the CEPCI 2025 provenance ... "
            f"accept the 1963-2025 historical as true.\" The publisher reported a change of "
            f"+1.6% on 2024 (800.3) and published no level; 800.3 x 1.016 = {level} is GEX's "
            f"arithmetic. Approving this authorises that level to price a run for {YEAR} only. "
            f"It does NOT make the level published: the record still says DERIVED, and a level "
            f"the publisher prints is a new observation citing this one."),
        "price_base_date": f"{YEAR}-12-31",
        "retrieved_at": "2026-12-04", "valid_from": "2026-12-04",
        "note": (f"Basis 1957-59 = 100. The {YEAR} level is the last point of the series the "
                 f"production forward is calibrated on (index_window_CEPCI, nominal 1963-{YEAR}), "
                 f"so it already moves the fit whether or not it prices a run -- a calibration "
                 f"takes PUBLISHED and DERIVED alike, because the window is history, not "
                 f"authority. What this row adds is the deflator. Record's own note: "
                 f"{note_from_record!r}"),
    }


def main(execute: bool) -> int:
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")   # curating GEX-held reference data
    try:
        rows = {r["year"]: r for r in ci.annual_series(conn, hist.INDEX_CODE,
                                                       kinds=("PUBLISHED", "DERIVED"))}
        obs = rows.get(YEAR)
        if obs is None:
            return _fail(f"the record holds no {hist.INDEX_CODE} {YEAR}. Run "
                         f"scripts/load_cost_index_observations_20261203.py --execute first.")
        if obs["kind"] != "DERIVED":
            # Not an error to shrug at: if the publisher has printed the level, the acceptance is
            # unnecessary and proposing it would imply a publication needed GEX's permission.
            return _fail(f"{hist.INDEX_CODE} {YEAR} is {obs['kind']} in the record at "
                         f"{obs['value']}. A published level needs no acceptance; it already "
                         f"prices runs. Nothing to propose.")
        proposal = _proposal(float(obs["value"]), str(obs["obs_id"]), obs.get("note") or "")
        reg.validate_proposal(proposal)
        key = proposal["parameter_key"]
        existing = conn.execute(
            "SELECT ref_id, state FROM reference_parameter WHERE parameter_key = ? "
            "ORDER BY proposed_at DESC", (key,)).fetchall()
        live = [r for r in existing if r["state"] in ("proposed", "approved")]
        if not execute:
            print(f"{key}: {hist.INDEX_CODE} {YEAR} = {obs['value']} ({obs['kind']}, "
                  f"observation {obs['obs_id']})")
            print(("already on record: " + ", ".join(f"{r['ref_id']} ({r['state']})" for r in live))
                  if live else "DRY RUN — valid; nothing written. Add --execute.")
            return 0
        if live:
            for r in live:
                print(f"already on record: {r['ref_id']} ({r['state']})")
        else:
            row = reg.propose(conn, proposal, actor=PROPOSER)
            print(f"proposed {row['ref_id']}: {key} = {row['value_base']} (state {row['state']})")
            print("APPROVE IT ON THE STAFF CONSOLE — /gex-console, \"Reference values awaiting "
                  "approval\". No script approves.")
        conn.commit()
        return 0
    finally:
        conn.close()


def _fail(message: str) -> int:
    print(f"REFUSED: {message}")
    return 2


if __name__ == "__main__":
    sys.exit(main("--execute" in sys.argv))
