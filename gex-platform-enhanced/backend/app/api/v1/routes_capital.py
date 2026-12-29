"""
Capital eligibility and counterparty decisions (GEX v5 Phase 2).

  GET  /api/v1/capital-eligibility/{project_id}
  GET  /api/v1/capital-policies[?project_id=]                       the rules this caller may read
  POST /api/v1/capital-policies                                     propose (GEX default, or a bank's own)
  POST /api/v1/capital-policies/entered                             an owner states a non-client bank's rule
  POST /api/v1/capital-policies/{rule_id}/approve|reject|withdraw
  POST /api/v1/capital-decisions/{project_id}                       record step 4, 5 or 6
  POST /api/v1/capital-decisions/{project_id}/{event_id}/confirm    the second person (5, 6)
  POST /api/v1/capital-decisions/{project_id}/{event_id}/withdraw

Readers: the owner's CEO, CFO and COO (financial plans); a capital provider with
access to the project, for its own institution only; GEX staff. Writers: that
capital provider, or GEX staff. PostgreSQL only.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from app.core import capital_decisions as cd
from app.core import capital_eligibility as ce
from app.core import capital_policy as cp
from app.core import financial_plans as fp
from app.core import pre_fid_access, readiness
from app.core.bankability_engine import CAPITAL_TYPE_LABELS, GATE_INDEX, STATE_ORDER
from app.core.request_tenant import payload_from_request

router = APIRouter()
_PROVIDER_SERVICES = {"BANK", "DFI", "INSURER", "INVESTOR"}
_DECIDER_FUNCTIONS = {"EXECUTIVE", "FINANCE_TREASURY"}


def _connection(company_id: Optional[str]):
    from app.core.db_backend import PLATFORM_ADMIN, fuelref_connection, fuelref_is_postgres
    if not fuelref_is_postgres():
        raise HTTPException(status_code=503, detail={"code": "POSTGRES_REQUIRED",
                                                     "message": "Capital eligibility needs PostgreSQL."})
    return fuelref_connection(company_id=company_id or None)


def _is_bank(payload: dict) -> bool:
    return bool(payload.get("company_id")) and payload.get("service_type") in _PROVIDER_SERVICES


def _decides(payload: dict) -> bool:
    return payload.get("business_function") in _DECIDER_FUNCTIONS


def _refused() -> HTTPException:
    return HTTPException(status_code=403, detail=fp.refusal())


def _provider_with_access(conn, payload: dict, project_id: str) -> bool:
    company = payload.get("company_id")
    if not company or payload.get("service_type") not in _PROVIDER_SERVICES:
        return False
    row = conn.execute("SELECT app_company_has_project_access(?, ?) AS ok",
                       (project_id, company)).fetchone()
    return bool(dict(row)["ok"])


@router.get("/capital-eligibility/{project_id}")
async def eligibility(project_id: str, request: Request):
    payload = payload_from_request(request) or {}
    access = pre_fid_access.resolve(request, project_id)
    admin = bool(payload.get("is_platform_admin"))
    company = payload.get("company_id")
    from app.core.db_backend import PLATFORM_ADMIN
    conn = _connection(PLATFORM_ADMIN if admin else company)
    try:
        owner = fp.reads_financial_plans(access.basis, payload)
        provider = not owner and not admin and _provider_with_access(conn, payload, access.project_id)
        if not (owner or admin or provider):
            raise _refused()
        snapshot, evaluated_at, stamp = await readiness.current(access.project_id)
        events = cd.events_for(conn, access.project_id)
        if provider:
            events = [e for e in events if e["institution_id"] == company]
            names = [company]
        else:
            # "GEX" is the default view: who might be interested, on GEX's assumptions.
            names = [cp.GEX] + ce.institutions(conn, access.project_id, events)
        ladders = []
        for name in names:
            for instrument in cp.INSTRUMENTS:
                ladder = ce.evaluate(conn, snapshot=snapshot, supports_judgement=stamp["supports_judgement"],
                                     institution_id=name, instrument=instrument,
                                     project_id=access.project_id, events=events)
                ladder["decision_eligible"] = ladder["step_1_potential_eligibility"] is True
                ladders.append(ladder)
    finally:
        conn.close()
    return {"project_id": access.project_id, "evaluated_at": evaluated_at, "readiness": stamp,
            "instruments": CAPITAL_TYPE_LABELS, "ladders": ladders,
            "you": {"role": "gex" if admin else "provider" if provider else "owner",
                    "user_id": payload.get("user_id"), "company_id": company,
                    "can_record": admin or (provider and _decides(payload))}}


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")          # who recorded it comes from the token
    institution_id: str
    instrument: str
    step: int
    decided_at: str
    evidence_sha256: str
    conditions: Optional[str] = None
    notes: Optional[str] = None


class Reason(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str


def _write(request: Request, project_id: str, act):
    """Run one write as the caller. `act(conn, actor, access, institution)` checks and writes."""
    payload = payload_from_request(request) or {}
    actor, company = payload.get("user_id"), payload.get("company_id")
    access = pre_fid_access.resolve(request, project_id)
    admin = bool(payload.get("is_platform_admin"))
    if not actor:
        raise HTTPException(status_code=401, detail="authenticated identity required")
    from app.core.db_backend import PLATFORM_ADMIN
    conn = _connection(PLATFORM_ADMIN if admin else company)
    try:
        if not admin and not (payload.get("business_function") in _DECIDER_FUNCTIONS
                              and _provider_with_access(conn, payload, access.project_id)):
            raise _refused()
        result = act(conn, actor, access.project_id, None if admin else company)
        conn.commit()
        return result
    except cp.PolicyError as exc:
        conn.rollback()
        raise HTTPException(status_code=exc.status, detail=str(exc))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _own_event(conn, event_id: str, project_id: str, company: Optional[str]) -> None:
    event = cd.get_event(conn, event_id)
    if not event or event["project_id"] != project_id or (company and event["institution_id"] != company):
        raise cp.PolicyError(f"no capital decision {event_id}", 404)


@router.post("/capital-decisions/{project_id}", status_code=201)
def record_decision(project_id: str, body: DecisionInput, request: Request):
    def act(conn, actor, pid, company):
        if company and body.institution_id != company:
            raise _refused()
        return cd.record(conn, project_id=pid, actor=actor, **body.model_dump())
    return _write(request, project_id, act)


@router.post("/capital-decisions/{project_id}/{event_id}/confirm")
def confirm_decision(project_id: str, event_id: str, request: Request):
    def act(conn, actor, pid, company):
        _own_event(conn, event_id, pid, company)
        return cd.confirm(conn, event_id, actor)
    return _write(request, project_id, act)


@router.post("/capital-decisions/{project_id}/{event_id}/withdraw")
def withdraw_decision(project_id: str, event_id: str, body: Reason, request: Request):
    def act(conn, actor, pid, company):
        _own_event(conn, event_id, pid, company)
        return cd.withdraw(conn, event_id, actor, body.reason)
    return _write(request, project_id, act)


# ── Policy rules ────────────────────────────────────────────────────────────

_LABEL_OF_CONDITION = {
    "required_gates": "Gates required",
    "dscr_min": "Minimum P90 debt service cover",
    "offtake_coverage_min": "Minimum offtake coverage",
    "maturity_min": "Minimum maturity state",
    "financing_model": "Financing model",
    "offtake_ladder_min": "Minimum offtake commitment (O0 to O7)",
    "epc_ladder_min": "Minimum EPC commitment (E0 to E6)",
}


def _words(code: str) -> str:
    return code.replace("_", " ").capitalize()


def _choices() -> dict[str, list[dict[str, str]]]:
    """What the value drop-down offers. For the two figures these are the usual
    steps, not a limit: the screen also takes another number."""
    def option(value: str, label: Optional[str] = None) -> dict[str, str]:
        return {"value": value, "label": label or value}

    return {
        "required_gates": [option(g, f"{g.split('_')[0]} {d.name}") for g, d in GATE_INDEX.items()],
        "dscr_min": [option(f"{x / 100:g}", f"{x / 100:.2f}") for x in range(100, 201, 5)],
        "offtake_coverage_min": [option(f"{x / 100:g}", f"{x}%") for x in range(5, 101, 5)],
        "maturity_min": [option(s.value, _words(s.value)) for s in STATE_ORDER],
        "financing_model": [option(m, _words(m)) for m in cp.FINANCING_MODELS],
        "offtake_ladder_min": [option(f"O{i}") for i in range(8)],
        "epc_ladder_min": [option(f"E{i}") for i in range(7)],
    }


class RuleInput(BaseModel):
    """The level and the institution follow from who is calling, so they are not fields."""
    model_config = ConfigDict(extra="forbid")
    instrument: str
    condition: str
    value: str
    source_name: str
    project_id: Optional[str] = None
    note: Optional[str] = None


class EnteredRuleInput(RuleInput):
    institution_id: str
    project_id: str


def _run_rules(company_id: Optional[str], act):
    conn = _connection(company_id)
    try:
        result = act(conn)
        conn.commit()
        return result
    except cp.PolicyError as exc:
        conn.rollback()
        raise HTTPException(status_code=exc.status, detail=str(exc))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _rule_writer(request: Request) -> tuple[dict, str, Optional[str]]:
    """(payload, actor, connection tenant) for GEX staff or a capital provider."""
    payload = payload_from_request(request) or {}
    actor = payload.get("user_id")
    if not actor:
        raise HTTPException(status_code=401, detail="authenticated identity required")
    if payload.get("is_platform_admin"):
        from app.core.db_backend import PLATFORM_ADMIN
        return payload, actor, PLATFORM_ADMIN
    if not (_is_bank(payload) and _decides(payload)):
        raise _refused()
    return payload, actor, payload["company_id"]


@router.get("/capital-policies")
def list_rules(request: Request, project_id: Optional[str] = None):
    payload = payload_from_request(request) or {}
    admin, company = bool(payload.get("is_platform_admin")), payload.get("company_id")
    owner = False
    if project_id:
        access = pre_fid_access.resolve(request, project_id)
        project_id = access.project_id
        owner = fp.reads_financial_plans(access.basis, payload)
    role = "gex" if admin else "bank" if _is_bank(payload) else "owner" if owner else None
    if role is None:
        raise _refused()
    from app.core.db_backend import PLATFORM_ADMIN

    def act(conn):
        sql = "SELECT * FROM capital_policy_rule WHERE state IN ('proposed', 'approved', 'entered')"
        args: tuple = ()
        if project_id:
            sql += " AND (project_id IS NULL OR project_id = ?)"
            args = (project_id,)
        return [dict(r) for r in conn.execute(
            sql + " ORDER BY institution_id, instrument, condition, level", args).fetchall()]

    rules = _run_rules(PLATFORM_ADMIN if admin else company, act)
    return {"rules": rules, "instruments": CAPITAL_TYPE_LABELS, "conditions": _LABEL_OF_CONDITION,
            "choices": _choices(),
            "labels": cp.LABELS, "you": {"role": role, "user_id": payload.get("user_id"),
                                         "company_id": company,
                                         "can_write": admin or _decides(payload)}}


@router.post("/capital-policies", status_code=201)
def propose_rule(body: RuleInput, request: Request):
    payload, actor, tenant = _rule_writer(request)
    if payload.get("is_platform_admin"):
        if body.project_id:
            raise HTTPException(status_code=422, detail="a GEX default has no project")
        level, institution = cp.GEX_DEFAULT, cp.GEX
    else:
        level = cp.BANK_PROJECT if body.project_id else cp.BANK
        institution = payload["company_id"]
    return _run_rules(tenant, lambda conn: cp.propose(
        conn, level=level, institution_id=institution, actor=actor, **body.model_dump()))


@router.post("/capital-policies/entered", status_code=201)
def enter_rule(body: EnteredRuleInput, request: Request):
    payload = payload_from_request(request) or {}
    access = pre_fid_access.resolve(request, body.project_id)
    if not (payload.get("user_id") and fp.reads_financial_plans(access.basis, payload)):
        raise _refused()
    fields = {**body.model_dump(), "project_id": access.project_id}
    return _run_rules(payload["company_id"],
                      lambda conn: cp.enter(conn, actor=payload["user_id"], **fields))


@router.post("/capital-policies/{rule_id}/approve")
def approve_rule(rule_id: str, request: Request):
    _, actor, tenant = _rule_writer(request)
    return _run_rules(tenant, lambda conn: cp.approve(conn, rule_id, actor))


@router.post("/capital-policies/{rule_id}/reject")
def reject_rule(rule_id: str, body: Reason, request: Request):
    _, actor, tenant = _rule_writer(request)
    return _run_rules(tenant, lambda conn: cp.reject(conn, rule_id, actor, body.reason))


@router.post("/capital-policies/{rule_id}/withdraw")
def withdraw_rule(rule_id: str, body: Reason, request: Request):
    payload = payload_from_request(request) or {}
    actor, company = payload.get("user_id"), payload.get("company_id")
    if not actor:
        raise HTTPException(status_code=401, detail="authenticated identity required")
    from app.core.db_backend import PLATFORM_ADMIN
    admin = bool(payload.get("is_platform_admin"))
    if not (admin or _decides(payload)):
        raise _refused()
    # Row-level security decides whose rows this tenant may change.
    return _run_rules(PLATFORM_ADMIN if admin else company,
                      lambda conn: cp.withdraw(conn, rule_id, actor, body.reason))
