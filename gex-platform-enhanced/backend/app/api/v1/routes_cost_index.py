"""
Recording a cost-index observation (R2/R3, 3 Dec 2026).
===================================================================================================
One write, and it lives here rather than on the GEX staff console because that console is GET-only
and a test pins it (`test_gex_console_pg.py::...router.routes ... methods <= {"GET", "HEAD"}`).
Reading the record is `GET /api/v1/gex-console/cost-indices`.

WHO. GEX platform administrators only. GEX curates its own reference data; a tenant has no business
writing an index level, and `cost_index_observation` carries no tenant column to scope it by.

WHAT THE DATABASE ENFORCES, not this route: the period must match the index's declared frequency; a
revision must cite a row of the same index and period; a DERIVED level must say how it was derived;
one original per period. Migration 136 holds those triggers and `gex_app` has SELECT and INSERT
only, so a bad write is refused rather than corrected here.

APPEND-ONLY. There is no PUT and no DELETE, deliberately. A value the publisher restates is a new
observation citing the old one with `revision_of`, which is why the screen asks for a reason.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter()


class ObservationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period:       str = Field(min_length=4, max_length=7)
    value:        float = Field(gt=0)
    kind:         str = Field(default="PUBLISHED")
    source:       str = Field(min_length=1)
    published_at: Optional[str] = None
    revision_of:  Optional[str] = None
    note:         Optional[str] = None


def _require_staff(request: Request) -> dict:
    payload = getattr(request.state, "user_payload", None) or {}
    if not (payload.get("user_id") or payload.get("sub")):
        raise HTTPException(status_code=401, detail="Authentication required")
    if not payload.get("is_platform_admin"):
        raise HTTPException(status_code=403, detail={
            "code": "GEX_STAFF_ONLY",
            "message": "Recording a cost-index observation is GEX platform administration."})
    return payload


@router.post("/{code}/observations", status_code=201)
async def record_observation(code: str, body: ObservationIn, request: Request) -> dict[str, Any]:
    """Record one observation of a registered cost index.

    The actor is the token's user, never a field in the body -- the same rule as evidence review.
    """
    payload = _require_staff(request)
    actor = str(payload.get("user_id") or payload.get("sub"))

    from app.core import cost_index as ci
    from app.core.db_backend import fuelref_connection

    conn = fuelref_connection(company_id="PLATFORM_ADMIN")   # curating GEX-held reference data
    try:
        ix = ci.index(conn, code)
        if ix is None:
            raise HTTPException(status_code=404, detail={
                "code": "NO_SUCH_INDEX",
                "message": f"No cost index {code!r} is registered. Register it first."})
        try:
            out = ci.record(conn, {"index_code": code, **body.model_dump()}, actor=actor)
        except ci.CostIndexError as exc:
            raise HTTPException(status_code=422, detail={
                "code": "OBSERVATION_REFUSED", "message": str(exc)}) from exc
        except Exception as exc:                       # the database's own triggers and constraints
            conn.rollback()
            raise HTTPException(status_code=422, detail={
                "code": "OBSERVATION_REFUSED", "message": str(exc)}) from exc
        conn.commit()
        return {"index_code": code, "obs_id": str(out["obs_id"]), "period": body.period,
                "kind": body.kind.upper(), "recorded_by": actor,
                "note": "Recorded. The series is append-only: this row cannot be edited, only "
                        "revised by a later row citing it."}
    finally:
        conn.close()
