"""The metric set a banker, insurer, consultant or agency expects (TEA results brief B6, 17 Dec 2026).

ASSEMBLES, COMPUTES NOTHING. Every row is either a field an engine already stored (the TEA run, or
the PF engine's returns version that cites it), shown with its source, or a gap stated as
"Not computed by this run". A value is never filled from another figure and never summed here.

Nothing in a row is a verdict: no "meets", "fails" or grade. The peer position (B5) is a later
work package and is not in this set.
"""
from __future__ import annotations

from typing import Any, Optional

NOT_COMPUTED = "NOT_COMPUTED"
SHOWN = "SHOWN"
GROUPS = ["Cost", "Tax", "Project returns", "Equity returns", "Debt", "Break-even", "Funding", "Sensitivity"]

NOT_BY_ANY_ENGINE = {
    "tax_schedule": "No engine reports a depreciation schedule or tax paid by year. The returns version applies one "
                    "tax rate to operating profit.",
    "loss_carry": "The PF engine does not carry losses forward: tax is never negative (engine definition).",
    "breakeven_irr": "No engine solves the price at which the owner's target equity IRR is met.",
    "breakeven_dscr": "No engine solves the price at which a minimum-DSCR covenant is met.",
    "irr_tornado": "The returns version carries scenario rows, not a one-way tornado on the unlevered IRR.",
    "operating_per_kg": "The TEA run states fixed and variable operating cost by line, not as one figure.",
}


def _row(group: str, key: str, metric: str, value: Any = None, unit: Optional[str] = None, source: str = "",
         field: Optional[str] = None, why: Optional[str] = None, note: Optional[str] = None) -> dict:
    row = {"group": group, "key": key, "metric": metric, "source": source, "field": field}
    if value is None:
        row.update(status=NOT_COMPUTED, value=None, unit=None, reason=why or "Not computed by this run.")
    else:
        row.update(status=SHOWN, value=value, unit=unit, reason=None)
        if note:
            row["note"] = note
    return row


def build(run: dict, version: Optional[dict], version_note: Optional[str], currency: str) -> dict[str, Any]:
    """The rows, in `GROUPS` order. `version` is the returns version already checked for currency."""
    analysis = (run.get("tea_inputs") or {}).get("analysis") or {}
    bd = analysis.get("breakdown") or {}
    caps = bd.get("capital_costs") or {}
    pk = bd.get("per_kg") or {}
    res = (version or {}).get("results") or (version or {}).get("figures") or {}
    inp = (version or {}).get("inputs") or {}
    cp = res.get("cash_profile") or {}
    dm = res.get("debt_metrics") or {}
    hurdle = res.get("hurdle") or {}
    vlabel = f"Returns version v{version.get('version_number')} (PF engine)" if version else "Returns version"
    gap = ((version_note or "No returns version cites this run.") if not version
           else "Not reported by this returns version, or not shown to this reader.")
    run_src = f"TEA run {run.get('claim_id') or ''}".strip()
    v = (lambda x: x) if version else (lambda x: None)  # no version: every version row is a stated gap
    C = currency
    rows: list[dict] = []
    add = rows.append

    # Cost: the TEA run.
    add(_row("Cost", "lcop", "Levelised cost, pre-tax", run.get("lcop"), f"{C}/kg", run_src, "lcop"))
    add(_row("Cost", "fixed_capital", "Fixed capital", caps.get("fixed_capital"), C, run_src,
             "breakdown.capital_costs.fixed_capital"))
    add(_row("Cost", "working_capital", "Working capital", caps.get("working_capital"), C, run_src,
             "breakdown.capital_costs.working_capital"))
    add(_row("Cost", "capital_per_kg", "Capital cost per kg, discounted", pk.get("capital"), f"{C}/kg", run_src,
             "breakdown.per_kg.capital"))
    add(_row("Cost", "operating_per_kg", "Operating cost per kg", None, None, run_src,
             why=NOT_BY_ANY_ENGINE["operating_per_kg"]))
    add(_row("Cost", "total_investment", "Total funding requirement", v(res.get("total_investment_eur")), C, vlabel,
             "total_investment_eur", gap))

    # Tax: the returns version.
    add(_row("Tax", "tax_rate", "Tax rate", v(inp.get("tax_rate")), "fraction", vlabel, "inputs.tax_rate", gap))
    add(_row("Tax", "depreciation", "Depreciation schedule", None, None, vlabel, why=NOT_BY_ANY_ENGINE["tax_schedule"]))
    add(_row("Tax", "tax_by_year", "Tax paid by year", None, None, vlabel, why=NOT_BY_ANY_ENGINE["tax_schedule"]))
    add(_row("Tax", "loss_carry_forward", "Loss carry-forward", None, None, vlabel,
             why=NOT_BY_ANY_ENGINE["loss_carry"]))

    # Project returns.
    add(_row("Project returns", "npv_unlevered", "NPV, unlevered", v(res.get("npv_unlevered_eur")), C, vlabel,
             "npv_unlevered_eur", gap))
    add(_row("Project returns", "irr_unlevered", "IRR, unlevered", v(res.get("unlevered_irr")), "fraction", vlabel,
             "unlevered_irr", (gap if not version else "The unlevered IRR is not defined for these cash flows.")))
    add(_row("Project returns", "payback_undiscounted", "Payback, undiscounted",
             v(cp.get("payback_undiscounted_years")), "years", vlabel, "cash_profile.payback_undiscounted_years",
             gap if not version else "Not reached within the project life, or not reported by this version."))
    add(_row("Project returns", "payback_discounted", "Payback, discounted", v(cp.get("payback_discounted_years")),
             "years", vlabel, "cash_profile.payback_discounted_years",
             gap if not version else "Not reached within the project life, or not reported by this version."))
    add(_row("Project returns", "roi_avg", "ROI, average annual", v(res.get("roi_avg_annual")), "fraction", vlabel,
             "roi_avg_annual", gap))
    add(_row("Project returns", "roi_cumulative", "ROI, cumulative", v(res.get("roi_cumulative")), "fraction", vlabel,
             "roi_cumulative", gap))

    # Equity returns.
    add(_row("Equity returns", "npv_levered", "NPV, levered", v(res.get("npv_levered_eur")), C, vlabel,
             "npv_levered_eur", gap))
    add(_row("Equity returns", "irr_levered", "IRR, levered", v(res.get("levered_irr")), "fraction", vlabel,
             "levered_irr", gap if not version else "The levered IRR is not defined for these cash flows."))
    add(_row("Equity returns", "equity_payback", "Equity payback", v(res.get("equity_payback_years")), "years", vlabel,
             "equity_payback_years", gap if not version else "Not reached within the project life."))
    add(_row("Equity returns", "roe_avg", "ROE, average annual", v(res.get("roe_avg_annual")), "fraction", vlabel,
             "roe_avg_annual", gap))
    add(_row("Equity returns", "cost_of_equity", "Cost of equity used",
             v(hurdle.get("cost_of_equity") if hurdle.get("cost_of_equity") is not None else inp.get("cost_of_equity")),
             "fraction", vlabel, "hurdle.cost_of_equity", gap))

    # Debt.
    add(_row("Debt", "debt", "Debt amount", v(res.get("debt_eur")), C, vlabel, "debt_eur", gap))
    add(_row("Debt", "tenor", "Debt tenor", v(inp.get("debt_tenor_years")), "years", vlabel, "inputs.debt_tenor_years", gap))
    add(_row("Debt", "rate", "Interest rate", v(inp.get("interest_rate")), "fraction", vlabel, "inputs.interest_rate", gap))
    add(_row("Debt", "idc", "Interest during construction", v(res.get("idc_eur")), C, vlabel, "idc_eur", gap))
    add(_row("Debt", "dscr_min", "DSCR, minimum", v(dm.get("dscr_min")), "x", vlabel, "debt_metrics.dscr_min",
             gap if not version else "No debt in this case, or not reported by this version.",
             note=dm.get("basis")))
    add(_row("Debt", "dscr_avg", "DSCR, average", v(dm.get("dscr_avg")), "x", vlabel, "debt_metrics.dscr_avg",
             gap if not version else "No debt in this case, or not reported by this version."))
    add(_row("Debt", "llcr", "LLCR", v(dm.get("llcr")), "x", vlabel, "debt_metrics.llcr",
             gap if not version else "No debt in this case, or not reported by this version."))

    # Break-even. Price for NPV = 0, pre-tax, IS the levelised cost, stated as such: the TEA's own figure.
    add(_row("Break-even", "price_npv_zero", "Price for NPV = 0, pre-tax", run.get("lcop"), f"{C}/kg", run_src, "lcop",
             note="Equal to the levelised cost by definition."))
    add(_row("Break-even", "price_target_irr", "Price for the owner's target equity IRR", None, None, vlabel,
             why=NOT_BY_ANY_ENGINE["breakeven_irr"]))
    add(_row("Break-even", "price_dscr", "Price for the minimum DSCR covenant", None, None, vlabel,
             why=NOT_BY_ANY_ENGINE["breakeven_dscr"]))

    # Funding: items as stored, not summed.
    add(_row("Funding", "peak_requirement", "Peak cumulative cash requirement", v(cp.get("peak_requirement")), C,
             vlabel, "cash_profile.peak_requirement", gap))
    for key, metric, val, fld in (
            ("use_fci", "Use: fixed capital", res.get("fci_eur"), "fci_eur"),
            ("use_devex", "Use: pre-FID spend", res.get("devex_eur"), "devex_eur"),
            ("use_idc", "Use: interest during construction", res.get("idc_eur"), "idc_eur"),
            ("src_debt", "Source: debt", res.get("debt_eur"), "debt_eur"),
            ("src_equity", "Source: equity invested", res.get("equity_invested_eur"), "equity_invested_eur"),
            ("src_grant", "Source: grant", res.get("grant_eur"), "grant_eur")):
        add(_row("Funding", key, metric, v(val), C, vlabel, fld, gap))

    # Sensitivity.
    tor = (analysis.get("sensitivity") or {}).get("tornado")
    add(_row("Sensitivity", "tornado_lcop", "Tornado on levelised cost", len(tor) if tor else None, "inputs varied",
             run_src, "sensitivity.tornado", "The run records no sensitivity.",
             note="Low and high input only; the curve between them is not computed."))
    add(_row("Sensitivity", "tornado_irr", "Tornado on unlevered IRR", None, None, vlabel,
             why=NOT_BY_ANY_ENGINE["irr_tornado"]))
    return {"groups": GROUPS, "rows": rows}
