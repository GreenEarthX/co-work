"""
GEX staff console (/api/v1/gex-console) — JML, 2026-11-03.
============================================================
The CISO workspace is a client company's view of itself. This is GEX's own:
who administers the platform, which companies are on it (test or real), what
GEX staff may and may not do, and where each client's onboarding stands.

READ ONLY. Every action this screen offers goes through an endpoint that
already enforces its rule: the vetting steps through /api/v1/account/…
(separation of duties is checked there, not here), reviewer appointments
through /api/v1/projects/{id}/reviewers. Nothing here writes.

GEX staff only (`is_platform_admin`), refused otherwise. Counting projects and
evidence across every tenant needs the PLATFORM_ADMIN tenant context; this is
GEX administration, the caller is checked first, and a read failure answers
503 rather than a count of zero.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import text

from app.core import reference_catalog as rc
from app.core.abac import PLATFORM_READ_RESOURCE_TYPES, REVIEWER_GATES

router = APIRouter()

PLATFORM_ADMIN = "PLATFORM_ADMIN"

# What GEX staff may do on a client's project, and what they may not. The
# readable set is the rule itself (abac R0P); the rest restates where the
# server refuses, so the screen cannot promise more than the code allows.
STAFF_MAY = [
    "Read gates and evidence on every project (ABAC rule R0P)",
    "Vet accounts: take on an application, record the verification call and the signed usage agreement",
    "Activate an account — only if someone else made the verification call",
    "Reject or suspend an account, with a reason",
    "Appoint or revoke an evidence reviewer, on a named party's written instruction",
    "Open a client's CISO workspace (read its accounts, sign-ins, barriers)",
]
STAFF_MAY_NOT = [
    "Verify evidence or confirm contract terms — independent reviewers and counterparties do",
    "Submit, edit, export or share a client's evidence",
    "Read financial models, contracts, data rooms or project activity",
    "Create a project for a client — the owner is always the company that creates it",
    "Activate an account it verified by telephone (separation of duties)",
    "Be appointed as a reviewer",
]


def _require_staff(request: Request) -> dict:
    payload = getattr(request.state, "user_payload", None) or {}
    if not (payload.get("user_id") or payload.get("sub")):
        raise HTTPException(status_code=401, detail="Authentication required")
    if not payload.get("is_platform_admin"):
        raise HTTPException(status_code=403, detail={
            "code": "GEX_STAFF_ONLY", "message": "The GEX staff console is for GEX platform administrators."})
    return payload


def _rows(sql: str, params: dict | None = None) -> list[dict]:
    from app.db.session import get_sync_engine
    try:
        with get_sync_engine().connect() as conn:
            conn.execute(text(f"SET LOCAL app.current_company_id = '{PLATFORM_ADMIN}'"))
            return [dict(r) for r in conn.execute(text(sql), params or {}).mappings()]
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail={
            "code": "STORE_UNREADABLE", "message": f"The account store could not be read: {type(exc).__name__}"}) from exc


def _is_test(company_id: str) -> bool:
    return company_id.startswith("test_")


@router.get("/summary")
def summary(request: Request) -> dict[str, Any]:
    caller = _require_staff(request)

    admins = _rows(
        "SELECT u.user_id, u.email, u.user_name, u.account_state, u.activated_by, u.activated_at, "
        "u.created_at, (SELECT max(h.timestamp) FROM auth_login_history h "
        "  WHERE h.user_id = u.user_id AND h.success = 1) AS last_sign_in "
        "FROM auth_users u WHERE u.is_platform_admin = 1 ORDER BY u.email")

    tenants = _rows("SELECT company_id, company_name, company_type FROM tenants ORDER BY company_name")
    states = _rows("SELECT company_id, account_state, count(*) AS n FROM auth_users "
                   "WHERE is_platform_admin = 0 GROUP BY 1, 2")
    owned = _rows("SELECT owner_tenant_id AS company_id, count(*) AS n, "
                  "count(*) FILTER (WHERE project_id LIKE 'proj_TEST_%') AS test_n "
                  "FROM projects GROUP BY 1")
    by_state: dict[str, dict[str, int]] = {}
    for r in states:
        by_state.setdefault(r["company_id"], {})[r["account_state"] or "UNKNOWN"] = int(r["n"])
    projects = {r["company_id"]: r for r in owned}

    companies = [{
        "company_id": t["company_id"], "company_name": t["company_name"], "company_type": t["company_type"],
        "is_test": _is_test(t["company_id"]),
        "accounts": by_state.get(t["company_id"], {}),
        "projects_owned": int(projects.get(t["company_id"], {}).get("n", 0)),
        "test_projects_owned": int(projects.get(t["company_id"], {}).get("test_n", 0)),
    } for t in tenants]

    queue = _rows("SELECT count(*) AS n FROM auth_users WHERE account_state IN ('PENDING', 'IN_VETTING')")

    return {
        "caller_user_id": caller.get("user_id") or caller.get("sub"),
        "administrators": [{**a, "activated_at": _s(a["activated_at"]), "created_at": _s(a["created_at"]),
                            "last_sign_in": _s(a["last_sign_in"])} for a in admins],
        "companies": companies,
        "vetting_queue_count": int(queue[0]["n"]) if queue else 0,
        "staff_rights": {
            "readable_on_every_project": sorted(PLATFORM_READ_RESOURCE_TYPES),
            "may": STAFF_MAY, "may_not": STAFF_MAY_NOT,
            "reviewer_gates": {role.value: sorted(g, key=lambda x: int(x[1:]))
                               for role, g in REVIEWER_GATES.items()},
        },
    }


def _s(v: Any) -> Any:
    return None if v is None else str(v)


def _step(key: str, label: str, actor: str, status: str, detail: str) -> dict:
    return {"key": key, "label": label, "actor": actor, "status": status, "detail": detail}


@router.get("/onboarding/{company_id}")
def onboarding(company_id: str, request: Request) -> dict[str, Any]:
    """Where a client's onboarding stands, step by step, from the records alone."""
    _require_staff(request)

    tenant = _rows("SELECT company_id, company_name FROM tenants WHERE company_id = :c", {"c": company_id})
    if not tenant:
        raise HTTPException(status_code=404, detail={"code": "TENANT_NOT_REGISTERED",
                                                     "message": f"No company {company_id!r} is registered."})
    name = tenant[0]["company_name"]

    # A registered account carries a provisional company id until activation binds it.
    users = _rows(
        "SELECT user_id, email, user_name, telephone, account_state, phone_verified_by, phone_verified_at, "
        "agreement_ref, agreement_signed_at, activated_by, activated_at, company_id "
        "FROM auth_users WHERE is_platform_admin = 0 AND (company_id = :c "
        "OR (company_id LIKE 'pending_%' AND company_name = :n)) ORDER BY user_name",
        {"c": company_id, "n": name})
    projects = _rows("SELECT project_id, project_name FROM projects WHERE owner_tenant_id = :c "
                     "AND project_id NOT LIKE 'proj_TEST_%' ORDER BY project_name", {"c": company_id})
    open_ev = _rows(
        "SELECT count(*) AS n, count(e.assignee_user_id) AS assigned FROM bankability_evidence e "
        "JOIN projects p ON p.project_id = e.project_id WHERE p.owner_tenant_id = :c "
        "AND e.status <> 'VERIFIED'", {"c": company_id})[0]

    active = [u for u in users if u["account_state"] == "ACTIVE"]
    steps = [
        _step("tenant", "Company registered", "GEX", "done", f"{name} ({company_id})"),
        _step("register", "Accounts registered", "Client, or GEX on its instruction",
              "done" if users else "waiting",
              f"{len(users)} account(s)" if users else "No account registered for this company yet"),
    ]
    for u in users:
        who = u["user_name"] or u["email"]
        state = u["account_state"]
        claimed = state != "PENDING"
        steps += [
            _step(f"claim:{u['user_id']}", f"{who}: application taken on", "GEX staff",
                  "done" if claimed else "waiting",
                  f"{state} · {u['telephone'] or 'no telephone recorded'}"),
            _step(f"call:{u['user_id']}", f"{who}: verification call recorded", "GEX staff",
                  "done" if u["phone_verified_by"] else "waiting",
                  f"by {u['phone_verified_by']}" if u["phone_verified_by"] else "Not recorded"),
            _step(f"agreement:{u['user_id']}", f"{who}: signed usage agreement recorded", "GEX staff",
                  "done" if u["agreement_ref"] else "waiting",
                  u["agreement_ref"] or "Not recorded"),
            _step(f"activate:{u['user_id']}", f"{who}: activated", "A second GEX admin",
                  "done" if state == "ACTIVE" else ("blocked" if state in ("REJECTED", "SUSPENDED") else "waiting"),
                  f"by {u['activated_by']}" if state == "ACTIVE"
                  else ("Needs the call and the agreement first" if not (u["phone_verified_by"] and u["agreement_ref"])
                        else f"Anyone but {u['phone_verified_by']}")),
        ]
    steps += [
        _step("project", "Project created by the client's own account", "Client",
              "done" if projects else "waiting",
              ", ".join(p["project_name"] for p in projects) if projects
              else ("Waiting for an active account" if not active else "No project created yet")),
        _step("evidence", "Open evidence requests assigned to named accounts", "GEX",
              "done" if projects and open_ev["n"] and open_ev["assigned"] == open_ev["n"]
              else "waiting",
              f"{open_ev['assigned']} of {open_ev['n']} assigned" if open_ev["n"] else "No open requests yet"),
    ]

    return {
        "company_id": company_id, "company_name": name,
        "accounts": [{**u, "phone_verified_at": _s(u["phone_verified_at"]),
                      "agreement_signed_at": _s(u["agreement_signed_at"]),
                      "activated_at": _s(u["activated_at"])} for u in users],
        "steps": steps,
    }


@router.get("/ledger-anchor")
def ledger_anchor_health(request: Request) -> dict[str, Any]:
    """Phase 4 (Q11): the outbox by status, the rows that FAILED after their eight
    attempts, and whether the worker runs. Hashes and statuses only: no contract
    reference, no party, no terms."""
    from app.core import ledger_anchor

    _require_staff(request)
    counts = _rows("SELECT status, count(*) AS n, count(*) FILTER (WHERE pseudo_id IS NULL) AS no_pseudo_id, "
                   "min(created_at) AS oldest FROM ledger_anchor_outbox GROUP BY status")
    failed = _rows("SELECT event_hash, event_type, attempts, last_error, created_at, next_attempt_at "
                   "FROM ledger_anchor_outbox WHERE status = 'FAILED' ORDER BY id LIMIT 100")
    state = dict(ledger_anchor.STATE)
    return {
        "backend": state["backend"], "worker_running": state["running"], "worker_refused": state["refused"],
        "last_run_at": state["last_run_at"], "last_result": state["last_result"], "last_error": state["last_error"],
        "by_status": {r["status"]: {"count": int(r["n"]), "without_pseudo_id": int(r["no_pseudo_id"]),
                                    "oldest": _s(r["oldest"])} for r in counts},
        "failed": [{"event_hash": f["event_hash"].strip(), "event_type": f["event_type"],
                    "attempts": int(f["attempts"]), "last_error": f["last_error"], "created_at": _s(f["created_at"]),
                    "next_attempt_at": _s(f["next_attempt_at"])} for f in failed],
    }


# ── Model parameters, read only (JML, 20 Nov 2026) ────────────────────────────
# Two screens for GEX administrators: what the Gabillon model runs on, and what the TEA
# engine runs on. Nothing is edited here. A reference value is approved on the console's
# "Reference values awaiting approval" panel; a Gabillon calibration is the PF engine's.

_REF_COLS = ("ref_id, parameter_key, pathway, region, value_low, value_base, value_high, unit, currency, "
             "price_base_date, source_class, source_name, valid_from, state, proposed_by, proposed_at, "
             "approved_by, approved_at, note")
TEA_REFERENCE_KEYS = ("tea_fx_usd_to_eur", "tea_lcop_plausible_band", "tea_mc_default_rel_std",
                      "tea_mc_max_rel_std", "co2_feedstock_price", "h2_density_normal_0c_101325pa",
                      "electrolyser_installed_capex", "electrolyser_system_sec", "stack_life_hours",
                      "stack_replacement_pct_capex")


def _plain(v: Any) -> Any:
    """Numbers stay numbers; anything else that is not JSON becomes text."""
    if v is None or isinstance(v, (int, float, str, bool)):
        return v
    try:
        return float(v)
    except (TypeError, ValueError):
        return str(v)


def _reference(where: str, params: dict) -> list[dict]:
    return [{k: _plain(v) for k, v in r.items()} for r in _rows(
        f"SELECT {_REF_COLS} FROM reference_parameter WHERE {where} "
        "ORDER BY parameter_key, valid_from DESC NULLS LAST, proposed_at DESC", params)]


@router.get("/gabillon")
async def gabillon_parameters(request: Request) -> dict[str, Any]:
    """
    What the Gabillon two-factor model prices: the CEPCI forward rows and the cost index record.

    RULE 1 (JML, 9 December 2026): Gabillon calibrates the CEPCI forward curve and NOTHING ELSE.
    This route used to open by asking the PF engine for `/params/{molecule}` and returning a
    column per molecule -- a Gabillon curve per fuel, which the rule does not permit. It no
    longer asks. The engine refuses those routes too; the point of not asking is that the answer
    must not depend on the engine being up, since the rule is the platform's.

    `fuel_curves` states the refusal in place of the table, and names what a fuel curve would
    need. It is NOT an empty list and NOT an `engine_error`: "the model does not apply here" and
    "the engine did not answer" are different facts, and on the screen where someone judges the
    model they must not be confused.
    """
    _require_staff(request)
    return {
        # Kept as an empty list so a reader of the payload sees the shape did not change its
        # meaning: there is no molecule whose parameters were withheld pending a fix.
        "molecules": [],
        "engine_error": None,
        "fuel_curves": {
            "applies": False,
            "model": "LBW",
            "reason": (
                "The Gabillon two-factor model calibrates the CEPCI forward curve and nothing "
                "else, so it is not the model for a renewable fuel's price curve. LBW is "
                "(rule 2, JML, 9 December 2026)."),
            "why_nothing_is_shown": (
                "No LBW curve is shown in its place: LBW needs at least ten annual observations "
                "and this platform records no price history for any fuel -- there is no "
                "price-series table. The figures this screen used to show came from the "
                "engine's SEED_PARAMS: six molecules of expert priors, every one with "
                "n_observations = 0. They were never market observations."),
            "action": (
                "Record a price series for the fuel. Until one exists, a fuel price is a stated "
                "assumption or an approved reference value, not a model output."),
        },
        "cepci_forward": _with_calibration(
            _reference("parameter_key LIKE 'cepci_forward_%' "
                       "OR parameter_key LIKE 'index_forward_%'", {})),
        "cost_indices": _cost_indices(),
        "notes": [
            "Gabillon's one subject is the CEPCI forward curve (rule 1). A fuel's price curve is "
            "LBW's subject (rule 2), and no fuel curve exists: the platform records no price "
            "history for any fuel.",
            "The GEX index forward rows are the Gabillon P-forward calibrated on the published "
            "CEPCI history; a TEA run uses only an APPROVED row, and a measured CEPCI value "
            "always wins for its year.",
            "A forward's key names its index and period: index_forward_<CODE>_<PERIOD> (R1). The "
            "older cepci_forward_<year> keys are DEPRECATED; rows in force under them still "
            "feed the engine, and the new key wins where both are in force.",
            "Approving a cost index row is NOT yet an action on this screen, and nothing gates "
            "on an index's state: a cost basis line may name any registered index. The state "
            "records intent until that action is built.",
        ]}


def _cost_indices() -> list[dict]:
    """The cost indices GEX holds (migration 136) with how many observations each carries."""
    return [{k: _plain(v) for k, v in r.items()} for r in _rows(
        "SELECT i.index_code, i.label, i.publisher, i.licence, i.basis, i.region, i.frequency, "
        "i.currency, i.source_url, i.state, i.proposed_by, i.proposed_at, i.approved_by, "
        "i.approved_at, count(o.obs_id) FILTER (WHERE o.obs_id IS NOT NULL) AS observations, "
        "min(o.period) AS first_period, max(o.period) AS last_period "
        "FROM cost_index i LEFT JOIN cost_index_observation o ON o.index_code = i.index_code "
        "GROUP BY i.index_code ORDER BY i.index_code", {})]


def _deflators_cited() -> set[str]:
    """Index codes at least one RECORDED calibration divided by (`index_calibration.deflator_code`).

    Read from the record rather than listed here. An index's role is a fact about what has been
    done with it, and a hardcoded list of "the deflators" goes stale the first time somebody
    runs a real-terms study against a series nobody thought of as one.
    """
    try:
        rows = _rows("SELECT DISTINCT deflator_code FROM index_calibration "
                     "WHERE deflator_code IS NOT NULL", {})
    except Exception:                                            # pragma: no cover - pre-137
        return set()
    return {r["deflator_code"] for r in rows if r.get("deflator_code")}


def _index_role(row: dict, deflators: set[str]) -> dict[str, Any]:
    """What this index is FOR, so eleven recorded series do not read as eleven alternatives.

    GEX holds one CEPCI history and ten other series, and they are kept for different reasons.
    Shown flat, the list invites the reading that any of them could price a run, which is the
    confusion the window CONFLICT came out of. So each row says its own role and, where it has
    none, says that plainly instead of leaving a blank the reader fills in.
    """
    code = row.get("index_code") or ""
    model = rc.model_for_subject("COST_INDEX") or ""
    applies = rc.model_may_be_applied(model, "COST_INDEX", code)
    annual = (row.get("frequency") or "") == "ANNUAL"
    out: dict[str, Any] = {
        "model": model if applies else None,
        "model_refusal": None if applies else rc.why_model_cannot_be_applied(
            model, "COST_INDEX", code),
        "prices_runs": applies,
        "is_deflator": code in deflators,
        "calibratable": bool(applies and annual),
    }
    if applies:
        out["role"] = "PRICES_RUNS"
        out["role_note"] = ("The escalation basis of every TEA run. Its forward curve is "
                            f"calibrated by {model} and the rows in force come from that fit.")
    elif code in deflators:
        out["role"] = "DEFLATOR"
        out["role_note"] = ("Kept as the DIVISOR of a real-terms study of the CEPCI. The subject "
                            "of such a fit is still the CEPCI, so this series is never itself "
                            "calibrated. It prices nothing.")
    else:
        out["role"] = "HELD"
        out["role_note"] = ("Kept as recorded history, with its licence and provenance. It "
                            "prices nothing and nothing is calibrated on it."
                            + ("" if annual else " It is not annual, and no rule for collapsing "
                               "it to annual points has been recorded, so it could not be "
                               "fitted even if it were a subject."))
    return out


def _index_families(indices: list[dict]) -> list[dict[str, Any]]:
    """The indices grouped by publisher and role, with one sentence on why each group is kept.

    "Keep them and show them cleanly" (JML, 9 Dec 2026): the groups are what makes the list
    readable, because a European PPI and a US deflator are kept for quite different reasons and
    neither is an alternative to the CEPCI.
    """
    def take(pred) -> list[str]:
        return [r["index_code"] for r in indices if pred(r)]

    groups = [
        {"key": "PRICED_HISTORY",
         "title": "The priced history",
         "why": ("One CEPCI history, with provenance published per span "
                 "(backend/data/reference/cepci_annual.csv -> cost_index_observation). It is "
                 "the only cost index that prices a TEA run, and the only subject the Gabillon "
                 "model is applied to."),
         "codes": take(lambda r: r.get("role") == "PRICES_RUNS")},
        {"key": "DEFLATORS",
         "title": "Deflators (real-terms studies)",
         "why": ("US BEA NIPA price indexes, kept so a real-terms study of the CEPCI can be run "
                 "and reproduced. Used as a divisor only; a real-terms window is a SENSITIVITY "
                 "study and cannot be the window in force."),
         "codes": take(lambda r: r.get("role") == "DEFLATOR")},
        {"key": "COMPONENTS",
         "title": "European components",
         "why": ("Eurostat STS series (CC BY 4.0), the published parts a European analogue of "
                 "the CEPCI would be built from. Nothing is blended today: the composite's "
                 "weights are a judgement that would have to be approved like the window, and "
                 "these series are monthly or quarterly with no recorded collapse rule."),
         "codes": take(lambda r: r.get("role") == "HELD")},
    ]
    return [g for g in groups if g["codes"]]


@router.get("/cepci-history")
async def cepci_history(request: Request) -> dict[str, Any]:
    """The CEPCI annual history GEX holds: the recorded series that prices TEA runs, the load
    file it came from, and any drift between them.

    `cost_index_observation` (migration 136) is the authority -- the bridge sends it with every
    TEA run. `backend/data/reference/cepci_annual.csv` is the file it was loaded from, kept so an
    approver can read the source. They should agree; where they do not, `drift` says so rather
    than picking one. A row is PUBLISHED or DERIVED and says which; a DERIVED level is never
    presented as published.
    """
    _require_staff(request)
    from app.core import cepci_history as hist
    h = hist.read()
    h["recorded"] = _recorded_cepci()
    h["drift"] = _cepci_drift(h["rows"], h["recorded"])
    h["notes"] = [
        "Basis 1957-59 = 100. One row per calendar year; a row says whether its level was "
        "PUBLISHED or DERIVED from a published rate of change.",
        "What prices a TEA run is the RECORDED series (cost_index_observation), sent with the run "
        "as cost_index_history. The run states which series it used in escalation.history.basis. "
        "openpytea's own data/cepci_values.csv covers 1990-2024 and is the fallback only.",
        "The record may RESTATE a year openpytea rounds differently (1987, 2003, 2024; all <= 0.3). "
        "A restatement moves cost_basis_hash, so a re-run visibly differs from a run priced on the "
        "shipped table. Stored runs are untouched.",
        "A DERIVED level is served to the engine labelled DERIVED and stays out of "
        "openpytea's own index, which reports its whole series as published.",
        "The CEPCI row of cost_index is still `proposed`: approving a cost index is NOT yet an "
        "action on this console, and nothing gates on an index's state. Confirm the DERIVED 2025 "
        "level with the publisher before anything rests on it.",
        "Nothing writes the file from the application. A new observation is a change to the file, "
        "then scripts/load_cost_index_observations_20261203.py.",
    ]
    return h


def _recorded_cepci() -> dict[str, Any]:
    """The in-force CEPCI observations, or why they could not be read. Never an empty series
    presented as a true one."""
    try:
        from app.core import cost_index as ci
        from app.core.db_backend import fuelref_connection
        conn = fuelref_connection(company_id="PLATFORM_ADMIN")
        try:
            ix = ci.index(conn, "CEPCI")
            rows = ci.annual_series(conn, "CEPCI")
        finally:
            conn.close()
    except Exception as exc:
        return {"readable": False, "reason": str(exc)[:300]}
    if ix is None:
        return {"readable": True, "registered": False,
                "reason": "No CEPCI row in cost_index: run migration 136."}
    return {"readable": True, "registered": True, "state": ix["state"],
            "licence": ix["licence"], "publisher": ix["publisher"], "basis": ix["basis"],
            "observations": len(rows),
            "years": [rows[0]["year"], rows[-1]["year"]] if rows else None,
            "derived_years": [r["year"] for r in rows if r["kind"] == "DERIVED"],
            "rows": [{"year": r["year"], "value": r["value"], "kind": r["kind"],
                      "obs_id": str(r["obs_id"])} for r in rows]}


def _cepci_drift(file_rows: list, recorded: dict[str, Any]) -> dict[str, Any]:
    """Where the loaded record and the load file disagree. A reconciliation, not a correction."""
    if not recorded.get("rows"):
        return {"checked": False, "reason": recorded.get("reason") or "No recorded series to compare."}
    rec = {int(r["year"]): r for r in recorded["rows"]}
    f = {int(r["year"]): r for r in file_rows}
    differs = [{"year": y, "file": float(f[y]["value"]), "recorded": float(rec[y]["value"])}
               for y in sorted(set(f) & set(rec)) if float(f[y]["value"]) != float(rec[y]["value"])]
    kinds = [{"year": y, "file": f[y]["kind"], "recorded": rec[y]["kind"]}
             for y in sorted(set(f) & set(rec)) if f[y]["kind"] != rec[y]["kind"]]
    # SOURCE too, since 8 Dec 2026. This check compared only value and kind, so correcting the
    # load file's provenance -- as JML's decision of that date did, splitting one collapsed
    # attribution into Vatavuk 2002 / DTU / Towering Skills / JML -- diverged from the recorded
    # rows in silence: `cost_index_observation` is append-only and the loader skips a period it
    # already holds, so neither a reload nor this screen would have shown it. Provenance decides
    # whether a level may be relied on and under what licence, so a difference is reportable.
    sources = [{"year": y, "file": f[y]["source"], "recorded": rec[y].get("source") or ""}
               for y in sorted(set(f) & set(rec))
               if (f[y]["source"] or "") != (rec[y].get("source") or "")]
    return {"checked": True, "in_file_only": sorted(set(f) - set(rec)),
            "recorded_only": sorted(set(rec) - set(f)), "value_differs": differs,
            "kind_differs": kinds, "source_differs": sources,
            "source_note": ("A level is corrected by a new observation citing the old one "
                            "(revision_of), never by editing the file: the loader skips a "
                            "period it already holds." if sources else None),
            "agrees": not (differs or kinds or sources or (set(f) ^ set(rec)))}


@router.get("/cepci-history.csv")
async def cepci_history_csv(request: Request) -> Response:
    """The same history as the file itself, for an approver who wants the source."""
    _require_staff(request)
    from app.core import cepci_history as hist
    return Response(
        content=hist.PATH.read_bytes(), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{hist.PATH.name}"',
                 "Cache-Control": "no-store"})


@router.get("/cost-indices")
async def cost_indices(request: Request, code: str | None = None) -> dict[str, Any]:
    """Every cost index GEX holds, and -- for one named `code` -- its observations and the inputs
    a calibration of it would take.

    This is a READ. Recording an observation is `POST /api/v1/cost-index/{code}/observations`,
    which lives in its own module because this console is GET-only (pinned by
    test_gex_console_pg.py). Calibrating is the PF engine's `POST /pf/index/forward`; its result
    is PROPOSED as an `index_forward_<CODE>_<PERIOD>` row and approved by a person, so no
    calibration is run from here either.
    """
    caller = _require_staff(request)
    ix = _cost_indices()
    deflators = _deflators_cited()
    for r in ix:
        r["last"] = _last_observation(r["index_code"])
        r.update(_index_role(r, deflators))
    # The caller, so the screen can offer a WITHDRAWAL only on a row this person approved
    # (migration 139). The server refuses anyone else regardless; this only keeps the button
    # from being offered where it would be refused.
    out: dict[str, Any] = {"indices": ix, "selected": None, "observations": [],
                           "families": _index_families(ix),
                           "calibration": _calibration_inputs(None), "calibrations": [],
                           "window_policy": None,
                           # Not per index: the admissible region belongs to the MODEL, not to
                           # any one series, so it is shown whether or not one is selected. The
                           # model is GABILLON2F because rule 1 applies no other to a cost
                           # index; it is read from the declaration, never spelled out here.
                           "bounds_policy": _bounds_policy(
                               rc.model_for_subject("COST_INDEX") or ""),
                           "forward_in_force": None,
                           "caller_user_id": caller.get("user_id") or caller.get("sub")}
    if code:
        hit = next((r for r in ix if r["index_code"] == code), None)
        if hit is None:
            raise HTTPException(status_code=404, detail={
                "code": "NO_SUCH_INDEX", "message": f"No cost index {code!r} is registered."})
        out["selected"] = code
        out["observations"] = _observations(code)
        out["calibration"] = _calibration_inputs(hit)
        out["calibrations"] = _calibrations(code)
        out["window_policy"] = _window_policy(code)
        # The curve a person approves is drawn against the rows that price runs today, not alone.
        out["forward_in_force"] = _forward_in_force(code, out["calibrations"])
    out["notes"] = [
        "A DERIVED level is one GEX computed from a publisher-reported change, not a published "
        "level. It is history and it is fitted, but it prices nothing until a person approves the "
        "index_level_<CODE>_<YEAR> row beside it on \"Reference values awaiting approval\" — "
        "and approving that authorises use, it does not make the level published.",
        "`cost_index_observation` is APPEND-ONLY. A correction is a new row citing the one it "
        "revises; nothing here rewrites a value.",
        "A level the publisher stated is PUBLISHED. One GEX computed from a published rate of "
        "change is DERIVED and must say how in its note. A PUBLISHED level reaches a TEA run "
        "unconditionally; a DERIVED one only once its index_level_<CODE>_<YEAR> row is approved "
        "(routes_tea._cost_index_history), and until then its year still needs a forward.",
        "Only the CEPCI prices anything today. The Eurostat series are recorded and licensed for "
        "redistribution but are components, not a plant cost index: blending them needs weights "
        "approved by a person, and the weights move the answer.",
        "A non-annual index is not collapsed to years anywhere. The Gabillon calibration takes "
        "annual points, so a monthly or quarterly index cannot be calibrated until the collapse "
        "rule is stated and recorded -- see `cost_index.annual_series`, which refuses to guess.",
        "The estimation WINDOW is a decision, so it is an approved `index_window_<CODE>` row "
        "(or `index_window_<CODE>_real_<DEFLATOR>` for a real-terms fit), not a constant in the "
        "code: it moves the CEPCI's 2030 forward by about 8.5%. The candidates are mutually "
        "exclusive -- approve exactly one. Two approved at once is a CONFLICT and every script "
        "that would fit refuses rather than choose.",
        "The BOUNDS a calibration may return are a decision too, and until 6 Dec 2026 they were "
        "five intervals in the engine's source with no recorded provenance. They are not only a "
        "guard against a degenerate optimum: on the CEPCI's 63 points BOTH edges of the widened "
        "2030 band are produced by parameter vectors sitting on three of them at once (kappa on "
        "its floor, rho at -0.95, mu_L at its ceiling), so the band's WIDTH is set by the bounds "
        "and not by the series -- and funding.index_exposure prices construction at the top of "
        "that band. Each endpoint is now an index_bound_<MODEL>_<PARAM>_<min|max> row. Unlike the "
        "window these do NOT fail closed: without the full approved set the engine's own declared "
        "defaults apply and each calibration records that they did (index_calibration."
        "bounds_basis). Tightening them would narrow the band and lower the capital exposure, "
        "which is exactly why it must be a decision with a before and an after.",
        "A REAL-terms fit prices in constant money. Its forward is NOT a nominal index and "
        "nothing in the platform carries an inflation view to turn it back into one, so "
        "approving a real window stops the forward proposals until that view exists.",
        "`index_calibration` is the run behind a forward, APPEND-ONLY: the window, n, the "
        "log-likelihood, every parameter with its standard error, which sat on a bound, and the "
        "sha256 of the series actually fitted. A re-calibration is a new row. A run marked "
        "SENSITIVITY was run to inform the window and is never proposed from.",
    ]
    return out


def _last_observation(code: str) -> dict | None:
    rows = _rows("SELECT period, value, kind FROM cost_index_observation WHERE index_code = :c "
                 "ORDER BY period DESC LIMIT 1", {"c": code})
    return {k: _plain(v) for k, v in rows[0].items()} if rows else None


def _observations(code: str, limit: int = 400) -> list[dict]:
    """Newest first, so a screen shows the live end of the series without paging.

    Each row carries its ACCEPTANCE where one exists (4 Dec 2026). A DERIVED level prices nothing
    until a person approves an `index_level_<CODE>_<YEAR>` row, so a screen that shows the kind
    and not the acceptance cannot answer the only question that matters about such a year: does it
    price a run today? `null` means no row has been proposed for it.
    """
    accept = _level_acceptances(code)
    out = []
    for r in _rows(
            "SELECT obs_id, period, value, kind, source, published_at, revision_of, note, "
            "recorded_by, recorded_at FROM cost_index_observation WHERE index_code = :c "
            "ORDER BY period DESC LIMIT :n", {"c": code, "n": limit}):
        row = {k: _plain(v) for k, v in r.items()}
        row["acceptance"] = accept.get(str(row.get("period")))
        out.append(row)
    return out


def _level_acceptances(code: str) -> dict[str, dict]:
    """period -> the `index_level_<CODE>_<YEAR>` row that accepts that DERIVED level, if any.

    The PARSE decides whose rows these are, as everywhere else: a prefix LIKE also matches a
    sibling index whose code starts with this one's. An unreadable record answers 503 through
    `_rows` rather than an empty dict -- "nothing accepted" and "could not look" must not read
    the same on the screen where a person decides.
    """
    from app.core.reference_catalog import parse_index_level
    out: dict[str, dict] = {}
    for r in _rows("SELECT ref_id, parameter_key, state, value_base, proposed_by, approved_by, "
                   "approved_at FROM reference_parameter WHERE parameter_key LIKE :k "
                   "AND state IN ('proposed', 'approved')", {"k": f"index_level_{code}_%"}):
        row = {k: _plain(v) for k, v in r.items()}
        parsed = parse_index_level(str(row["parameter_key"]))
        if parsed and parsed[0] == code:
            out[parsed[1]] = row
    return out


def _with_calibration(rows: list[dict]) -> list[dict]:
    """Attach each forward row's calibration, so the person approving it reads the fit (R6).

    This is the point of the record: the row is five numbers and a prose paragraph, and what the
    approver needs is the window, n, which drivers the data pins down, and the hash of the series
    fitted. `calibration` is null where none was recorded -- rows proposed before 4 Dec 2026
    state their fit in prose only, and that is said rather than papered over.

    `found_by` matters and is carried through: CITED means the row's own source names the run that
    produced its numbers; PRODUCED_KEYS means a calibration run FOR that key was found, which may
    be a later re-calibration whose rows nobody approved.

    A record that cannot be READ answers 503, as `_rows` does. It must never fall back to null:
    `calibration: null` means "none was recorded", and a swallowed connection error would make
    that a lie on the one screen where a person decides whether to approve the number.
    """
    from app.core import index_calibration as ical
    from app.core.db_backend import fuelref_connection
    keep = ("calibration_id", "standing", "window_first", "window_last", "observations",
            "series_sha256", "loglik", "model", "method", "horizon_years", "engine",
            "filtered_level", "last_observed", "calibrated_at", "recorded_by", "found_by")
    conn = None
    try:
        conn = fuelref_connection(company_id=PLATFORM_ADMIN)
        for r in rows:
            hit = ical.for_key(conn, r["parameter_key"], source_name=r.get("source_name"))
            if hit:
                slim = {k: _plain(hit.get(k)) for k in keep}
                slim["identified"] = ical.identified(hit)
                r["calibration"] = slim
            else:
                r["calibration"] = None
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail={
            "code": "CALIBRATION_RECORD_UNREADABLE",
            "message": f"The calibration record could not be read: {type(exc).__name__}. "
                       f"No forward is shown as uncalibrated on this basis."}) from exc
    finally:
        if conn is not None:
            conn.close()
    return rows


def _calibrations(code: str, limit: int = 20) -> list[dict]:
    """The calibration runs recorded for this index, newest first (R6, migration 137).

    Each carries `identified`, the plain reading of the fit from
    `index_calibration.identified` -- which forward drivers the data actually pins down. It is
    not a score and it gates nothing: it is the single thing a person approving a forward most
    needs and is least likely to work out of a prose paragraph. Nothing is recomputed here.
    """
    from app.core import index_calibration as ical
    # The JSONB columns come back as objects and must NOT go through `_plain`, which stringifies
    # anything it cannot read as a number -- a dict would arrive as a Python repr the screen
    # cannot parse. Only the scalars are normalised.
    jsonb = {"params", "standard_errors", "on_a_bound", "fixed", "produced_keys",
             # 7 Dec 2026: the forward TABLE the fit produced, and the parameter envelope (140),
             # so the screen can draw the curve instead of listing five numbers. Both are jsonb
             # and must bypass `_plain` for the reason above.
             "forward", "forward_envelope", "bounds_used"}
    rows = [{k: (v if k in jsonb else _plain(v)) for k, v in r.items()} for r in _rows(
        "SELECT calibration_id, standing, window_first, window_last, observations, "
        "series_sha256, model, method, loglik, params, standard_errors, on_a_bound, fixed, "
        "observed_growth, filtered_level, last_observed, engine, horizon_years, produced_keys, "
        "terms, deflator_code, deflator_sha256, forward, forward_envelope, band_basis, "
        "bounds_basis, bounds_used, "
        "note, calibrated_at, recorded_by FROM index_calibration WHERE index_code = :c "
        "ORDER BY calibrated_at DESC LIMIT :n", {"c": code, "n": limit})]
    for r in rows:
        for k in jsonb:
            if isinstance(r.get(k), str):          # a shim that hands back text, not jsonb
                r[k] = json.loads(r[k])
        r["identified"] = ical.identified(r)
    return rows


def _forward_in_force(code: str, calibrations: list[dict]) -> dict[str, Any]:
    """The approved forward rows for this index, over every period any recorded calibration covers.

    This is on the screen for one reason: today the CEPCI rows IN FORCE come from the 1990-2024 fit
    (2030 = 914.8) while the 63-point BASIS calibration says 964.7. A curve drawn from a calibration
    alone would read as the curve that prices runs, and it is not. 503 rather than an empty dict --
    "nothing approved" and "the registry could not be read" are different facts.
    """
    from app.api.v1.routes_tea import approved_index_forward
    periods = {str(f.get("year")) for cal in calibrations for f in (cal.get("forward") or [])
               if f.get("year")}
    if not periods:
        return {"rows": [], "periods": []}
    try:
        got = approved_index_forward(code, periods)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail={
            "code": "FORWARD_IN_FORCE_UNREADABLE",
            "message": f"The approved forward rows for {code} could not be read: {exc}. The curve is "
                       "not drawn against them rather than drawn as if nothing were in force."})
    rows = [{"year": int(p), **v} for p, v in sorted(got.items())]
    return {"rows": rows, "periods": sorted(periods),
            "deprecated_key": any(str(r.get("parameter_key", "")).startswith("cepci_forward_")
                                  for r in rows)}


def _bounds_policy(model: str) -> dict[str, Any]:
    """The admissible region a calibration of `model` is fitted in (141).

    503 rather than an empty policy, for the reason `_window_policy` gives: "no bounds are
    approved" and "the registry could not be read" are different facts, and this screen is where
    the second one would be mistaken for the first. Unlike the window, an unapproved region does
    NOT stop a fit -- the engine's own declared defaults apply and each run records that they
    did -- so the state is shown beside the numbers rather than as a blocker.
    """
    from app.core import index_bounds as ib
    from app.core.db_backend import fuelref_connection
    try:
        conn = fuelref_connection(company_id="PLATFORM_ADMIN")
        try:
            return ib.bounds_policy(conn, model)
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail={
            "code": "BOUNDS_POLICY_UNREADABLE",
            "message": f"The calibration-bounds policy could not be read: {type(exc).__name__}. "
                       f"No region is shown as approved or unapproved on this basis."}) from exc


def _window_policy(code: str) -> dict[str, Any]:
    """What has been decided about how this index may be calibrated (R4, migration 138).

    The window moves the answer -- on the CEPCI, 1963 against 1990 moves the 2030 forward by
    about 8.5% -- so it is an approved reference row, not a constant in the tree. The states this
    can report are APPROVED, AWAITING_APPROVAL, NOT_PROPOSED and CONFLICT; CONFLICT is two rows
    approved at once, which is not a choice, and nothing here picks between them.

    A record that cannot be READ answers 503, never an empty policy: "no window is approved" and
    "the registry could not be reached" are different facts, and only one of them means a script
    should refuse to fit.
    """
    from app.core import index_calibration as ical
    from app.core.db_backend import fuelref_connection
    try:
        conn = fuelref_connection(company_id="PLATFORM_ADMIN")
        try:
            return ical.window_policy(conn, code)
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail={
            "code": "WINDOW_POLICY_UNREADABLE",
            "message": f"The estimation-window policy could not be read: {type(exc).__name__}. "
                       f"No index is shown as having an unapproved window on this basis."}) from exc


def _calibration_inputs(ix: dict | None) -> dict[str, Any]:
    """What a Gabillon calibration of this index would take, as the ENGINE defines it.

    The engine's `IndexForwardRequest` is the authority: index_name, source, series (at least 10
    annual points) and horizon_years 1..15. There is no window parameter -- the window IS which
    points are sent, which is why it has to be chosen and recorded rather than defaulted.
    """
    periods: list[str] = []
    annual = bool(ix) and ix["frequency"] == "ANNUAL"
    if ix and annual:
        periods = [str(r["period"]) for r in _rows(
            "SELECT period FROM cost_index_observation WHERE index_code = :c AND kind = 'PUBLISHED'"
            " ORDER BY period", {"c": ix["index_code"]})]
    blocked = None if annual else (
        "This index is not annual. The calibration takes annual points and nothing collapses a "
        "monthly or quarterly series yet." if ix else "Select an index.")
    return {
        "engine_route": "POST /pf/index/forward (PF engine, :8001)",
        "fields": [
            {"name": "index_code", "kind": "index", "value": (ix or {}).get("index_code"),
             "note": "The registered index. Its code names the forward rows: "
                     "index_forward_<CODE>_<PERIOD>."},
            {"name": "window_first", "kind": "period", "value": periods[0] if periods else None,
             "options": periods,
             "note": "First point sent. THE WINDOW IS AN INPUT, not a default: on the CEPCI, "
                     "1963 vs 1990 moves the 2030 forward by about 8.5%."},
            {"name": "window_last", "kind": "period", "value": periods[-1] if periods else None,
             "options": periods,
             "note": "Last point sent. PUBLISHED levels only are offered; a DERIVED level is "
                     "history but is not a published observation."},
            {"name": "horizon_years", "kind": "int", "value": 5, "min": 1, "max": 15,
             "note": "Years forward of the last point. The engine refuses outside 1..15."},
            {"name": "lambda_S", "kind": "fixed", "value": 0,
             "note": "Fixed at 0 and not an input: a cost index is not traded, so it carries no "
                     "market price of risk."},
        ],
        "derived": {"points_available": len(periods),
                    "minimum_points": 10,
                    "enough": len(periods) >= 10},
        "blocked": blocked,
        "result_is_a_proposal": "The calibration's output is PROPOSED as index_forward_<CODE>_"
                                "<PERIOD> rows with their low/base/high band and the fit quoted "
                                "in the source basis. A person approves each row. No script, and "
                                "no screen, approves.",
    }


@router.get("/tea-parameters")
async def tea_parameters(request: Request) -> dict[str, Any]:
    """What the TEA engine prices with: the pinned correlation set, GEX's equipment train under
    four eyes, and the TEA reference values."""
    _require_staff(request)
    import httpx
    from app.api.v1.routes_tea import TEA_ENGINE_URL
    engine, engine_error = None, None
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(f"{TEA_ENGINE_URL}/tea/correlations",
                                 headers={"Authorization": request.headers.get("Authorization", "")})
        if r.status_code == 200:
            engine = r.json()
        else:
            engine_error = f"TEA engine answered {r.status_code}"
    except httpx.HTTPError as e:
        engine_error = f"TEA engine unavailable: {type(e).__name__}"
    spec = [{k: _plain(v) for k, v in r.items()} for r in _rows(
        "SELECT spec_id, fuel_id, role, node, category, equipment_type, material, base_param, base_param_unit, "
        "scale_exp, reference_nameplate_t_per_year, state, proposed_by, proposed_at, approved_by, approved_at, note "
        "FROM tea_equipment_spec ORDER BY fuel_id, state, role")]
    pinned = [{k: _plain(v) for k, v in r.items()} for r in _rows(
        "SELECT set_hash, openpytea_version, correlations, cepci_year_min, cepci_year_max, "
        "gex_supplied_cepci_years, state, first_seen_at, first_seen_project, reviewed_by, reviewed_at, note "
        "FROM tea_correlation_set ORDER BY first_seen_at")]
    return {"engine": engine, "engine_error": engine_error, "equipment_spec": spec,
            "correlation_sets_seen": pinned,
            "reference": _reference("parameter_key = ANY(:k)", {"k": list(TEA_REFERENCE_KEYS)})}


# --------------------------------------------------------------------------------------------
# Choosing the estimation window. Both of these are READS: this console is GET-only (pinned by
# `test_gex_console_pg.py`), so the proposal that follows a preview goes to the reference
# router, as approving and withdrawing already do.

@router.get("/cost-indices/{code}/window-candidates")
def window_candidates(code: str, request: Request, deflator: str | None = None) -> dict[str, Any]:
    """Every first year the record admits for this index, and how many points each leaves.

    The last year is never a choice -- it is whatever the record holds now -- so the number of
    points IS the first year. A year added to the record widens every window by one without
    anybody re-approving it; the fit behind an already-approved forward does NOT move with it.
    """
    _require_staff(request)
    from app.core import index_window as iw
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")
    try:
        return iw.candidates(conn, code, deflator=deflator)
    except iw.WindowChoiceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:                                   # noqa: BLE001
        # 503 and not an empty list: "no candidates" and "I could not read the record" must not
        # look the same on the screen where the window is chosen.
        raise HTTPException(status_code=503,
                            detail=f"WINDOW_CANDIDATES_UNREADABLE: {exc}") from exc
    finally:
        conn.close()


@router.get("/cost-indices/{code}/window-preview")
def window_preview(code: str, request: Request, first_year: int, horizon_years: int = 5,
                   deflator: str | None = None) -> dict[str, Any]:
    """What this window would give, before anyone proposes it. RECORDS NOTHING.

    It calibrates through the PF engine and returns the fit with its standard errors and a plain
    reading of which parameters the data supports. That reading is the point: the window in
    force came from 36 points and leaves two of five parameters unidentified, and nothing on a
    screen said so until it had already been approved.
    """
    _require_staff(request)
    from app.core import index_window as iw
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")
    try:
        out = iw.preview(conn, code, int(first_year), horizon_years=int(horizon_years),
                         deflator=deflator)
        out["policy"] = _window_policy_for(conn, code)
        return out
    except iw.WindowChoiceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/cost-indices/{code}/weighting-preview")
def weighting_preview(code: str, request: Request, method: str = "UNIFORM",
                      first_year: int | None = None, horizon_years: int = 5,
                      half_life: float | None = None, window_years: int | None = None,
                      w: str | None = None) -> dict[str, Any]:
    """What weighting this index's own history would do to the fit. RECORDS NOTHING (7 Dec 2026).

    The manual calibration methodology, reachable at last. The computation has been in the PF
    engine since 5 December (`POST /pf/index/forward-lbw`, the reduced LBW model with optional
    per-year weights) with no caller, so nobody could see what a weighting costs.

    It PROPOSES nothing, and `core/index_weighting.BLOCKED` says why in words: a weight
    configuration has no reference key shape yet, and `index_calibration` refuses a second model
    on one series at one horizon. Both are decisions, not omissions.

    `w` carries a MANUAL weighting as `2021:3,2022:3` -- a query string, because this console is
    GET-only and a GET cannot write. A repeated year is refused rather than letting the last one
    win, the same rule the engine applies to its own weights array.
    """
    _require_staff(request)
    from app.core import index_weighting as iwt
    from app.core.db_backend import fuelref_connection
    manual: dict[str, float] = {}
    for part in (w or "").split(","):
        if not part.strip():
            continue
        year, _, weight = part.partition(":")
        if not _:
            raise HTTPException(status_code=422, detail=f"{part!r} is not year:weight")
        if year.strip() in manual:
            raise HTTPException(status_code=422,
                                detail=f"year {year.strip()} is weighted twice")
        try:
            manual[year.strip()] = float(weight)
        except ValueError:
            raise HTTPException(status_code=422,
                                detail=f"{weight!r} is not a weight") from None
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")
    try:
        return iwt.preview(conn, code, method=method,
                           first_year=int(first_year) if first_year else None,
                           horizon_years=int(horizon_years), half_life=half_life,
                           window_years=window_years, manual=manual or None)
    except iwt.WeightingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        conn.close()


def _window_policy_for(conn, code: str) -> dict[str, Any]:
    """What stands today, so the screen can say what proposing this would have to displace."""
    from app.core import index_calibration as ical
    try:
        p = ical.window_policy(conn, code)
    except Exception as exc:                                   # noqa: BLE001
        return {"state": "UNREADABLE", "message": str(exc)}
    approved = p.get("approved") or ([p["window"]] if p.get("window") else [])
    return {"state": p.get("state"), "message": p.get("message"),
            "approved": approved,
            "must_be_withdrawn_first": [a.get("parameter_key") for a in approved]}
