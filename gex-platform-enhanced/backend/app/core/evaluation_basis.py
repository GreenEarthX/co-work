"""A project's evaluation basis: the currency and the ONE rate its figures are stated in (JML, 29 Nov 2026).

India demo v4, decisions D1 and D2 (`demo/india_h2_meoh/AUDIT_V4.md`; alembic 134). Before: the TEA discounted at the
cost basis's `wacc_pct`, the returns at a WACC the PF engine derived from the capital stack, and the currency was
fixed in code, so one project showed a levelised cost at 10 % and an NPV at 7.9 %.

Now the owner states, once per project: {currency, rate, rate_basis, source}. The chain reads it (later steps of
D1): the cost basis's currency, the TEA's discount rate, the rate the returns' NPV and IRR are reported against, the
consolidated view's rate. It is the OWNER's rate, never a GEX hurdle. GEX converts nothing: a project states one
currency, and a record in another is refused.

Who: the owner's CEO or CFO states it (the functions that read financial plans, core/financial_plans.py); the owner
(and its delegated engineer, in the owner's tenant) reads it. The database keeps every statement, numbered
(`evaluation_basis_history`, written by trigger only).
"""
from __future__ import annotations

import json
import re
from typing import Optional

KIND = "evaluation_basis"
RATE_BASES = ("nominal", "real")
_CCY = re.compile(r"^[A-Z]{3}$")


class BasisError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def validate(body: dict) -> dict:
    """The payload to store, or BasisError. A rate is a fraction (0.10 = 10 %), never a percentage."""
    body = body or {}
    unknown = sorted(set(body) - {"currency", "rate", "rate_basis", "source"})
    if unknown:
        raise BasisError("UNKNOWN_FIELD", f"Not part of an evaluation basis: {', '.join(unknown)}.")
    ccy = str(body.get("currency") or "").strip().upper()
    if not _CCY.match(ccy):
        raise BasisError("CURRENCY", "State the currency as a three-letter ISO code (e.g. USD).")
    rate = body.get("rate")
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not (0 <= rate < 1):
        raise BasisError("RATE", "State the rate as a fraction from 0 to below 1 (0.10 is 10 %).")
    if body.get("rate_basis") not in RATE_BASES:
        raise BasisError("RATE_BASIS", "Say whether the rate is nominal or real.")
    source = str(body.get("source") or "").strip()
    if not source:
        raise BasisError("SOURCE_REQUIRED", "Say where the rate comes from (e.g. the sponsor's screening hurdle).")
    return {"currency": ccy, "rate": float(rate), "rate_basis": body["rate_basis"], "source": source}


def _conn(tenant: str):
    from app.core.db_backend import domain_connection, domain_is_postgres, require_postgres
    require_postgres(domain_is_postgres(), "The evaluation basis", "DOMAIN_DB_BACKEND")
    return domain_connection(company_id=tenant)


def current(project_id: str, tenant: str) -> Optional[dict]:
    """The basis in force, read in `tenant` (the owner's), or None when none is stated."""
    conn = _conn(tenant)
    try:
        row = conn.execute("SELECT payload, source, updated_at FROM project_dataset WHERE project_id = ? AND kind = ?",
                           [project_id, KIND]).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    payload = row["payload"] if isinstance(row["payload"], dict) else json.loads(row["payload"])
    return {**payload, "stated_at": str(row["updated_at"])}


def history(project_id: str, tenant: str) -> list[dict]:
    conn = _conn(tenant)
    try:
        rows = conn.execute("SELECT version, payload, written_at FROM evaluation_basis_history WHERE project_id = ? "
                            "ORDER BY version", [project_id]).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        payload = r["payload"] if isinstance(r["payload"], dict) else json.loads(r["payload"])
        out.append({**payload, "version": r["version"], "written_at": str(r["written_at"])})
    return out


def state(project_id: str, tenant: str, body: dict, *, user_id: str) -> dict:
    """Record a new statement (the database numbers it and keeps the previous one)."""
    payload = {**validate(body), "stated_by": user_id}
    conn = _conn(tenant)
    try:
        conn.execute("INSERT INTO project_dataset (project_id, kind, payload, source) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT (project_id, kind) DO UPDATE SET payload = EXCLUDED.payload, "
                     "source = EXCLUDED.source, updated_at = now()",
                     [project_id, KIND, json.dumps(payload), payload["source"]])
        conn.commit()
    finally:
        conn.close()
    return current(project_id, tenant)
