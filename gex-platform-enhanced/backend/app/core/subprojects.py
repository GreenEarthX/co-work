"""Management subprojects, internal transfers and the consolidated view (alembic 133, India demo E1).

A subproject is a second GEX project of the SAME owner, run inside the same legal entity (e.g. an
e-methanol unit fed by half of a hydrogen plant's output). Each keeps its own chain: cost basis, TEA,
financing, published returns. What connects them:

  · the link (one level, same owner: the database refuses anything else);
  · the internal transfer: per stream, the quantity the parent supplies, its unit, its basis and an
    optional management transfer price. A management allocation, never a sale;
  · the subproject's plant boundary answers INTERNAL_TRANSFER for each transferred stream (no CAPEX to
    make it there, no external purchase), and its TEA run is refused unless a recorded transfer covers
    the quantity it takes.

The consolidated view adds each project's latest published, chain-traced case year by year. Those cases
carry no internal transaction (the parent sells only externally; the subproject buys none of the
transferred streams, checked against its boundary). The segment views add the transfer at its management
price (revenue to the parent, cost to the subproject) and the elimination line takes it out again, so the
consolidated total excludes it by construction and shows that it does. Returns of the consolidated flows
come from the PF engine, never from here.
"""
from __future__ import annotations

import uuid
from typing import Optional

MAX_STREAMS = 10


class SubprojectRefused(ValueError):
    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def transfer_streams(streams: list) -> list[dict]:
    """Validate the streams of one transfer version: [{stream, quantity, unit, basis, transfer_price_eur_per_unit?}]."""
    if not isinstance(streams, list) or not 0 < len(streams) <= MAX_STREAMS:
        raise SubprojectRefused("STREAMS_REQUIRED", f"State 1 to {MAX_STREAMS} streams.")
    out, seen = [], set()
    for s in streams:
        name = str((s or {}).get("stream") or "").strip().lower()
        unit = str((s or {}).get("unit") or "").strip()
        basis = str((s or {}).get("basis") or "").strip()
        if not name or not unit or not basis:
            raise SubprojectRefused("STREAM_INCOMPLETE", "Each stream needs its name, unit and basis.")
        if name in seen:
            raise SubprojectRefused("STREAM_TWICE", f"{name} is stated twice.")
        seen.add(name)
        try:
            qty = float(s["quantity"])
        except (KeyError, TypeError, ValueError):
            raise SubprojectRefused("QUANTITY_INVALID", f"{name}: the quantity must be a number.")
        if qty <= 0:
            raise SubprojectRefused("QUANTITY_INVALID", f"{name}: the quantity must be positive.")
        price = s.get("transfer_price_eur_per_unit")
        if price not in (None, ""):
            try:
                price = float(price)
            except (TypeError, ValueError):
                raise SubprojectRefused("PRICE_INVALID", f"{name}: the transfer price must be a number.")
            if price < 0:
                raise SubprojectRefused("PRICE_INVALID", f"{name}: the transfer price cannot be negative.")
        else:
            price = None                     # unknown, not zero: the segment views then show no internal amount
        out.append({"stream": name, "quantity": qty, "unit": unit, "basis": basis,
                    "transfer_price_eur_per_unit": price})
    return out


def transfer_record(*, parent: str, sub: str, streams: list, note: Optional[str], previous: Optional[dict],
                    recorded_by: str) -> dict:
    return {"transfer_id": str(uuid.uuid4()), "parent_project_id": parent, "subproject_id": sub,
            "version_number": (previous["version_number"] + 1) if previous else 1,
            "streams": transfer_streams(streams), "note": (note or "").strip() or None, "recorded_by": recorded_by}


def covers(transfer: Optional[dict], stream: str, t_per_year: float) -> bool:
    """Whether a recorded transfer supplies at least this many tonnes a year of the stream."""
    s = next((x for x in (transfer or {}).get("streams") or [] if x["stream"] == stream), None)
    return bool(s) and s["unit"] in ("t/yr", "t/year", "t_per_year") and s["quantity"] + 1e-9 >= t_per_year


def internal_amount_eur(transfer: Optional[dict]) -> Optional[float]:
    """The transfer's yearly management amount, or None when any stream has no stated price."""
    streams = (transfer or {}).get("streams") or []
    if not streams or any(s.get("transfer_price_eur_per_unit") is None for s in streams):
        return None
    return sum(s["quantity"] * s["transfer_price_eur_per_unit"] for s in streams)


def _by_year(schedule: list) -> dict:
    return {r["year"]: r for r in schedule or []}


def consolidate(parent: dict, subs: list[dict]) -> dict:
    """parent/subs: {project_id, project_name, version (published returns version), transfer, boundary}.
    Returns segment rows, the elimination and the consolidated schedule and unlevered flows."""
    segments = [parent] + subs
    years = sorted({y for s in segments for y in _by_year(s["version"]["results"].get("schedule"))})
    fields = ("revenue", "opex", "ebitda", "fcf_unlevered")
    total_internal = 0.0
    priced = True
    for s in subs:
        amt = internal_amount_eur(s.get("transfer"))
        s["internal_amount_eur"] = amt
        if amt is None:
            priced = False
        else:
            total_internal += amt
    rows = []
    for y in years:
        row = {"year": y}
        for seg in segments:
            r = _by_year(seg["version"]["results"].get("schedule")).get(y) or {}
            row[seg["project_id"]] = {f: r.get(f) for f in fields}
        # elimination: the transfer at its management price, in the operating years of the subproject
        op_years = any(_by_year(s["version"]["results"].get("schedule")).get(y) for s in subs)
        row["elimination_eur"] = (-total_internal if (priced and op_years) else (None if op_years else 0.0))
        row["consolidated"] = {f: (sum((row[seg["project_id"]].get(f) or 0.0) for seg in segments)
                                   if any(row[seg["project_id"]].get(f) is not None for seg in segments) else None)
                               for f in fields}
        rows.append(row)
    # unlevered flows, aligned on period
    firsts = {s["project_id"]: s["version"]["results"]["flows"]["first_period"] for s in segments}
    start = min(firsts.values())
    length = max(firsts[s["project_id"]] - start + len(s["version"]["results"]["flows"]["unlevered"]) for s in segments)
    flows = [0.0] * length
    for s in segments:
        off = firsts[s["project_id"]] - start
        for i, v in enumerate(s["version"]["results"]["flows"]["unlevered"]):
            flows[off + i] += v
    return {"years": rows, "flows": {"unlevered": flows, "first_period": start},
            "internal_amount_eur_per_year": total_internal if priced else None,
            "internal_priced": priced}


def boundary_checks(subs: list[dict]) -> list[dict]:
    """Each transferred stream must be INTERNAL_TRANSFER in the subproject's cost basis boundary (never bought)."""
    out = []
    for s in subs:
        pb = (s.get("cost_basis") or {}).get("configuration", {}).get("plant_boundary") or {}
        for st in (s.get("transfer") or {}).get("streams") or []:
            key = f"boundary.{st['stream']}"
            if key not in pb:
                out.append({"check": f"{s['project_id']}: {st['stream']} not bought", "result": "REPORTED",
                            "detail": f"The cost basis states no boundary for {st['stream']} (only hydrogen, "
                                      "CO2 and nitrogen are boundary streams); not checked."})
                continue
            route = (pb.get(key) or {}).get("value")
            out.append({"check": f"{s['project_id']}: {st['stream']} not bought", "result":
                        "PASS" if route == "INTERNAL_TRANSFER" else "FAIL",
                        "detail": f"boundary answer {route}; an internal transfer must be INTERNAL_TRANSFER, "
                                  "or the consolidated case would count it twice or as an outside purchase."})
    return out
