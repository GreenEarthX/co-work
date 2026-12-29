"""The TEA results screen's one object (India demo v4, Phase 2, JML 29 Nov 2026).

The results screen (operator view and committee report) renders this object and nothing else: every figure in it
was computed by an engine and stored with its record (the TEA run by OpenPyTEA 3.2, the returns version by the PF
engine). This module ASSEMBLES; it computes no figure. What no engine computes is listed in `not_computed`, and the
screen says "Not computed by this run" for it.

Decisions it follows:
- D1: every amount is in `currency` (the run's; the version must agree, or the version is not shown).
- D2: the NPV and the IRR comparison are at the owner's stated evaluation rate (`basis`); without one, the
  version's own derived hurdle, labelled as such.
- D3: no verdict. `statement` states the result against the owner's rate as facts.
"""
from __future__ import annotations

from typing import Any, Optional

from app.core import tea_metric_set as metric_set

NOT_COMPUTED = {
    "shared_infrastructure_allocation": "Shared infrastructure between parent and subproject is not allocated by any "
                                        "engine: each segment's cost basis prices its own lines.",
    "contracted_revenue_split": "Revenue is not split by contract status by the PF engine; the contract status of "
                                "each product is stated beside the total.",
    "consolidated_levelised_cost": "There is no consolidated levelised cost: each product has its own TEA run.",
    "one_way_curves": "The TEA engine runs each sensitivity at its low and high input only: the curve between them "
                      "is not computed.",
    "levered_return_at_the_index_band": "The LEVERED return at the top of the cost index's band is not computed: the "
                                        "higher capital's funding is a decision for the owner and its lenders, and "
                                        "assuming it is equity would publish a gearing, a DSCR and an equity return "
                                        "nobody has agreed. The unlevered return at that capital is stated, and the "
                                        "funding need at it is on the funding plan.",
}

LINE_STATUS = {
    "SCREENING_ALLOWANCE_NOT_QUOTATION": "Screening allowance, not a quotation",
}
KIND_STATUS = {"AGGREGATE": "Estimate covering several items", "QUOTE": "Vendor quotation",
               "CATALOGUE": "GEX catalogue price"}


def line_status(line: dict) -> str:
    """How firm a cost line is, from its own record: the source's stated status first, else its kind."""
    src = str(line.get("source") or "")
    for code, words in LINE_STATUS.items():
        if code in src:
            return words
    kind = KIND_STATUS.get(str(line.get("kind") or "").upper(), "Not stated")
    cls = line.get("estimate_class")
    return f"{kind}{f', AACE class {cls}' if cls else ''}"


def revenue_standing(contracts: Optional[list[dict]]) -> dict:
    """The contract status of a product's sales, from the contract record (never a figure)."""
    if contracts is None:
        return {"status": "WITHHELD", "label": "The contract record is the owner's; not shown to this reader"}
    trades = [c for c in contracts if c.get("kind") == "trade" and c.get("trade_status") == "confirmed"]
    cards = [c for c in contracts if c.get("kind") == "offtake"]
    if trades:
        return {"status": "CONTRACTED", "label": f"Contracted: {len(trades)} trade(s) confirmed by both parties "
                                                  f"({', '.join(c['contract_ref'] for c in trades)})"}
    if cards:
        state = str(cards[0].get("verification_state") or "UNVERIFIED").lower()
        return {"status": "CONTRACTED_ILLUSTRATIVE",
                "label": f"Contracted (illustrative take-or-pay): offtake card {cards[0]['contract_ref']}, {state}, "
                         "not an executed agreement"}
    return {"status": "UNCONTRACTED", "label": "Uncontracted: no offtake recorded"}


def reference_price(cost_basis: Optional[dict], standing: dict, currency: str) -> Optional[dict]:
    """The price the levelised cost is set against: the cost basis's stated selling price, per kg."""
    v = ((cost_basis or {}).get("configuration") or {}).get("target_market_price_eur_t")
    if v in (None, "", 0):
        return None
    kind = "contract price" if standing["status"].startswith("CONTRACTED") else "target price"
    return {"value": float(v) / 1000.0, "unit": f"{currency}/kg", "kind": kind,
            "source": f"cost basis v{cost_basis.get('version_number')}: expected selling price ({kind})"}


def statement(*, lcop: Optional[float], ref: Optional[dict], npv: Optional[float], irr: Optional[float],
              rate: Optional[float], rate_basis: str, payback_d: Optional[float], life: Optional[int],
              currency: str, computed: bool, profile: bool = True, band: Optional[dict] = None) -> str:
    """D3: the result in plain words, against the OWNER's rate. Facts only; never a verdict."""
    parts = []
    if lcop is not None:
        if ref:
            gap = lcop - ref["value"]
            parts.append(f"The levelised cost is {lcop:.2f} {currency}/kg, {abs(gap):.2f} {currency}/kg "
                         f"{'above' if gap > 0 else 'below'} the {ref['kind']} of {ref['value']:.2f}.")
        else:
            parts.append(f"The levelised cost is {lcop:.2f} {currency}/kg; no selling price is stated to set it against.")
    if not computed:
        parts.append("No returns version cites this run: NPV, IRR and capital recovery are not computed for it.")
        return " ".join(parts)
    r = f"{rate * 100:.1f} %" if rate is not None else "the stated rate"
    who = "the owner's stated rate" if rate_basis == "STATED" else "the derived project hurdle"
    if npv is not None:
        parts.append(f"At {who} of {r} the net present value is {npv / 1e6:,.2f} M {currency}.")
    parts.append("The unlevered IRR is not defined for these cash flows." if irr is None
                 else f"The unlevered IRR is {irr * 100:.2f} %.")
    if not profile:
        parts.append("Discounted capital recovery is not computed for this version (published before the engine "
                     "reported it).")
        return " ".join(parts)
    parts.append(f"Capital is recovered after {payback_d:.1f} years on a discounted basis." if payback_d is not None
                 else f"Capital is not recovered within the {life}-year life on a discounted basis." if life
                 else "Capital is not recovered within the life on a discounted basis.")
    # R7, the returns half (7 Dec 2026). The sentence above is at the expected capital; the cost index has a
    # band, and the same figures at the top of it are a fact of this version too. Stated, never scored: no
    # "still positive", no "remains above". The levered return at that capital is not computed and says so.
    if band and band.get("applies") and not band.get("moves_nothing"):
        bn, bi = band.get("npv_unlevered_eur"), band.get("unlevered_irr")
        said = (f"At the top of the cost index's band construction capital is "
                f"{band['construction_at_index_high'] / 1e6:,.2f} M {currency} "
                f"({band['increase_pct'] * 100:+.2f} %)")
        if bn is not None:
            said += f", and at the same rate the net present value is {bn / 1e6:,.2f} M {currency}"
            said += (f" and the unlevered IRR {bi * 100:.2f} %" if bi is not None
                     else ", and the unlevered IRR is not defined for those cash flows")
        parts.append(said + ".")
        parts.append("The levered return at that capital is not computed: the overrun's funding is not decided.")
    return " ".join(parts)


def open_items(run: dict, cost_basis: Optional[dict]) -> list[dict]:
    """What is missing or unresolved and affects the figures, from the records themselves."""
    out: list[dict] = []
    for issue in (cost_basis or {}).get("open_issues") or []:
        out.append({"kind": "COST_BASIS", "text": issue.get("detail") if isinstance(issue, dict) else str(issue)})
    opex = (((cost_basis or {}).get("result") or {}).get("opex") or {})
    if opex and not opex.get("opex_complete", True):
        out.append({"kind": "COST_BASIS", "text": "Operating cost is incomplete in the cost basis: unknown items are "
                                                   "left out, not counted as zero."})
    for f in (run.get("tea_inputs") or {}).get("feedstock_balance") or []:
        if f.get("status") == "UNKNOWN_MOLECULE":
            out.append({"kind": "TEA", "text": "Feedstock balance not checked: the TEA has no process function for "
                                               "this product; power and water are priced from the cost basis as stated."})
    for c in run.get("review_conditions") or []:
        out.append({"kind": "REVIEW", "text": f"Review condition: {c}"})
    defaults = [d for d in (run.get("tea_inputs") or {}).get("defaults_used") or []
                if str(d.get("name", "")).startswith("openpytea.")]
    if defaults:
        out.append({"kind": "DEFAULTS", "text": "OpenPyTEA defaults still applied: " + ", ".join(
            f"{d['name'].split('.', 1)[1]} {d.get('value')}" for d in defaults) + "."})
    return out


def assemble(*, project: dict, access: str, run: dict, cost_basis: Optional[dict], version: Optional[dict],
             version_note: Optional[str], basis: Optional[dict], segments: list[dict], transfer: Optional[dict],
             contracts: Optional[list[dict]], people: dict) -> dict[str, Any]:
    from app.core.calculation_chain import run_currency
    currency = run_currency(run)
    if version is not None and str(version.get("currency") or currency) != currency:
        version, version_note = None, (f"The returns version citing this run is in {version.get('currency')}; the "
                                       f"run is in {currency}. GEX converts nothing, so it is not shown here.")
    res = (version or {}).get("results") or (version or {}).get("figures") or {}
    er = res.get("evaluation_rate") or {}
    rate = er.get("rate") if er else (res.get("hurdle") or {}).get("project_hurdle")
    rate_basis = er.get("basis") or ("DERIVED" if rate is not None else "NONE")
    cp = res.get("cash_profile") or {}
    standing = revenue_standing(contracts)
    ref = reference_price(cost_basis, standing, currency)
    life = ((run.get("tea_inputs") or {}).get("analysis") or {}).get("breakdown", {}).get("project_lifetime")
    cb_out = None
    if cost_basis is not None:
        cfg = cost_basis.get("configuration") or {}
        cb_out = {"version_number": cost_basis.get("version_number"), "molecule": cost_basis.get("molecule"),
                  "status": cost_basis.get("status"), "plant_boundary": cfg.get("plant_boundary"),
                  "lines": [{**{k: l.get(k) for k in ("line_ref", "description", "kind", "scope", "quantity",
                                                       "estimate_class", "price_year", "source", "as_of",
                                                       "installed_cost_eur", "annual_om_eur")},
                             "status_label": line_status(l)} for l in cfg.get("own_lines") or []],
                  "currency": currency}
    return {
        "project": project, "access": access, "currency": currency,
        "run": run, "cost_basis": cb_out,
        "version": version, "version_note": version_note,
        "basis": basis or ({"currency": currency, "rate": rate, "rate_basis": None, "source": None,
                            "from": "the returns version"} if rate is not None else None),
        "rate": {"value": rate, "basis": rate_basis},
        "reference_price": ref, "revenue_standing": standing,
        "statement": statement(lcop=run.get("lcop"), ref=ref, npv=res.get("npv_unlevered_eur"),
                               irr=res.get("unlevered_irr"), rate=rate, rate_basis=rate_basis,
                               payback_d=cp.get("payback_discounted_years"), life=life, currency=currency,
                               computed=version is not None, profile=bool(cp),
                               band=res.get("index_band_case")),
        "index_band_case": res.get("index_band_case"),
        "cash_profile_computed": bool(cp),
        "segments": segments, "transfer": transfer,
        "open_items": open_items(run, cost_basis),
        "not_computed": NOT_COMPUTED, "people": people,
        "metric_set": metric_set.build(run, version, version_note, currency),
    }
