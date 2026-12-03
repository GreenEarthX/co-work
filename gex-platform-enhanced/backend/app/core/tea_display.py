"""How a stored TEA run is SHOWN (JML's operating-costs review, 24 Nov 2026).

Display only: nothing here changes a stored run. The screen (frontend features/finance/teaDisplay.ts) and
the workbook (core/tea_report_workbook.py) apply the same rules:

  · a forward index year is the GEX index, never "CEPCI" (measured years keep the CEPCI name);
  · people appear by name and organisation from their records, never by the email-derived user id;
  · a time is stored UTC (ISO-8601 with +00:00) and shown in the viewer's zone with its offset, plus UTC in exports;
  · a feedstock line states required, self-supplied and purchased tonnes, and the price's registry row;
  · a version-dependent note is keyed to the run's STORED OpenPyTEA version, never fixed text.
Findings: docs/reviews/TEA_opcost_review_findings.md.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
FORWARD_RE = re.compile(r"^CEPCI\s+(\d{4})\s*\(Gabillon forward(?:,\s*row\s+[0-9a-f-]+)?\)\s*$", re.I)


# ── index labels ────────────────────────────────────────────────────────────────

def index_label(basis: Optional[str]) -> str:
    """'CEPCI 2026 (Gabillon forward, row …)' -> 'GEX index 2026 (forward, Gabillon P-forward, approved)'.
    A measured year ('CEPCI 2024') keeps its name. The row id stays in the record, not in the label."""
    s = str(basis or "").strip()
    m = FORWARD_RE.match(s)
    return f"GEX index {m.group(1)} (forward, Gabillon P-forward, approved)" if m else s


def forward_default_name(name: str) -> str:
    """defaults_used name 'cepci_forward.2026' -> 'GEX index forward 2026' (the stored key is unchanged)."""
    m = re.match(r"^cepci_forward\.(\d{4})$", str(name or ""))
    return f"GEX index forward {m.group(1)}" if m else name


def forward_basis_text(basis: str) -> str:
    """A forward row's stored basis names the CEPCI it was calibrated on; the forward VALUE must not
    carry that name, so the history is called what it is: the published index."""
    return re.sub(r"\bCEPCI\b", "published cost index", str(basis or ""))


# ── people and time ─────────────────────────────────────────────────────────────

def initials(name: Optional[str]) -> str:
    return "".join(p[0].upper() for p in re.split(r"[\s\-]+", str(name or "")) if p)


def person_label(people: dict, user_id: Optional[str]) -> str:
    """'Lisa Friedrich, HamburgOne.com'. A user with no record shows 'unknown user', never the id."""
    if not user_id:
        return "not recorded"
    p = people.get(user_id) or {}
    if not p.get("name"):
        return "unknown user"
    org = f", {p['organisation']}" if p.get("organisation") else ""
    notice = f" ({p['organisation_notice']})" if p.get("organisation_notice") else ""
    return f"{p['name']}{org}{notice}" + (" (TEST firm: its reviews count only on TEST projects)" if p.get("is_test_firm") else "")


def parse_utc(iso: Optional[str]) -> Optional[datetime]:
    if not iso:
        return None
    dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    return dt if dt.tzinfo else None          # no offset = cannot be placed in time; never guessed


def format_time(iso: Optional[str], tz_name: Optional[str] = None, with_utc: bool = True) -> str:
    """'2026-11-21 00:07 CET (UTC+01:00) · 2026-11-20 23:07 UTC'. Without a zone, UTC only."""
    dt = parse_utc(iso)
    if dt is None:
        return "time not recorded"
    utc = dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if not tz_name:
        return utc
    from zoneinfo import ZoneInfo
    local = dt.astimezone(ZoneInfo(tz_name))
    off = local.strftime("%z")
    shown = f"{local:%Y-%m-%d %H:%M} {local.tzname()} (UTC{off[:3]}:{off[3:]})"
    return f"{shown} · {utc}" if with_utc else shown


# ── feedstock lines ─────────────────────────────────────────────────────────────

def feed_line(stream: str, balance: Iterable[dict], stored_source: Optional[str], refs: dict,
              people: dict) -> str:
    """'required 61,875 t/yr · self-supplied 50,000 · purchased 11,875 (shortfall) · price: registry …'.
    'shortfall' only when 0 < self-supplied < required; 'purchased in full' when nothing is self-supplied.
    A stream with no balance row shows its stored source unchanged."""
    row = next((b for b in balance or [] if b.get("feedstock") == stream), None)
    price = price_source(stored_source, refs, people)
    if not row:
        return price or str(stored_source or "")
    req = row.get("required_t_per_year") or 0.0
    own = row.get("on_site_t_per_year") or 0.0
    bought = row.get("purchased_t_per_year")
    if bought is None:
        bought = max(req - own, 0.0)
    if own <= 0:
        how = "purchased in full"
    elif own < req:
        how = "shortfall"
    else:
        how = "self-supplied in full"
    parts = [f"required {req:,.0f} t/yr", f"self-supplied {min(own, req):,.0f}",
             f"purchased {bought:,.0f} ({how})"]
    if price:
        parts.append(f"price: {price}")
    return " · ".join(parts)


def price_source(stored_source: Optional[str], refs: dict, people: dict) -> str:
    """The registry row a stated price cites, with its approver's initials and date; else the stored text."""
    s = str(stored_source or "")
    m = UUID_RE.search(s)
    ref = refs.get(m.group(0)) if m else None
    if not ref:
        return s
    # a person's initials when the approver is an account; else the record's own words (an approval made
    # before 19 Nov 2026 by script carries free text), never invented
    who = (initials((people.get(ref.get("approved_by")) or {}).get("name"))
           or (f'"{ref["approved_by"]}"' if ref.get("approved_by") else "approver not recorded"))
    when = str(ref.get("approved_at") or "")[:10] or "date not recorded"
    unit = f" {ref['unit']}" if ref.get("unit") else ""
    val = ref.get("value_base")
    shown = f" {val:g}{unit}" if isinstance(val, (int, float)) else ""
    return (f"registry {ref.get('parameter_key')}{(' ' + ref['region']) if ref.get('region') else ''}{shown}, "
            f"approved {who} {when} ({m.group(0)[:8]})")


# ── version-keyed notes ─────────────────────────────────────────────────────────

def _ver(v: Optional[str]) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split(".")[:3])
    except (TypeError, ValueError):
        return ()


def version_label(v: Optional[str]) -> str:
    return f"OpenPyTEA {v}" if v else "OpenPyTEA version not recorded"


def wc_interest_note(engine_version: Optional[str]) -> str:
    """Interest on working capital, by the version that priced the run."""
    v = _ver(engine_version)
    if not v:
        return "version not recorded"
    return "none by default from OpenPyTEA 3.1" if v >= (3, 1) else "OpenPyTEA 3.0 charged the discount rate"


def default_basis_for(name: str, basis: str, engine_version: Optional[str]) -> str:
    """Strip version history written into an old run's stored basis; add the note keyed to its version."""
    if name.endswith("working_capital_interest"):
        return f"x working capital ({wc_interest_note(engine_version)})"
    return basis


# ── readers (chain read) ────────────────────────────────────────────────────────

def read_people(user_ids: Iterable[str]) -> dict[str, dict]:
    """{user_id: {name, organisation}} from auth_users + tenants (neither carries row security)."""
    ids = sorted({u for u in user_ids if u})
    if not ids:
        return {}
    from sqlalchemy import text
    from app.db.session import get_sync_engine
    try:
        with get_sync_engine().connect() as conn:
            rows = conn.execute(text(
                "SELECT u.user_id, u.user_name, t.company_name, f.firm_kind, f.is_test, n.notice FROM auth_users u "
                "LEFT JOIN tenants t ON t.company_id = u.company_id "
                "LEFT JOIN reviewer_firm f ON f.company_id = u.company_id "
                "LEFT JOIN organisation_notice n ON n.company_id = u.company_id WHERE u.user_id = ANY(:ids)"),
                {"ids": ids}).mappings().all()
    except Exception:                    # names are display only: unreadable -> 'unknown user', never the id
        return {}
    # A reviewer's organisation is its firm (130): name and kind, and TEST when it is a fixture.
    # An organisation's notice (131), e.g. "Illustrative — not affiliated with …", travels with its name.
    return {r["user_id"]: {"name": r["user_name"], "organisation": r["company_name"],
                           "organisation_notice": r["notice"],
                           "firm_kind": r["firm_kind"], "is_test_firm": bool(r["is_test"])} for r in rows}


def read_refs(texts: Iterable[str]) -> dict[str, dict]:
    """Registry rows cited by uuid in stored source texts (reference data: readable by all)."""
    ids = sorted({m.group(0) for t in texts for m in UUID_RE.finditer(str(t or ""))})
    if not ids:
        return {}
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection()
    try:
        marks = ",".join("?" for _ in ids)
        rows = conn.execute(f"SELECT ref_id, parameter_key, region, value_base, unit, state, approved_by, "
                            f"approved_at FROM reference_parameter WHERE ref_id IN ({marks})", tuple(ids)).fetchall()
        return {r["ref_id"]: {k: (float(r[k]) if k == "value_base" and r[k] is not None else r[k])
                              for k in ("parameter_key", "region", "value_base", "unit", "state", "approved_by",
                                        "approved_at")} for r in rows}
    except Exception:
        return {}
    finally:
        conn.close()


def run_display(bases: list[dict]) -> None:
    """Attach `people` and `registry_refs` to each run for display (chain read and workbook)."""
    sources = []
    for b in bases:
        q = ((b.get("tea_inputs") or {}).get("request") or {}).get("quote_plant") or {}
        sources += [v.get("source") for v in (q.get("variable_opex") or {}).values()]
    refs = read_refs(sources)
    people = read_people([u for b in bases for u in (b.get("run_by"), b.get("approved_by"))]
                         + [r.get("approved_by") for r in refs.values()])
    instructions = {}
    for pid in {b.get("project_id") for b in bases if b.get("approved_by")}:
        from app.core.reviewer_appointments import latest_instructions
        instructions[pid] = latest_instructions(pid)
    for b in bases:
        b["people"] = people
        b["registry_refs"] = refs
        # Who hired the reviewer of this run (JML, 24 Nov 2026: "owner may hire; labelled").
        mine = [v for k, v in instructions.get(b.get("project_id"), {}).items()
                if b.get("approved_by") and k.startswith(f"{b['approved_by']}:")]
        b["review_instruction"] = mine[-1] if mine else None
