"""A TEA run's cost escalation: per line as applied, and over construction as a DISCLOSURE
(JML, 26 Nov 2026: TEA results brief B1, Q2 and Q3).

Per line: the TEA engine records how it escalated each capital line (`breakdown.escalation`,
tea_engine/escalation.line_record). Nothing here recomputes that.

Over construction: the run is in constant cost-base money. Where the project records a
construction start - the schedule card's `fid_target_date` (Q2) - each construction year gets a
calendar year, and its index is an observation of the governed series (PUBLISHED, or DERIVED and
labelled so) or an APPROVED `index_forward_CEPCI_<year>` row.
The escalated capital is shown BESIDE the run (Q3: disclosure only). It changes no figure of
the run, enters no TEA computation and no `cost_basis_hash`. Working capital is not escalated.

Missing input is never filled: no date, or a year with neither a published index nor an
approved row, gives `construction: null` with the reason.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Optional

DISCLOSURE = ("Disclosure only: the TEA run is in constant cost-base money and is unchanged. "
              "This shows the same capital spend at each construction year's index.")


def _year(value) -> Optional[int]:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10]).year
    except ValueError:
        return None


def construction(breakdown: dict, fid_target_date, forecast_cod_date,
                 forward_rows: dict[int, dict]) -> dict:
    """{construction: {...} | None, reason}. `forward_rows`: approved rows by calendar year."""
    esc = (breakdown or {}).get("escalation") or {}
    if not esc.get("lines"):
        return {"construction": None, "reason": "The run records no per-line escalation (runs before 26 Nov 2026)."}
    fid_year = _year(fid_target_date)
    if fid_year is None:
        return {"construction": None,
                "reason": "No construction start recorded: the schedule card has no FID target date."}
    years = (breakdown or {}).get("years") or []
    caps = (breakdown or {}).get("capital_costs") or {}
    fixed, wc = caps.get("fixed_capital"), caps.get("working_capital") or 0.0
    spend = [(y["year"], float(y["capital"])) for y in years if float(y.get("capital") or 0) > 0]
    if not spend or not fixed:
        return {"construction": None, "reason": "The run states no capital spend by year."}
    # Working capital sits in the last capital year (OpenPyTEA); only fixed capital escalates.
    total = sum(c for _, c in spend)
    if wc and abs(total - fixed - wc) <= 1.0:
        last = spend[-1][0]
        spend = [(t, c - wc if t == last else c) for t, c in spend]
    elif abs(total - fixed) > 1.0:
        return {"construction": None,
                "reason": "The capital by year does not add up to fixed capital (+ working capital): not split."}
    base = esc.get("cost_base_year")
    # A history year carries its own kind (R2, 3 Dec 2026): PUBLISHED where the publisher stated
    # the level, DERIVED where GEX derived it from a published change. Both are history and both
    # may date a construction year -- but the label travels, so a disclosure never shows a derived
    # level as published. Only a FORWARD is a forecast.
    history = {s["year"]: s for s in esc.get("series") or [] if s.get("kind") in ("PUBLISHED", "DERIVED")}
    index_base = next((s for s in esc.get("series") or [] if s.get("year") == base), None)
    if not index_base:
        return {"construction": None, "reason": f"The run records no index for its cost base year {base}."}
    rows, missing = [], []
    for t, c in spend:
        cal = fid_year + int(t)
        if cal in history:
            h = history[cal]
            ix = {"value": h["value"], "kind": h["kind"],
                  **({"basis": h["basis"]} if h.get("basis") else {}),
                  **({"obs_id": h["obs_id"]} if h.get("obs_id") else {})}
        elif cal in forward_rows:
            f = forward_rows[cal]
            ix = {"value": float(f["value"]), "kind": "FORWARD", "ref_id": f["ref_id"],
                  "low": f.get("low"), "high": f.get("high")}
        else:
            missing.append(cal)
            continue
        factor = ix["value"] / float(index_base["value"])
        rows.append({"year": int(t), "calendar_year": cal, "spend_share": c / float(fixed),
                     "index": ix, "factor": factor, "capital_cost_base": c, "capital_escalated": c * factor})
    if missing:
        return {"construction": None,
                "reason": ("No index observation and no approved forward for "
                           + ", ".join(map(str, missing)) + ": approve "
                           + ", ".join(f"index_forward_CEPCI_{y}" for y in missing)
                           + " on the GEX staff console.")}
    first_prod = next((y["year"] for y in years if float(y.get("production_kg") or 0) > 0), None)
    cod_year = fid_year + int(first_prod) if first_prod is not None else None
    stated = _year(forecast_cod_date)
    return {"construction": {
        "fid_target_date": str(fid_target_date)[:10], "cost_base_year": base,
        "index_cost_base": {"year": base, "value": index_base["value"], "kind": index_base.get("kind"),
                            "ref_id": index_base.get("ref_id")},
        "years": rows,
        "fixed_capital_cost_base": float(fixed),
        "fixed_capital_escalated": sum(r["capital_escalated"] for r in rows),
        "working_capital_not_escalated": float(wc),
        "cod_year": cod_year,
        "cod_basis": "first production year of the run, counted from the FID target date",
        "forecast_cod_date": str(forecast_cod_date)[:10] if forecast_cod_date else None,
        "forecast_cod_matches": (None if stated is None or cod_year is None else stated == cod_year),
        "note": DISCLOSURE}, "reason": None}


_QUOTE_NAME = re.compile(r"^(?P<tag>.+) x(?P<qty>[0-9]+(?:\.[0-9]+)?)$")

FX_NONE = "None: this line is quoted in the run's own currency, so nothing is converted."
FX_APPLIED = ("The engine's USD benchmark rate for this run, applied to a USD cost correlation. "
              "No rate date is recorded in the run, so none is stated here.")


def _label_lines(esc: dict) -> dict:
    """B1 (TEA results brief, 17 Dec 2026): name each line's tag and say what its FX is.

    ADDITIVE ONLY. Nothing here changes an amount, index or factor the engine recorded. A quote
    line is named `<equipment_id> x<quantity>` (calculation_chain); the tag is that equipment id
    and is read from the name only when the line is a QUOTE and the name has exactly that shape.
    Any other name is its own tag. The run records no FX DATE, so none is invented: the note says so.
    """
    out = []
    for l in esc.get("lines") or []:
        name = str(l.get("name") or "")
        m = _QUOTE_NAME.match(name) if l.get("basis") == "QUOTE" else None
        extra = {"tag": m.group("tag") if m else name}
        if m:
            extra["quantity"] = float(m.group("qty"))
        extra["fx_note"] = FX_NONE if not l.get("fx") else FX_APPLIED
        out.append({**l, **extra})
    return {**esc, "lines": out}


def _label_source(esc: dict) -> dict:
    """The series label, from what the run itself recorded.

    The engine's provider text names openpytea's own CEPCI file even where the run priced on the
    GEX record (`history.basis == RECORD`), which contradicts the one-dataset rule (JML, 9 Dec).
    Where the basis is RECORD, the label says so, from the run's own `history` block.
    """
    h = esc.get("history") or {}
    if h.get("basis") != "RECORD":
        return esc
    yrs = h.get("years") or []
    span = f"{yrs[0]}-{yrs[1]}" if len(yrs) == 2 else "years as listed"
    return {**esc, "source": f"GEX CEPCI record (cost_index_observation): {h.get('observations')} observations, "
                             f"{span}; forward years from approved index_forward_CEPCI rows",
            "source_engine_text": esc.get("source")}


def record(breakdown: Optional[dict], project_id: str) -> Optional[dict]:
    """The escalation block stored with a run: the engine's per-line record + the disclosure."""
    esc = (breakdown or {}).get("escalation")
    if not esc or esc.get("error"):
        return {"lines": None, "construction": None,
                "reason": (esc or {}).get("error") or "The engine returned no per-line escalation."}
    esc = _label_source(_label_lines(esc))
    schedule = _schedule(project_id)
    if schedule is None:
        return {**esc, "construction": None,
                "construction_reason": "The schedule card could not be read: construction not dated."}
    fid = schedule.get("fid_target_date")
    rows = {}
    if _year(fid) is not None:
        from app.api.v1.routes_tea import approved_cepci_forward
        n = len([y for y in (breakdown.get("years") or []) if float(y.get("capital") or 0) > 0])
        rows = approved_cepci_forward({_year(fid) + i for i in range(n)})
    c = construction(breakdown, fid, schedule.get("forecast_cod_date"), rows)
    return {**esc, "construction": c["construction"], "construction_reason": c["reason"]}


def _schedule(project_id: str) -> Optional[dict]:
    """The schedule card's terms ({} when the project has none), None when it cannot be read."""
    try:
        from app.api.v1.routes_bankability_proxy import _get_db
        from app.core.contract_tokens import card_view
        conn = _get_db()
        try:
            return (card_view(project_id, conn=conn).get("schedule") or {}).get("terms") or {}
        finally:
            conn.close()
    except Exception:
        return None
