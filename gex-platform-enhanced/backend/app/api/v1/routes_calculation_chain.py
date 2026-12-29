"""
The calculation chain — saved cost basis -> reviewed TEA -> financing -> returns (JML, 18 Nov).
==============================================================================================
Three prefixes, because three different functions act (domain_authorization):

  /api/v1/cost-basis/{project_id}            projects domain (engineering acts)
     POST   /                                 save the current Cost Basis configuration
     POST   /{version_id}/tea                 run the TEA priced from that saved version
     GET    /workbook/template                the Cost Basis + TEA workbook (filled from the latest version)
     POST   /workbook/preview                 read a filled workbook: report, changes, nothing saved
     POST   /workbook/commit                  save exactly the previewed file as the next cost basis
  /api/v1/tea-review/{project_id}            verification domain (the reviewer acts)
     POST   /{claim_id}                       review a TEA base case run from a cost basis
  /api/v1/calculation-chain/{project_id}     finance domain (the owner's finance acts)
     GET    /                                 the whole chain, as recorded
     GET    /tea/{claim_id}/workbook          the published TEA case as a frozen workbook
     GET    /tea/{claim_id}/openpytea-config  the exact OpenPyTEA config of that run
     POST   /financing                        save a financing case on a reviewed TEA
     POST   /returns                          publish a returns version built from the chain

Rules: core/calculation_chain.py. Only the owner company writes. Only the owner and
the appointed independent engineer read: the chain is the client's, and GEX staff
do not read it (JML, 23 Nov 2026; R0P opens gates and evidence to them, nothing
else). The reviewer is an appointed independent engineer or the owner's finance
or executive function, never the person who saved the cost basis or ran the TEA.
Every response is no-store. Nothing here is shown to a shared reader: a bank
reads the returns version, which cites these records by id and hash.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from app.api.v1.routes_plant_builder import PlantConfigRequest, _equipment_to_dict, _serialize_result
from app.api.v1.routes_tea import ApprovalRequest, ComputeRequest, apply_approval, get_db, run_compute
from app.core import calculation_chain as cc
from app.core import cost_workbook as cw
from app.core import financial_plans as fp
from app.core import pre_fid_access
from app.core import technical_delegate as td
from app.core.request_tenant import payload_from_request

cost_basis_router = APIRouter(prefix="/api/v1/cost-basis", tags=["calculation-chain"])
review_router = APIRouter(prefix="/api/v1/tea-review", tags=["calculation-chain"])
chain_router = APIRouter(prefix="/api/v1/calculation-chain", tags=["calculation-chain"])

_JSON = ("configuration", "result", "terms", "review_conditions", "tea_inputs", "limitations", "open_issues",
         "declared", "funding_plan")


# ── plumbing ───────────────────────────────────────────────────────────────────

def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _refuse(e: cc.ChainError, status: int = 409) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": e.code, "message": e.message})


def _owner(request: Request, project_id: str, functions: frozenset, *,
           delegate_ok: bool = False) -> tuple[pre_fid_access.Access, dict]:
    """The owner's function, or (where `delegate_ok`) the outside engineer the owner delegated the
    technical record to (core/technical_delegate, E2). A delegate acts in the owner's tenant."""
    payload = payload_from_request(request) or {}
    if not payload.get("user_id"):
        raise HTTPException(status_code=401, detail="Authentication required")
    access = pre_fid_access.resolve(request, project_id)
    if delegate_ok and access.basis != "owner" and _delegated(payload, access.project_id):
        return replace(access, basis=td.BASIS), payload
    if access.basis != "owner" or payload.get("business_function") not in functions:
        raise HTTPException(status_code=403, detail={
            "code": "OWNER_ONLY",
            "message": "Only the project owner's " + ", ".join(sorted(f.lower() for f in functions))
                       + " function acts on its calculation chain."})
    return access, payload


def _delegated(payload: dict, project_id: str) -> bool:
    return (payload.get("business_function") in td.DELEGATE_FUNCTIONS and not payload.get("is_platform_admin")
            and td.is_delegate(payload.get("user_id"), project_id))


@contextmanager
def _tea_db(access, db):
    """Where TEA runs are read and written: the caller's connection, or for a technical delegate the
    owner's tenant (the runs are the owner's record; RLS would otherwise hide them from the delegate)."""
    if access.basis != td.BASIS:
        yield db
        return
    conn = _conn(access.owner_tenant)
    try:
        yield conn
    finally:
        conn.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row(r) -> dict:
    d = dict(r)
    for k in _JSON:
        if isinstance(d.get(k), str):
            try:
                d[k] = json.loads(d[k])
            except ValueError:
                pass
    for k in ("saved_at",):
        if d.get(k) is not None:
            d[k] = str(d[k])
    return d


def _conn(tenant: str):
    from app.core.db_backend import domain_connection, domain_is_postgres, require_postgres
    require_postgres(domain_is_postgres(), "The calculation chain", "DOMAIN_DB_BACKEND")
    return domain_connection(company_id=tenant)


def _evaluation_basis(access) -> Optional[dict]:
    """The owner's evaluation basis in force (alembic 134), read in the owner's tenant; None when none is stated."""
    from app.core import evaluation_basis as eb
    return eb.current(access.project_id, access.owner_tenant)


def _read(table: str, project_id: str, tenant: str) -> list[dict]:
    conn = _conn(tenant)
    try:
        rows = conn.execute(f"SELECT * FROM {table} WHERE project_id = ? ORDER BY version_number",
                            [project_id]).fetchall()
    finally:
        conn.close()
    return [_row(r) for r in rows]


def _one(table: str, project_id: str, tenant: str, version_id: str) -> dict:
    found = next((v for v in _read(table, project_id, tenant) if v["version_id"] == version_id), None)
    if found is None:
        raise HTTPException(status_code=404, detail=f"No such {table.replace('_', ' ')} on this project")
    return found


def _insert(table: str, tenant: str, record: dict) -> dict:
    cols = list(record)
    conn = _conn(tenant)
    try:
        conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                     [json.dumps(record[c]) if c in _JSON else record[c] for c in cols])
        conn.commit()
        return _row(conn.execute(f"SELECT * FROM {table} WHERE version_id = ?", [record["version_id"]]).fetchone())
    finally:
        conn.close()


def _insert_many(tenant: str, rows: list[tuple[str, dict]]) -> dict:
    """Insert several records in ONE transaction: all or none (19 Nov: a financing case and the
    workbook import that declared beside it are never left half-written). Returns the first."""
    conn = _conn(tenant)
    try:
        for table, record in rows:
            cols = list(record)
            conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                         [json.dumps(record[c]) if c in _JSON else record[c] for c in cols])
        table, record = rows[0]
        first = _row(conn.execute(f"SELECT * FROM {table} WHERE version_id = ?", [record["version_id"]]).fetchone())
        conn.commit()
        return first
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _test_world(owner_tenant: str) -> bool:
    """Whether this project is a TEST world (its owner is a TEST fixture company). Fails CLOSED: if the
    accounts cannot be read, a TEST review counts for nothing, as everywhere else."""
    from app.core import reviewer_authority as ra
    try:
        return ra.is_test_company(owner_tenant)
    except ra.AuthorityError:
        return False


def _base_case(db, claim_id: str, project_id: str) -> dict:
    row = db.execute("SELECT * FROM model_base_case WHERE claim_id=? AND project_id=?",
                     (claim_id, project_id)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="No such TEA base case on this project")
    return _row(row)


def _event(event_type: str, project_id: str, user_id: Optional[str], data: dict) -> None:
    try:
        from app.core.event_store import append_event
        append_event(event_type=event_type, aggregate_type="project", aggregate_id=project_id,
                     data=data, user_id=user_id)
    except Exception:  # noqa: BLE001 — the record stands; the trace failure is logged by the store
        pass


# ── 1. Save a cost basis ───────────────────────────────────────────────────────

@cost_basis_router.post("/{project_id}", status_code=201)
def save_cost_basis(project_id: str, body: PlantConfigRequest, request: Request, response: Response):
    """The server recomputes the result from the configuration and stores both."""
    _no_store(response)
    from app.core.plant_builder import (EQUIPMENT_CATALOG, CapacityFactorRequired, PlantConfiguration,
                                        get_plant_builder)

    access, payload = _owner(request, project_id, cc.COST_BASIS_FUNCTIONS, delegate_ok=True)
    configuration = {**body.model_dump(exclude={"project_id", "equipment"}),
                     "equipment": _equipment_to_dict(body.equipment)}
    try:                                   # the owner's evaluation basis (alembic 134): its currency and its rate
        configuration = cc.apply_evaluation_basis(configuration, _evaluation_basis(access),
                                                  rate_stated="wacc_pct" in body.model_fields_set)
    except cc.ChainError as e:
        raise _refuse(e, 422)
    catalogue = {i.id: i for i in EQUIPMENT_CATALOG}
    unknown = [e["equipment_id"] for e in configuration["equipment"] if e["equipment_id"] not in catalogue]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown equipment: {', '.join(unknown)}")
    try:
        result = get_plant_builder().build(PlantConfiguration(
            project_id=access.project_id, molecule=body.molecule, location_jurisdiction=body.location_jurisdiction,
            equipment=configuration["equipment"], power_price_eur_mwh=body.power_price_eur_mwh,
            water_price_eur_m3=body.water_price_eur_m3, labour_count=body.labour_count,
            labour_cost_eur_year=body.labour_cost_eur_year, insurance_pct_capex=body.insurance_pct_capex,
            contingency_pct=body.contingency_pct, target_market_price_eur_t=body.target_market_price_eur_t,
            wacc_pct=configuration["wacc_pct"], project_life_years=body.project_life_years,
            capacity_factor=body.capacity_factor))
        product = cc.product_output(configuration, catalogue)
    except CapacityFactorRequired as e:
        raise HTTPException(status_code=422, detail=str(e))
    except cc.ChainError as e:
        raise _refuse(e, 422)
    versions = _read("cost_basis_version", access.project_id, access.owner_tenant)
    record = cc.cost_basis_record(
        project_id=access.project_id, owner_tenant=access.owner_tenant, configuration=configuration,
        result=_serialize_result(result), product=product, catalogue_hash=cc.catalogue_sha256(EQUIPMENT_CATALOG),
        previous=versions[-1] if versions else None, saved_by=access.user_id,
        saved_by_function=payload.get("business_function"))
    stored = _insert("cost_basis_version", access.owner_tenant, record)
    _event("cost_basis.saved", access.project_id, access.user_id,
           {"version_id": stored["version_id"], "version_number": stored["version_number"],
            "content_sha256": stored["content_sha256"]})
    return cc.with_currency("cost_basis", stored)


# ── 1b. The workbook: template, preview, commit ───────────────────────────────
# One workbook, four tabs (Cost Basis, TEA inputs, Financing, Offtake). The preview reads
# them all and writes nothing; each tab is saved on its own call, by the function that may
# act on it, from exactly the previewed file.

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
OFFTAKE_FUNCTIONS = frozenset({"COMMERCIAL", "FINANCE_TREASURY", "EXECUTIVE"})


def _financing_functions() -> frozenset:
    from app.core.devex_share import PRODUCER_FUNCTIONS
    return PRODUCER_FUNCTIONS


def _workbook_functions() -> frozenset:
    return cc.COST_BASIS_FUNCTIONS | OFFTAKE_FUNCTIONS | _financing_functions()


def _catalogue() -> dict:
    from app.core.plant_builder import EQUIPMENT_CATALOG
    return {i.id: i for i in EQUIPMENT_CATALOG}


def _xlsx(data: bytes, name: str) -> Response:
    return Response(content=data, media_type=XLSX, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


def _imports(project_id: str, tenant: str, tab: str) -> list[dict]:
    conn = _conn(tenant)
    try:
        rows = conn.execute("SELECT * FROM workbook_import WHERE project_id = ? AND tab = ? ORDER BY imported_at",
                            [project_id, tab]).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        d = dict(r)
        if isinstance(d.get("declared"), str):
            d["declared"] = json.loads(d["declared"])
        out.append(d)
    return out


def _import_row(access, tab: str, parsed: dict, target_kind: str, target_ref: str,
                target_sha256: Optional[str], declared: dict) -> dict:
    import uuid
    return {"import_id": str(uuid.uuid4()), "project_id": access.project_id, "owner_tenant_id": access.owner_tenant,
            "tab": tab, "template_version": parsed["template_version"], "file_sha256": parsed["file_sha256"],
            "target_kind": target_kind, "target_ref": target_ref, "target_sha256": target_sha256,
            "declared": declared, "imported_by": access.user_id}


def _insert_import(conn, row: dict) -> None:
    cols = list(row)
    conn.execute(f"INSERT INTO workbook_import ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                 [json.dumps(row[c]) if c == "declared" else row[c] for c in cols])


def _offtake_card(project_id: str) -> dict:
    from app.api.v1.routes_bankability_proxy import _get_db
    from app.core.contract_tokens import card_view
    conn = _get_db()
    try:
        return (card_view(project_id, conn=conn).get("offtake") or {}).get("terms") or {}
    finally:
        conn.close()


def _reviewed_runs(db, project_id: str) -> list[dict]:
    return [_row(r) for r in db.execute(
        "SELECT * FROM model_base_case WHERE project_id=? AND state='verified' AND review_basis='INDEPENDENT' "
        "AND cost_basis_version_id IS NOT NULL ORDER BY created_at", (project_id,)).fetchall()]


@cost_basis_router.get("/{project_id}/workbook/template")
def workbook_template(project_id: str, request: Request, blank: bool = False, db: Any = Depends(get_db)):
    from app.core import finance_workbook as fw
    from app.core.contract_tokens import terms_hash
    access, _ = _owner(request, project_id, _workbook_functions(), delegate_ok=True)
    if blank:
        data = cw.template(_catalogue(), project_id=access.project_id, project_name=access.project_name or "",
                           currency=(_evaluation_basis(access) or {}).get("currency"))
        return _xlsx(data, f"GEX_workbook_{access.project_id}_blank.xlsx")
    cbs = _read("cost_basis_version", access.project_id, access.owner_tenant)
    if access.basis == td.BASIS:
        # The delegate edits the technical record only: no financing or offtake data leaves with it.
        data = cw.template(_catalogue(), project_id=access.project_id, project_name=access.project_name or "",
                           currency=(_evaluation_basis(access) or {}).get("currency"),
                           cost_basis=cbs[-1] if cbs else None)
        suffix = f"cb-v{cbs[-1]['version_number']}" if cbs else "current"
        return _xlsx(data, f"GEX_workbook_{access.project_id}_{suffix}_technical.xlsx")
    fins = _read("financing_case_version", access.project_id, access.owner_tenant)
    fin_decl = next((i["declared"] for i in reversed(_imports(access.project_id, access.owner_tenant, "financing"))
                     if fins and i["target_ref"] == fins[-1]["version_id"]), None)
    if fins and fin_decl is None:
        # a version saved on the screen carries no declaration: keep the case's last declared stack
        fin_decl = next((i["declared"] for i in reversed(_imports(access.project_id, access.owner_tenant, "financing"))
                         if (i["declared"] or {}).get("case_id") == fins[-1]["case_id"]), None)
    runs = _reviewed_runs(db, access.project_id)
    card = _offtake_card(access.project_id)
    off_decl = next((i["declared"] for i in reversed(_imports(access.project_id, access.owner_tenant, "offtake"))
                     if card and i["target_sha256"] == terms_hash(card)), None)
    data = cw.template(_catalogue(), project_id=access.project_id, project_name=access.project_name or "",
                           currency=(_evaluation_basis(access) or {}).get("currency"),
                       cost_basis=cbs[-1] if cbs else None,
                       financing=fw.fill_financing(fins[-1] if fins else None, fin_decl,
                                                   runs[-1]["claim_id"] if runs else None),
                       offtake=fw.fill_offtake(card, off_decl))
    suffix = f"cb-v{cbs[-1]['version_number']}" if cbs else "current"
    return _xlsx(data, f"GEX_workbook_{access.project_id}_{suffix}.xlsx")


async def _parse_upload(file: UploadFile, access, db) -> dict:
    """The workbook read in the project's currency (D1): messages about its amounts name it."""
    token = cw.DISPLAY_CCY.set(((_evaluation_basis(access) or {}).get("currency") or "EUR").upper())
    try:
        return await _parse_upload_in(file, access, db)
    finally:
        cw.DISPLAY_CCY.reset(token)


async def _parse_upload_in(file: UploadFile, access, db) -> dict:
    """Every tab, with what saving it would change and what would refuse it. Writes nothing."""
    from app.core.contract_tokens import terms_hash
    data = await file.read(cw.MAX_BYTES + 1)
    catalogue = _catalogue()
    try:
        parsed = cw.parse_all(data, catalogue=catalogue, project_id=access.project_id)
    except cw.WorkbookError as e:
        raise HTTPException(status_code=422, detail={"code": e.code, "message": e.message})
    tabs = parsed["tabs"]
    if access.basis == td.BASIS:
        for name in ("financing", "offtake"):
            tabs[name] = {"provided": False, "can_commit": False, "report": [],
                          "withheld": "A technical delegate saves the Cost Basis and TEA tabs only."}

    cb = tabs["cost_basis"]
    cbs = _read("cost_basis_version", access.project_id, access.owner_tenant)
    if cb["provided"] and cb["can_commit"]:
        try:                               # the evaluation basis decides the currency and the rate (alembic 134)
            cb["configuration"] = cc.apply_evaluation_basis(cb["configuration"], _evaluation_basis(access))
        except cc.ChainError as e:         # shown in the preview; the commit re-reads the file and refuses the same
            cb["can_commit"] = False
            cb["report"].append({"status": "CONFLICTING", "where": "Cost Basis", "field": e.code,
                                 "detail": e.message, "blocking": True})
    if cb["provided"]:
        cb["currency"] = cc.cost_basis_currency({"configuration": cb["configuration"]})
        cb["versus_current"] = cw.versus_current(cbs[-1] if cbs else None, cb["configuration"])
        cb["_previous"] = cbs[-1] if cbs else None
        if cb["can_commit"]:
            try:
                cb["result_preview"] = cw.compute_result(cb["configuration"], catalogue)
                cc.product_output(cb["configuration"], catalogue)
            except Exception as e:  # noqa: BLE001 — shown, not swallowed: the commit would refuse the same
                cb["can_commit"] = False
                cb["report"].append({"status": "CONFLICTING", "where": "Cost Basis", "field": "result",
                                     "detail": f"The cost basis cannot be computed: {e}", "blocking": True})
        if cb.get("versus_current", {}).get("unchanged"):
            cb["can_commit"] = False

    fin = tabs["financing"]
    if fin["provided"]:
        fins = _read("financing_case_version", access.project_id, access.owner_tenant)
        fin["_previous"] = fins[-1] if fins else None
        fin["_case_latest"] = None
        if fin.get("case_id"):
            same = [f for f in fins if f["case_id"] == fin["case_id"]]
            if not same:
                fin["report"].append({"status": "UNSUPPORTED", "where": "Financing", "field": "financing.case_id",
                                      "detail": f"No financing case {fin['case_id']} on this project: clear the "
                                                "cell to record a new case.", "blocking": True, "issue": False})
            else:
                fin["_case_latest"] = same[-1]
        base = None
        if fin.get("tea_claim_id"):
            row = db.execute("SELECT * FROM model_base_case WHERE claim_id=? AND project_id=?",
                             (fin["tea_claim_id"], access.project_id)).fetchone()
            if row is None:
                fin["report"].append({"status": "UNSUPPORTED", "where": "Financing", "field": "financing.tea_claim_id",
                                      "detail": f"No TEA run '{fin['tea_claim_id']}' on this project.",
                                      "blocking": True, "issue": False})
            else:
                base = _row(row)
        fin["_base"] = base
        fin["currency"] = cc.run_currency(base)            # D1: the case's amounts are in its TEA run's currency
        from app.core import funding
        fin["funding"] = funding.reconcile(fin["funding_plan"], base_case=base, terms=fin["terms"],
                                           gearing_policy=_gearing_policy())
        fin["limitations"] = (cc.draft_limitations(base, fin["terms"], test_world=_test_world(access.owner_tenant))
                             + fin["funding"]["limitations"])
        fin["would_save_as"] = "DRAFT"
        for l in fin["funding"]["limitations"]:
            fin["report"].append({"status": "CONFLICTING" if l["code"] in cc.STICKY_LIMITATIONS else "MISSING",
                                  "where": "Financing", "field": l["code"], "detail": l["detail"],
                                  "blocking": False, "issue": True})
        latest = fin["_case_latest"]
        if latest and latest.get("tea_claim_id") == fin.get("tea_claim_id") and \
                {k: v["value"] for k, v in fin["terms"].items()} == \
                {k: v["value"] for k, v in (latest.get("terms") or {}).items()} and \
                (fin["funding_plan"] == _plan_key(latest.get("funding_plan")) or
                 (not latest.get("funding_plan") and
                  _stack_key(fin["capital_sources"]) == _stack_key(_declared_stack(access, latest)))):
            fin["unchanged"] = True
        fin["can_commit"] = not any(r["blocking"] for r in fin["report"]) and not fin.get("unchanged")

    off = tabs["offtake"]
    if off["provided"]:
        current = _offtake_card(access.project_id)
        off["unchanged"] = off.get("card") is not None and terms_hash(off["card"]) == terms_hash(current)
        if off.get("card") and off["card"].get("buyers"):
            from app.api.v1.routes_bankability_proxy import _check_frame_buyers
            from app.core.commitment_terms import TermsValidationError
            try:
                _check_frame_buyers(access.project_id, off["card"]["buyers"])
            except TermsValidationError as e:
                off["can_commit"] = False
                off["report"] += [{"status": "CONFLICTING", "where": "Offtake", "field": "company_id",
                                   "detail": p, "blocking": True} for p in e.problems]
        if off["unchanged"]:
            off["can_commit"] = False
    for t in tabs.values():
        t["summary"] = _summary(t["report"])
    return parsed


def _plan_key(plan: Optional[dict]) -> dict:
    # CALCULATED uses are the engine's, never in a workbook (finance_workbook drops them on read): they are left out
    # of this comparison, so an UNMODIFIED download re-uploaded reads as "no change" and cannot delete them.
    return {"sources": list((plan or {}).get("sources") or []),
            "uses": [u for u in (plan or {}).get("uses") or [] if u.get("standing") != "CALCULATED"]}


def _stack_key(stack: list) -> list:
    return sorted((c.get("source_id") or "", c["name"], c["type"], c["amount_eur"], c.get("rate"),
                   c.get("tenor_years"), c.get("status")) for c in stack or [])


def _declared_stack(access, version: dict) -> list:
    return next((i["declared"].get("capital_sources") or [] for i in
                 reversed(_imports(access.project_id, access.owner_tenant, "financing"))
                 if i["target_ref"] == version["version_id"]), [])


def _summary(report: list) -> dict:
    out = {s: 0 for s in ("ACCEPTED", "CONVERTED", "MISSING", "CONFLICTING", "UNSUPPORTED")}
    for r in report:
        out[r["status"]] += 1
    out["blocking"] = sum(1 for r in report if r["blocking"])
    out["open_issues"] = sum(1 for r in report if r.get("issue"))
    return out


def _public(parsed: dict) -> dict:
    return {**parsed, "tabs": {k: {kk: vv for kk, vv in t.items() if not kk.startswith("_")}
                               for k, t in parsed["tabs"].items()}}


@cost_basis_router.post("/{project_id}/workbook/preview")
async def workbook_preview(project_id: str, request: Request, response: Response, file: UploadFile = File(...),
                           db: Any = Depends(get_db)):
    """Reads every tab and says what saving each would do. Writes nothing."""
    _no_store(response)
    access, _ = _owner(request, project_id, _workbook_functions(), delegate_ok=True)
    return _public(await _parse_upload(file, access, db))


@cost_basis_router.post("/{project_id}/workbook/commit", status_code=201)
async def workbook_commit(project_id: str, request: Request, response: Response, file: UploadFile = File(...),
                          expected_file_sha256: str = Form(...), tab: str = Form("cost_basis"),
                          db: Any = Depends(get_db)):
    """Saves ONE tab from exactly the file that was previewed, by the function that may act on it."""
    _no_store(response)
    functions = {"cost_basis": cc.COST_BASIS_FUNCTIONS, "financing": _financing_functions(),
                 "offtake": OFFTAKE_FUNCTIONS}.get(tab)
    if functions is None:
        raise HTTPException(status_code=422, detail={"code": "UNKNOWN_TAB", "message": f"No tab '{tab}'."})
    access, payload = _owner(request, project_id, functions, delegate_ok=(tab == "cost_basis"))
    parsed = await _parse_upload(file, access, db)
    if parsed["file_sha256"] != expected_file_sha256:
        raise HTTPException(status_code=409, detail={
            "code": "NOT_THE_PREVIEWED_FILE", "message": "This is not the file you previewed: preview it again."})
    t = parsed["tabs"][tab]
    if not t["provided"]:
        raise HTTPException(status_code=422, detail={"code": "TAB_EMPTY", "message": f"The {tab} tab is empty."})
    if t.get("unchanged") or (t.get("versus_current") or {}).get("unchanged"):
        raise HTTPException(status_code=409, detail={"code": "NO_CHANGE", "message": f"The {tab} tab changes nothing."})
    if not t["can_commit"]:
        raise HTTPException(status_code=422, detail={
            "code": "WORKBOOK_HAS_BLOCKING_ENTRIES", "message": f"{t['summary']['blocking']} entries block the "
            f"{tab} tab; see the preview.", "report": [r for r in t["report"] if r["blocking"]]})
    if tab == "cost_basis":
        return _commit_cost_basis(access, payload, t)
    if tab == "financing":
        return _commit_financing(access, parsed, t, db)
    return await _commit_offtake(access, payload, parsed, t)


def _commit_cost_basis(access, payload, t) -> dict:
    configuration = t["configuration"]
    catalogue = _catalogue()
    try:
        result = cw.compute_result(configuration, catalogue)
        product = cc.product_output(configuration, catalogue)
    except cc.ChainError as e:
        raise _refuse(e, 422)
    from app.core.plant_builder import EQUIPMENT_CATALOG
    record = cc.cost_basis_record(
        project_id=access.project_id, owner_tenant=access.owner_tenant, configuration=configuration,
        result=result, product=product, catalogue_hash=cc.catalogue_sha256(EQUIPMENT_CATALOG),
        previous=t["_previous"], saved_by=access.user_id, saved_by_function=payload.get("business_function"),
        open_issues=t.get("open_issues"))
    stored = _insert("cost_basis_version", access.owner_tenant, record)
    _event("cost_basis.saved", access.project_id, access.user_id,
           {"version_id": stored["version_id"], "version_number": stored["version_number"],
            "content_sha256": stored["content_sha256"], "status": stored["status"], "from_workbook": t["file_sha256"]})
    return {"tab": "cost_basis", **cc.with_currency("cost_basis", stored), "report_summary": t["summary"]}


def _commit_financing(access, parsed, t, db) -> dict:
    """Always a DRAFT: an import never promotes. The case and its declared stack in ONE transaction."""
    import uuid
    stack = [{**c, "source_id": c.get("source_id") or f"CAP-{uuid.uuid4().hex[:10]}"} for c in t["capital_sources"]]
    uses = [{**u, "use_id": u.get("use_id") or f"USE-{uuid.uuid4().hex[:10]}"} for u in t["funding_plan"]["uses"]]
    try:
        record = cc.financing_draft_record(
            project_id=access.project_id, owner_tenant=access.owner_tenant, case_id=t.get("case_id"),
            base_case=t["_base"], terms=t["terms"], previous=t["_previous"], case_latest=t["_case_latest"],
            saved_by=access.user_id, funding_plan={"sources": stack, "uses": uses} if (stack or uses) else None,
            gearing_policy=_gearing_policy(), test_world=_test_world(access.owner_tenant))
    except cc.ChainError as e:
        raise _refuse(e, 422)
    imp = _import_row(access, "financing", parsed, "financing_case_version", record["version_id"],
                      record["content_sha256"], {"case_id": record["case_id"], "capital_sources": stack, "uses": uses})
    stored = _insert_many(access.owner_tenant, [("financing_case_version", record), ("workbook_import", imp)])
    _event("financing_case.saved", access.project_id, access.user_id,
           {"version_id": stored["version_id"], "case_id": stored["case_id"], "status": "DRAFT",
            "content_sha256": stored["content_sha256"], "from_workbook": parsed["file_sha256"]})
    return {"tab": "financing", **cc.with_currency("financing", stored), "capital_sources": stack,
            "report_summary": t["summary"]}


async def _commit_offtake(access, payload, parsed, t) -> dict:
    from app.api.v1.routes_bankability_proxy import reevaluate, save_card
    from app.core.contract_tokens import terms_hash
    imp = _import_row(access, "offtake", parsed, "offtake_card", access.project_id, terms_hash(t["card"]),
                      t["declared"])
    changed = save_card(access.project_id, "offtake", t["card"], access.user_id, payload.get("company_id"),
                        also=lambda conn: _insert_import(conn, imp))
    reevaluation = None
    if changed:
        try:
            reevaluation = (await reevaluate(access.project_id, reason="terms offtake (workbook)",
                                             actor=access.user_id))["changes"]
        except HTTPException as exc:
            reevaluation = {"error": exc.detail, "state_withdrawn": True}
    return {"tab": "offtake", "terms": t["card"], "changed": changed, "reevaluation": reevaluation,
            "report_summary": t["summary"],
            "note": "Saved on the contract record. Each counterparty confirms its own terms before the gate "
                    "engine uses them."}


# ── 2. TEA from a saved cost basis ─────────────────────────────────────────────

class TeaFromCostBasis(BaseModel):
    model_config = {"extra": "forbid"}
    pathway_id: Optional[str] = None
    # Stated by whoever runs the TEA, each with its basis (core/calculation_chain.tea_request).
    stated: dict = Field(default_factory=dict)
    # Use the TEA inputs the workbook recorded with this cost basis (explicit, never a fallback).
    stated_from_workbook: bool = False


def _fuel_id(molecule: str) -> str:
    """The fuel catalogue's id for the cost basis molecule (its id or a legacy alias)."""
    from app.core.db_backend import domain_connection
    conn = domain_connection()
    try:
        rows = conn.execute("SELECT fuel_id, legacy_aliases_json FROM fuel_catalog WHERE is_active = 1").fetchall()
    finally:
        conn.close()
    for r in rows:
        if molecule == r["fuel_id"] or molecule in json.loads(r["legacy_aliases_json"] or "[]"):
            return r["fuel_id"]
    raise HTTPException(status_code=422, detail={"code": "FUEL_NOT_IN_CATALOGUE",
                                                 "message": f"'{molecule}' is not in the fuel catalogue."})


@cost_basis_router.post("/{project_id}/{version_id}/tea", status_code=201)
async def tea_from_cost_basis(project_id: str, version_id: str, body: TeaFromCostBasis, request: Request,
                              response: Response, db: Any = Depends(get_db)):
    _no_store(response)
    access, _ = _owner(request, project_id, cc.COST_BASIS_FUNCTIONS, delegate_ok=True)
    cb = _one("cost_basis_version", access.project_id, access.owner_tenant, version_id)
    stated = body.stated
    if body.stated_from_workbook:
        recorded = (cb["configuration"].get("workbook") or {}).get("tea_stated")
        if body.stated or not recorded:
            raise HTTPException(status_code=422, detail={
                "code": "TEA_INPUT_SOURCE", "message": "Send either the stated inputs or stated_from_workbook "
                "on a cost basis saved from a workbook, not both."})
        stated = recorded
    try:
        cc.check_evaluation_basis(cb, _evaluation_basis(access))
        tea_body = cc.tea_request(cb, fuel_id=_fuel_id(cb["molecule"]),
                                  pathway_id=body.pathway_id or f"{access.project_id}:cost-basis",
                                  stated=stated, registry=_registry())
    except cc.ChainError as e:
        raise _refuse(e, 422)
    _check_internal_transfers(access, cb, tea_body)
    with _tea_db(access, db) as tdb:
        out = await run_compute(access.project_id, request, ComputeRequest(**tea_body), tdb,
                                link={"cost_basis_version_id": cb["version_id"],
                                      "cost_basis_sha256": cb["content_sha256"], "run_by": access.user_id,
                                      "entered_price": _entered_price(cb)})
        base = _row(tdb.execute("SELECT * FROM model_base_case WHERE claim_id=?",
                                (out["base_case"]["claim_id"],)).fetchone())
    return {**out, "base_case": cc.with_currency("tea_run", base), "currency": cc.run_currency(base),
            "tea_request": tea_body,
            "reconciliation": cc.cost_basis_vs_tea(cb, base)}


class _RegistryReader:
    """The reference registry for cc.cite_registry: reference data, readable by all."""
    def _q(self, sql: str, args: tuple) -> Optional[dict]:
        from app.core import reference_registry as reg
        conn = reg._connection()
        try:
            r = conn.execute(sql, args).fetchone()
            return dict(r) if r else None
        finally:
            conn.close()

    def in_force(self, key: str, region: str, pathway: str = "ANY") -> Optional[dict]:
        """The registry's own rule: the approved (or since superseded) row with the latest valid_from today."""
        from app.core import reference_registry as reg
        conn = reg._connection()
        try:
            return reg.in_force(conn, key, pathway, region)
        finally:
            conn.close()

    def row(self, ref_id: str) -> Optional[dict]:
        return self._q("SELECT * FROM reference_parameter WHERE ref_id = ?", (ref_id,))


def _registry() -> Optional[_RegistryReader]:
    from app.core import reference_registry as reg
    return _RegistryReader() if reg.registry_available() else None


def _entered_price(cb: dict) -> Optional[dict]:
    """The cost basis's stated selling price, shown beside the Gabillon curve; None when not stated."""
    v = (cb.get("configuration") or {}).get("target_market_price_eur_t")
    if v in (None, "", 0):
        return None
    return {"eur_t": float(v), "source": f"cost basis v{cb.get('version_number')}: expected selling price"}


# ── 3. Review ──────────────────────────────────────────────────────────────────

class ReviewRequest(BaseModel):
    outcome: str = Field(..., description="approve | approve_with_conditions | reject")
    conditions: list[str] = []


def _appointed_ie(user_id: str, project_id: str) -> bool:
    from app.core.projects_store import _rows
    return bool(_rows("SELECT 1 FROM auth_user_project_roles WHERE user_id = :u AND project_id = :p "
                      "AND actor_type = 'INDEPENDENT_ENGINEER'", {"u": user_id, "p": project_id}))


@review_router.post("/{project_id}/{claim_id}")
def review_tea(project_id: str, claim_id: str, body: ReviewRequest, request: Request, response: Response,
               db: Any = Depends(get_db)):
    _no_store(response)
    payload = payload_from_request(request) or {}
    access = pre_fid_access.resolve(request, project_id)
    if body.outcome not in cc.REVIEW_OUTCOMES:
        raise HTTPException(status_code=422, detail=f"outcome must be one of {list(cc.REVIEW_OUTCOMES)}")
    if body.outcome == "approve_with_conditions" and not [c for c in body.conditions if c.strip()]:
        raise HTTPException(status_code=422, detail="State the conditions.")
    base = _base_case(db, claim_id, access.project_id)
    if not base.get("cost_basis_version_id"):
        raise _refuse(cc.ChainError("TEA_NOT_FROM_COST_BASIS", "This base case was not priced from a saved "
                                    "cost basis; review it on the TEA screen."))
    cb = _one("cost_basis_version", access.project_id, access.owner_tenant, base["cost_basis_version_id"])
    from app.core import reviewer_authority as ra
    try:
        test_account = bool(payload.get("user_id")) and ra.is_test_account(payload["user_id"])
        standing = cc.review_standing(
            reviewer=payload, run_by=base.get("run_by"), cost_basis_saved_by=cb["saved_by"],
            owner_tenant=access.owner_tenant,
            appointed_ie=bool(payload.get("user_id")) and _appointed_ie(payload["user_id"], access.project_id),
            test_account=test_account)
    except cc.ChainError as e:
        raise _refuse(e, 403)
    except ra.AuthorityError as e:
        raise HTTPException(status_code=e.status, detail={"code": e.code, "message": e.message})
    checks = cc.cost_basis_vs_tea(cb, base)
    if body.outcome == "approve" and cc.failed(checks):
        raise _refuse(cc.ChainError("CHECKS_FAILED", "These checks fail: " + "; ".join(cc.failed(checks))
                                    + ". Approve with conditions or reject."), 409)
    reviewed_at = _now()
    out = apply_approval(db.execute("SELECT * FROM model_base_case WHERE claim_id=?", (claim_id,)).fetchone(),
                         ApprovalRequest(approved_by=payload["user_id"], outcome=body.outcome,
                                         conditions=body.conditions,
                                         approver_role={"INDEPENDENT": "independent_engineer",
                                                        "TEST": "test_reviewer"}.get(standing,
                                                                                     "owner_internal_review")),
                         db, review={"review_basis": standing,
                                     "reviewed_by_company": payload.get("company_id"),
                                     "reviewed_at": reviewed_at, "review_conditions": body.conditions})
    base = _row(out["base_case"])
    _event("tea_base_case.reviewed", access.project_id, payload["user_id"],
           {"claim_id": claim_id, "outcome": body.outcome, "review_basis": standing})
    return {**out, "base_case": cc.with_currency("tea_run", base), "currency": cc.run_currency(base),
            "review_basis": standing,
            "review_label": {"INDEPENDENT": "Independent review",
                             "TEST": "TEST review by a test account — not a review"}.get(
                standing, "Owner's internal review — not independent"),
            "reconciliation": cc.cost_basis_vs_tea(cb, base)}


# ── 4. Financing case ──────────────────────────────────────────────────────────

class Term(BaseModel):
    value: float
    source: str
    verification_status: Optional[str] = None


class FinancingRequest(BaseModel):
    tea_claim_id: str
    terms: dict[str, Term]


@chain_router.post("/{project_id}/financing", status_code=201)
def save_financing(project_id: str, body: FinancingRequest, request: Request, response: Response,
                   db: Any = Depends(get_db)):
    _no_store(response)
    from app.core.devex_share import PRODUCER_FUNCTIONS
    access, _ = _owner(request, project_id, PRODUCER_FUNCTIONS)
    base = _base_case(db, body.tea_claim_id, access.project_id)
    if not base.get("review_basis"):
        raise _refuse(cc.ChainError("TEA_NOT_REVIEWED", "This TEA base case has no review on the calculation "
                                    "chain. Review it first."))
    versions = _read("financing_case_version", access.project_id, access.owner_tenant)
    try:
        record = cc.financing_record(project_id=access.project_id, owner_tenant=access.owner_tenant,
                                     base_case=base, terms={k: v.model_dump() for k, v in body.terms.items()},
                                     previous=versions[-1] if versions else None, saved_by=access.user_id,
                                     case_id=versions[-1]["case_id"] if versions else None)
    except cc.ChainError as e:
        raise _refuse(e)
    stored = _insert("financing_case_version", access.owner_tenant, record)
    _event("financing_case.saved", access.project_id, access.user_id,
           {"version_id": stored["version_id"], "content_sha256": stored["content_sha256"]})
    return cc.with_currency("financing", stored)


@chain_router.post("/{project_id}/financing/{version_id}/promote", status_code=201)
def promote_financing(project_id: str, version_id: str, request: Request, response: Response,
                      db: Any = Depends(get_db)):
    """A DRAFT becomes ELIGIBLE as a NEW version of the same case, on the 124 rules: an
    independently reviewed TEA run, every term with a source, debt + grant within fixed capital."""
    _no_store(response)
    from app.core.devex_share import PRODUCER_FUNCTIONS
    access, _ = _owner(request, project_id, PRODUCER_FUNCTIONS)
    versions = _read("financing_case_version", access.project_id, access.owner_tenant)
    draft = next((v for v in versions if v["version_id"] == version_id), None)
    if draft is None:
        raise HTTPException(status_code=404, detail="No such financing case version on this project")
    latest_of_case = [v for v in versions if v["case_id"] == draft["case_id"]][-1]
    if latest_of_case["version_id"] != draft["version_id"]:
        raise _refuse(cc.ChainError("NOT_THE_LATEST", f"v{latest_of_case['version_number']} supersedes this "
                                    "version; promote that one."))
    base = _base_case(db, draft["tea_claim_id"], access.project_id) if draft.get("tea_claim_id") else None
    try:
        record = cc.promotion_record(draft=draft, base_case=base, previous=versions[-1], saved_by=access.user_id,
                                     test_world=_test_world(access.owner_tenant),
                                     gearing_policy=_gearing_policy())
    except cc.ChainError as e:
        raise _refuse(e)
    stored = _insert("financing_case_version", access.owner_tenant, record)
    _event("financing_case.promoted", access.project_id, access.user_id,
           {"version_id": stored["version_id"], "case_id": stored["case_id"], "from_draft": draft["version_id"],
            "content_sha256": stored["content_sha256"]})
    return cc.with_currency("financing", stored)


class ConstructionFinanceBody(BaseModel):
    """The timeline and fees GEX will not assume. Everything else comes from the financing case."""
    # Optional here on purpose: a missing figure must reach `construction_inputs.assemble`, which names it
    # ("State fid_quarter: GEX does not assume a timeline"), not FastAPI's bare 422.
    start_year: Optional[int] = None
    quarters: Optional[int] = None
    fid_quarter: Optional[int] = None
    cod_quarter: Optional[int] = None
    equity_first_ratio: Optional[float] = None
    construction_inflation: Optional[float] = None
    currency: Optional[str] = None
    fees: dict[str, dict[str, float]] = Field(default_factory=dict, description="{debt source name: {upfront_fee, commitment_fee}}")
    save: bool = Field(True, description="False runs the engine and returns what would be saved; nothing is written")


@chain_router.post("/{project_id}/financing/{version_id}/construction-finance", status_code=201)
async def financing_construction_finance(project_id: str, version_id: str, body: ConstructionFinanceBody,
                                         request: Request, response: Response, db: Any = Depends(get_db)):
    """Interest during construction, upfront and commitment fees for THIS case, calculated by the PF engine
    by quarter and saved with the plan as CALCULATED uses (21 Dec 2026). A new DRAFT version of the same case:
    a changed plan is promoted again, never silently still eligible. The owner's CEO or CFO only."""
    from datetime import date
    from app.api.v1.routes_finance_model import _call_model
    from app.core import construction_inputs as ci
    from app.core import funding
    _no_store(response)
    access, payload = _owner(request, project_id, fp.FINANCIAL_PLAN_FUNCTIONS)
    versions = _read("financing_case_version", access.project_id, access.owner_tenant)
    version = next((v for v in versions if v["version_id"] == version_id), None)
    if version is None:
        raise HTTPException(status_code=404, detail="No such financing case version on this project")
    latest = [v for v in versions if v["case_id"] == version["case_id"]][-1]
    if latest["version_id"] != version["version_id"]:
        raise _refuse(cc.ChainError("NOT_THE_LATEST", f"v{latest['version_number']} supersedes this version."))
    base = _base_case(db, version["tea_claim_id"], access.project_id) if version.get("tea_claim_id") else None
    plan = version.get("funding_plan") or {}
    try:
        inputs = ci.assemble(plan=plan, base_case=base, currency=version.get("currency") or (cc.run_currency(base) if base else None),
                             timeline=body.model_dump(exclude={"fees", "save"}), fees=body.fees)
    except ci.InputsError as e:
        raise _refuse(cc.ChainError(e.code, e.message), 422)
    result = await _call_model("/construction/finance", method="POST", json_data=inputs, request=request)
    digest = cc.sha256(inputs)[:16]
    try:
        calculated = funding.financing_uses_from_engine(result, as_of=date.today().isoformat(),
                                                        source=f"PF engine construction finance, inputs {digest}", inputs=inputs)
    except ValueError as e:
        raise _refuse(cc.ChainError("ENGINE_RESULT_UNBALANCED", str(e)), 502)
    new_plan = ci.merged_plan(plan, calculated)
    summary = {"inputs_sha256": digest, "inputs": inputs, "currency": result.get("currency"), "totals": result["totals"],
               "balances_at_cod": result["balances_at_cod"], "calculated_uses": calculated}
    if not body.save:
        return {"saved": False, **summary}
    terms = {k: v for k, v in (version.get("terms") or {}).items()}
    try:
        record = cc.financing_draft_record(
            project_id=access.project_id, owner_tenant=access.owner_tenant, case_id=version["case_id"], base_case=base,
            terms=terms, previous=versions[-1], case_latest=latest, saved_by=access.user_id,
            funding_plan=new_plan, gearing_policy=_gearing_policy(), test_world=_test_world(access.owner_tenant))
    except cc.ChainError as e:
        raise _refuse(e, 422)
    stored = _insert("financing_case_version", access.owner_tenant, record)
    _event("financing_case.construction_finance", access.project_id, access.user_id,
           {"version_id": stored["version_id"], "case_id": stored["case_id"], "from_version": version["version_id"],
            "inputs_sha256": digest, "financing_costs": result["totals"]["financing_costs"],
            "content_sha256": stored["content_sha256"]})
    return {"saved": True, "version": cc.with_currency("financing", stored), **summary}


# ── 5. Returns from the chain ──────────────────────────────────────────────────

class ChainReturnsRequest(BaseModel):
    financing_version_id: str
    case_name: str = Field(..., min_length=1)
    scenario: str = "BASE"
    valuation_boundary: str = "FULL_PROJECT"
    stated: dict[str, Any] = Field(..., description="{field: {value, source, verification_status}}")


def _gearing_policy() -> Optional[dict]:
    """The registry's gearing value as a REFERENCE: who set it, which row and version. Not a hurdle."""
    g = _approved_gearing()
    if not g:
        return None
    return {"owner": f"GEX reference registry: debt_gearing (source {g['source']})", "reference": g["ref_id"],
            "value": float(g["value"]), "standing": "REFERENCE: reported, not a GEX hurdle"}


def _funding_view(version: dict, base: Optional[dict]) -> Optional[dict]:
    from app.core import funding
    plan = version.get("funding_plan") or {}
    if not plan:
        return None
    return funding.reconcile(plan, base_case=base, terms=version.get("terms") or {}, gearing_policy=_gearing_policy())


def _approved_gearing() -> Optional[dict]:
    try:
        from app.core.db_backend import domain_connection
        conn = domain_connection()
        try:
            r = conn.execute("SELECT ref_id, value_base, source_name FROM reference_parameter WHERE "
                             "parameter_key = 'debt_gearing' AND state = 'approved' ORDER BY valid_from DESC "
                             "LIMIT 1").fetchone()
        finally:
            conn.close()
        return {"ref_id": r["ref_id"], "value": r["value_base"], "source": r["source_name"]} if r else None
    except Exception:  # noqa: BLE001 — the check says it could not be read
        return None


def _project_capex(project_id: str) -> Optional[float]:
    from app.core.projects_store import _rows
    rows = _rows("SELECT capex_eur FROM projects WHERE project_id = :p", {"p": project_id})
    return float(rows[0]["capex_eur"]) if rows and rows[0]["capex_eur"] is not None else None


@chain_router.post("/{project_id}/returns", status_code=201)
async def publish_from_chain(project_id: str, body: ChainReturnsRequest, request: Request, response: Response,
                             db: Any = Depends(get_db)):
    _no_store(response)
    from app.api.v1.routes_returns_cases import PublishRequest, publish_version
    from app.core.devex_share import PRODUCER_FUNCTIONS
    access, payload = _owner(request, project_id, PRODUCER_FUNCTIONS)
    fin = _one("financing_case_version", access.project_id, access.owner_tenant, body.financing_version_id)
    base = _base_case(db, fin["tea_claim_id"], access.project_id)
    if not base.get("review_basis"):
        raise _refuse(cc.ChainError("TEA_NOT_REVIEWED", "The TEA base case has no review on the chain."))
    cb = _one("cost_basis_version", access.project_id, access.owner_tenant, base["cost_basis_version_id"])
    from app.api.v1.routes_returns_cases import _versions, _withdrawals
    from app.core import returns_cases as rc
    cid = rc.case_id(access.project_id, body.case_name)
    prior = [v for v in _versions(access.project_id, access.owner_tenant) if v["case_id"] == cid]
    previous = None
    if prior:
        previous = {**prior[-1], "withdrawal": _withdrawals(access.project_id, access.owner_tenant).get(
            prior[-1]["version_id"])}
    try:
        built = cc.returns_inputs(cost_basis=cb, base_case=base, financing=fin,
                                  stated={k: dict(v) for k, v in body.stated.items()},
                                  project_capex_eur=_project_capex(access.project_id),
                                  approved_gearing=_approved_gearing(), previous=previous,
                                  test_world=_test_world(access.owner_tenant),
                                  evaluation_basis=_evaluation_basis(access))
    except cc.ChainError as e:
        raise _refuse(e)
    tea_case = {"claim_id": base["claim_id"], "pathway_id": base.get("pathway_id"),
                "cost_basis_hash": base["cost_basis_hash"], "state": base["state"],
                "review_basis": base["review_basis"]}
    pub = PublishRequest(case_name=body.case_name, scenario=body.scenario, valuation_boundary=body.valuation_boundary,
                         inputs=built["inputs"], tea_case=tea_case, assumptions=built["remaining_assumptions"])
    return await publish_version(access, payload, request, pub,
                                 chain={k: built[k] for k in ("source_versions", "checks", "remaining_assumptions",
                                                              "reconciliation_vs_previous", "currency", "idc_reference") if k in built})


# ── The chain, as recorded ─────────────────────────────────────────────────────

def _report_status(bases: list[dict], cbs: list[dict]) -> None:
    """Each run's fixed report reference and whether its inputs still hold (core/tea_report)."""
    from app.core import tea_report
    from app.api.v1.routes_tea import TEA_ENGINE_URL
    cited = set().union(*[set(tea_report.cited_refs(b)) for b in bases]) if bases else set()
    try:
        states = tea_report.ref_states(cited)
    except Exception:                      # unreadable registry: those checks say NOT_CHECKED
        states = {}
    engine_now = tea_report.engine_version_now(TEA_ENGINE_URL) if bases else None
    for b in bases:
        b["report"] = tea_report.report_ref(b)
        b["inputs_now"] = tea_report.inputs_status(b, cbs, states, engine_now)
    from app.core import tea_display
    tea_display.run_display(bases)           # names, organisations, cited registry rows: display only


@chain_router.get("/{project_id}")
def read_chain(project_id: str, request: Request, response: Response, db: Any = Depends(get_db)):
    _no_store(response)
    access, payload = _chain_reader(request, project_id)
    delegate = access.basis == td.BASIS
    reviewer = access.basis != "owner" and not delegate   # past the check: the appointed engineer
    from app.core.plant_builder import EQUIPMENT_CATALOG
    catalogue = {i.id: i for i in EQUIPMENT_CATALOG}
    cbs = _read("cost_basis_version", access.project_id, access.owner_tenant)
    for c in cbs:
        c["outputs_by_molecule"] = cc.outputs_by_molecule(c, catalogue)
    with _tea_db(access, db) as tdb:
        bases = [_row(r) for r in tdb.execute(
            "SELECT * FROM model_base_case WHERE project_id=? AND cost_basis_version_id IS NOT NULL "
            "ORDER BY created_at", (access.project_id,)).fetchall()]
    by_cb = {c["version_id"]: c for c in cbs}
    for b in bases:
        cb = by_cb.get(b["cost_basis_version_id"])
        b["reconciliation"] = cc.cost_basis_vs_tea(cb, b) if cb else []
        b["failed_checks"] = cc.failed(b["reconciliation"])
        b["can_review"] = (b["state"] == "submitted" and not delegate and payload.get("user_id") not in
                           {b.get("run_by"), cb and cb["saved_by"]}
                           and (reviewer or (payload.get("business_function") in cc.OWNER_REVIEW_FUNCTIONS
                                             and access.basis == "owner")))
        b["review_would_be"] = ("INDEPENDENT" if reviewer else "OWNER_INTERNAL") if b["can_review"] else None
    _report_status(bases, cbs)
    cbs = [cc.with_currency("cost_basis", c) for c in cbs]          # D1: every record says its currency
    bases = [cc.with_currency("tea_run", b) for b in bases]
    from app.core import tea_display as _td
    cb_people = _td.read_people([c.get("saved_by") for c in cbs])     # who saved each version, by name
    if delegate:
        return {"project_id": access.project_id, "project_name": access.project_name, "cost_bases": cbs,
                "tea_base_cases": bases, "financing_cases": [], "returns_versions": [], "people": cb_people,
                "viewer": {"user_id": payload.get("user_id"), "business_function": payload.get("business_function"),
                           "is_owner": False, "is_technical_delegate": True},
                "withheld": "Financing and returns are the owner's; a technical delegate saves cost bases and "
                            "runs the TEA."}
    if reviewer:
        return {"project_id": access.project_id, "project_name": access.project_name, "cost_bases": cbs,
                "tea_base_cases": bases, "financing_cases": [], "returns_versions": [], "people": cb_people,
                "viewer": {"user_id": payload.get("user_id"), "business_function": payload.get("business_function"),
                           "is_owner": False, "is_appointed_reviewer": True},
                "withheld": "Financing and returns are the owner's; a reviewer sees the cost bases and TEA runs."}
    if not fp.reads_financial_plans(access.basis, payload):
        # JML, 25 Nov 2026: the CEO, CFO and COO read financial plans by default; other owner functions
        # see the cost bases and TEA runs only (core/financial_plans.py).
        return {"project_id": access.project_id, "project_name": access.project_name, "cost_bases": cbs,
                "tea_base_cases": bases, "financing_cases": [], "returns_versions": [], "people": cb_people,
                "viewer": {"user_id": payload.get("user_id"), "business_function": payload.get("business_function"),
                           "is_owner": True, "reads_financial_plans": False},
                "withheld": f"Financing and returns: {fp.NO_RIGHTS}"}
    fins = _read("financing_case_version", access.project_id, access.owner_tenant)
    by_claim = {b["claim_id"]: b for b in bases}
    test_world = _test_world(access.owner_tenant)
    for f in fins:
        f["funding"] = _funding_view(f, by_claim.get(f.get("tea_claim_id")))
        f["standing"] = cc.financing_standing(f, bases, fins, test_world=test_world)
    fins = [cc.with_currency("financing", f) for f in fins]
    from app.api.v1.routes_returns_cases import _versions
    from app.core import returns_cases as rc
    from app.api.v1.routes_returns_cases import _withdrawals
    withdrawn = _withdrawals(access.project_id, access.owner_tenant)
    returns = [{**rc.identity(v), "chain": (v.get("input_versions") or {}).get("chain"),
                "withdrawal": withdrawn.get(v["version_id"])}
               for v in _versions(access.project_id, access.owner_tenant)
               if (v.get("input_versions") or {}).get("chain")]
    from app.core import tea_display
    people = tea_display.read_people([(r.get("withdrawal") or {}).get("withdrawn_by") for r in returns]
                                     + [f.get("saved_by") for f in fins] + [c.get("saved_by") for c in cbs])
    return {"project_id": access.project_id, "project_name": access.project_name, "cost_bases": cbs,
            "tea_base_cases": bases, "financing_cases": fins, "returns_versions": returns, "people": people,
            "viewer": {"user_id": payload.get("user_id"), "business_function": payload.get("business_function"),
                       "is_owner": access.basis == "owner", "reads_financial_plans": True}}


def _chain_bases(owner_tenant: str, project_id: str) -> list[dict]:
    conn = _conn(owner_tenant)
    try:
        return [_row(r) for r in conn.execute(
            "SELECT * FROM model_base_case WHERE project_id=? AND cost_basis_version_id IS NOT NULL "
            "ORDER BY created_at", [project_id]).fetchall()]
    finally:
        conn.close()


def working_financing(access) -> list[dict]:
    """The owner's financing cases as the Capital Stack and the Debt Waterfall show them (JML, 24 Nov 2026):
    each case's latest version, its ONE standing, its stored figures and its funding plan reconciled.
    Nothing is computed here that the chain does not already compute."""
    bases = _chain_bases(access.owner_tenant, access.project_id)
    fins = _read("financing_case_version", access.project_id, access.owner_tenant)
    by_claim = {b["claim_id"]: b for b in bases}
    out = []
    test_world = _test_world(access.owner_tenant)
    for f in fins:
        standing = cc.financing_standing(f, bases, fins, test_world=test_world)
        if standing["standing"] == "SUPERSEDED":
            continue
        tea = by_claim.get(f.get("tea_claim_id"))
        out.append({k: f.get(k) for k in ("version_id", "case_id", "version_number", "status", "saved_at", "saved_by",
                                          "tea_claim_id", "fci_eur", "debt_eur", "grant_eur", "interest_rate",
                                          "debt_tenor_years", "terms", "uses_total_eur")}
                   | {"standing": standing, "currency": cc.with_currency("financing", f)["currency"],
                      "tea_run": ({"claim_id": tea["claim_id"], "state": tea.get("state"),
                                   "review_basis": tea.get("review_basis"), "capex_eur": tea.get("capex_eur")}
                                  if tea else None),
                      "funding": _funding_view(f, tea)})
    return out


# ── Management subprojects (E1, alembic 133): link, internal transfer, consolidated view ──

def _sub_rows(sql: str, params: list, tenant: str) -> list[dict]:
    conn = _conn(tenant)
    try:
        out = []
        for r in conn.execute(sql, params).fetchall():
            d = dict(r)
            for k in ("linked_at", "recorded_at"):
                if d.get(k) is not None:
                    d[k] = str(d[k])
            if isinstance(d.get("streams"), str):
                d["streams"] = json.loads(d["streams"])
            out.append(d)
        return out
    finally:
        conn.close()


def _link_of(sub_id: str, tenant: str) -> Optional[dict]:
    rows = _sub_rows("SELECT * FROM project_subproject_link WHERE subproject_id = ?", [sub_id], tenant)
    return rows[0] if rows else None


def _latest_transfer(sub_id: str, tenant: str) -> Optional[dict]:
    rows = _sub_rows("SELECT * FROM internal_transfer WHERE subproject_id = ? ORDER BY version_number DESC LIMIT 1",
                     [sub_id], tenant)
    return rows[0] if rows else None


def _check_internal_transfers(access, cb: dict, tea_body: dict) -> None:
    """A stream the boundary says comes from the parent needs a recorded transfer covering what the TEA takes."""
    from app.core import subprojects as sp
    pb = cb["configuration"].get("plant_boundary") or {}
    internal = [k.split(".", 1)[1] for k, b in pb.items()
                if k.startswith("boundary.") and (b or {}).get("value") == "INTERNAL_TRANSFER"]
    if not internal:
        return
    link = _link_of(access.project_id, access.owner_tenant)
    if link is None:
        raise HTTPException(status_code=422, detail={"code": "NOT_A_SUBPROJECT", "message":
                            f"The boundary takes {', '.join(internal)} from a parent project, but this project is "
                            "not linked to one. The owner links it on the parent first."})
    transfer = _latest_transfer(access.project_id, access.owner_tenant)
    on_site = (tea_body.get("quote_plant") or {}).get("on_site_supply") or {}
    short = [st for st in internal if not sp.covers(transfer, st, float((on_site.get(st) or {}).get("t_per_year") or 0))]
    if short:
        raise HTTPException(status_code=422, detail={"code": "INTERNAL_TRANSFER_NOT_RECORDED", "message":
                            f"No recorded internal transfer from {link['parent_project_id']} covers "
                            f"{', '.join(short)} at the quantity this TEA takes (t/yr). Record it first."})


class LinkRequest(BaseModel):
    model_config = {"extra": "forbid"}
    subproject_id: str
    note: Optional[str] = None


class TransferRequest(BaseModel):
    model_config = {"extra": "forbid"}
    streams: list[dict]
    note: Optional[str] = None


def _owner_of_both(request: Request, parent: str, sub: str, functions: frozenset):
    access, payload = _owner(request, parent, functions)
    sub_access = pre_fid_access.resolve(request, sub)
    if sub_access.basis != "owner" or sub_access.owner_tenant != access.owner_tenant:
        raise HTTPException(status_code=403, detail={"code": "NOT_SAME_OWNER", "message":
                            "A subproject is a project of the same owner as its parent."})
    return access, sub_access, payload


@chain_router.post("/{project_id}/subprojects", status_code=201)
def link_subproject(project_id: str, body: LinkRequest, request: Request, response: Response):
    """The owner's executive links one of its projects as a management subproject of this one."""
    _no_store(response)
    access, sub, payload = _owner_of_both(request, project_id, body.subproject_id, frozenset({"EXECUTIVE"}))
    if _link_of(sub.project_id, access.owner_tenant):
        raise HTTPException(status_code=409, detail={"code": "ALREADY_LINKED", "message": "That project is already a subproject."})
    conn = _conn(access.owner_tenant)
    try:
        conn.execute("INSERT INTO project_subproject_link (subproject_id, parent_project_id, note, linked_by) "
                     "VALUES (?, ?, ?, ?)", [sub.project_id, access.project_id, (body.note or "").strip() or None,
                                              access.user_id])
        conn.commit()
    except Exception as exc:  # noqa: BLE001 — the trigger's refusal (one level, same owner) is the answer
        conn.rollback()
        raise HTTPException(status_code=409, detail={"code": "LINK_REFUSED", "message": str(exc).splitlines()[0]})
    finally:
        conn.close()
    _event("subproject.linked", access.project_id, access.user_id, {"subproject_id": sub.project_id})
    return _link_of(sub.project_id, access.owner_tenant)


@chain_router.post("/{project_id}/subprojects/{sub_id}/transfers", status_code=201)
def record_transfer(project_id: str, sub_id: str, body: TransferRequest, request: Request, response: Response):
    """A new version of what the parent supplies the subproject (a management allocation, not a sale)."""
    _no_store(response)
    from app.core import subprojects as sp
    access, sub, payload = _owner_of_both(request, project_id, sub_id, cc.COST_BASIS_FUNCTIONS)
    link = _link_of(sub.project_id, access.owner_tenant)
    if not link or link["parent_project_id"] != access.project_id:
        raise HTTPException(status_code=404, detail={"code": "NOT_A_SUBPROJECT",
                                                     "message": f"{sub_id} is not a subproject of {project_id}."})
    try:
        rec = sp.transfer_record(parent=access.project_id, sub=sub.project_id, streams=body.streams, note=body.note,
                                 previous=_latest_transfer(sub.project_id, access.owner_tenant),
                                 recorded_by=access.user_id)
    except sp.SubprojectRefused as e:
        raise HTTPException(status_code=e.status, detail={"code": e.code, "message": e.message})
    conn = _conn(access.owner_tenant)
    try:
        cols = list(rec)
        conn.execute(f"INSERT INTO internal_transfer ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                     [json.dumps(rec[c]) if c == "streams" else rec[c] for c in cols])
        conn.commit()
    finally:
        conn.close()
    _event("internal_transfer.recorded", access.project_id, access.user_id,
           {"subproject_id": sub.project_id, "version_number": rec["version_number"]})
    return _latest_transfer(sub.project_id, access.owner_tenant)


@chain_router.get("/{project_id}/subprojects")
def list_subprojects(project_id: str, request: Request, response: Response):
    """The parent and subprojects of this project, with each subproject's current transfer (owner only)."""
    _no_store(response)
    access, payload = _chain_reader(request, project_id)
    if access.basis != "owner":
        raise HTTPException(status_code=403, detail=fp.refusal("OWNER_ONLY"))
    t = access.owner_tenant
    parent = _link_of(access.project_id, t)
    if parent:      # the parent's name, as the subprojects carry theirs (never a bare id on screen)
        parent = {**parent, "parent_project_name":
                  (pre_fid_access._owner_record(parent["parent_project_id"]) or {}).get("project_name")}
    subs = _sub_rows("SELECT * FROM project_subproject_link WHERE parent_project_id = ? ORDER BY linked_at",
                     [access.project_id], t)
    for s in subs:
        s["transfer"] = _latest_transfer(s["subproject_id"], t)
        rec = pre_fid_access._owner_record(s["subproject_id"]) or {}
        s["project_name"] = rec.get("project_name")
    return {"project_id": access.project_id, "parent": parent, "subprojects": subs,
            "can_link": payload.get("business_function") == "EXECUTIVE" and parent is None,
            "can_record_transfer": payload.get("business_function") in cc.COST_BASIS_FUNCTIONS,
            "meaning": "A management subproject: same owner and legal entity, its own chain. What the parent "
                       "supplies it is a management allocation, eliminated in the consolidated view."}


def _latest_published(project_id: str, tenant: str) -> Optional[dict]:
    from app.api.v1.routes_returns_cases import _versions, _withdrawals
    withdrawn = _withdrawals(project_id, tenant)
    live = [v for v in _versions(project_id, tenant)
            if (v.get("input_versions") or {}).get("chain") and v["version_id"] not in withdrawn]
    return max(live, key=lambda v: str(v.get("published_at") or ""), default=None)


@chain_router.get("/{project_id}/consolidated")
async def consolidated(project_id: str, request: Request, response: Response, rate: Optional[float] = None):
    """The parent and its subprojects added year by year from their latest published, chain-traced cases,
    with the internal transfer shown in the segments and eliminated in the total (owner CEO/CFO/COO)."""
    _no_store(response)
    from app.api.v1.routes_finance_model import _call_model
    from app.core import subprojects as sp
    access, payload = _chain_reader(request, project_id)
    if not fp.reads_financial_plans(access.basis, payload):
        raise HTTPException(status_code=403, detail=fp.refusal())
    t = access.owner_tenant
    if _link_of(access.project_id, t):
        raise HTTPException(status_code=409, detail={"code": "IS_A_SUBPROJECT",
                                                     "message": "Read the consolidated view on the parent project."})
    links = _sub_rows("SELECT * FROM project_subproject_link WHERE parent_project_id = ? ORDER BY linked_at",
                      [access.project_id], t)
    if not links:
        raise HTTPException(status_code=404, detail={"code": "NO_SUBPROJECTS", "message": "This project has no subprojects."})

    def segment(pid: str, transfer=None) -> dict:
        v = _latest_published(pid, t)
        if v is None:
            raise HTTPException(status_code=409, detail={"code": "NOT_PUBLISHED", "message":
                                f"{pid} has no published, chain-traced returns case: publish it first."})
        cbv = (((v.get("input_versions") or {}).get("chain") or {}).get("source_versions") or {}).get("cost_basis") or {}
        cb = next((c for c in _read("cost_basis_version", pid, t) if c["version_id"] == cbv.get("version_id")), None)
        rec = pre_fid_access._owner_record(pid) or {}
        return {"project_id": pid, "project_name": rec.get("project_name"), "version": v, "transfer": transfer,
                "cost_basis": cb}

    parent = segment(access.project_id)
    subs = [segment(l["subproject_id"], _latest_transfer(l["subproject_id"], t)) for l in links]
    from app.core import returns_cases as rc
    currencies = {seg["project_id"]: rc.currency_of(seg["version"]) for seg in [parent] + subs}
    if len(set(currencies.values())) > 1:
        raise HTTPException(status_code=409, detail={"code": "CURRENCY_MISMATCH", "message": (
            "The segments are published in different currencies (" + ", ".join(
                f"{p} {c}" for p, c in currencies.items()) + "). GEX converts nothing: publish them in one.")})
    currency = currencies[parent["project_id"]]
    built = sp.consolidate(parent, subs)
    hurdle = ((parent["version"]["results"].get("hurdle") or {}).get("project_hurdle"))
    basis = _evaluation_basis(access)                    # D2: the owner's one rate, when stated
    if basis is not None and rate is not None and abs(rate - float(basis["rate"])) > 1e-9:
        raise HTTPException(status_code=422, detail={"code": "RATE_CONFLICT", "message": (
            f"The project's evaluation basis states {float(basis['rate']):.4%}; the consolidated view uses it.")})
    if basis is not None and basis["currency"] != currency:
        raise HTTPException(status_code=409, detail={"code": "CURRENCY_MISMATCH", "message": (
            f"The published segments are in {currency}; the evaluation basis now states {basis['currency']}. "
            "Publish them again under the basis.")})
    used = float(basis["rate"]) if basis is not None else (rate if rate is not None else hurdle)
    metrics = (await _call_model("/returns/flow-metrics", method="POST", request=request,
                                 json_data={"flows": built["flows"]["unlevered"],
                                            "first_period": built["flows"]["first_period"],
                                            "rate": used, "currency": currency})) if used is not None else None

    def ident(seg):
        v = seg["version"]
        r = v["results"]
        return {"project_id": seg["project_id"], "project_name": seg["project_name"],
                "version_id": v["version_id"], "version_number": v["version_number"], "case_name": v["case_name"],
                "published_at": str(v.get("published_at")), "npv_unlevered_eur": r.get("npv_unlevered_eur"),
                "unlevered_irr": r.get("unlevered_irr"), "project_hurdle": (r.get("hurdle") or {}).get("project_hurdle"),
                "transfer": seg.get("transfer"), "internal_amount_eur": seg.get("internal_amount_eur")}

    return {"project_id": access.project_id, "segments": [ident(parent)] + [ident(s) for s in subs],
            "years": built["years"], "flows": built["flows"],
            "internal_amount_eur_per_year": built["internal_amount_eur_per_year"],
            "checks": sp.boundary_checks(subs),
            "consolidated_returns": metrics, "currency": currency,
            "rate_basis": (f"the project's evaluation basis (version {basis.get('version')}, {basis['source']})"
                           if basis is not None else "stated" if rate is not None else
                           "the parent case's own project hurdle"),
            "basis": "Each segment is its latest published, chain-traced case (external transactions only). "
                     "The internal transfer is shown at its management price and eliminated; the consolidated "
                     "total therefore excludes it. Returns of the added flows come from the PF engine."}


# ── The evaluation basis: the project's currency and its one rate (alembic 134, JML 29 Nov 2026, D1/D2) ──

class EvaluationBasisIn(BaseModel):
    currency: str
    rate: float
    rate_basis: str
    source: str


@chain_router.get("/{project_id}/evaluation-basis")
def get_evaluation_basis(project_id: str, request: Request, response: Response):
    """The basis in force and every earlier statement. 404 NOT_STATED when the owner has stated none: nothing is
    assumed in its place."""
    from app.core import evaluation_basis as eb
    _no_store(response)
    access, _ = _chain_reader(request, project_id)
    basis = eb.current(access.project_id, access.owner_tenant)
    if basis is None:
        raise HTTPException(status_code=404, detail={
            "code": "NOT_STATED", "message": "The owner has not stated this project's currency and rate."})
    return {"project_id": access.project_id, "basis": basis,
            "history": eb.history(access.project_id, access.owner_tenant)}


@chain_router.put("/{project_id}/evaluation-basis")
def put_evaluation_basis(project_id: str, body: EvaluationBasisIn, request: Request, response: Response):
    """The owner's CEO or CFO states the currency and the rate. A new statement is a new version; the earlier
    ones are kept. It is the owner's rate, not a GEX hurdle."""
    from app.core import evaluation_basis as eb
    _no_store(response)
    access, payload = _owner(request, project_id, fp.FINANCIAL_PLAN_FUNCTIONS)
    try:
        basis = eb.state(access.project_id, access.owner_tenant, body.model_dump(), user_id=payload["user_id"])
    except eb.BasisError as e:
        raise HTTPException(status_code=422, detail={"code": e.code, "message": e.message})
    return {"project_id": access.project_id, "basis": basis,
            "history": eb.history(access.project_id, access.owner_tenant)}


# ── Technical delegates (E2): the owner lets an outside engineer edit the technical record ──

class DelegateRequest(BaseModel):
    model_config = {"extra": "forbid"}
    user_id: str
    expires_at: Optional[str] = None      # ISO-8601 date or datetime; none = until revoked
    reason: Optional[str] = None


def _delegate_row(r: dict) -> dict:
    return {k: r.get(k) for k in ("entitlement_id", "user_id", "granted_by", "granted_at", "expires_at",
                                  "revoked_at", "revoked_by", "reason", "status")}


def _delegate_manager(request: Request, project_id: str):
    payload = payload_from_request(request) or {}
    if not payload.get("user_id"):
        raise HTTPException(status_code=401, detail="Authentication required")
    access = pre_fid_access.resolve(request, project_id)
    if not td.may_grant(owns_project=access.basis == "owner", business_function=payload.get("business_function")):
        raise HTTPException(status_code=403, detail={
            "code": "OWNER_EXECUTIVE_ONLY",
            "message": "Only the project owner's executive grants or revokes technical edit rights."})
    return access, payload


@chain_router.get("/{project_id}/technical-delegates")
def list_delegates(project_id: str, request: Request, response: Response):
    _no_store(response)
    access, payload = _chain_reader(request, project_id)
    if access.basis != "owner":        # the owner's list: not the delegate's, not the reviewer's
        raise HTTPException(status_code=403, detail=fp.refusal("OWNER_ONLY"))
    from app.core import entitlements as ent
    from app.core import tea_display
    rows = [_delegate_row(r) for r in ent.list_entitlements(project_id=access.project_id)
            if r["capability"] == td.CAPABILITY]
    return {"project_id": access.project_id, "delegates": rows,
            "can_manage": td.may_grant(owns_project=True, business_function=payload.get("business_function")),
            "people": tea_display.read_people([r["user_id"] for r in rows] + [r["granted_by"] for r in rows]),
            "rights": "Save cost bases (form or the workbook's Cost Basis and TEA tabs) and run the TEA. "
                      "No financing, offtake, returns, sharing, review or publication."}


@chain_router.post("/{project_id}/technical-delegates", status_code=201)
def grant_delegate(project_id: str, body: DelegateRequest, request: Request, response: Response):
    _no_store(response)
    access, payload = _delegate_manager(request, project_id)
    from app.core import entitlements as ent
    from app.core.devex_share import normalise_expiry
    try:
        grantee = td.validate_grantee(body.user_id, project_id=access.project_id, owner_tenant=access.owner_tenant)
        expires = normalise_expiry(body.expires_at)
    except td.DelegateRefused as e:
        raise HTTPException(status_code=422, detail={"code": e.code, "message": e.message})
    except ValueError as e:
        raise HTTPException(status_code=422, detail={"code": "EXPIRY_INVALID", "message": str(e)})
    if td.is_delegate(grantee.user_id, access.project_id):
        raise HTTPException(status_code=409, detail={"code": "ALREADY_DELEGATED",
                                                     "message": "That engineer already holds technical edit rights."})
    row = ent.grant_entitlement(user_id=grantee.user_id, project_id=access.project_id,
                                granted_by=access.user_id or payload["user_id"], capability=td.CAPABILITY,
                                reason=body.reason, expires_at=expires)
    _event("technical_delegate.granted", access.project_id, access.user_id,
           {"entitlement_id": row["entitlement_id"], "user_id": grantee.user_id, "company_id": grantee.company_id})
    return _delegate_row(row)


@chain_router.delete("/{project_id}/technical-delegates/{entitlement_id}")
def revoke_delegate(project_id: str, entitlement_id: str, request: Request, response: Response):
    _no_store(response)
    access, payload = _delegate_manager(request, project_id)
    from app.core import entitlements as ent
    row = ent.get_entitlement(entitlement_id)
    if not row or row["project_id"] != access.project_id or row["capability"] != td.CAPABILITY:
        raise HTTPException(status_code=404, detail="No such technical delegation on this project")
    out = ent.revoke_entitlement(entitlement_id, revoked_by=access.user_id or payload["user_id"])
    _event("technical_delegate.revoked", access.project_id, access.user_id,
           {"entitlement_id": entitlement_id, "user_id": row["user_id"]})
    return _delegate_row(out)


# ── The TEA, out of GEX ────────────────────────────────────────────────────────

def chain_read_allowed(basis: str, appointed_ie: bool) -> bool:
    """Who reads the chain: the owner, or the independent engineer appointed on the project.
    Not GEX staff (basis "platform_admin") and not a shared reader."""
    return basis == "owner" or appointed_ie


def _chain_reader(request: Request, project_id: str):
    """The one read check for every chain route (the chain, its workbook, its OpenPyTEA config)."""
    payload = payload_from_request(request) or {}
    access = pre_fid_access.resolve(request, project_id)
    if access.basis != "owner" and _delegated(payload, access.project_id):
        return replace(access, basis=td.BASIS), payload       # E2: cost bases and TEA runs, nothing financial
    appointed = (access.basis != "owner" and bool(payload.get("user_id"))
                 and _appointed_ie(payload["user_id"], access.project_id))
    if not chain_read_allowed(access.basis, appointed):
        raise HTTPException(status_code=403, detail=fp.refusal("OWNER_ONLY"))   # JML, 25 Nov 2026
    return access, payload


def _run_and_basis(db, access, claim_id: str) -> tuple[dict, dict]:
    base = _base_case(db, claim_id, access.project_id)
    if not base.get("cost_basis_version_id"):
        raise _refuse(cc.ChainError("TEA_NOT_FROM_COST_BASIS", "This run was not priced from a saved cost basis."))
    return base, _one("cost_basis_version", access.project_id, access.owner_tenant, base["cost_basis_version_id"])


@chain_router.get("/{project_id}/returns-seed")
def returns_seed(project_id: str, request: Request, response: Response, db: Any = Depends(get_db)):
    """The Returns page sandbox's starting figures, each with its chain source, and whether step 4 could
    publish now (JML, 24 Nov 2026). The chain's readers only; nothing is written."""
    _no_store(response)
    access, payload = _chain_reader(request, project_id)
    if not fp.reads_financial_plans(access.basis, payload):
        raise HTTPException(status_code=403, detail=fp.refusal())
    bases = [_row(r) for r in db.execute(
        "SELECT * FROM model_base_case WHERE project_id=? AND cost_basis_version_id IS NOT NULL "
        "ORDER BY created_at", (access.project_id,)).fetchall()]
    return cc.returns_seed(bases, _read("financing_case_version", access.project_id, access.owner_tenant),
                           _read("cost_basis_version", access.project_id, access.owner_tenant),
                           test_world=_test_world(access.owner_tenant))


def _valid_tz(tz: Optional[str]) -> Optional[str]:
    """The viewer's IANA zone for the workbook's times; an unknown name is ignored (UTC only)."""
    if not tz:
        return None
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(tz)
        return tz
    except Exception:
        return None


@chain_router.get("/{project_id}/tea/{claim_id}/workbook")
def tea_workbook(project_id: str, claim_id: str, request: Request, tz: Optional[str] = None,
                 db: Any = Depends(get_db)):
    access, payload = _chain_reader(request, project_id)
    with _tea_db(access, db) as tdb:
        base, cb = _run_and_basis(tdb, access, claim_id)
    _report_status([base], _read("cost_basis_version", access.project_id, access.owner_tenant))
    base["viewer_tz"] = _valid_tz(tz)
    data = cw.export_tea(_catalogue(), project_id=access.project_id, project_name=access.project_name or "",
                         cost_basis=cb, base_case=base, checks=cc.cost_basis_vs_tea(cb, base),
                         generated_by=payload.get("user_id"))
    return _xlsx(data, f"GEX_TEA_{access.project_id}_{claim_id}.xlsx")


@chain_router.get("/{project_id}/tea/{claim_id}/openpytea-config")
def tea_openpytea_config(project_id: str, claim_id: str, request: Request, response: Response,
                         db: Any = Depends(get_db)):
    _no_store(response)
    access, _ = _chain_reader(request, project_id)
    with _tea_db(access, db) as tdb:
        base, _cb = _run_and_basis(tdb, access, claim_id)
    cfg = (base.get("tea_inputs") or {}).get("openpytea_config")
    if not cfg:
        raise HTTPException(status_code=404, detail={"code": "NO_CONFIG_RECORDED",
                                                     "message": "No OpenPyTEA config was recorded for this run."})
    return cfg


# ── The TEA report a returns version cites, for whoever may read that version (JML, 26 Nov 2026, Q7 a) ──

def tea_report_allowed(chain_reader: bool, version_readable: bool, cites_run: bool) -> bool:
    """A chain reader reads any run. Anyone else reads ONLY the run a returns version it may read
    cites: an active RETURNS share, or the appointed engineer. Never the cost basis or the chain."""
    return chain_reader or (version_readable and cites_run)


@chain_router.get("/{project_id}/tea-results")
def tea_results(project_id: str, request: Request, response: Response, claim_id: Optional[str] = None,
                version_id: Optional[str] = None):
    """The TEA results screen's one object (core/tea_results.py): the run, its cost basis lines, the returns
    version citing it, the owner's evaluation basis, the segments and the contract status, as THIS reader may see
    them. Assembled from stored records; nothing is computed here.

    A chain reader (the owner, its delegated engineer, the appointed engineer) names a run or gets the latest live
    one. Anyone else names a returns version shared with it and reads only the run that version cites (the same
    rule as the shared TEA report)."""
    from app.api.v1 import routes_returns_cases as rr
    from app.core import evaluation_basis as eb
    from app.core import returns_cases as rc
    from app.core import tea_display
    from app.core import tea_results as tr
    _no_store(response)
    try:                                   # the chain's one read check first (owner, delegate, appointed engineer)
        access, payload = _chain_reader(request, project_id)
        chain_reader = True
    except HTTPException as e:
        if e.status_code != 403:
            raise
        payload = payload_from_request(request) or {}
        access, chain_reader = pre_fid_access.resolve(request, project_id), False
    t = access.owner_tenant
    delegate = access.basis == td.BASIS
    appointed = chain_reader and access.basis not in ("owner", td.BASIS)
    withdrawn = rr._withdrawals(access.project_id, t)
    versions = [v for v in rr._versions(access.project_id, t) if v["version_id"] not in withdrawn]

    def cites(v):
        return ((((v.get("input_versions") or {}).get("chain") or {}).get("source_versions") or {})
                .get("tea_base_case") or {}).get("claim_id")

    conn = _conn(t)
    try:
        if chain_reader:
            if claim_id:
                row = conn.execute("SELECT * FROM model_base_case WHERE claim_id = ? AND project_id = ?",
                                   [claim_id, access.project_id]).fetchone()
            else:
                row = conn.execute("SELECT * FROM model_base_case WHERE project_id = ? AND cost_basis_version_id IS "
                                   "NOT NULL AND state NOT IN ('superseded','rejected','expired','failed') "
                                   "ORDER BY created_at DESC LIMIT 1", [access.project_id]).fetchone()
        else:
            v = next((v for v in versions if v["version_id"] == version_id), None) if version_id else None
            if not tea_report_allowed(False, v is not None and rr._readable(access, payload)(v), bool(v and cites(v))):
                pre_fid_access._audit(allowed=False, user_id=access.user_id, project_id=access.project_id,
                                      basis=access.basis, route="tea_results", reason=f"version={version_id}")
                raise HTTPException(status_code=403, detail=fp.refusal("RETURNS_NOT_SHARED"))
            row = conn.execute("SELECT * FROM model_base_case WHERE claim_id = ? AND project_id = ?",
                               [cites(v), access.project_id]).fetchone()
        contracts = [dict(r) for r in conn.execute(
            "SELECT contract_ref, kind, trade_status, verification_state FROM tb_contract WHERE project_id = ?",
            [access.project_id]).fetchall()] if chain_reader else None
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "NO_TEA_RUN", "message":
                            "No TEA run priced from a saved cost basis is on record for this project."})
    run = _row(row)
    cb = None
    if chain_reader and run.get("cost_basis_version_id"):
        cb = next((c for c in _read("cost_basis_version", access.project_id, t)
                   if c["version_id"] == run["cost_basis_version_id"]), None)
    _report_status([run], [cb] if cb else [])

    version, note = None, None
    if chain_reader:
        if fp.reads_financial_plans(access.basis, payload):
            mine = [v for v in versions if cites(v) == run["claim_id"]]
            version = rc.disclose(mine[-1], full=True) if mine else None
            note = None if mine else "No returns version cites this run yet."
        else:
            note = f"Financing and returns are the owner's financial plans: {fp.NO_RIGHTS}"
    else:
        v = next(v for v in versions if v["version_id"] == version_id)
        version = rc.disclose(v, full=False, devex_sections=access.sections)

    basis = eb.current(access.project_id, t) if chain_reader else None
    segments, transfer = [], None
    if chain_reader:
        link = _link_of(access.project_id, t)
        parent_id = link["parent_project_id"] if link else access.project_id
        subs = _sub_rows("SELECT * FROM project_subproject_link WHERE parent_project_id = ? ORDER BY linked_at",
                         [parent_id], t)
        if subs:
            def seg(pid, role):
                return {"project_id": pid, "role": role, "current": pid == access.project_id,
                        "project_name": (pre_fid_access._owner_record(pid) or {}).get("project_name")}
            segments = [seg(parent_id, "PARENT")] + [seg(x["subproject_id"], "SUBPROJECT") for x in subs]
            segments.append({"project_id": parent_id, "role": "CONSOLIDATED", "current": False,
                             "project_name": "Consolidated"})
            transfer = _latest_transfer(subs[0]["subproject_id"] if not link else access.project_id, t)
            if transfer:
                transfer["direction"] = "OUT_TO_SUBPROJECT" if not link else "IN_FROM_PARENT"
    people = tea_display.read_people([run.get("run_by"), run.get("approved_by"),
                                      ((version or {}).get("identity") or {}).get("published_by")])
    out = tr.assemble(project={"project_id": access.project_id, "project_name": access.project_name},
                       access=("OWNER" if access.basis == "owner" else "DELEGATE" if delegate else
                               "APPOINTED_ENGINEER" if appointed else "RETURNS_SHARE"),
                       run=run, cost_basis=cb, version=version, version_note=note, basis=basis, segments=segments,
                       transfer=transfer, contracts=contracts, people=people)
    from app.core import peer_position as pp   # B5, behind PEER_POSITION_ENABLED (off by default)
    extra = pp.exposure(access.project_id, run, internal=chain_reader)
    if extra is not None:
        out.update(extra)
    return out


# ── The GreenMesh attribute chain, read-only (India demo v4 Phase 4, D4: JML 30 Nov 2026) ──────────────
def _custody_counts(conn, project_id: str) -> dict:
    """What GreenMesh's tables hold for one project (custody 097, meters 098, PPAs 099), as counts."""
    def one(sql):
        r = conn.execute(sql, [project_id]).fetchone()
        return list(dict(r).values())[0] if r else 0
    by_type = {str(r["input_type"]).upper(): int(r["n"]) for r in (dict(x) for x in conn.execute(
        "SELECT input_type, count(*) AS n FROM coc_input i JOIN coc_period p ON p.period_id = i.period_id "
        "WHERE p.project_id = ? GROUP BY input_type", [project_id]).fetchall())}
    return {"periods": int(one("SELECT count(*) FROM coc_period WHERE project_id = ?") or 0),
            "closed_periods": int(one("SELECT count(*) FROM coc_period WHERE project_id = ? AND status = 'CLOSED'") or 0),
            "lots": int(one("SELECT count(*) FROM mass_balance_lots WHERE project_id = ?") or 0),
            "lot_kg": float(one("SELECT coalesce(sum(total_volume_kg), 0) FROM mass_balance_lots WHERE project_id = ?") or 0),
            "allocated_kg": float(one("SELECT coalesce(sum(allocated_volume_kg), 0) FROM mass_balance_lots "
                                      "WHERE project_id = ?") or 0),
            "ppas": int(one("SELECT count(*) FROM coc_ppa WHERE project_id = ?") or 0),
            "facility_profiles": int(one("SELECT count(*) FROM coc_facility_profile WHERE project_id = ?") or 0),
            "generation_readings": int(one("SELECT count(*) FROM plant_data WHERE project_id = ? "
                                           "AND data_type = 'PPA_GENERATION'") or 0),
            "inputs_by_type": by_type}


@chain_router.get("/{project_id}/attribute-chain")
def attribute_chain(project_id: str, request: Request, response: Response):
    """The GreenMesh attribute chain of this project's parent and subprojects (core/attribute_chain.py): planned
    links from the cost bases, TEA runs and internal transfer; the attribute records GreenMesh holds for them; the
    certification evidence; the premium's standing. Read-only; assembled from stored records. Each segment is read
    with the chain's one check: a segment this reader may not read is withheld."""
    from app.core import attribute_chain as ac
    from app.core import evaluation_basis as eb
    _no_store(response)
    access, _payload = _chain_reader(request, project_id)
    t = access.owner_tenant
    link = _link_of(access.project_id, t)
    parent_id = link["parent_project_id"] if link else access.project_id
    subs = _sub_rows("SELECT * FROM project_subproject_link WHERE parent_project_id = ? ORDER BY linked_at",
                     [parent_id], t)
    order = [(parent_id, "PARENT" if subs else "PROJECT")] + [(x["subproject_id"], "SUBPROJECT") for x in subs]
    segments, evidence = [], []
    conn = _conn(t)
    try:
        for pid, role in order:
            if pid != access.project_id:
                try:
                    _chain_reader(request, pid)
                except HTTPException as e:
                    if e.status_code != 403:
                        raise
                    segments.append({"project_id": pid, "role": role, "withheld": True})
                    continue
            p = dict(conn.execute("SELECT project_id, project_name, molecule FROM projects WHERE project_id = ?",
                                  [pid]).fetchone() or {"project_id": pid})
            ctx = conn.execute("SELECT power_model, phase FROM project_context WHERE project_id = ?", [pid]).fetchone()
            p.update({"power_model": dict(ctx)["power_model"], "phase": dict(ctx)["phase"]} if ctx else
                     {"power_model": None, "phase": None})
            run = conn.execute("SELECT * FROM model_base_case WHERE project_id = ? AND cost_basis_version_id IS NOT NULL "
                               "AND state NOT IN ('superseded','rejected','expired','failed') ORDER BY created_at DESC "
                               "LIMIT 1", [pid]).fetchone()
            run = _row(run) if run else None
            cb = next((c for c in _read("cost_basis_version", pid, t)
                       if run and c["version_id"] == run.get("cost_basis_version_id")), None)
            tokens = [dict(r) for r in conn.execute(
                "SELECT k.verification_state, k.lifecycle_state FROM tokens k JOIN capacities c ON c.id = k.capacity_id "
                "WHERE c.project_id = ?", [pid]).fetchall()]
            contracts = [dict(r) for r in conn.execute(
                "SELECT contract_ref, kind, trade_status FROM tb_contract WHERE project_id = ?", [pid]).fetchall()]
            evidence += [dict(r) for r in conn.execute(
                "SELECT project_id, evidence_key, status, verified_by, notes FROM bankability_evidence "
                "WHERE project_id = ? ORDER BY evidence_key", [pid]).fetchall()]
            segments.append({"project": p, "role": role, "run": run, "cost_basis": cb,
                             "transfer_in": _latest_transfer(pid, t) if role == "SUBPROJECT" else None,
                             "custody": _custody_counts(conn, pid), "tokens": tokens, "contracts": contracts})
        premium_rows = [dict(r) for r in conn.execute(
            "SELECT parameter_key, pathway, region, currency, state FROM reference_parameter "
            "WHERE parameter_key LIKE ?", ["certification_premium%"]).fetchall()]
        catalogue = [dict(r) for r in conn.execute("SELECT fuel_id, label, legacy_aliases_json FROM fuel_catalog")]
        rules = [dict(r) for r in conn.execute(
            "SELECT rule_key, valid_from, valid_to, legal_basis FROM rfnbo_rule ORDER BY rule_key, valid_from").fetchall()]
    finally:
        conn.close()
    for r in rules:
        for k in ("valid_from", "valid_to"):
            r[k] = str(r[k]) if r.get(k) is not None else None
    basis = eb.current(access.project_id, t)
    first_run = next((s.get("run") for s in segments if s.get("run")), None)
    currency = str((basis or {}).get("currency") or cc.run_currency(first_run)).upper()
    return ac.assemble(project={"project_id": access.project_id, "project_name": access.project_name},
                       segments=segments, evidence=evidence, premium_rows=premium_rows, rules=rules,
                       currency=currency, catalogue=catalogue)


@chain_router.get("/{project_id}/returns/{version_id}/tea-report")
def returns_tea_report(project_id: str, version_id: str, request: Request, response: Response):
    """The TEA run a published returns version cites, as its report shows it (the run's own record,
    its fixed reference, people by name). Read in the owner's tenant after the share check."""
    _no_store(response)
    from app.api.v1 import routes_returns_cases as rr
    payload = payload_from_request(request) or {}
    access = pre_fid_access.resolve(request, project_id)
    owner = fp.reads_financial_plans(access.basis, payload)
    version = next((v for v in rr._versions(access.project_id, access.owner_tenant)
                    if v["version_id"] == version_id), None)
    withdrawn = rr._withdrawals(access.project_id, access.owner_tenant)
    readable = bool(version) and version_id not in withdrawn and (owner or rr._readable(access, payload)(version))
    claim = ((((version or {}).get("input_versions") or {}).get("chain") or {}).get("source_versions") or {}) \
        .get("tea_base_case", {}).get("claim_id")
    chain_reader = access.basis == "owner"
    if not tea_report_allowed(chain_reader, readable, bool(claim)):
        pre_fid_access._audit(allowed=False, user_id=access.user_id, project_id=access.project_id,
                              basis=access.basis, route="returns_tea_report", reason=f"version={version_id}")
        raise HTTPException(status_code=403, detail=fp.refusal("RETURNS_NOT_SHARED"))
    if not claim:
        raise HTTPException(status_code=404, detail={"code": "NO_TEA_CITED",
                                                     "message": "This returns version cites no TEA run."})
    conn = rr._conn(access.owner_tenant)
    try:
        row = conn.execute("SELECT * FROM model_base_case WHERE claim_id = ? AND project_id = ?",
                           [claim, access.project_id]).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(status_code=404, detail={"code": "NO_SUCH_RUN", "message": "The cited TEA run is not on record."})
    base = _row(row)
    _report_status([base], [])
    return {"project_id": access.project_id, "version_id": version_id, "run": base,
            "disclosure": "OWNER" if chain_reader else "CITED_BY_SHARED_RETURNS",
            "withheld": None if chain_reader else
            "The cost basis and the rest of the calculation chain are the owner's; this is the run the returns version cites."}
