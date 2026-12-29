"""Construction finance by quarter: uses, funding, interest during construction, fees, reserves.
=========================================================================================
GEX, 21 Dec 2026. Before this module GEX stated IDC and fees (core/funding.py: "the engine calculation
is the target, not built yet") and drew down on milestone percentages with no interest. The Capital
Bridge workbook calculates all of it by quarter; this is that arithmetic, in the engine, with the
workbook's order of funding.

Order of funding, each quarter
  1. Grants arrive pro rata to the quarter's base uses.
  2. Equity pays everything else until FID. After FID equity continues until `equity_first_ratio` of
     the base uses (net of grants) is in; the rest is debt.
  3. Debt is drawn pro rata to the tranches' commitments, up to the commitment still available.
     What the debt cannot cover is `sponsor_shortfall`: equity, named, never hidden.
  4. The reserve (DSRA) and working capital are funded by equity in quarter `cod_quarter - 1`.

Interest and commitment fees use OPENING balances, so nothing is circular. Upfront fees fall in the
FID quarter. Interest is capitalised (it is a use funded by the same sources) until COD.

Every figure is in the caller's `currency`, which is echoed and never converted. A blank is not a zero:
a missing tranche rate is refused. The result carries a `check` (sources minus uses) that must be zero.
"""
from __future__ import annotations

from typing import Optional

from pf_engine.core.timebase import annualise, calendar_year

EPS = 1e-9

DEFINITIONS = {
    "idc": "Interest on each tranche's OPENING balance for the quarter, from FID until COD, capitalised into uses.",
    "commitment_fee": "Commitment fee rate on the undrawn part of each tranche's commitment, quarterly, from FID until COD.",
    "upfront_fee": "Upfront fee rate on each tranche's commitment, paid in the FID quarter.",
    "sponsor_shortfall": "Funding need the tranches' commitments cannot meet. It is equity, shown apart so it is visible.",
    "escalation": "Construction inflation applied to the quarter's scheduled spend: spend x ((1 + rate)^((q-1)/4) - 1).",
}
LIMITATIONS = [
    "Debt is drawn pro rata to commitments, not against milestone certificates; certification is the drawdown schedule's job.",
    "One interest rate per tranche, no margin step-ups, no hedging, no fee on the reserve.",
    "Grants arrive pro rata to spend, not on their own award dates.",
    "The reserve and working capital amounts are stated by the caller; this module does not size them.",
]


class ConstructionFinanceError(ValueError):
    pass


def _num(x, what):
    if x is None or isinstance(x, bool):
        raise ConstructionFinanceError(f"{what} is missing: a blank is not zero")
    x = float(x)
    if x < 0:
        raise ConstructionFinanceError(f"{what} cannot be negative")
    return x


def construction_finance(*, quarters: int, fid_quarter: int, cod_quarter: int, uses: list[dict],
                         tranches: list[dict], grant_total: float = 0.0, equity_first_ratio: float,
                         construction_inflation: float = 0.0, dsra: float = 0.0,
                         working_capital: float = 0.0, start_year: Optional[int] = None,
                         currency: Optional[str] = None) -> dict:
    """uses: [{name, amount, start_quarter, duration_quarters}]; tranches: [{name, commitment, rate,
    upfront_fee, commitment_fee}]. Amounts in one currency; rates are fractions per year."""
    if not (1 <= fid_quarter < cod_quarter <= quarters + 1):
        raise ConstructionFinanceError("need 1 <= fid_quarter < cod_quarter <= quarters + 1")
    if cod_quarter - 1 < 1 or cod_quarter - 1 > quarters:
        raise ConstructionFinanceError("the quarter before COD is outside the modelled quarters")
    if not uses:
        raise ConstructionFinanceError("no uses stated")
    if not 0 <= equity_first_ratio <= 1:
        raise ConstructionFinanceError("equity_first_ratio must be between 0 and 1")
    grant_total = _num(grant_total, "grant_total")
    dsra, working_capital = _num(dsra, "dsra"), _num(working_capital, "working_capital")
    names = [t.get("name") for t in tranches]
    if len(set(names)) != len(names) or not all(names):
        raise ConstructionFinanceError("tranches need distinct names")
    tr = []
    for t in tranches:
        nm = t["name"]
        tr.append({"name": nm, "commitment": _num(t.get("commitment"), f"{nm} commitment"),
                   "rate": _num(t.get("rate"), f"{nm} rate"),
                   "upfront_fee": _num(t.get("upfront_fee", 0.0), f"{nm} upfront_fee"),
                   "commitment_fee": _num(t.get("commitment_fee", 0.0), f"{nm} commitment_fee")})
    debt_c = sum(t["commitment"] for t in tr)
    q_range = range(1, quarters + 1)

    spend = [0.0] * (quarters + 1)
    for u in uses:
        amt = _num(u.get("amount"), f"{u.get('name')} amount")
        s, d = int(u["start_quarter"]), int(u["duration_quarters"])
        if d < 1 or s < 1:
            raise ConstructionFinanceError(f"{u.get('name')}: start and duration must be at least 1")
        if s + d - 1 > quarters:
            raise ConstructionFinanceError(f"{u.get('name')} runs past quarter {quarters}")
        for q in range(s, s + d):
            spend[q] += amt / d
    esc = [spend[q] * ((1 + construction_inflation) ** ((q - 1) / 4) - 1) if q else 0.0 for q in range(quarters + 1)]
    base = [spend[q] + esc[q] for q in range(quarters + 1)]
    base_total = sum(base)
    if base_total <= 0:
        raise ConstructionFinanceError("the uses total zero")
    if grant_total > base_total + EPS:
        raise ConstructionFinanceError("grant_total exceeds the base uses")
    eq_target = equity_first_ratio * (base_total - grant_total)

    open_bal = {t["name"]: 0.0 for t in tr}
    cum_need = cum_eq = cum_debt = 0.0
    rows = []
    for q in q_range:
        building = fid_quarter <= q < cod_quarter
        upfront = sum(t["commitment"] * t["upfront_fee"] for t in tr) if q == fid_quarter else 0.0
        cfee = sum((t["commitment"] - open_bal[t["name"]]) * t["commitment_fee"] for t in tr) / 4 if building else 0.0
        idc = sum(open_bal[t["name"]] * t["rate"] for t in tr) / 4 if building else 0.0
        fin = upfront + cfee + idc
        reserve = dsra if q == cod_quarter - 1 else 0.0
        wc = working_capital if q == cod_quarter - 1 else 0.0
        total_uses = base[q] + fin + reserve + wc
        grant = grant_total * base[q] / base_total
        need = base[q] + fin - grant
        cum_need += need
        new_cum_eq = cum_need if q < fid_quarter else max(cum_eq, min(cum_need, eq_target))
        equity = new_cum_eq - cum_eq
        cum_eq = new_cum_eq
        debt_need = need - equity
        drawn = 0.0 if q < fid_quarter else min(debt_need, debt_c - cum_debt)
        cum_debt += drawn
        shortfall = debt_need - drawn
        draws = {t["name"]: (drawn * t["commitment"] / debt_c if debt_c else 0.0) for t in tr}
        for t in tr:
            open_bal[t["name"]] += draws[t["name"]]
        total_equity = equity + shortfall + reserve + wc
        sources = grant + total_equity + drawn
        rows.append({"quarter": q, "base_uses": base[q], "escalation": esc[q], "upfront_fees": upfront,
                     "commitment_fees": cfee, "idc": idc, "financing_costs": fin, "dsra": reserve,
                     "working_capital": wc, "total_uses": total_uses, "grants": grant, "equity": equity,
                     "sponsor_shortfall": shortfall, "reserve_equity": reserve + wc, "total_equity": total_equity,
                     "debt_drawn": drawn, "draws": draws, "closing_balances": dict(open_bal),
                     "total_sources": sources, "check": sources - total_uses})
    sum_ = lambda k: sum(r[k] for r in rows)                                       # noqa: E731
    out = {
        "currency": currency, "quarters": quarters, "fid_quarter": fid_quarter, "cod_quarter": cod_quarter,
        "rows": rows,
        "totals": {k: sum_(k) for k in ("base_uses", "escalation", "upfront_fees", "commitment_fees", "idc",
                                        "financing_costs", "dsra", "working_capital", "total_uses", "grants",
                                        "equity", "sponsor_shortfall", "total_equity", "debt_drawn", "total_sources")},
        "balances_at_cod": dict(open_bal),
        "debt_commitment": debt_c,
        "check": max(abs(r["check"]) for r in rows),
        "definitions": DEFINITIONS, "limitations": LIMITATIONS,
    }
    if start_year is not None:
        out["annual"] = {k: annualise(rows, k, int(start_year)) for k in ("base_uses", "financing_costs", "idc", "total_uses",
                                                                          "total_equity", "debt_drawn", "grants")}
        out["start_year"] = int(start_year)
        out["cod_calendar_year"] = calendar_year(int(start_year), cod_quarter)
    return out
