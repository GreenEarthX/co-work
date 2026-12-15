"""The GreenMesh attribute chain of a project and its subprojects: read-only (India demo v4 Phase 4, D4, JML 30 Nov 2026).

GreenMesh follows renewable and carbon attributes from production onwards: custody periods, inputs, lots, meter
readings, PPAs, allocations to tokens. This module shows, for one chain of segments (a parent and its
subprojects), what each link's attributes rest on TODAY, read from stored records:

- the planned chain, from each segment's cost basis (plant boundary, planned output), its latest live TEA run
  (what it consumes) and the internal transfer between segments;
- the attribute records GreenMesh holds for it (custody periods, lots, allocations, PPAs, meter readings, inputs);
- the certification evidence and the reviewer's notes on it;
- the certification premium: none is earned, and the reference premiums' standing in the registry.

It ASSEMBLES; it computes no premium, certifies nothing and infers no attribute. Before production every link reads
"not recorded": GreenMesh records production that has happened, never production that is planned.

Fuel-neutral (plan v0.2 §2.3): no fuel or product name appears in this module. Products and streams are named by
their records (the project's molecule, the TEA run's stream keys, the transfer's streams).

Not built, and said so in `not_built`: enrolment (a project choosing GreenMesh on the record, plan v0.2 A1), and a
correlation rule for directly connected generation (correlation is computed for PPAs only, 099).
"""
from __future__ import annotations

import json
from typing import Any, Optional

# The certification evidence this view lists (the reviewer's items; labels for the screen).
CERT_EVIDENCE = {
    "power_sourcing_alignment_note": "Power sourcing alignment note",
    "certification_scheme_selection": "Certification scheme selection",
    "ghg_methodology_memo": "GHG methodology memo",
    "generation_yield_study": "Generation yield study",
}

NOT_BUILT = [
    {"item": "Enrolment", "detail": "A project cannot yet choose GreenMesh on the record (plan v0.2, part A, not "
                                    "built). This view reads records only and writes nothing."},
    {"item": "Directly connected generation", "detail": "Correlation is computed for PPAs only (rule table 099). "
                                                         "No rule exists for electricity generated on site and "
                                                         "directly connected, so such a link cannot be checked yet."},
]

ELECTRICITY = "electricity"            # the TEA run's variable-OPEX stream key for power (a stream, not a fuel)


def catalogue_label(catalogue: list[dict], code: Optional[str]) -> Optional[str]:
    """The fuel catalogue's label for a code or one of its aliases (the one fuel master); None if it names none."""
    if not code:
        return None
    for d in catalogue:
        aliases = d.get("legacy_aliases_json") or "[]"
        aliases = json.loads(aliases) if isinstance(aliases, str) else aliases
        if code.upper() == str(d.get("fuel_id")).upper() or code.lower() in [str(a).lower() for a in aliases]:
            return d.get("label")
    return None


def _f(v: Any) -> Optional[float]:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def origin(stream: str, boundary: dict, transfer_streams: set[str]) -> dict:
    """Where an input comes from, by the records: a recorded internal transfer first, then the plant boundary
    the cost basis states (`boundary.<stream>`; for power, `scope.power_infrastructure`)."""
    if stream in transfer_streams:
        return {"code": "INTERNAL_TRANSFER", "label": "From the parent segment by internal transfer"}
    b = (boundary.get(f"boundary.{stream}") or {}).get("value")
    if stream == ELECTRICITY and not b:
        # The plant boundary says where power comes from: its own power infrastructure INCLUDED is generation on
        # site; EXCLUDED is power bought from outside the plant (a grid-connected plant, Hydreen Punjab 1, 10 Dec 2026).
        pi = (boundary.get("scope.power_infrastructure") or {}).get("value")
        b = "ON_SITE" if pi == "INCLUDED" else "PURCHASED" if pi == "EXCLUDED" else None
    labels = {"ON_SITE": "Generated on site" if stream == ELECTRICITY else "Produced on site", "PURCHASED": "Purchased",
              "INTERNAL_TRANSFER": "From the parent segment by internal transfer"}
    return {"code": b or "NOT_STATED", "label": labels.get(b or "", "Not stated in the plant boundary")}


def input_link(stream: str, src: dict, *, planned: dict, custody: dict, transfer: Optional[dict]) -> dict:
    """One input link and the attribute records behind it."""
    code = src["code"]
    if code == "INTERNAL_TRANSFER":
        attribute = {"state": "NOT_RECORDED", "detail": (
            f"Management allocation, transfer v{(transfer or {}).get('version_number')}: unpriced, not a sale and "
            "not a token. The upstream proof applies to a settled token only, so this link follows the parent "
            "segment's own custody record, which holds no production yet.")}
    elif code == "ON_SITE" and stream == ELECTRICITY:
        n_ppa, n_read = custody["ppas"], custody["generation_readings"]
        attribute = {"state": "RECORDED" if n_read else "NOT_RECORDED", "detail": (
            f"{n_ppa} PPA(s) and {n_read} generation meter reading(s) recorded; "
            f"{custody['facility_profiles']} facility profile(s). " +
            ("Generated on site with no PPA: GEX computes correlation for PPAs only, so this link cannot be "
             "checked until a rule for directly connected generation exists." if not n_ppa else
             "Correlation is computed per period once production is recorded."))}
    elif code == "PURCHASED" and stream == ELECTRICITY:
        n_ppa = custody["ppas"]
        attribute = {"state": "RECORDED" if n_ppa else "NOT_IDENTIFIED", "detail": (
            f"Bought from outside the plant. {n_ppa} PPA(s) recorded. " + (
                "Bought power counts as renewable only under the grid rules (a PPA with additionality, temporal and "
                "geographic correlation, or a qualifying bidding zone); with none on record this link cannot pass."
                if not n_ppa else "Correlation is computed per period once production is recorded."))}
    elif code == "PURCHASED":
        n = custody["inputs_by_type"].get(stream.upper(), 0)
        attribute = {"state": "RECORDED" if n else "NOT_IDENTIFIED", "detail": (
            f"{n} consignment(s) recorded. " + ("" if n else
                                               "No supplier, supply agreement or consignment is on record: the "
                                               "input's origin cannot be assessed."))}
    else:
        attribute = {"state": "NOT_RECORDED", "detail": "No attribute record."}
    return {"kind": "INPUT", "stream": stream, "label": None, "origin": src, "planned": planned, "attribute": attribute}


def product_link(project: dict, planned_t: Optional[float], custody: dict, tokens: list[dict],
                 contracts: list[dict]) -> dict:
    """The segment's product: planned output, what custody holds, its tokens and contracts."""
    lots = custody["lots"]
    states: dict[str, int] = {}
    for t in tokens:
        k = str(t.get("verification_state") or "UNVERIFIED")
        states[k] = states.get(k, 0) + 1
    trades = [c["contract_ref"] for c in contracts if c.get("kind") == "trade" and c.get("trade_status") == "confirmed"]
    return {"kind": "PRODUCT", "stream": project.get("molecule"), "label": None,
            "planned": {"value": planned_t, "unit": "t/yr", "source": "cost basis: nameplate x capacity factor"}
            if planned_t is not None else None,
            "custody": {"periods": custody["periods"], "closed_periods": custody["closed_periods"],
                        "lots": lots, "lot_kg": custody["lot_kg"], "allocated_kg": custody["allocated_kg"]},
            "tokens": states, "confirmed_trades": trades,
            "attribute": {"state": "RECORDED" if lots else "NOT_RECORDED", "detail": (
                f"{lots} lot(s) in {custody['periods']} custody period(s)." if lots else
                "No custody period or lot: nothing has been produced, so there is nothing to balance. "
                + (f"Its token(s) are {', '.join(f'{v} {k.lower()}' for k, v in states.items())}: a token is not "
                   "an attribute record." if states else ""))}}


def segment(seg: dict, catalogue: Optional[list[dict]] = None) -> dict:
    """One segment's links, in flow order: its inputs, then its product."""
    if seg.get("withheld"):
        return {"project_id": seg["project_id"], "role": seg["role"], "withheld": True,
                "detail": "This segment's records are its owner's; not shown to this reader."}
    project, run, cb = seg["project"], seg.get("run") or {}, seg.get("cost_basis") or {}
    req = ((run.get("tea_inputs") or {}).get("request") or {}).get("quote_plant") or {}
    boundary = (cb.get("configuration") or {}).get("plant_boundary") or {}
    transfer = seg.get("transfer_in")
    t_streams = {s["stream"] for s in (transfer or {}).get("streams") or []}
    links = []
    power = (req.get("variable_opex") or {}).get(ELECTRICITY)
    seen = set()
    if power or ELECTRICITY in t_streams:
        tq = next((s for s in (transfer or {}).get("streams") or [] if s["stream"] == ELECTRICITY), None)
        planned = ({"value": _f(tq["quantity"]), "unit": tq["unit"], "source": f"internal transfer v{transfer['version_number']}"}
                   if tq else {"value": _f(power.get("consumption")), "unit": power.get("unit"),
                               "source": f"TEA run {run.get('claim_id')}: {power.get('source') or 'stated'}",
                               "basis": "per day of operation, as the TEA run states it",
                               "price": _f(power.get("price"))})
        links.append(input_link(ELECTRICITY, origin(ELECTRICITY, boundary, t_streams), planned=planned,
                                custody=seg["custody"], transfer=transfer))
        seen.add(ELECTRICITY)
    for fb in (run.get("tea_inputs") or {}).get("feedstock_balance") or []:
        stream = fb.get("feedstock")
        if not stream or stream in seen:
            continue
        seen.add(stream)
        qty = fb.get("purchased_t_per_year") if fb.get("purchased") else fb.get("on_site_t_per_year")
        links.append(input_link(stream, origin(stream, boundary, t_streams), custody=seg["custody"],
                                transfer=transfer, planned={"value": _f(qty), "unit": "t/yr",
                                                            "required": _f(fb.get("required_t_per_year")),
                                                            "source": f"TEA run {run.get('claim_id')} feedstock balance"}))
    for s in (transfer or {}).get("streams") or []:              # a transfer stream the TEA run does not name
        if s["stream"] not in seen:
            seen.add(s["stream"])
            links.append(input_link(s["stream"], origin(s["stream"], boundary, t_streams), custody=seg["custody"],
                                    transfer=transfer, planned={"value": _f(s.get("quantity")), "unit": s.get("unit"),
                                                                "source": f"internal transfer v{transfer['version_number']}"}))
    planned_t = None
    product = (cb.get("result") or {}).get("product") or {}
    cf = _f((cb.get("configuration") or {}).get("capacity_factor"))
    if _f(product.get("nameplate_t_per_year")) is not None and cf is not None:
        planned_t = round(_f(product["nameplate_t_per_year"]) * cf, 2)
    links.append(product_link(project, planned_t, seg["custody"], seg.get("tokens") or [], seg.get("contracts") or []))
    for link in links:
        link["label"] = catalogue_label(catalogue or [], link["stream"]) or link.get("label")
    return {"project_id": project["project_id"], "project_name": project.get("project_name"), "role": seg["role"],
            "phase": project.get("phase"), "power_model": project.get("power_model"),
            "tea_run": run.get("claim_id"), "cost_basis_version": cb.get("version_number"), "links": links}


def premium(molecules: list[str], rows: list[dict], currency: str) -> dict:
    """No premium is earned: zero until the attributes are verified. The registry's reference premiums for these
    products are reported by state only: a proposed row is not in force, and a row in another currency is not
    this project's figure."""
    mine = [r for r in rows if str(r.get("pathway") or "").upper() in {m.upper() for m in molecules if m}]
    in_force = [r for r in mine if r.get("state") == "approved"]
    proposed = [r for r in mine if r.get("state") == "proposed"]
    other_ccy = sorted({str(r.get("currency")) for r in mine if r.get("currency") and r.get("currency") != currency})
    ref = (f"{len(proposed)} reference premium(s) proposed for these products, {len(in_force)} in force"
           + ("; stated in another currency than this project's, so no figure is shown" if other_ccy else ""))
    return {"status": "PENDING", "applied": {"value": 0, "currency": currency},
            "label": "None earned: a premium stays at zero until the attributes are verified.",
            "reference": {"proposed": len(proposed), "in_force": len(in_force), "currencies": other_ccy,
                          "label": ref}}


def assemble(*, project: dict, segments: list[dict], evidence: list[dict], premium_rows: list[dict],
             rules: list[dict], currency: str, catalogue: Optional[list[dict]] = None) -> dict:
    """The one object the GreenMesh screen renders."""
    segs = [segment(s, catalogue) for s in segments]
    shown = [s for s in segments if not s.get("withheld")]
    totals = {k: sum(s["custody"][k] for s in shown) for k in ("periods", "closed_periods", "lots")}
    totals.update({k: round(sum(s["custody"][k] for s in shown), 3) for k in ("lot_kg", "allocated_kg")})
    recorded = totals["lots"] or totals["periods"]
    statement = (f"GreenMesh holds {totals['lots']} lot(s) in {totals['periods']} custody period(s) for this chain."
                 if recorded else
                 "Before production GreenMesh holds no attribute record for this chain. The links below are planned "
                 "from the cost bases, the TEA runs and the internal transfer. Nothing is certified and no premium "
                 "is earned.")
    ev = [{"project_id": e["project_id"], "key": e["evidence_key"],
           "label": CERT_EVIDENCE.get(e["evidence_key"], e["evidence_key"]), "status": e.get("status"),
           "verified": bool(e.get("verified_by")), "note": e.get("notes")}
          for e in evidence if e.get("evidence_key") in CERT_EVIDENCE]
    return {"project": project, "currency": currency, "statement": statement, "stage":
            "RECORDING" if recorded else "BEFORE_PRODUCTION", "segments": segs,
            "mass_balance": {**totals, "label": "Mass balance: inputs, lots and allocations by custody period"
                             if recorded else "Mass balance: no period is open; nothing to balance before "
                                              "production"},
            "evidence": ev,
            "premium": premium([s["project"].get("molecule") for s in shown], premium_rows, currency),
            "rules": [{"rule": r["rule_key"], "valid_from": r.get("valid_from"), "valid_to": r.get("valid_to"),
                       "legal_basis": r.get("legal_basis")} for r in rules],
            "rules_note": "Applied only to recorded production, and only if the scheme chosen is EU RFNBO. The rule "
                          "table is the Delegated Regulation as written, under targeted review.",
            "not_built": NOT_BUILT}
