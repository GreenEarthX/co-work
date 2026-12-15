"""
Compare project maturity under rules 4.9.0 vs 5.0.0 for every project
with a stored gate evaluation snapshot.

The only change: G9 (Permits) moves from FINANCEABLE to BUILDABLE.

Usage:
    export DATABASE_URL="postgresql://gex_app:<password>@localhost:55432/gex_platform"
    cd backend
    ./venv/bin/python scripts/compare_maturity_v490_v500.py
"""
import json
import os
import sys

STATE_ORDER = [
    "SPECULATIVE",
    "TECHNICALLY_PLAUSIBLE",
    "COMMERCIALLY_PLAUSIBLE",
    "BUILDABLE",
    "STRUCTURALLY_BANKABLE",
    "CREDIT_APPROVED",
    "FINANCEABLE",
    "OPERATIONAL",
    "REFINANCING_ELIGIBLE",
]

STATE_REQUIREMENTS_490 = {
    "TECHNICALLY_PLAUSIBLE": ["G0_SITE_RIGHTS", "G1_GRID_UTILITIES_REALITY"],
    "COMMERCIALLY_PLAUSIBLE": ["G2_CERTIFICATION_PATH_LOCKED", "G3_INPUTS_SECURED"],
    "BUILDABLE": ["G4_OFFTAKE_BANKABLE", "G5_EPC_RISK_PRICED"],
    "STRUCTURALLY_BANKABLE": ["G6_IE_SIGNOFF", "G7_INSURANCE_BOUND"],
    "CREDIT_APPROVED": ["G8_AUDIT_GRADE_MODEL"],
    "FINANCEABLE": ["G9_PERMITS_SAFE", "G10_FINANCIAL_CLOSE_CP"],
    "OPERATIONAL": ["G11_COD_STABILIZATION"],
    "REFINANCING_ELIGIBLE": ["G11_COD_STABILIZATION"],
}

STATE_REQUIREMENTS_500 = {
    "TECHNICALLY_PLAUSIBLE": ["G0_SITE_RIGHTS", "G1_GRID_UTILITIES_REALITY"],
    "COMMERCIALLY_PLAUSIBLE": ["G2_CERTIFICATION_PATH_LOCKED", "G3_INPUTS_SECURED"],
    "BUILDABLE": ["G4_OFFTAKE_BANKABLE", "G5_EPC_RISK_PRICED", "G9_PERMITS_SAFE"],
    "STRUCTURALLY_BANKABLE": ["G6_IE_SIGNOFF", "G7_INSURANCE_BOUND"],
    "CREDIT_APPROVED": ["G8_AUDIT_GRADE_MODEL"],
    "FINANCEABLE": ["G10_FINANCIAL_CLOSE_CP"],
    "OPERATIONAL": ["G11_COD_STABILIZATION"],
    "REFINANCING_ELIGIBLE": ["G11_COD_STABILIZATION"],
}


def compute_state(complete_gates, waived_gates, state_reqs):
    evidenced = set(complete_gates)
    waived = set(waived_gates)
    all_complete = evidenced | waived
    achieved = "SPECULATIVE"
    for state in STATE_ORDER[1:]:
        reqs = state_reqs.get(state, [])
        if not reqs:
            continue
        prev = STATE_ORDER[STATE_ORDER.index(state) - 1]
        if achieved != prev:
            break
        if (
            all(g in all_complete for g in reqs)
            and any(g in evidenced for g in reqs)
        ):
            achieved = state
        else:
            break
    return achieved


def main():
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL not exported. Falling back to SQLite.", file=sys.stderr)
        import sqlite3
        conn = sqlite3.connect(
            os.path.join(os.path.dirname(__file__), "..", "gex_platform.db")
        )
        rows = conn.execute(
            "SELECT project_id, current_state, snapshot_json "
            "FROM bankability_snapshots"
        ).fetchall()
        conn.close()
    else:
        try:
            import psycopg2
        except ImportError:
            print("psycopg2 not installed. pip install psycopg2-binary", file=sys.stderr)
            sys.exit(1)
        conn = psycopg2.connect(dsn)
        cur = conn.cursor()
        cur.execute(
            "SELECT project_id, current_state, snapshot_json "
            "FROM bankability_snapshots"
        )
        rows = cur.fetchall()
        conn.close()

    if not rows:
        print("No snapshots found.")
        return

    hdr = (
        f"{'project_id':<45} | {'stored':^28} | {'4.9.0':^28} | "
        f"{'5.0.0':^28} | {'change':^12} | G9"
    )
    print(hdr)
    print("-" * len(hdr))

    changes = 0
    for pid, stored_state, sj in rows:
        snap = json.loads(sj) if isinstance(sj, str) else sj
        evals = snap.get("gate_evaluations", [])
        complete = [g["gate_id"] for g in evals if g.get("is_complete")]
        waived = snap.get("waived_gates", [])

        state_490 = compute_state(complete, waived, STATE_REQUIREMENTS_490)
        state_500 = compute_state(complete, waived, STATE_REQUIREMENTS_500)

        g9_ok = "G9_PERMITS_SAFE" in set(complete) | set(waived)
        g9_str = "complete" if "G9_PERMITS_SAFE" in complete else (
            "waived" if "G9_PERMITS_SAFE" in waived else "incomplete"
        )

        if state_490 == state_500:
            change = "unchanged"
        else:
            idx_490 = STATE_ORDER.index(state_490)
            idx_500 = STATE_ORDER.index(state_500)
            diff = idx_500 - idx_490
            change = f"DOWN {abs(diff)}" if diff < 0 else f"UP {diff}"
            changes += 1

        print(
            f"{pid:<45} | {stored_state:^28} | {state_490:^28} | "
            f"{state_500:^28} | {change:^12} | {g9_str}"
        )

    print()
    print(f"Total projects: {len(rows)}, changed: {changes}")

    if changes:
        print()
        print("Projects that regress under 5.0.0 have G4+G5 complete but G9 incomplete.")
        print("Capital eligibility (_compute_capital_unlocks) is NOT affected — it gates")
        print("on individual gates, not the maturity state. See Deliverable 3 §3.")


if __name__ == "__main__":
    main()
