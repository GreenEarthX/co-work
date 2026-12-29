"""The engine's construction-finance request, assembled from a financing case (21 Dec 2026).

Pure rules, no database, no engine. What comes from the case and what the caller must state:

  FROM THE CASE   construction = the TEA run's fixed capital; stated DEVELOPMENT and OWNERS_COSTS uses;
                  RESERVES and WORKING_CAPITAL uses (funded at COD-1); every in-plan debt source (its
                  amount is the commitment, its rate the rate); every in-plan GRANT source.
  FROM THE CALLER the timeline (start year, quarters, FID and COD quarter), the equity-first ratio, and
                  each debt source's upfront and commitment fee. A fee is never defaulted: a blank is
                  not zero, and 0 is accepted only when it is stated.

Timing is the plan's own rule, stated so it can be argued with: construction is spread evenly from the
FID quarter to the quarter before COD; development and owner's costs evenly over the quarters before
FID. Nothing is read from a milestone date. A use of another kind is refused rather than guessed at.
"""
from __future__ import annotations

from typing import Optional

from app.core import funding as fd


class InputsError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


PRE_FID = ("DEVELOPMENT", "OWNERS_COSTS")


def assemble(*, plan: dict, base_case: Optional[dict], currency: Optional[str], timeline: dict,
             fees: dict) -> dict:
    """`timeline`: start_year, quarters, fid_quarter, cod_quarter, equity_first_ratio, construction_inflation?
    `fees`: {source name: {upfront_fee, commitment_fee}} for every debt source in the plan."""
    missing = [k for k in ("start_year", "quarters", "fid_quarter", "cod_quarter", "equity_first_ratio")
               if timeline.get(k) is None]
    if missing:
        raise InputsError("TIMELINE_MISSING", f"State {', '.join(missing)}: GEX does not assume a timeline.")
    fid, cod = int(timeline["fid_quarter"]), int(timeline["cod_quarter"])
    if not base_case or not base_case.get("capex_eur"):
        raise InputsError("NO_TEA_RUN", "Construction is the TEA run's fixed capital: the case names no TEA run.")
    if currency and timeline.get("currency") and timeline["currency"] != currency:
        raise InputsError("CURRENCY_MISMATCH", f"The case is in {currency}; the request states {timeline['currency']}. "
                          "GEX converts nothing.")
    uses = [{"name": "Construction (TEA fixed capital)", "amount": float(base_case["capex_eur"]),
             "start_quarter": fid, "duration_quarters": cod - fid}]
    dsra = wc = 0.0
    for u in plan.get("uses") or []:
        kind, amt = u["kind"], float(u.get("amount_eur") or 0.0)
        if kind == "CONSTRUCTION" or kind == "FINANCING_COSTS":
            continue                        # the TEA run's capital is used; financing costs are what is calculated
        if kind in PRE_FID:
            if fid < 2:
                raise InputsError("NO_PRE_FID_QUARTERS", f"{kind} is stated but FID is quarter {fid}: nothing is before it.")
            uses.append({"name": f"{kind} {u.get('use_id') or ''}".strip(), "amount": amt,
                         "start_quarter": 1, "duration_quarters": fid - 1})
        elif kind == "RESERVES":
            dsra += amt
        elif kind == "WORKING_CAPITAL":
            wc += amt
        else:
            raise InputsError("USE_NOT_TIMED", f"A use of kind {kind} has no timing rule here; state it as one of "
                              "development, owner's costs, reserves or working capital, or remove it.")
    tranches, grant = [], 0.0
    for s in plan.get("sources") or []:
        if not s.get("in_plan", True):
            continue
        if s["type"] in fd.DEBT_TYPES:
            nm = s["name"]
            if s.get("rate") is None:
                raise InputsError("RATE_MISSING", f"{nm} has no rate: a blank is not zero.")
            f = fees.get(nm)
            if not f or f.get("upfront_fee") is None or f.get("commitment_fee") is None:
                raise InputsError("FEES_MISSING", f"State {nm}'s upfront and commitment fee (0 only if it is 0).")
            tranches.append({"name": nm, "commitment": float(s["amount_eur"]), "rate": float(s["rate"]),
                             "upfront_fee": float(f["upfront_fee"]), "commitment_fee": float(f["commitment_fee"])})
        elif s["type"] == "GRANT":
            grant += float(s["amount_eur"])
    if not tranches:
        raise InputsError("NO_DEBT", "The plan has no debt source: there is nothing to draw, so no IDC or fees.")
    return {"quarters": int(timeline["quarters"]), "fid_quarter": fid, "cod_quarter": cod, "uses": uses,
            "tranches": tranches, "grant_total": grant, "equity_first_ratio": float(timeline["equity_first_ratio"]),
            "construction_inflation": float(timeline.get("construction_inflation") or 0.0), "dsra": dsra,
            "working_capital": wc, "start_year": int(timeline["start_year"]), "currency": currency}


def merged_plan(plan: dict, calculated: list[dict]) -> dict:
    """The plan with any earlier CALCULATED uses replaced by these. Stated uses are never touched."""
    kept = [u for u in plan.get("uses") or [] if u.get("standing") != fd.CALCULATED]
    return {"sources": list(plan.get("sources") or []), "uses": kept + calculated}
