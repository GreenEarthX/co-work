"""Sources and uses for ONE financing case (JML, 19 Nov 2026). Pure rules, no database.

What it decides, for the SELECTED case only (pipeline opportunities are shown, never counted):

Uses (total project cost), each from exactly one place:
  CONSTRUCTION      the named TEA run's fixed capital (calculated by the TEA engine). Stated only
                    when no TEA run is named, and then labelled an estimate.
  DEVELOPMENT, OWNERS_COSTS, RESERVES, OTHER   stated, each with its source.
  FINANCING_COSTS   IDC, upfront fees and commitment fees are CALCULATED by the PF engine
                    (core/construction_finance.py, 21 Dec 2026) and enter the plan as uses with
                    standing CALCULATED (`financing_uses_from_engine`). A component stated by a
                    person instead is still accepted with its source AND the reason it replaces
                    the calculation; stating AND calculating one component counts it twice, and
                    that is refused as a limitation. Hedging and other components stay stated.
  WORKING_CAPITAL   D4: an explicit amount or a documented calculation, a zero only with its
                    reason. OpenPyTEA's own figure (0.15 x fixed capital in 3.0.0, kept in its
                    OPEX as interest and in its cash flow) is shown beside it, never added.
  A required use not stated is UNKNOWN: the total is then a floor, and it is said.

Sources, by the substance of the obligation (D2), not the document's title:
  NONE / INDICATIVE   pipeline-grade: shown, never deducted
  CONDITIONAL         obliged subject to stated conditions: shown separately, not deducted
  BINDING             obliged; `available_eur` is what may be drawn now; `received_eur` is cash in
  in_plan = No        a pipeline opportunity: outside the selected case altogether

  remaining need = total uses - received - binding available (a floor when uses are unknown)

Gearing: numerator the case's debt, denominator the case's total uses. Compared with a policy
value that names its owner and version (the registry row), REPORTED, never a GEX hurdle. A
lender's own limit is checked for that lender and attributed to it.
"""
from __future__ import annotations

from typing import Optional

USE_KINDS = ("DEVELOPMENT", "CONSTRUCTION", "OWNERS_COSTS", "FINANCING_COSTS", "RESERVES",
             "WORKING_CAPITAL", "OTHER")
REQUIRED_USES = ("DEVELOPMENT", "CONSTRUCTION", "FINANCING_COSTS", "RESERVES", "WORKING_CAPITAL")
FINANCING_COMPONENTS = ("IDC", "UPFRONT_FEES", "COMMITMENT_FEES", "HEDGING", "OTHER")
OBLIGATIONS = ("NONE", "INDICATIVE", "CONDITIONAL", "BINDING")
DEBT_TYPES = ("SENIOR_DEBT", "DFI_LOAN", "GREEN_BOND", "MEZZANINE")
EQUITY_TYPES = ("SPONSOR_EQUITY", "THIRD_PARTY_EQUITY")
OPENPYTEA_WC_FACTOR = 0.15          # openpytea 3.0.0, plant.py: working_capital = 0.15 x fixed_capital
STICKY = ("STACK_DEBT_UNRECONCILED", "GRANTS_UNRECONCILED")


def _num(v) -> float:
    return float(v or 0.0)


CALCULATED = "CALCULATED"
_ENGINE_COMPONENTS = (("IDC", "idc"), ("UPFRONT_FEES", "upfront_fees"), ("COMMITMENT_FEES", "commitment_fees"))


def financing_uses_from_engine(result: dict, *, as_of: str, source: str, inputs: Optional[dict] = None) -> list[dict]:
    """The three financing-cost uses an engine `construction_finance` result calculates, ready to sit in
    a plan beside the stated ones. They carry the result's currency so `reconcile` can refuse a mismatch.
    `source` names the run. `inputs` is the request the engine was given (timeline, tranches with rates and fees,
    equity-first ratio, reserves): it is STORED on each use, so the figure can be reproduced and audited from the
    saved version alone, not only recognised by a hash. Nothing is rounded here."""
    if abs(float(result.get("check", 1.0))) > 1e-6:
        raise ValueError("the engine result does not balance (sources != uses); it is not a plan input")
    t = result["totals"]
    return [{"use_id": f"CALC-{comp}", "kind": "FINANCING_COSTS", "component": comp, "amount_eur": round(float(t[key]), 2),
             "standing": CALCULATED, "reason": None, "source": source, "as_of": as_of,
             "currency": result.get("currency"),
             **({"calculation": {"engine": "pf_engine construction_finance", "inputs": inputs,
                                 "balances_at_cod": result.get("balances_at_cod")}} if inputs else {})}
            for comp, key in _ENGINE_COMPONENTS]


INDEX_EXPOSURE_BASIS = ("The cost index only: the TEA run priced again with every forward index year at "
                        "its 95% value. Every other use is the figure stated in the plan, unchanged.")


def index_exposure(base_case: Optional[dict], *, fci: Optional[float], total_uses: float,
                   received: float, binding: float, unknown: list, ccy: str) -> dict:
    """What the plan's remaining need becomes if the cost index comes in at the top of its band
    (R7, 4 Dec 2026).

    The run already carries the band: `tea_inputs.analysis.index_band` holds the same plant priced
    with every forward index year at its 5% and then its 95% value (engine `run_index_band`). Until
    now that band stopped at the TEA report. The funding plan was reconciled against the EXPECTED
    capital alone, so a plan that is exactly funded at expected read as fully funded -- which is
    the decision R7 says is the one that matters.

    This does not widen the band and does not model anything. It swaps ONE number -- construction --
    for the run's own 95% figure and runs the same arithmetic as `reconcile`. Three refusals rather
    than a figure:

      * the run records no band, or its band does not apply (no forward year, or an approved row
        with no low/high): the band's own reason is carried through verbatim;
      * construction in this case is not the TEA run's fixed capital (the owner stated it): the
        index does not move a stated figure, and this says so instead of moving it anyway;
      * the band's base does not match the case's capital: two different runs, so nothing is
        compared. Mixing them would produce an exposure that belongs to neither.
    """
    from app.core import index_band as ibm      # the one reading of the band (R7, 7 Dec 2026)
    ib = ibm.read(base_case)
    # The currency is on this dict too, not only on `reconcile`'s result: an exposure may be
    # read on its own, and an amount without its currency is D1's whole objection.
    out: dict = {"basis": INDEX_EXPOSURE_BASIS, "currency": ccy,
                 "not_covered": ibm.not_covered(ib)}
    if fci is None:
        # This refusal is the funding decision's own: the returns decision cannot reach it, because
        # its construction figure is a chain field and is always the TEA run's fixed capital.
        return {**out, "applies": False,
                "reason": ("Construction in this case is not the TEA run's fixed capital, so the "
                           "cost index does not move it. The exposure of a stated construction "
                           "figure is the person who stated it to answer for.")}
    band_base, band_high, refusal = ibm.capital(ib, fci=fci, ccy=ccy)
    if refusal:
        return {**out, "applies": False, "reason": refusal}

    increase = round(band_high - band_base, 2)
    uses_high = round(total_uses + increase, 2)
    committed = received + binding

    def need(total: float) -> Optional[float]:
        # Same rule as reconcile: with a use unstated, a need that nets to zero says nothing.
        if unknown and total - committed <= 0:
            return None
        return round(max(total - committed, 0.0), 2)

    at_expected, at_high = need(total_uses), need(uses_high)
    res = {**out, "applies": True,
           "construction_expected": round(band_base, 2),
           "construction_at_index_high": round(band_high, 2),
           "increase": increase,
           "increase_pct": round(increase / band_base, 4) if band_base else None,
           "total_uses_at_index_high": uses_high,
           "committed_eur": round(committed, 2),
           "remaining_need_at_index_high": at_high,
           "additional_need": (None if at_high is None or at_expected is None
                                   else round(at_high - at_expected, 2)),
           "covered": committed + 0.5 >= uses_high,
           "total_is_floor": bool(unknown)}
    if increase == 0:
        res["moves_nothing"] = True
        res["reason"] = ("No line is priced before the cost-base year, so the index moves nothing and "
                         "this exposure is zero. A line whose real price year is earlier must state "
                         "it, or this understates the exposure.")
    return res


def reconcile(plan: dict, *, base_case: Optional[dict], terms: dict,
              gearing_policy: Optional[dict] = None) -> dict:
    """The selected case's sources and uses, its remaining need, and what stops promotion."""
    sources = plan.get("sources") or []
    uses_in = plan.get("uses") or []
    from app.core.calculation_chain import run_currency      # amounts are in the TEA run's currency (D1)
    ccy = run_currency(base_case)
    limitations: list[dict] = []
    notes: list[str] = []

    uses: list[dict] = []
    fci = _num(base_case.get("capex_eur")) if base_case and base_case.get("capex_eur") else None
    stated_construction = [u for u in uses_in if u["kind"] == "CONSTRUCTION"]
    if fci is not None:
        uses.append({"kind": "CONSTRUCTION", "amount_eur": fci, "origin": "CALCULATED",
                     "source": f"TEA run {base_case['claim_id']} fixed capital (OpenPyTEA: ISBL, OSBL, D&E, contingency)"})
        if stated_construction:
            limitations.append({"code": "CONSTRUCTION_TWICE", "detail": "Construction is the TEA run's fixed capital; "
                                "remove the stated construction use (it would count twice)."})
    for u in uses_in:
        if u["kind"] == "CONSTRUCTION" and fci is not None:
            continue
        origin = "ESTIMATE" if u["kind"] == "CONSTRUCTION" else (u.get("standing") or "STATED")
        uses.append({**u, "origin": origin})
    present = {u["kind"] for u in uses}
    unknown = [k for k in REQUIRED_USES if k not in present]
    if unknown:
        limitations.append({"code": "USES_INCOMPLETE", "detail": f"Not stated: {', '.join(unknown)}. The total "
                            "is a floor; a zero is stated with its reason."})
    for u in uses:
        if u["kind"] == "FINANCING_COSTS" and u.get("standing") == CALCULATED:
            if u.get("currency") and ccy and u["currency"] != ccy:
                limitations.append({"code": "FINANCING_CURRENCY_MISMATCH",
                                    "detail": f"Calculated {u.get('component')} is in {u['currency']}; the case is in {ccy}. "
                                              "GEX converts nothing."})
            continue
        if u["kind"] == "FINANCING_COSTS" and not (u.get("reason") or "").strip():
            limitations.append({"code": "FINANCING_COSTS_UNEXPLAINED",
                                "detail": f"Financing cost {u.get('component') or ''} is stated without the reason "
                                          "it replaces the engine calculation."})
        if u["kind"] == "WORKING_CAPITAL" and _num(u["amount_eur"]) == 0 and not (u.get("reason") or "").strip():
            limitations.append({"code": "WORKING_CAPITAL_ZERO_UNEXPLAINED",
                                "detail": "Working capital is zero without the reason."})
    calc_components = {u.get("component") for u in uses if u["kind"] == "FINANCING_COSTS" and u.get("standing") == CALCULATED}
    for u in uses:
        if u["kind"] == "FINANCING_COSTS" and u.get("standing") != CALCULATED and u.get("component") in calc_components:
            limitations.append({"code": "FINANCING_COSTS_TWICE",
                                "detail": f"{u['component']} is both calculated by the engine and stated; it would count twice. "
                                          "Remove the stated one."})
    total_uses = sum(_num(u["amount_eur"]) for u in uses)
    tea_wc = round(OPENPYTEA_WC_FACTOR * fci, 2) if fci is not None else None

    in_plan = [s for s in sources if s.get("in_plan", True)]
    pipeline = [s for s in sources if not s.get("in_plan", True)]
    received = sum(_num(s.get("received_eur")) for s in in_plan)
    binding = sum(_num(s.get("available_eur")) for s in in_plan if s.get("obligation") == "BINDING")
    conditional = [s for s in in_plan if s.get("obligation") == "CONDITIONAL"]
    uncommitted = [s for s in in_plan if s.get("obligation") in (None, "NONE", "INDICATIVE")]
    allocated = sum(_num(s["amount_eur"]) for s in in_plan)

    case_debt = _num((terms.get("debt_eur") or {}).get("value")) if "debt_eur" in terms else None
    case_grant = _num((terms.get("grant_eur") or {}).get("value"))
    plan_debt = sum(_num(s["amount_eur"]) for s in in_plan if s["type"] in DEBT_TYPES)
    plan_grant = sum(_num(s["amount_eur"]) for s in in_plan if s["type"] == "GRANT")
    if in_plan and case_debt is not None and abs(plan_debt - case_debt) > 0.5:
        limitations.append({"code": "STACK_DEBT_UNRECONCILED",
                            "detail": f"The plan's debt sources total {ccy} {plan_debt:,.0f}; the case's debt is "
                                      f"{ccy} {case_debt:,.0f}."})
    if in_plan and abs(plan_grant - case_grant) > 0.5:
        limitations.append({"code": "GRANTS_UNRECONCILED",
                            "detail": f"The plan's grants total {ccy} {plan_grant:,.0f}; the case's grants are "
                                      f"{ccy} {case_grant:,.0f}."})
    if uses and case_debt is not None and case_debt + case_grant > total_uses + 0.5:
        limitations.append({"code": "DEBT_EXCEEDS_USES",
                            "detail": f"Debt plus grants ({ccy} {case_debt + case_grant:,.0f}) exceed the case's defined "
                                      f"uses ({ccy} {total_uses:,.0f})."})
    if uses and in_plan and abs(allocated - total_uses) > 0.5:
        notes.append(f"The plan allocates {ccy} {allocated:,.0f} against {ccy} {total_uses:,.0f} of defined uses "
                     f"({'over' if allocated > total_uses else 'under'} by {ccy} {abs(allocated - total_uses):,.0f}).")

    gearing = []
    if case_debt is not None and total_uses > 0:
        ratio = case_debt / total_uses
        if gearing_policy:
            gearing.append({"by": gearing_policy["owner"], "reference": gearing_policy.get("reference"),
                            "threshold": gearing_policy["value"], "ratio": round(ratio, 4),
                            "result": "ABOVE" if ratio > gearing_policy["value"] else "WITHIN",
                            "basis": "debt / total defined uses of this case",
                            "standing": gearing_policy.get("standing", "REFERENCE: reported, not a GEX hurdle")})
        for s in in_plan:
            if s.get("lender_max_gearing") is not None:
                gearing.append({"by": s["name"], "reference": s.get("source"), "threshold": s["lender_max_gearing"],
                                "ratio": round(ratio, 4),
                                "result": "ABOVE" if ratio > float(s["lender_max_gearing"]) else "WITHIN",
                                "basis": "debt / total defined uses of this case",
                                "standing": "this lender's own limit, as declared"})
    return {
        "currency": ccy,                     # D1: every amount below is in the TEA run's currency
        "uses": uses, "unknown_uses": unknown, "total_uses_eur": round(total_uses, 2),
        "total_is_floor": bool(unknown), "openpytea_working_capital_eur": tea_wc,
        "sources_in_plan": len(in_plan), "allocated_eur": round(allocated, 2),
        "received_eur": round(received, 2), "binding_available_eur": round(binding, 2),
        "conditional": [{"name": s["name"], "amount_eur": s["amount_eur"], "conditions": s.get("conditions")}
                        for s in conditional],
        "uncommitted": [{"name": s["name"], "amount_eur": s["amount_eur"], "obligation": s.get("obligation")}
                        for s in uncommitted],
        "pipeline": [{"name": s["name"], "amount_eur": s["amount_eur"], "obligation": s.get("obligation")}
                     for s in pipeline],
        "pipeline_total_eur": round(sum(_num(s["amount_eur"]) for s in pipeline), 2),
        # With uses unknown, a need that nets to zero or less says nothing: unknown, not "at least 0".
        "remaining_need_eur": (None if not uses or (unknown and total_uses - received - binding <= 0)
                               else round(max(total_uses - received - binding, 0.0), 2)),
        "gearing": gearing, "notes": notes, "limitations": limitations,
        # R7: the same need at the top of the cost index's band. Reported beside the expected
        # case, never instead of it, and it never becomes a limitation: an index coming in high
        # is an exposure the owner carries, not a defect in the plan.
        "index_exposure": index_exposure(base_case, fci=fci, total_uses=total_uses,
                                         received=received, binding=binding, unknown=unknown,
                                         ccy=ccy),
    }
