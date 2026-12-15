"""
Reference data registry API — /api/v1/reference. Schema: alembic 061.

Reads are open to every authenticated caller: reference data is the same for all
tenants. Every write is GEX staff only (`is_platform_admin`), which is also what
RLS requires — the staff caller's connection runs as PLATFORM_ADMIN through the
request-bound tenant, so no escalated connection is opened here. A tenant that
reached the SQL anyway would be refused by the policy.

Approval enforces separation of duties: the approver is not the proposer.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict

from app.core import reference_registry as reg
from app.core.reference_catalog import PARAMETERS, UNIT_FAMILIES
from app.core.request_tenant import payload_from_request

router = APIRouter()


class ProposalInput(BaseModel):
    parameter_key: str
    pathway: str = "ANY"
    region: str = "ANY"
    value_low: Optional[float] = None
    value_base: float
    value_high: Optional[float] = None
    unit: str
    currency: Optional[str] = None
    price_base_date: Optional[str] = None
    source_class: str
    source_name: str
    source_url: Optional[str] = None
    retrieved_at: Optional[str] = None
    valid_from: Optional[str] = None
    note: Optional[str] = None


def _staff(request: Request) -> str:
    payload = payload_from_request(request) or {}
    if not payload.get("is_platform_admin"):
        raise HTTPException(status_code=403, detail="GEX staff only: reference data is curated")
    actor = payload.get("user_id")
    if not actor:
        raise HTTPException(status_code=401, detail="authenticated identity required")
    return actor


def _conn(write: bool = False):
    if not reg.registry_available():
        raise HTTPException(status_code=503,
                            detail="the reference registry needs FUELREF_DB_BACKEND=postgres")
    if write:
        # The registry's write policies (061) admit only PLATFORM_ADMIN. Every write route has
        # passed _staff() first, so this is GEX curating GEX-held reference data, the same
        # bootstrap reason as entitlements; the use is logged by _tenant_context. Under the
        # caller's own company (greenearthx) an approval's UPDATE matched 0 rows and its version
        # insert was refused: from 19 Nov no on-screen approval was ever recorded (20 Nov).
        from app.core.db_backend import PLATFORM_ADMIN, fuelref_connection
        return fuelref_connection(company_id=PLATFORM_ADMIN)
    return reg._connection()


def _run(fn, *args, write: bool = False, **kwargs):
    # kwargs are forwarded to fn: index_window.propose takes its actor and the years examined
    # keyword-only, and silently dropping them would propose a row under the wrong name.
    conn = _conn(write)
    try:
        result = fn(conn, *args, **kwargs)
        if write:
            conn.commit()
        return result
    except reg.RegistryError as exc:
        conn.rollback()
        raise HTTPException(status_code=exc.status, detail=str(exc))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.get("/catalog")
def catalog():
    """The closed parameter catalog: keys, unit family and allowed units."""
    return [{"parameter_key": k, "family": d.family, "units": list(UNIT_FAMILIES[d.family]),
             "description": d.description} for k, d in sorted(PARAMETERS.items())]


@router.get("/parameters")
def list_parameters(key: Optional[str] = None, pathway: Optional[str] = None,
                    region: Optional[str] = None, as_of: Optional[str] = None):
    """Approved values in force on `as_of` (default today), filtered exactly."""
    return _run(reg.list_in_force, key, pathway, region, as_of)


@router.get("/resolve")
def resolve(key: str, pathway: str = "ANY", region: str = "ANY",
            as_of: Optional[str] = None):
    """The most specific value in force, falling back toward ANY. 404 if none."""
    row = _run(reg.resolve, key, pathway, region, as_of)
    if row is None:
        raise HTTPException(status_code=404,
                            detail=f"no approved {key} for {pathway}/{region}")
    return row


@router.get("/parameters/proposed")
def list_proposed(request: Request):
    """GEX staff: what awaits approval, beside what it would supersede (the staff console)."""
    _staff(request)
    return _run(reg.list_proposed)


@router.get("/parameters/{ref_id}")
def get_parameter(ref_id: str):
    row = _run(reg.get_row, ref_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"no reference row {ref_id}")
    return row


@router.post("/parameters", status_code=201)
def propose(body: ProposalInput, request: Request):
    actor = _staff(request)
    return _run(reg.propose, body.model_dump(), actor, write=True)


class IndexWindowProposal(BaseModel):
    """An estimation window, chosen on the console and put forward as a reference row.

    A dedicated route rather than the generic proposal, because a window's row has a shape a
    screen must not have to get right: `value_base` is the FIRST year, `value_low`/`value_high`
    are the range of first years examined, the unit is "-" and the key is built from the index
    and (in real terms) its deflator. Hand-assembling that is how a record ends up saying
    something nobody meant.

    `extra="forbid"` so the body cannot name the proposer: that comes from the token.
    """
    model_config = ConfigDict(extra="forbid")
    index_code: str
    first_year: int
    #: The first years the proposer actually looked at. Recorded as the row's low/high: a
    #: window chosen out of five is a different claim from one nobody compared.
    examined: list[int] = []
    deflator_code: Optional[str] = None
    note: Optional[str] = None


@router.post("/index-window")
def propose_index_window(body: IndexWindowProposal, request: Request):
    """Propose an estimation window. Proposing is NOT approving.

    `approve` refuses the proposer, so a second GEX administrator has to approve this one; and
    a second approved window for one index is refused outright, so whatever stands has to be
    withdrawn first. This route does neither -- it proposes and stops.
    """
    actor = _staff(request)
    from app.core import index_window as iw
    try:
        return _run(iw.propose, body.index_code, body.first_year, write=True,
                    actor=actor, examined=body.examined, deflator=body.deflator_code,
                    note=body.note)
    except iw.WindowChoiceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/parameters/{ref_id}/approve")
def approve(ref_id: str, request: Request):
    actor = _staff(request)
    return _run(reg.approve, ref_id, actor, write=True)


@router.post("/parameters/{ref_id}/reject")
def reject(ref_id: str, request: Request):
    actor = _staff(request)
    return _run(reg.reject, ref_id, actor, write=True)


class WithdrawalInput(BaseModel):
    """A withdrawal's reason, and nothing else.

    `extra="forbid"` so the body cannot name the actor: who withdrew it comes from the token,
    as it does for every other decision on this router.
    """
    model_config = ConfigDict(extra="forbid")
    reason: str


@router.post("/parameters/{ref_id}/withdraw")
def withdraw(ref_id: str, body: WithdrawalInput, request: Request):
    """Take back an approval (migration 139). The approver only, with a reason."""
    actor = _staff(request)
    return _run(reg.withdraw, ref_id, actor, body.reason, write=True)


@router.get("/versions/latest")
def latest_version():
    v = _run(reg.latest_version)
    if v is None:
        raise HTTPException(status_code=404, detail="no reference version")
    return v


@router.get("/versions/{version_id}")
def get_version(version_id: str):
    v = _run(reg.get_version, version_id)
    if v is None:
        raise HTTPException(status_code=404, detail=f"no reference version {version_id}")
    return v
