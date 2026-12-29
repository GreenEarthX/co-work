"""
Capital eligibility — the six-step ladder (GEX v5 Phase 2; JML, 15-16 Dec 2026).
=================================================================================
Steps 1-3 are computed from the gate engine's stored result and the rules in
force (`capital_policy`). Steps 4-6 are what the institution did
(`capital_decisions`); GEX never computes them.

  1 potential eligibility       required gates earned, instrument in scope
  2 ready for engagement        step 1 + the conditions that fit the funding
                                type (STEP_2_REQUIRED), plus any other step 2
                                rule that is in force for it
  3 ready for due diligence     step 2 + the commitment levels that fit the
                                type (STEP_3_REQUIRED), plus any other step 3
                                rule that is in force for it

A step is true, false, "NO_APPROVED_POLICY" (nobody has approved a threshold) or
"NOT_ASSESSABLE" (the figure it needs does not exist, or the gate result is
stale). Neither of the last two is ever a pass.

The engine computes no P90 DSCR, so `dscr_min` cannot be judged yet. A figure a
person typed is not used in its place.

Pure apart from the registry reads.
"""
from __future__ import annotations

from typing import Optional

from app.core import capital_policy as cp
from app.core.bankability_engine import STATE_ORDER

NO_POLICY, NOT_ASSESSABLE = cp.NO_APPROVED_POLICY, "NOT_ASSESSABLE"
STATES = tuple(s.value for s in STATE_ORDER)
STEP_2 = ("dscr_min", "offtake_coverage_min", "maturity_min")
_EARLY, _DEBT = ("maturity_min",), STEP_2
# What step 2 cannot be answered without (JML, 16 Dec 2026).
STEP_2_REQUIRED = {
    "GRANTS_TA": _EARLY, "SEED_VC_ANGEL": _EARLY, "STRATEGIC_EQUITY": _EARLY,
    "PROJECT_EQUITY": ("offtake_coverage_min", "maturity_min"),
    "DFI_MEZZ_GUARANTEES": _DEBT, "SENIOR_DEBT_COMMITMENT": _DEBT,
    "DEBT_DRAWDOWN": _DEBT, "REFINANCE_BONDS_INFRA": _DEBT,
}
STEP_3 = ("offtake_ladder_min", "epc_ladder_min")
# What step 3 cannot be answered without: the money that funds construction needs
# both contracts, earlier money neither (grouped as step 2, 16 Dec 2026).
STEP_3_REQUIRED = {i: () if r == _EARLY else STEP_3 for i, r in STEP_2_REQUIRED.items()}


def _level(name: Optional[str]) -> int:
    return int(name[1:]) if name else 0


def _judge(condition: str, needed: str, snapshot: dict) -> tuple[object, Optional[str]]:
    """(True / False / NOT_ASSESSABLE, what is missing) for one condition."""
    if condition == "dscr_min":
        return NOT_ASSESSABLE, f"P90 DSCR of at least {needed}: GEX computes no P90 DSCR"
    if condition == "offtake_coverage_min":
        pct = (snapshot.get("offtake") or {}).get("coverage_pct")
        if pct is None:
            return NOT_ASSESSABLE, "offtake coverage is not recorded"
        ok = pct / 100 >= float(needed)
        return ok, None if ok else f"offtake coverage {pct:g}% is below {float(needed) * 100:g}%"
    if condition == "maturity_min":
        have = snapshot.get("current_state")
        if have not in STATES:
            return NOT_ASSESSABLE, "the project has no maturity state"
        ok = STATES.index(have) >= STATES.index(needed)
        return ok, None if ok else f"maturity {have} is below {needed}"
    side = "offtake" if condition == "offtake_ladder_min" else "epc"
    have = (snapshot.get(side) or {}).get("level")
    ok = _level(have) >= _level(needed)
    return ok, None if ok else f"{side} commitment {have or 'none'} is below {needed}"


def evaluate(conn, *, snapshot: Optional[dict], supports_judgement: bool, institution_id: str,
             instrument: str, project_id: str, events: list[dict] = ()) -> dict:
    """One institution, one instrument, one project."""
    rules = {c: cp.resolve(conn, institution_id=institution_id, instrument=instrument,
                           condition=c, project_id=project_id) for c in cp.CONDITIONS}
    used = {c: r for c, r in rules.items() if r["outcome"] == "FOUND"}
    out = {"institution_id": institution_id, "instrument": instrument,
           "rules": {c: {k: r[k] for k in ("value", "level", "label", "rule_id", "source")}
                     for c, r in used.items()},
           "blocking_conditions": []}
    recorded = {e["step"]: e for e in events
                if e["institution_id"] == institution_id and e["instrument"] == instrument}
    for step, key in ((4, "step_4_conditional_approval"), (5, "step_5_binding_commitment"),
                      (6, "step_6_available_for_drawdown")):
        out[key] = recorded.get(step)

    if not snapshot or not supports_judgement:
        why = "the project's gates are not evaluated, or the result is stale"
        out.update(step_1_potential_eligibility=NOT_ASSESSABLE, step_2_engagement_ready=NOT_ASSESSABLE,
                   step_3_due_diligence_ready=NOT_ASSESSABLE, blocking_conditions=[why])
        return out

    # Step 1. The engine's own map is the one fallback, and only here.
    unlock = next((u for u in snapshot.get("capital_unlocks") or []
                   if u.get("capital_type") == instrument), {})
    gates = {g["gate_id"]: g for g in snapshot.get("gate_evaluations") or []}
    if "required_gates" in used:
        required = used["required_gates"]["value"].split(",")
        out["gate_basis"] = used["required_gates"]["label"]
    else:
        required = list(unlock.get("gating_gates") or [])
        out["gate_basis"] = "GEX gate map"
    waived = set(snapshot.get("financing_waived_gates") or [])
    missing = [g for g in required if g not in waived and not gates.get(g, {}).get("is_complete")]
    model = (used.get("financing_model") or {}).get("value")
    if model and model != "ANY":
        in_scope = snapshot.get("financing_model") == model
    else:
        in_scope = unlock.get("financing_applicable", True)
    # No gate at all (or only waived ones) is not a satisfied requirement.
    step1 = bool(in_scope and set(required) - waived and not missing)
    out["step_1_potential_eligibility"] = step1
    blocking = [f"gate {g} is not earned" for g in missing]
    if not in_scope:
        blocking.append("this instrument is out of scope for the project's financing model")
    if not required:
        blocking.append("no gates are mapped to this instrument")

    def step(required: tuple[str, ...], allowed: tuple[str, ...], previous: object) -> object:
        absent = [c for c in required if c not in used]
        if absent:
            if previous is True:
                blocking.append("no approved policy for " + ", ".join(absent))
            return NO_POLICY
        # A rule somebody set is judged even where the type does not require it.
        results = [_judge(c, used[c]["value"], snapshot) for c in allowed if c in used]
        if previous is True:
            blocking.extend(why for _, why in results if why)
        if previous is False or any(ok is False for ok, _ in results):
            return False
        if previous == NO_POLICY:
            return NO_POLICY
        if previous is not True or any(ok == NOT_ASSESSABLE for ok, _ in results):
            return NOT_ASSESSABLE
        return True

    out["step_2_engagement_ready"] = step(STEP_2_REQUIRED[instrument], STEP_2, step1)
    out["step_3_due_diligence_ready"] = step(STEP_3_REQUIRED[instrument], STEP_3, out["step_2_engagement_ready"])
    out["blocking_conditions"] = blocking
    return out


def institutions(conn, project_id: str, events: list[dict] = ()) -> list[str]:
    """Institutions this caller can see rules or decisions for, on this project."""
    rows = conn.execute(
        "SELECT DISTINCT institution_id FROM capital_policy_rule "
        "WHERE state IN ('approved', 'entered') AND level <> 'GEX_DEFAULT' "
        "AND (project_id IS NULL OR project_id = ?)", (project_id,)).fetchall()
    return sorted({dict(r)["institution_id"] for r in rows} | {e["institution_id"] for e in events})
