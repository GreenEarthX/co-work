"""
seed_demo.py — the India H2 + e-methanol demo world, seeded to a scene checkpoint (Phase 3).
=============================================================================================
Fixtures that no route creates (organisations, TEST accounts, reviewer firms, the bank's notice) are
written as gex_user, each carrying MARKER. EVERYTHING ELSE goes through the live platform's own routes,
signed in as the party who acts (producer, EPC, engineer, GEX staff, bank, buyers): no state is written
behind the platform's back, so every status on screen is one the workflow produced.

    --until S1   organisations and users only (the producer creates the project on screen)
    --until S2   + both projects, the subproject link, the internal transfer, the EPC's delegation,
                   the schedule and the DEMO hydrogen agreement
    --until S3   + the EPC's cost bases and TEA runs, the engineer and certifier appointed by GEX staff
    --until S4   + the engineer's conditioned TEA reviews (TEST), finding IE-01 and its resolution, the
                   certifier's assessments, financing cases (70 % debt), both returns versions published
                   and shared with the bank (that version only)
    --until S5   + the bank's recorded CONDITIONS on both versions (it approves nothing)
    --until S6   + methanol capacity, an UNVERIFIED token, the producer's FCA Kandla listing, three buyers'
                   RFQs (one compatible, two not, with the platform's reasons), the buyer's enquiry
    --until S7   + LOI and MoU kept as non-binding documents, planned output on the offtake card, the
                   buyer's proposal, the producer's acceptance, the contract confirmed four-eyes by both
    --until END  + methanol Base case v2 published from the contract; v1 and the bank's review of it kept

Each checkpoint is the state at the START of that scene: what a scene shows being entered is entered by
the recording script, not here. Re-running is idempotent: every step looks for its own result first.

    --reset      removes every demo record (by MARKER, the demo tenants and their projects), documents
                 on disk included. Ledger events are kept: they are hash-chained.

Credentials: demo/india_h2_meoh/.env.demo (git-ignored, mode 600), created on first run with a random
password per account. They are never printed.

    cd backend && set -a && . ./.env && set +a && export DATABASE_URL ALEMBIC_DATABASE_URL
    ./venv/bin/python ../demo/india_h2_meoh/seed_demo.py --until S3
    ./venv/bin/python ../demo/india_h2_meoh/seed_demo.py --reset
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1] / "backend"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(BACKEND))

import demo_world as W  # noqa: E402

API = os.environ.get("DEMO_API", "http://localhost:8000")
STAGES = ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "END")
LOG: list[str] = []


def say(line: str) -> None:
    LOG.append(line)
    print(line, flush=True)


class SeedStop(RuntimeError):
    """A step the platform refused: reported as it came, never worked around."""


# ── credentials (.env.demo) ────────────────────────────────────────────────────

def credentials() -> dict:
    found = {}
    if W.ENV_FILE.exists():
        for line in W.ENV_FILE.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                found[k.strip()] = v.strip()
    changed = False
    for key in W.USERS:
        env = f"DEMO_{key.upper()}_PASSWORD"
        if env not in found:
            # letters, digits and the policy's symbol, so any password rule in auth accepts it
            found[env] = "Dm-" + secrets.token_urlsafe(18) + "9a!"
            changed = True
    if changed:
        lines = ["# India demo TEST accounts (seed_demo.py). Git-ignored. Never commit, never print.",
                 "# Sign-in e-mail for account <key> is <key with dots>@" + W.EMAIL_DOMAIN]
        lines += [f"DEMO_{k.upper()}_EMAIL={W.email(k)}" for k in W.USERS]
        lines += [f"{k}={v}" for k, v in sorted(found.items()) if k.endswith("_PASSWORD")]
        W.ENV_FILE.write_text("\n".join(lines) + "\n")
        os.chmod(W.ENV_FILE, 0o600)
    return {k: found[f"DEMO_{k.upper()}_PASSWORD"] for k in W.USERS}


# ── the database, for fixtures only (gex_user) ─────────────────────────────────

def db():
    import psycopg2
    import psycopg2.extras
    dsn = os.environ.get("ALEMBIC_DATABASE_URL")
    if not dsn:
        sys.exit("Export ALEMBIC_DATABASE_URL (gex_user) first; see .claude/CLAUDE.md.")
    conn = psycopg2.connect(dsn.replace("postgresql+psycopg2://", "postgresql://"),
                            cursor_factory=psycopg2.extras.RealDictCursor)
    with conn.cursor() as c:
        c.execute("SET app.current_company_id = 'PLATFORM_ADMIN'")
    return conn


def fixtures(passwords: dict) -> None:
    from app.core.auth import pwd_context
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    note = ("TEST fixture for the India H2 + e-methanol demo film (JML 2026-11-27). Vetting BYPASSED: no "
            "telephone verification, no usage agreement. Fictional organisation and person.")
    conn = db()
    try:
        c = conn.cursor()
        made = []
        for cid, (name, ctype, jur) in W.ORGS.items():
            c.execute("INSERT INTO tenants (company_id, company_name, company_type, jurisdiction) VALUES "
                      "(%s,%s,%s,%s) ON CONFLICT (company_id) DO NOTHING", (cid, name, ctype, jur))
            made += [f"tenant {cid}"] if c.rowcount else []
        for key, (cid, uname, function, service, admin) in W.USERS.items():
            ctype, jur = (W.ORGS[cid][1], W.ORGS[cid][2]) if cid in W.ORGS else ("THIRD_PARTY", "GB")
            cname = W.ORGS[cid][0] if cid in W.ORGS else "GreenEarthX"
            c.execute(
                "INSERT INTO auth_users (user_id, email, password_hash, company_id, company_name, company_type, "
                "service_type, business_function, user_name, jurisdiction, kyc_status, is_active, account_state, "
                "registered_at, activated_at, activated_by, vetting_note, is_platform_admin) VALUES "
                "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'TEST',1,'ACTIVE',%s,%s,%s,%s,%s) ON CONFLICT (user_id) DO NOTHING",
                (W.user_id(key), W.email(key), pwd_context.hash(passwords[key]), cid, cname, ctype, service,
                 function, uname, jur, now, now, W.MARKER, note, 1 if admin else 0))
            made += [f"account {key}"] if c.rowcount else []
        for cid, (kind, services, desc) in W.FIRMS.items():
            c.execute("INSERT INTO reviewer_firm (company_id, firm_kind, services, description, is_test, registered_by) "
                      "VALUES (%s,%s,%s,%s,true,%s) ON CONFLICT (company_id) DO NOTHING",
                      (cid, kind, services, desc, W.MARKER))
            made += [f"reviewer firm {cid} (TEST)"] if c.rowcount else []
        for cid, notice in W.NOTICES.items():
            c.execute("INSERT INTO organisation_notice (company_id, notice, set_by) VALUES (%s,%s,%s) "
                      "ON CONFLICT (company_id) DO NOTHING", (cid, notice, W.MARKER))
            made += [f"notice on {cid}"] if c.rowcount else []
        conn.commit()
        say("fixtures: " + (", ".join(made) if made else "all present"))
    finally:
        conn.close()


def demo_tenants(c) -> list[str]:
    """The demo companies: those declared, and any company a MARKER account belongs to. GEX's own tenant is
    never one of them (the TEST staff account sits in it): refusing here is the guard."""
    c.execute("SELECT DISTINCT company_id FROM auth_users WHERE activated_by = %s", (W.MARKER,))
    found = set(W.ORGS) | {r["company_id"] for r in c.fetchall()}
    found.discard(W.GEX_TENANT)
    if not found or any(not t for t in found):
        raise SeedStop("reset: no demo tenant identified")
    return sorted(found)


def demo_projects(c, tenants: list[str]) -> list[str]:
    c.execute("SELECT project_id FROM projects WHERE owner_tenant_id = ANY(%s)", (tenants,))
    return [r["project_id"] for r in c.fetchall()]


_FKS = """SELECT con.conrelid::regclass::text AS child, a.attname AS ccol,
                  con.confrelid::regclass::text AS parent, af.attname AS pcol
           FROM pg_constraint con
           JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = con.conkey[1]
           JOIN pg_attribute af ON af.attrelid = con.confrelid AND af.attnum = con.confkey[1]
           WHERE con.contype = 'f' AND array_length(con.conkey, 1) = 1
             AND con.connamespace = 'public'::regnamespace"""


def _orphans(c, fk) -> set:
    c.execute(f'SELECT DISTINCT ch."{fk["ccol"]}"::text AS v FROM {fk["child"]} ch WHERE ch."{fk["ccol"]}" IS NOT NULL '
              f'AND NOT EXISTS (SELECT 1 FROM {fk["parent"]} p WHERE p."{fk["pcol"]}" = ch."{fk["ccol"]}")')
    return {r["v"] for r in c.fetchall()}


# Hash-chained across the whole platform: a deletion would break every later link. Kept, as every
# other fixture removal keeps them; the demo's events name demo ids, which is how they are recognised.
KEEP = {"platform_events", "canonical_ledger_entries", "evidence_ledger", "alembic_version", "tenants", "auth_users"}


def reset(execute: bool = True) -> None:
    """Every row of the demo: in any table with a project column naming a demo project, or a company / tenant
    / user column naming a demo party; then the rows that only point at those (foreign keys), and the anchor
    outbox of the demo's contracts. Append-only and immutable triggers are suspended for THIS transaction only
    (session_replication_role = replica), as the other fixture removals do. Orphans that existed BEFORE the
    reset are left alone: only the ones it creates are removed."""
    import shutil
    conn = db()
    try:
        c = conn.cursor()
        tenants = demo_tenants(c)
        projects = demo_projects(c, tenants)
        users = [W.user_id(k) for k in W.USERS]
        c.execute(_FKS)
        fks = [dict(r) for r in c.fetchall() if r["child"] not in KEEP]
        before = {(f["child"], f["ccol"]): _orphans(c, f) for f in fks}
        c.execute("SET LOCAL session_replication_role = replica")
        c.execute("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema='public' "
                  "AND table_name IN (SELECT table_name FROM information_schema.tables WHERE table_schema='public' "
                  "AND table_type='BASE TABLE')")
        cols: dict[str, set] = {}
        for r in c.fetchall():
            cols.setdefault(r["table_name"], set()).add(r["column_name"])
        # tokens carry no project or party column and no foreign key to capacities: follow them by id
        c.execute("SELECT id::text AS id FROM capacities WHERE project_id = ANY(%s)", (projects,))
        capacities = [r["id"] for r in c.fetchall()]
        c.execute("WITH RECURSIVE t AS (SELECT id FROM tokens WHERE capacity_id::text = ANY(%s) UNION "
                  "SELECT k.id FROM tokens k JOIN t ON k.parent_token_id = t.id) SELECT id::text AS id FROM t",
                  (capacities,))
        tokens = [r["id"] for r in c.fetchall()]
        c.execute("SELECT id FROM tb_contract WHERE project_id = ANY(%s) OR owner_company_id = ANY(%s)",
                  (projects, tenants))
        contracts = [str(r["id"]) for r in c.fetchall()]
        if contracts:
            c.execute("DELETE FROM ledger_anchor_outbox WHERE contract_id::text = ANY(%s)", (contracts,))
        keep = KEEP
        project_cols = ("project_id", "parent_project_id", "subproject_id")
        party_cols = ("company_id", "owner_tenant_id", "owner_company_id", "tenant_id", "buyer_company_id",
                      "seller_company_id", "holder_company_id", "reviewer_company_id", "counterparty_company_id",
                      "grantee_company_id")
        user_cols = ("user_id", "reviewer_user_id", "grantee_user_id")
        removed = {}
        for t, cs in sorted(cols.items()):
            if t in keep:
                continue
            where, args = [], []
            for col in project_cols:
                if col in cs and projects:
                    where.append(f"{col} = ANY(%s)")
                    args.append(projects)
            for col in party_cols:
                if col in cs:
                    where.append(f"{col} = ANY(%s)")
                    args.append(tenants)
            for col in user_cols:
                if col in cs:
                    where.append(f"{col} = ANY(%s)")
                    args.append(users)
            for col, ids in (("capacity_id", capacities), ("token_id", tokens), ("parent_token_id", tokens)):
                if col in cs and ids:
                    where.append(f"{col}::text = ANY(%s)")
                    args.append(ids)
            if t == "tokens" and tokens:
                where.append("id::text = ANY(%s)")
                args.append(tokens)
            if not where:
                continue
            c.execute("SAVEPOINT s")
            try:
                c.execute(f'DELETE FROM "{t}" WHERE ' + " OR ".join(where), args)
                if c.rowcount:
                    removed[t] = c.rowcount
                c.execute("RELEASE SAVEPOINT s")
            except Exception as exc:  # noqa: BLE001 — a column of another type: report, never guess
                c.execute("ROLLBACK TO SAVEPOINT s")
                say(f"  reset: {t} skipped ({str(exc).splitlines()[0]})")
        c.execute("DELETE FROM projects WHERE owner_tenant_id = ANY(%s)", (tenants,))
        removed["projects"] = c.rowcount
        c.execute("DELETE FROM auth_users WHERE user_id = ANY(%s) AND activated_by = %s", (users, W.MARKER))
        removed["auth_users"] = c.rowcount
        c.execute("DELETE FROM tenants WHERE company_id = ANY(%s)", (tenants,))
        removed["tenants"] = c.rowcount
        for _ in range(10):                      # rows that pointed only at what was removed
            n = 0
            for f in fks:
                gone = _orphans(c, f) - before[(f["child"], f["ccol"])]
                if gone:
                    c.execute(f'DELETE FROM {f["child"]} WHERE "{f["ccol"]}"::text = ANY(%s)', (list(gone),))
                    removed[f["child"]] = removed.get(f["child"], 0) + c.rowcount
                    n += c.rowcount
            if not n:
                break
        if not execute:
            conn.rollback()
            say("reset DRY RUN (nothing deleted): tenants " + ", ".join(tenants) + "; projects " + ", ".join(projects))
            say("  would remove: " + ", ".join(f"{t} {n}" for t, n in sorted(removed.items()) if n))
            return
        conn.commit()
        say("reset: " + ", ".join(f"{t} {n}" for t, n in sorted(removed.items()) if n) if removed else "reset: nothing")
        docs_root = Path(os.environ.get("EVIDENCE_DOCS_DIR", BACKEND / "data" / "evidence_docs"))
        for p in projects:
            d = docs_root / p
            if d.is_dir():
                shutil.rmtree(d)
                say(f"  removed stored documents {d}")
    finally:
        conn.close()


# ── the platform, as each party ────────────────────────────────────────────────

class Party:
    def __init__(self, key: str, password: str):
        import httpx
        self.key = key
        r = httpx.post(f"{API}/api/v1/auth/login", json={"email": W.email(key), "password": password}, timeout=30)
        if r.status_code != 200:
            raise SeedStop(f"sign-in as {key} answered {r.status_code}: {r.text[:300]}")
        self.c = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {r.json()['access_token']}"},
                              timeout=180)

    def call(self, method: str, path: str, ok=(200, 201), **kw):
        r = self.c.request(method, path, **kw)
        if r.status_code not in ok:
            raise SeedStop(f"{self.key}: {method} {path} answered {r.status_code}: {r.text[:900]}")
        ct = r.headers.get("content-type", "")
        return r.json() if "json" in ct else r.content


_PARTIES: dict[str, Party] = {}
_PW: dict = {}


def as_(key: str, fresh: bool = False) -> Party:
    """Signed in as `key`. `fresh` signs in again (an appointment reaches the token at the next sign-in)."""
    if fresh or key not in _PARTIES:
        _PARTIES[key] = Party(key, _PW[key])
    return _PARTIES[key]


def project_ids() -> dict:
    conn = db()
    try:
        c = conn.cursor()
        c.execute("SELECT project_id, project_name FROM projects WHERE owner_tenant_id = %s", (W.PRODUCER,))
        return {r["project_name"]: r["project_id"] for r in c.fetchall()}
    finally:
        conn.close()


def document(name: str, text: str) -> tuple[bytes, str]:
    """A synthetic document, marked DEMO on every page it has, kept in documents/ for the record."""
    body = ("DEMO — SYNTHETIC DOCUMENT FOR THE GEX INDIA DEMONSTRATION. NOT A REAL AGREEMENT, INSTRUCTION OR "
            "FINDING. ALL PARTIES ARE FICTIONAL.\n\n" + text.strip() + "\n\nDEMO — END OF DOCUMENT\n").encode()
    W.DOCS.mkdir(exist_ok=True)
    (W.DOCS / name).write_bytes(body)
    return body, hashlib.sha256(body).hexdigest()


# ── the workbook, edited by its grey keys (as an engineer's Excel edits it) ────

def _wb(data: bytes):
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(data))


def _put(wb, sheet: str, key: str, value, source=None, standing=None):
    ws = wb[sheet]
    for r in range(1, ws.max_row + 1):
        if ws.cell(r, 1).value == key:
            ws.cell(r, 3).value = value
            if source is not None:
                ws.cell(r, 5).value = source
            if not key.startswith(("boundary.", "scope.")):
                ws.cell(r, 6).value = W.AS_OF
                ws.cell(r, 7).value = standing
            return
    raise SeedStop(f"workbook sheet {sheet!r} has no row {key!r}")


def _rows(wb, sheet: str, header: str, columns, data: list[dict]):
    ws = wb[sheet]
    start = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == header)
    r = start + 1
    while ws.cell(r, 1).value == "row":
        values = data[r - start - 1] if r - start - 1 < len(data) else {}
        for j, name in enumerate(columns, 2):
            ws.cell(r, j).value = values.get(name)
        r += 1
    if len(data) > r - start - 1:
        raise SeedStop(f"{sheet}: {len(data)} rows do not fit the template's {r - start - 1}")


def _blob(wb) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── S2: the producer's set-up ──────────────────────────────────────────────────

def _create_project(ceo: Party, name: str, molecule: str, mtpd: float) -> str:
    found = project_ids().get(name)
    if found:
        return found
    out = ceo.call("POST", "/api/v1/projects", json={
        "name": name, "molecule": molecule, "location": W.SITE, "country": "IN", "capacity_mtpd": mtpd,
        # No CapEx at creation: the record's field is EUR, the project is USD (D1). The plant's figure comes
        # from its TEA run; a missing record CapEx is null end to end, never 0.
        "capex_eur": None, "power_model": "OFF_GRID_BTM", "financing_model": "PROJECT_FINANCE",
        "phase": "development", "lat": W.LAT, "lng": W.LNG})
    say(f"  project {out['id']} created ({name})")
    return out["id"]


def stage_s2() -> None:
    ceo = as_("producer_ceo")
    parent = _create_project(ceo, W.PARENT_NAME, "H2", round(W.H2_T / 365, 4))
    sub = _create_project(ceo, W.SUB_NAME, "E_METHANOL", round(W.MEOH_T / 365, 4))
    # D1/D2: the producer's CFO states each project's currency and its one rate before anything is priced.
    cfo = as_("producer_cfo")
    for p in (parent, sub):
        try:
            have = cfo.call("GET", f"/api/v1/calculation-chain/{p}/evaluation-basis")["basis"]
        except SeedStop:
            have = None
        if not have or (have["currency"], have["rate"]) != (W.CURRENCY, W.RATE):
            cfo.call("PUT", f"/api/v1/calculation-chain/{p}/evaluation-basis", json=W.BASIS)
            say(f"  evaluation basis stated on {p}: {W.CURRENCY}, {W.RATE:.0%} nominal (pack)")
    listing = ceo.call("GET", f"/api/v1/calculation-chain/{parent}/subprojects")
    if not any(s["subproject_id"] == sub for s in listing["subprojects"]):
        ceo.call("POST", f"/api/v1/calculation-chain/{parent}/subprojects", json={"subproject_id": sub})
        say(f"  {sub} linked as a management subproject of {parent}")
        listing = ceo.call("GET", f"/api/v1/calculation-chain/{parent}/subprojects")
    s = next(x for x in listing["subprojects"] if x["subproject_id"] == sub)
    if not s.get("transfer"):
        ceo.call("POST", f"/api/v1/calculation-chain/{parent}/subprojects/{sub}/transfers", json={"streams": [
            {"stream": "hydrogen", "quantity": W.H2_INT_T, "unit": "t/yr",
             "basis": "50% of usable hydrogen by mass (pack h2_external_fraction); management allocation, not a sale",
             "transfer_price_eur_per_unit": None},
            {"stream": "electricity", "quantity": W.MEOH_MWH, "unit": "MWh/yr",
             "basis": "methanol unit power from the parent's off-grid PV, 1.111 MWh/t (pack); no tariff",
             "transfer_price_eur_per_unit": None}],
            "note": "No management transfer price is stated in the research pack: left unknown, not zero."})
        say("  internal transfer v1 recorded (hydrogen 134.01 t/yr, electricity 744.5 MWh/yr, unpriced)")
    epc = W.user_id("epc_engineer")
    for p in (parent, sub):
        d = ceo.call("GET", f"/api/v1/calculation-chain/{p}/technical-delegates")
        if not any(x["user_id"] == epc and x["status"] == "active" for x in d["delegates"]):
            ceo.call("POST", f"/api/v1/calculation-chain/{p}/technical-delegates",
                     json={"user_id": epc, "reason": "EPC: technical and equipment scope, cost sources, TEA"})
            say(f"  technical edit delegated to the EPC engineer on {p}")
    for p in (parent, sub):
        _card(ceo, p, "schedule", {"fid_target_date": "2027-01-01", "construction_months_p80": 24,
                                   "forecast_cod_date": "2029-01-01"})
    _offtake_card(as_("producer_commercial"), parent, shared={
        "planned_output_tonnes_per_year": W.H2_T,
        "product_spec_standard": "99.999 % vol H2 target (ISO 14687 evidence pending)"}, buyer={
        "counterparty_name": "TEST — Western India Industrial Hydrogen Demo", "counterparty_role": "END_USER",
        "commitment_form": "TAKE_OR_PAY", "take_or_pay_pct": 0.9, "contracted_tonnes_per_year": W.H2_EXT_T,
        "tenor_years": 15, "price_mechanism": "FIXED", "first_delivery_date": "2029-01-01",
        "source": "DEMO illustrative hydrogen SPA (H2_SPA_illustrative_DEMO.txt), not executed", "as_of": W.AS_OF})
    _h2_agreement_document(ceo, parent)


def _card(party: Party, project: str, kind: str, terms: dict) -> None:
    have = party.call("GET", "/api/v1/bankability/terms", params={"project_id": project})
    current = ((have.get("cards") or {}).get(kind) or {}).get("terms") or {}
    if all(current.get(k) == v for k, v in terms.items()):
        return
    party.call("PUT", "/api/v1/bankability/terms", json={"project_id": project, "card_type": kind, "terms": terms})
    say(f"  {kind} card saved on {project}")


def _offtake_card(cfo: Party, project: str, *, shared: dict, buyer: dict) -> None:
    """The producer DECLARES the offtake terms through the workbook's Offtake tab, as its commercial lead (the producer's route to
    the card; the gate route reserves it for the offtaker). The counterparty has not confirmed them."""
    from app.core import finance_workbook as fw
    have = cfo.call("GET", "/api/v1/bankability/terms", params={"project_id": project})
    current = ((have.get("cards") or {}).get("offtake") or {}).get("terms") or {}
    if current.get("counterparty_name") == buyer["counterparty_name"]:
        return
    wb = _wb(cfo.call("GET", f"/api/v1/cost-basis/{project}/workbook/template", params={"blank": True}))
    ws = wb["Offtake"]
    for field, value in shared.items():
        r = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == f"offtake.{field}")
        ws.cell(r, 3).value, ws.cell(r, 5).value, ws.cell(r, 6).value = value, buyer["source"], W.AS_OF
    _rows(wb, "Offtake", "buyers.header", fw.BUYER_COLUMNS, [buyer])
    data = _blob(wb)
    pv = cfo.call("POST", f"/api/v1/cost-basis/{project}/workbook/preview", files={"file": ("offtake.xlsx", data)})
    off = pv["tabs"]["offtake"]
    if off["summary"].get("blocking"):
        raise SeedStop(f"offtake tab blocked: {[r for r in off['report'] if r.get('blocking')][:4]}")
    cfo.call("POST", f"/api/v1/cost-basis/{project}/workbook/commit", files={"file": ("offtake.xlsx", data)},
             data={"expected_file_sha256": pv["file_sha256"], "tab": "offtake"})
    say(f"  offtake card declared on {project} by the commercial lead (counterparty has not confirmed)")


H2_AGREEMENT = """
HYDROGEN SALE AND PURCHASE AGREEMENT (ILLUSTRATIVE) — TEST

Seller: TEST — Kutch Coastal Renewables Demo Private Limited (fictional SPV), Kandla area, Gujarat.
Buyer:  TEST — Western India Industrial Hydrogen Demo (fictional).
Status: illustrative draft for a demonstration. NOT EXECUTED. NOT EVIDENCE OF ANY REAL CONTRACT.

1. Term: 15 years from the commercial operation date (target 1 January 2029).
2. Annual contract quantity: based on a reference 134.01 t/yr, on the ramped schedule (70 % in year 1,
   90 % in year 2), under an agreed monthly nomination schedule that follows the solar profile.
   No promise of flat daily output.
3. Price: INR 550 per kg, provisional; escalation not agreed.
4. Take-or-pay: 90 % of the seller-available nominated quantity. Seller non-delivery is not billable.
5. Delivery: ex-plant tube-trailer loading at the seller's site; the buyer provides the trailers.
6. Quality: 99.999 % vol hydrogen target; ISO 14687 impurity evidence to be attached if the end use needs it.

Binding clauses identified in this draft: 1 (term), 4 (take-or-pay), 5 (delivery point and risk).
Not yet specified (needed before a real financing review): escalation, make-up rights, credit support,
availability relief, termination compensation.
"""


def _h2_agreement_document(party: Party, project: str) -> None:
    body, sha = document("H2_SPA_illustrative_DEMO.txt", H2_AGREEMENT)
    docs = party.call("GET", "/api/v1/bankability/evidence/documents", params={"project_id": project}, ok=(200, 404))
    rows = docs.get("documents", docs) if isinstance(docs, dict) else docs
    if any((d.get("sha256") == sha) for d in (rows or []) if isinstance(d, dict)):
        return
    party.call("POST", "/api/v1/bankability/evidence/document",
               data={"project_id": project, "evidence_key": "take_or_pay_floor"},
               files={"file": ("H2_SPA_illustrative_DEMO.txt", body, "text/plain")})
    say(f"  DEMO hydrogen agreement filed on {project} (take_or_pay_floor: SUBMITTED, not verified)")



# ── S3: the EPC's cost bases and TEA runs; GEX staff appoint the reviewers ──────

# The pack's 18 equipment lines -> (line ref, GEX scope, O&M share of the line, power MWh/yr, note on O&M).
# O&M shares are the pack's own (build_case.py opex lines): PV 1.5 %, BESS 2 %, PEM 3 %, H2 storage 1.5 %,
# methanol 3 % of its whole CAPEX (put on the synthesis line). Every other line has no O&M in the pack: 0,
# said so on the line, never left to a model default.
H2_LINES = {
    "PV field, mounts, inverters and PV-side cabling": ("H2-01", "POWER_INFRASTRUCTURE", 0.015, 0),
    "BESS, PCS and energy management": ("H2-02", "POWER_INFRASTRUCTURE", 0.02, 0),
    "PEM electrolysis package": ("H2-03", "ELECTROLYSIS", 0.03, W.ELEC_MWH),
    "Hydrogen buffer vessel bank": ("H2-04", "STORAGE_LOGISTICS", 0.015, 0),
    "Raw-water supply and pretreatment": ("H2-05", "UTILITIES", 0.0, 0),
    "Cooling package": ("H2-06", "UTILITIES", 0.0, 0),
    "H2 compression, loading and safety": ("H2-07", "STORAGE_LOGISTICS", 0.0, 0),
    "Common civil, roads and site electrical": ("H2-08", "SITE_CIVIL", 0.0, round(0.030 * 8760, 1)),
    "Engineering, commissioning and contingency": ("H2-09", "OTHER", 0.0, 0),
}
MEOH_LINES = {
    "Liquid CO2 tank and vaporisation": ("M-01", "STORAGE_LOGISTICS", 0.0, 0),
    "CO2/recycle gas compression and conditioning": ("M-02", "SYNTHESIS", 0.0, 0),
    "Catalytic synthesis and recycle package": ("M-03", "SYNTHESIS", None, W.MEOH_MWH),
    "Separation and distillation": ("M-04", "SYNTHESIS", 0.0, 0),
    "Heat recovery and electric startup heat": ("M-05", "UTILITIES", 0.0, 0),
    "Utility and cooling connections": ("M-06", "UTILITIES", 0.0, 0),
    "Product tank and loading": ("M-07", "STORAGE_LOGISTICS", 0.0, 0),
    "Controls, process safety and integration": ("M-08", "OTHER", 0.0, 0),
    "Engineering, commissioning and contingency": ("M-09", "OTHER", 0.0, 0),
}
LINE_SRC = ("Research pack equipment_budget.json: {status}; USD {usd:,.0f}. {note}")


def _lines(project: str, table: dict) -> list[dict]:
    out = []
    for e in (x for x in W.EQUIPMENT if x["project"] == project):
        ref, scope, om_share, mwh = table[e["item"]]
        usd = e["installed_budget_usd"]
        if om_share is None:                        # methanol: 3 % of the unit's whole CAPEX on one line
            om_usd, om_note = 5_500_000 * 0.03, "O&M: 3 % of the methanol unit's USD 5.5m CAPEX, carried on this line (pack)."
        elif om_share:
            om_usd, om_note = usd * om_share, f"O&M {om_share:.1%} of the line (pack)."
        else:
            om_usd, om_note = 0.0, "The pack carries no O&M allowance on this line."
        out.append({"line_ref": ref, "kind": "AGGREGATE", "description": f"{e['item']} ({e['quantity']} {e['unit']})",
                    "scope": scope, "quantity": 1, "installed_cost_eur": W.usd(usd), "price_year": 2026,
                    "estimate_class": 5, "annual_om_eur": W.usd(om_usd), "annual_power_mwh": mwh,
                    "source": LINE_SRC.format(status=e["status"], usd=usd, note=f"{e['boundary_note']}. {om_note}"),
                    "as_of": W.AS_OF})
    return out


ZERO_FIXED = ("supervision_costs", "direct_salary_overhead", "laboratory_charges", "rent_of_land_costs",
              "environmental_charges", "operating_supplies", "patents_royalties", "distribution_selling_costs",
              "RnD_costs")


def _cost_basis_workbook(wb, *, molecule, nameplate, nameplate_src, cf, cf_src, labour_usd, labour_src, power_src,
                         price_eur_t, price_src, boundary, lines, feeds, overhead_usd, de_src) -> None:
    from app.core import cost_workbook as cw
    std = "MANAGEMENT_ASSUMPTION"
    for k, v, src in (
            ("molecule", molecule, "the project's product"),
            ("detail_level", "EARLY_ESTIMATE", "screening allowances (AACE class 5), not quotations"),
            ("location_jurisdiction", "IN", "Kandla area, Gujarat"),
            ("nameplate_t_per_year", nameplate, nameplate_src),
            ("capacity_factor", cf, cf_src),
            ("project_life_years", 20, W.PACK_SRC + ": operating_life 20 years"),
            ("wacc_pct", 0.10, W.PACK_SRC + ": discount_rate 10 % nominal (sponsor screening hurdle)"),
            ("contingency_pct", 0, "0: the pack carries contingency in its own line (engineering, commissioning and contingency)"),
            ("power_price_eur_mwh", 0, power_src),
            ("labour_count", 1, labour_src),
            ("labour_cost_eur_year", W.usd(labour_usd), labour_src),
            ("insurance_pct_capex", 0.005, W.PACK_SRC + ": insurance 0.5 % of installed CAPEX"),
            ("target_market_price_eur_t", price_eur_t, price_src)):
        _put(wb, "Cost Basis", k, v, source=src, standing=std)
    for k, v in boundary.items():
        _put(wb, "Cost Basis", k, v, source="stated by the EPC from the pack's boundary notes")
    _rows(wb, "Cost Basis", "lines.header", cw.LINE_COLUMNS, lines)
    _put(wb, "TEA inputs", "tea.process_type", "Fluids", source="gas and liquid process")
    _put(wb, "TEA inputs", "tea.loc_factor", 1.0, source="screening allowances for the Kandla site, converted at "
         "USD as stated; no further location adjustment")
    _put(wb, "TEA inputs", "tea.de_factor", 0, source=de_src)
    _put(wb, "TEA inputs", "tea.fixed_opex.general_plant_overhead", W.usd(overhead_usd),
         source=W.PACK_SRC + f": fixed site overhead USD {overhead_usd:,.0f}/yr")
    for k in ZERO_FIXED:
        _put(wb, "TEA inputs", f"tea.fixed_opex.{k}", 0, source="0: the pack's OPEX has no such item; its fixed "
             "items are line O&M, insurance, labour and site overhead (build_case.py)")
    _rows(wb, "TEA inputs", "feedstocks.header", cw.FEED_COLUMNS, feeds)


def _save_cost_basis(epc: Party, project: str, fill) -> dict:
    chain = epc.call("GET", f"/api/v1/calculation-chain/{project}")
    if chain["cost_bases"]:
        return chain["cost_bases"][-1]
    data = epc_workbook(epc, project, fill)
    pv = epc.call("POST", f"/api/v1/cost-basis/{project}/workbook/preview", files={"file": ("epc.xlsx", data)})
    tab = pv["tabs"]["cost_basis"]
    stops = [r for r in tab["report"] if r.get("blocking") or r.get("issue")]
    if stops:
        raise SeedStop(f"{project} cost basis preview: " + "; ".join(f"{r.get('field')}: {r.get('detail')}" for r in stops[:6]))
    out = epc.call("POST", f"/api/v1/cost-basis/{project}/workbook/commit", files={"file": ("epc.xlsx", data)},
                   data={"expected_file_sha256": pv["file_sha256"], "tab": "cost_basis"})
    say(f"  cost basis v{out['version_number']} saved by the EPC on {project} ({out['status']})")
    return out


def _tea(epc: Party, project: str, cb: dict) -> dict:
    chain = epc.call("GET", f"/api/v1/calculation-chain/{project}")
    live = [b for b in chain["tea_base_cases"] if b.get("cost_basis_version_id") == cb["version_id"]
            and b.get("state") not in ("superseded", "rejected")]
    if live:
        return live[-1]
    out = epc.call("POST", f"/api/v1/cost-basis/{project}/{cb['version_id']}/tea", json={"stated_from_workbook": True})
    b = out["base_case"]
    failed = [c for c in out.get("reconciliation", []) if c.get("result") == "FAIL"]
    say(f"  TEA {b['claim_id']} on {project}: CAPEX {W.CURRENCY} {b['capex_eur']:,.0f}, OPEX {W.CURRENCY} {b['opex_eur_per_year']:,.0f}/yr"
        + (f"; FAILED checks: {[c['check'] for c in failed]}" if failed else "; all checks pass"))
    return b


def fill_h2(wb) -> None:
    """The EPC's hydrogen cost-basis workbook (pack lines, boundary, TEA inputs)."""
    water_m3 = round(W.H2_T * 15, 1)          # pack raw_water_intensity 15 l/kg
    _cost_basis_workbook(
        wb, molecule="H2", nameplate=W.H2_NAMEPLATE,
        nameplate_src="5 MW AC hydrogen-train ceiling (JML 2026-11-27) / 55 kWh/kg usable H2 x 8,760 h",
        cf=W.H2_CF, cf_src=f"{W.H2_T} t/yr usable H2 from the pack's 2019-2023 PVGIS hourly dispatch / nameplate",
        labour_usd=180_000, labour_src="pack: fixed labour USD 180,000/yr as one lump sum; held as 1 FTE-equivalent "
        "(the pack names no headcount)",
        power_src="0: off-grid; the PV field and BESS are in this CAPEX (lines H2-01, H2-02), no tariff",
        price_eur_t=W.H2_PRICE_T, price_src="pack: INR 550/kg provisional; " + W.H2_FX_NOTE + "; demo "
        "assumption, not a market quote",
        boundary={"boundary.hydrogen": "ON_SITE", "boundary.co2": "NOT_USED", "boundary.nitrogen": "NOT_USED",
                  "scope.electrolysis": "INCLUDED", "scope.power_infrastructure": "INCLUDED",
                  "scope.co2_supply": "NOT_APPLICABLE", "scope.nitrogen_supply": "NOT_APPLICABLE",
                  "scope.storage_logistics": "INCLUDED", "scope.site_civil": "INCLUDED"},
        lines=_lines("H2", H2_LINES),
        feeds=[{"stream": "hydrogen", "on_site_t_per_year": W.H2_T,
                "on_site_basis": "the product: 5 MW PEM at the dispatch run time (pack)"},
               {"stream": "water", "purchase_unit": "m3/day",
                "consumption_per_day": round(water_m3 / (365 * W.H2_CF), 3), "price_eur_per_unit": W.WATER_M3,
                "price_source": f"pack: raw water 15 l/kg H2 ({water_m3:,.0f} m3/yr) at USD 2/m3; no executed "
                "water supply agreement", "as_of": W.AS_OF}],
        overhead_usd=60_000, de_src="0: line H2-09 carries engineering, commissioning and contingency (pack)")


def fill_meoh(wb) -> None:
    """The EPC's methanol cost-basis workbook (hydrogen as INTERNAL_TRANSFER, CO2 purchased)."""
    _cost_basis_workbook(
        wb, molecule="E_METHANOL", nameplate=W.MEOH_NAMEPLATE, nameplate_src="pack: methanol unit nameplate 0.15 t/h x 8,760 h",
        cf=W.MEOH_CF, cf_src=f"{W.MEOH_T} t/yr methanol from {W.H2_INT_T} t/yr transferred H2 at 0.200 t H2/t (pack)",
        labour_usd=100_000, labour_src="pack: fixed labour USD 100,000/yr as one lump sum; held as 1 FTE-equivalent "
        "(the pack names no headcount)",
        power_src="0: power from the parent's off-grid PV, recorded on the internal transfer; no PPA or grid tariff",
        price_eur_t=W.MEOH_PRICE_T, price_src="pack: USD 1,200/t uncontracted target; NOT a buyer bid",
        boundary={"boundary.hydrogen": "INTERNAL_TRANSFER", "boundary.co2": "PURCHASED", "boundary.nitrogen": "NOT_USED",
                  "scope.electrolysis": "NOT_APPLICABLE", "scope.power_infrastructure": "NOT_APPLICABLE",
                  "scope.co2_supply": "EXCLUDED", "scope.nitrogen_supply": "NOT_APPLICABLE",
                  "scope.storage_logistics": "INCLUDED", "scope.site_civil": "EXCLUDED"},
        lines=_lines("MeOH", MEOH_LINES),
        feeds=[{"stream": "hydrogen", "on_site_t_per_year": W.H2_INT_T,
                "on_site_basis": f"internal transfer from {W.PARENT_NAME} (management allocation, recorded transfer v1)"},
               {"stream": "co2", "purchase_unit": "t/day", "consumption_per_day": round(W.CO2_T / (365 * W.MEOH_CF), 4),
                "price_eur_per_unit": W.CO2_PRICE_T,
                "price_source": "pack: delivered biogenic CO2 at USD 120/t, 1.45 t/t methanol; supplier PENDING",
                "as_of": W.AS_OF}],
        overhead_usd=30_000, de_src="0: line M-09 carries engineering, commissioning and contingency (pack)")


def epc_workbook(epc: Party, project: str, fill) -> bytes:
    """The filled workbook as the EPC uploads it (the recorder uploads the same file on screen)."""
    wb = _wb(epc.call("GET", f"/api/v1/cost-basis/{project}/workbook/template", params={"blank": True}))
    fill(wb)
    return _blob(wb)


def stage_s3() -> None:
    ids = project_ids()
    parent, sub = ids[W.PARENT_NAME], ids[W.SUB_NAME]
    epc = as_("epc_engineer", fresh=True)
    h2 = _save_cost_basis(epc, parent, fill_h2)
    meoh = _save_cost_basis(epc, sub, fill_meoh)
    _appoint_reviewers(parent, sub)
    _tea(epc, parent, h2)
    _tea(epc, sub, meoh)
    _producer_submissions(parent, sub)


def _producer_submissions(parent: str, sub: str) -> None:
    """What the producer has on file when the reviewers start: submitted, never verified."""
    ceo = as_("producer_ceo")
    for project, key, name, text in ((parent, "generation_yield_study", "yield_study_v1_DEMO.txt", YIELD_V1),
                                     (sub, "power_sourcing_alignment_note", "power_sourcing_note_DEMO.txt", POWER_NOTE),
                                     (sub, "certification_scheme_selection", "scheme_selection_DEMO.txt", SCHEME_NOTE),
                                     (sub, "ghg_methodology_memo", "ghg_memo_DEMO.txt", GHG_MEMO)):
        if not _item(ceo, project, key):
            _file(ceo, project, key, name, text)
            say(f"  the producer filed {name} ({key}: SUBMITTED)")


INSTRUCTION = """
INSTRUCTION TO ACT AS {role} — TEST

Instructing party: {instructor} (the project owner; an owner-instructed appointment is labelled as such).
Appointee: {firm}.
Project: {project}.
Scope: {scope}
This instruction names no fee and creates no obligation: it exists so the platform can record who
instructed the appointment.
"""


def _appoint_reviewers(parent: str, sub: str) -> None:
    staff = as_("gex_staff")
    plan = (("ie_engineer", "INDEPENDENT_ENGINEER", W.NAMES["IE"],
             "pre-construction technical review of the cost basis, TEA runs and technical evidence; records "
             "findings and resolutions; changes no source fact."),
            ("cert_reviewer", "CERTIFIER", W.NAMES["CERT"],
             "assessment of the certification evidence (electricity provenance, CO2 sourcing, emissions method) "
             "and readiness. It issues no certificate for production that does not yet exist."))
    for p in (parent, sub):
        have = staff.call("GET", f"/api/v1/projects/{p}/reviewers")
        rows = have.get("reviewers") or []
        for key, role, firm, scope in plan:
            uid = W.user_id(key)
            if any(r.get("user_id") == uid and r.get("role") == role for r in rows):
                continue
            _, sha = document(f"instruction_{role.lower()}_{p}.txt", INSTRUCTION.format(
                role=role.replace("_", " "), instructor=W.NAMES["PRODUCER"], firm=firm, project=p, scope=scope))
            staff.call("POST", f"/api/v1/projects/{p}/reviewers", json={
                "user_id": uid, "role": role, "instructed_by": W.NAMES["PRODUCER"], "instruction_sha256": sha})
            say(f"  GEX staff appointed {key} as {role} on {p} (instructed by the owner; TEST firm)")



# ── S4: what S3 leaves (engineer, certifier) and the producer's financing ──────

IE_CONDITIONS = {
    "H2": [
        "CAPEX and O&M are AACE class-5 screening allowances from the research pack, not EPC or OEM quotations: "
        "obtain them before FID.",
        "The TEA runs at a constant 33.7 % run time. The 2019-2023 hourly dispatch (10 % minimum load, BESS "
        "critical-load window, curtailment 3,687 MWh/yr) is not re-run by the TEA: it rests on the dispatch study.",
        "No feedstock balance is computed for a hydrogen product: water (15 l/kg) and power (55 kWh/kg) come from "
        "the cost basis, unchecked by the TEA.",
    ],
    "MeOH": [
        "Vendor availability for a 0.15 t/h synthesis unit is not established (pack): the CAPEX may not be buildable.",
        "CO2 supplier PENDING: USD 120/t delivered is a screening allowance and the origin is unevidenced.",
        "The methanol LCOP excludes hydrogen: the internal transfer carries no price. Read it with the "
        "consolidated view, never alone.",
    ],
}

YIELD_V1 = """
GENERATION YIELD STUDY v1 — Kutch Solar Hydrogen Demo
PV 12 MWp DC, fixed 23 deg tilt, south; PVGIS ERA5 hourly 2019-2023 (5 weather years), 14 % system loss.
Mean PV available 19,499.8 MWh/yr; hydrogen-train electricity 14,741.1 MWh/yr; 2,948 full-load hours.
"""
YIELD_FINDING = ("FINDING IE-01: the yield rests on five ERA5 weather years with no exceedance statistics; a "
                 "lender case needs a P90 and a statement that the 14 % PVGIS loss is applied once only.")
YIELD_V2 = YIELD_V1 + """
REVISION v2 (answers finding IE-01):
- Range over the five weather years: usable H2 265.0-270.2 t/yr (mean 268.02). Five years support no P90;
  a long-term P90 study (>= 20 years, second irradiance source) is required before financial close.
- The 14 % PVGIS system-loss setting is applied once, in the PVGIS request; no further loss is deducted.
"""
POWER_NOTE = """
POWER SOURCING NOTE — electricity provenance
Electrolyser and methanol unit are supplied only by the project's own 12 MWp PV and 2 MW / 20 MWh BESS,
off-grid, no grid connection, no PPA. Target pathway: EU RFNBO (direct connection, Delegated Regulation
2023/1184 Art. 3); India green hydrogen standard: CLAIMED / ASSESSMENT PENDING.
Not evidenced yet: commissioning dates, metering design, no-grid declaration.
"""
GHG_MEMO = """
GHG METHODOLOGY MEMO — emissions assessment approach
Method: Delegated Regulation 2023/1185 (RFNBO GHG), fossil comparator 94 g CO2e/MJ. Electricity: off-grid
PV at zero emission intensity. CO2: delivered biogenic CO2 at 1.45 t/t methanol; SUPPLIER PENDING, origin
and capture route not identified. No emissions value is calculated in this memo.
"""
SCHEME_NOTE = """
CERTIFICATION SCHEME SELECTION
Target: an EU-recognised voluntary scheme for RFNBO methanol (selection pending). India: green hydrogen
standard (19 Aug 2023) for the hydrogen, CLAIMED / ASSESSMENT PENDING. No certificate exists or is claimed:
there is no production before COD (1 Jan 2029).
"""


def _evidence(party: Party, project: str, key: str, status: str, notes: str, sha: str | None = None):
    body = {"project_id": project, "evidence_key": key, "new_status": status, "notes": notes}
    if sha:
        body["document_sha256"] = sha
    return party.call("POST", "/api/v1/bankability/evidence", json=body)


def _file(party: Party, project: str, key: str, name: str, text: str) -> str:
    body, sha = document(name, text)
    party.call("POST", "/api/v1/bankability/evidence/document", data={"project_id": project, "evidence_key": key},
               files={"file": (name, body, "text/plain")})
    return sha


def _item(party: Party, project: str, key: str) -> dict:
    rows = party.call("GET", "/api/v1/bankability/evidence", params={"project_id": project})
    rows = rows.get("evidence", rows) if isinstance(rows, dict) else rows
    return next((r for r in rows or [] if isinstance(r, dict) and r.get("key") == key), {})


def stage_s4() -> None:
    ids = project_ids()
    parent, sub = ids[W.PARENT_NAME], ids[W.SUB_NAME]
    ie = as_("ie_engineer", fresh=True)               # the appointment reaches the token at sign-in
    for p, kind in ((parent, "H2"), (sub, "MeOH")):
        run = ie.call("GET", f"/api/v1/calculation-chain/{p}")["tea_base_cases"][-1]
        if not run.get("review_basis"):
            out = ie.call("POST", f"/api/v1/tea-review/{p}/{run['claim_id']}",
                          json={"outcome": "approve_with_conditions", "conditions": IE_CONDITIONS[kind]})
            say(f"  engineer reviewed {run['claim_id']}: {out['review_label']} ({len(IE_CONDITIONS[kind])} conditions)")
    ceo = as_("producer_ceo")
    # a finding and its resolution (the engineer's verification of the resolution waits on JML's TEST decision)
    if _item(ceo, parent, "generation_yield_study").get("status") == "SUBMITTED" and not _item(
            ceo, parent, "generation_yield_study").get("notes"):
        _evidence(ie, parent, "generation_yield_study", "REJECTED", YIELD_FINDING)
        _file(ceo, parent, "generation_yield_study", "yield_study_v2_DEMO.txt", YIELD_V2)
        say("  finding IE-01 recorded (REJECTED), the producer's revised study v2 submitted")
    cert = as_("cert_reviewer", fresh=True)
    for key, name, text, status, note in (
            ("power_sourcing_alignment_note", "power_sourcing_note_DEMO.txt", POWER_NOTE, "UNDER_REVIEW",
             "Readiness: design-stage provenance is coherent with direct connection. Assessment of production "
             "evidence (metering, no-grid declaration, commissioning dates) only after COD."),
            ("certification_scheme_selection", "scheme_selection_DEMO.txt", SCHEME_NOTE, "UNDER_REVIEW",
             "Readiness: EU RFNBO is a target pathway, not verified. India hydrogen: CLAIMED / ASSESSMENT PENDING. "
             "No certificate can be issued before production."),
            ("ghg_methodology_memo", "ghg_memo_DEMO.txt", GHG_MEMO, "REJECTED",
             "FINDING CR-01: the CO2 supplier and capture route are not identified, so CO2 origin and its "
             "eligibility cannot be assessed. Resubmit with the supplier and a chain-of-custody plan.")):
        if _item(ceo, sub, key).get("status") == "SUBMITTED":
            _evidence(cert, sub, key, status, note)
            say(f"  certifier on {key}: {status}")
    # the engineer verifies the producer's resolution of finding IE-01, naming the revised study
    item = _item(ceo, parent, "generation_yield_study")
    if item.get("status") != "VERIFIED":
        _evidence(ie, parent, "generation_yield_study", "VERIFIED", "IE-01 resolved: v2 states the five-year range "
                  "and the single application of the PVGIS loss. A long-term P90 study remains a condition before "
                  "financial close.", sha=item.get("document_hash"))
        say("  finding IE-01 resolved: the engineer verified the revised yield study v2 (TEST reviewer)")
    cfo = as_("producer_cfo")
    uses = {parent: 24_000_000 + 500_000 + 200_000, sub: 5_500_000 + 200_000 + 150_000}   # pack, by project
    for p in (parent, sub):
        chain = cfo.call("GET", f"/api/v1/calculation-chain/{p}")
        if chain.get("financing_cases"):
            continue
        run = chain["tea_base_cases"][-1]
        debt_usd = W.DEBT_SHARE * uses[p]
        out = cfo.call("POST", f"/api/v1/calculation-chain/{p}/financing", json={"tea_claim_id": run["claim_id"], "terms": {
            "debt_eur": {"value": W.usd(debt_usd), "source": f"{W.DEBT_SOURCE}; USD {debt_usd:,.0f} = 70 % of this "
                         f"project's USD {uses[p]:,.0f} uses (pack management allocation)"},
            "interest_rate": {"value": 0.095, "source": "pack: 9.5 % USD, illustrative; not a Macquarie term"},
            "debt_tenor_years": {"value": 12, "source": "pack: 12 years after COD, level principal (GEX repays as annuity)"},
            "grant_eur": {"value": 0, "source": "pack: no subsidy assumed"}}})
        say(f"  financing case v{out['version_number']} on {p}: debt {W.CURRENCY} {out['debt_eur']:,.0f} ({out['status']})")
    refused = []
    for p, kind in ((parent, "H2"), (sub, "MeOH")):
        try:
            _publish(cfo, p, kind)
        except SeedStop as e:
            refused.append(str(e))
    if refused:
        raise SeedStop("publication refused by the platform:\n    " + "\n    ".join(refused))
    bank = W.user_id("bank_analyst")
    for p in (parent, sub):
        shares = cfo.call("GET", f"/api/v1/returns-cases/{p}/shares")
        rows = shares.get("shares", shares) if isinstance(shares, dict) else shares
        if any(r.get("user_id") == bank and r.get("status", "active") == "active" for r in rows or []):
            continue
        v = cfo.call("GET", f"/api/v1/calculation-chain/{p}")["returns_versions"][-1]
        cfo.call("POST", f"/api/v1/returns-cases/{p}/shares", json={
            "user_id": bank, "version_id": v["version_id"],
            "reason": "Illustrative lender review of the published base case (demo; uncommitted financing)"})
        say(f"  returns version {v['version_id'][:8]} on {p} shared with the bank analyst (this version only)")


def _returns_stated(kind: str, fci_eur: float) -> dict:
    """The pack's returns assumptions, each with its source. FCI, OPEX, life and debt come from the chain."""
    src = W.PACK_SRC
    pre_fid_usd = 500_000 if kind == "H2" else 200_000
    shares = (0.3, 0.7)
    sched = [round(fci_eur * shares[0], 2)]
    sched.append(round(fci_eur - sched[0], 2))            # the two years total the reviewed FCI exactly
    if kind == "H2":
        revenue = {"revenue_y1_eur": {"value": round(W.H2_EXT_T * W.H2_PRICE_T, 2), "source":
                   f"{src}: external H2 {W.H2_EXT_T} t/yr x INR 550/kg ({W.H2_FX_NOTE}). Stated as "
                   "revenue, not price x volume: half the output is the internal transfer, which earns nothing here"}}
    else:
        revenue = {"product_price_eur_t": {"value": W.MEOH_PRICE_T, "source":
                   f"{src}: USD 1,200/t UNCONTRACTED TARGET, not a buyer bid"}}
    return {**revenue,
            "tax_rate": {"value": 0.25168, "source": f"{src}: 115BAA illustrative election, subject to eligibility"},
            "depreciation_years": {"value": 20, "source": f"{src}: straight line over 20 years (no WDV)"},
            "revenue_growth": {"value": round(1.02 * 0.995 - 1, 6), "source": f"{src}: 2 % price escalation with 0.5 %/yr PV output decline"},
            "opex_growth": {"value": 0.02, "source": f"{src}: 2 % escalation of base OPEX"},
            "pre_fid_spend_eur": {"value": [round(W.usd(pre_fid_usd) * 0.3, 2), round(W.usd(pre_fid_usd) * 0.7, 2)],
                                  "source": f"{src}: DEVEX USD {pre_fid_usd:,} spent 30 % / 70 % with construction"},
            "construction_schedule_eur": {"value": sched, "source": f"{src}: CAPEX 30 % in 2027, 70 % in 2028; COD 1 Jan 2029"},
            "ramp_up": {"value": [0.7, round(0.9 / 0.995, 6)], "source": f"{src}: output 70 % in year 1, 90 % in year 2"},
            "cost_of_equity": {"value": 0.10, "source": f"{src}: 10 % nominal sponsor screening hurdle, not lender policy"}}


def _publish(cfo: Party, project: str, kind: str) -> dict:
    chain = cfo.call("GET", f"/api/v1/calculation-chain/{project}")
    if chain.get("returns_versions"):
        return chain["returns_versions"][-1]
    fin = chain["financing_cases"][-1]
    run = chain["tea_base_cases"][-1]
    r = cfo.c.post(f"/api/v1/calculation-chain/{project}/returns", json={
        "financing_version_id": fin["version_id"], "case_name": "Base case",
        "stated": _returns_stated(kind, float(run["capex_eur"]))})
    if r.status_code != 201:
        d = r.json().get("detail") if "json" in r.headers.get("content-type", "") else r.text
        raise SeedStop(f"{project}: {r.status_code} {d.get('code') if isinstance(d, dict) else ''}: "
                       f"{d.get('message') if isinstance(d, dict) else d}")
    out = r.json()
    say(f"  returns version published on {project}")
    return out


# ── S5: what the bank scene leaves — the bank's recorded conditions (it approves nothing) ──

BANK_REVIEW = {
    "H2": ("CONDITIONS", [
        "Debt service is not covered: minimum DSCR -0.08 and average -0.01 at 70 % gearing; no debt can be sized "
        "on this case.",
        "The hydrogen offtake is a producer-declared illustrative agreement the buyer has not confirmed; an "
        "executed take-or-pay with credit support is required.",
        "CAPEX is a class-5 screening allowance: EPC and OEM quotations and a long-term P90 yield study before any "
        "credit process.",
        "Dated BESS and stack replacements and working capital are not in the case."],
        "Illustrative review for a demonstration; no credit decision is made or implied."),
    "MeOH": ("CONDITIONS", [
        "Methanol revenue is an UNCONTRACTED target (USD 1,200/t): a binding offtake with an applicable price, "
        "quantity and delivery schedule is required.",
        "The case carries no hydrogen cost (an unpriced internal transfer): assess the SPV on the consolidated "
        "view, not this segment.",
        "CO2 supplier, price and origin to be evidenced (the certifier's finding CR-01 is open)."],
        "Illustrative review for a demonstration; no credit decision is made or implied."),
}


def stage_s5() -> None:
    _bank_conditions()
    stage_market_supply()


def _bank_conditions() -> None:
    ids = project_ids()
    bank = as_("bank_analyst", fresh=True)
    for name, kind in ((W.PARENT_NAME, "H2"), (W.SUB_NAME, "MeOH")):
        p = ids[name]
        mine = bank.call("GET", f"/api/v1/returns-cases/{p}/reviews").get("reviews") or []
        if mine:
            continue
        v = bank.call("GET", f"/api/v1/returns-cases/{p}/financing-view")["published"]["identity"]["version_id"]
        decision, conditions, note = BANK_REVIEW[kind]
        bank.call("POST", f"/api/v1/returns-cases/{p}/versions/{v}/reviews",
                  json={"decision": decision, "conditions": conditions, "note": note})
        say(f"  the bank recorded {decision} ({len(conditions)}) on version {v[:8]} of {p}")



# ── S6: what the market scene leaves — listing, three RFQs, the assessment, the buyer's response ──

MEOH_MTPD = round(W.MEOH_T / 365, 4)                 # 1.8357 t/day planned output
RFQ_MTPD = round(W.REGISTER["methanol_rfq_quantity"]["value"] / 365, 4)   # 603 t/yr, 90 % sales allocation
WINDOW = ("2029-01-01", "2038-12-31")                 # 10-year tenor from COD (pack)
PRICE_KG = round(W.MEOH_PRICE_T / 1000, 4)        # USD/kg: the USD 1,200/t target


def _key(label: str) -> dict:
    """One Idempotency-Key per step and demo world: a re-run replays the stored answer, never a second record."""
    return {"Idempotency-Key": "india-demo-" + hashlib.sha256(label.encode()).hexdigest()[:32]}


RFQS = {
    "buyer_commercial": dict(volume_mtpd=RFQ_MTPD, currency=W.CURRENCY, max_price_eur_kg=1.21, buyer_contact="TEST methanol desk",
        location="Kandla area, Gujarat", requirements={
            "physical_form": "liquid", "incoterms": ["FCA"], "named_place": "seller's plant loading point, Kandla area",
            "delivery_country": "IN", "regimes": ["EU RFNBO"], "quality_limits": {"purity_pct_mass": {"min": 99.85}},
            "mandatory": ["physical_form", "incoterms"]}),
    "x1_commercial": dict(volume_mtpd=round(1500 / 365, 4), currency=W.CURRENCY, max_price_eur_kg=1.05, buyer_contact="TEST solvents desk",
        location="Dahej, Gujarat", requirements={
            "physical_form": "liquid", "incoterms": ["DAP"], "named_place": "buyer's tank farm, Dahej",
            "delivery_country": "IN", "quality_limits": {"purity_pct_mass": {"min": 99.99}},
            "mandatory": ["incoterms", "quality_limits"]}),
    "x2_commercial": dict(volume_mtpd=round(5000 / 365, 4), currency=W.CURRENCY, max_price_eur_kg=1.54, buyer_contact="TEST bunker desk",
        location="Rotterdam", requirements={
            "physical_form": "liquid", "incoterms": ["CIF"], "named_place": "Rotterdam", "delivery_country": "NL",
            "regimes": ["EU RFNBO"], "min_evidence_state": "verified",
            "mandatory": ["incoterms", "delivery_country", "min_evidence_state"]}),
}


def stage_market_supply() -> None:
    """The producer's listing and the two other buyers' RFQs (already on the market when S5 starts)."""
    ids = project_ids()
    sub = ids[W.SUB_NAME]
    seller = as_("producer_commercial")
    caps = seller.call("GET", "/api/v1/capacities/", params={"project_id": sub}).get("capacities") or []
    cap = caps[0] if caps else seller.call("POST", "/api/v1/capacities/", headers=_key(f"{sub}:capacity"), json={
        "project_id": sub, "project_name": W.SUB_NAME, "molecule": "e-Methanol", "capacity_mtpd": MEOH_MTPD,
        "location": "Kandla area, Gujarat (IN)", "production_start": "2029-01-01", "production_end": "2048-12-31"})
    if not caps:
        say(f"  capacity {cap['id']} declared: {MEOH_MTPD} t/day planned from 1 Jan 2029 (pre-COD)")
    toks = [t for t in (seller.call("GET", "/api/v1/tokens/", params={"capacity_id": cap["id"]}).get("tokens") or [])
            if t.get("capacity_id") == cap["id"]]
    tok = toks[0] if toks else seller.call("POST", "/api/v1/tokens/", headers=_key(f"{sub}:token"), json={
        "capacity_id": cap["id"], "tokenised_mtpd": RFQ_MTPD, "delivery_start": WINDOW[0], "delivery_end": WINDOW[1],
        "production_pathway": "PEM electrolysis on off-grid PV + delivered biogenic CO2 synthesis (planned, pre-COD)",
        "physical_form": "liquid", "specification_standard": "99.85 % m/m merchant-grade target (full spec to attach)"})
    if not toks:
        say(f"  token {tok['id']} minted UNVERIFIED by the commercial lead: {RFQ_MTPD} t/day (603 t/yr, 90 % sales allocation)")
    offers = seller.call("GET", "/api/v1/marketplace/offers").get("offers") or []
    offer = next((o for o in offers if o.get("token_id") == tok["id"]), None)
    if offer is None:
        offer = seller.call("POST", "/api/v1/marketplace/offers", headers=_key(f"{sub}:offer"), json={
            "token_id": tok["id"], "volume_mtpd": RFQ_MTPD, "price_eur_kg": PRICE_KG, "currency": W.CURRENCY, "price_basis": "FIXED",
            "delivery_start": WINDOW[0], "delivery_end": WINDOW[1], "offer_type": "firm", "incoterm": "FCA",
            "named_place": "seller's plant loading point, Kandla area", "location": "Kandla area, Gujarat (IN)",
            "min_order_kg": 25_000, "listing_state": "OPEN"})
        say(f"  listing {offer['id']} OPEN: FCA Kandla, USD {PRICE_KG}/kg (the USD 1,200/t target), 25 t ISO-tank parcels")
    _rfqs_and_assessments(offer, [k for k in RFQS if k != "buyer_commercial"])


def _market_offer() -> dict:
    seller = as_("producer_commercial")
    return next(o for o in seller.call("GET", "/api/v1/marketplace/offers")["offers"])


def _rfqs_and_assessments(offer: dict, keys: list[str]) -> None:
    sub = project_ids()[W.SUB_NAME]
    for key in keys:
        rfq = RFQS[key]
        buyer = as_(key)
        mine = buyer.call("GET", "/api/v1/market/rfqs/mine").get("rfqs") or []
        if not mine:
            out = buyer.call("POST", "/api/v1/market/rfqs", headers=_key(f"{sub}:rfq:{key}"), json={
                "molecule": "e-Methanol", "delivery_start": WINDOW[0], "delivery_end": WINDOW[1], **rfq})
            say(f"  {key} raised RFQ {out['id']}")
            mine = [out]
        found = buyer.call("GET", f"/api/v1/market/rfqs/{mine[0]['id']}/compatibility",
                           params={"offer_ids": offer["id"]}).get("candidates") or []
        a = (found[0]["assessment"] if found else {})
        say(f"    assessment for {key}: {a.get('status')} (eligible {a.get('eligible')}) — "
            + "; ".join(f"{o['label']}: {o['outcome']} ({o['reason']})" for o in a.get("outcomes", [])
                        if o["outcome"] != "compatible"))



def stage_s6() -> None:
    """What the market scene leaves: the Arabian Sea buyer's RFQ, its assessment, its enquiry."""
    sub = project_ids()[W.SUB_NAME]
    offer = _market_offer()
    _rfqs_and_assessments(offer, ["buyer_commercial"])
    buyer = as_("buyer_commercial")
    rfq_id = buyer.call("GET", "/api/v1/market/rfqs/mine")["rfqs"][0]["id"]
    sent = buyer.call("GET", "/api/v1/market/enquiries/mine").get("enquiries") or []
    if not sent:
        e = buyer.call("POST", "/api/v1/market/enquiries", headers=_key(f"{sub}:enquiry"), json={
            "listing_id": offer["id"], "about_rfq_id": rfq_id,
            "body": "We can take 603 t/yr FCA Kandla from 2029 on a ramped schedule, in 25 t ISO tanks. Please confirm "
                    "the delivery profile and the specification you can attach.",
            "evidence_request": "Full methanol specification and test methods; RFNBO evidence plan"})
        say(f"  the buyer sent a non-binding enquiry {e['id']} on the listing")
    document("methanol_LOI_DEMO.txt", LOI)
    document("methanol_MoU_DEMO.txt", MOU)
    _offtake_shared(as_("producer_commercial"), sub)



# ── S7: what the contracts scene leaves — LOI and MoU (non-binding), then the binding trade ──

LOI = """
LETTER OF INTENT (NON-BINDING) — TEST
Parties: TEST — Kutch Coastal Renewables Demo (seller); TEST — Arabian Sea Methanol Buyer Demo (buyer).
Intent: about 603 t/yr of methanol from 2029 for 10 years, FCA seller's plant loading point, Kandla area,
25 t ISO-tank parcels; target price USD 1,200/t. Nothing in this letter binds either party.
Binding clauses: none (confidentiality only).
"""
MOU = """
MEMORANDUM OF UNDERSTANDING (NON-BINDING) — TEST
As the LOI, plus: ramped schedule (70 % of reference in year 1, 90 % in year 2), monthly nominations, purity
99.85 % m/m with full specification and test methods to be attached; RFNBO is a TARGET pathway, not a
verified claim. Binding clauses: confidentiality and exclusivity for 90 days. Quantity, price and delivery
do not bind until the Master Offtake Agreement.
"""
REVIEW_COMMENT = "Buyer review comment: the specification and test methods must be attached before delivery starts."


def stage_s7() -> None:
    ids = project_ids()
    sub = ids[W.SUB_NAME]
    seller, seller_ceo = as_("producer_commercial"), as_("producer_ceo")
    buyer, buyer_ceo = as_("buyer_commercial"), as_("buyer_ceo")
    # LOI and MoU bind nothing, so neither is filed as evidence of an offtake item: they are kept as documents and
    # named as the source of the shared terms. The binding step is the confirmed trade below.
    document("methanol_LOI_DEMO.txt", LOI)
    document("methanol_MoU_DEMO.txt", MOU)
    _offtake_shared(seller, sub)
    offer = next(o for o in seller.call("GET", "/api/v1/marketplace/offers")["offers"])
    rfq = buyer.call("GET", "/api/v1/market/rfqs/mine")["rfqs"][0]
    matches = buyer.call("GET", "/api/v1/market/matches/mine").get("matches") or []
    if not matches:
        buyer.call("POST", "/api/v1/market/matches", headers=_key(f"{sub}:proposal"), json={
            "offer_id": offer["id"], "rfq_id": rfq["id"],
            "delivery_terms": "FCA seller's plant loading point, Kandla area (Incoterms 2020); 25 t ISO tanks; "
                              "monthly nominations on the ramped schedule",
            "payment_terms": "30 days from bill of lading (DEMO)"})
        matches = buyer.call("GET", "/api/v1/market/matches/mine")["matches"]
        say(f"  the buyer proposed on the listing (match {matches[0]['id']})")
    m = matches[0]
    if m.get("status") != "accepted":
        seller.call("POST", f"/api/v1/market/matches/{m['id']}/accept", headers=_key(f"{sub}:accept"))
        say("  the producer accepted the proposal")
    contracts = buyer.call("GET", "/api/v1/market/contracts/mine").get("contracts") or []
    cid = contracts[0]["id"] if contracts else buyer.call("POST", "/api/v1/market/contracts",
                                                           json={"match_id": m["id"]})["id"]
    status = buyer.call("GET", f"/api/v1/market/contracts/{cid}/record")
    if (status.get("trade_status") or (status.get("record") or {}).get("trade_status")) != "confirmed":
        for first, second in ((seller, seller_ceo), (buyer, buyer_ceo)):
            req = first.call("POST", f"/api/v1/market/contracts/{cid}/confirm")["request_id"]
            done = second.call("POST", f"/api/v1/market/contracts/{cid}/confirm/{req}/approve")
        say(f"  contract {cid} confirmed four-eyes by both parties: {done.get('trade_status')}")


def _offtake_shared(seller: Party, project: str) -> None:
    """The producer records the planned output (so an accepted trade becomes the buyer's LOCKED sub-leg of the
    offtake frame, Q6.4) and the shared commercial terms. It declares no buyer: the trade will."""
    have = seller.call("GET", "/api/v1/bankability/terms", params={"project_id": project})
    if (((have.get("cards") or {}).get("offtake") or {}).get("terms") or {}).get("planned_output_tonnes_per_year"):
        return
    wb = _wb(seller.call("GET", f"/api/v1/cost-basis/{project}/workbook/template", params={"blank": True}))
    ws = wb["Offtake"]
    for field, value in (("planned_output_tonnes_per_year", W.MEOH_T),
                         ("product_spec_standard", "99.85 % m/m merchant grade (full specification to attach)"),
                         ("certification_scheme", "EU RFNBO target pathway (not verified)")):
        r = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == f"offtake.{field}")
        ws.cell(r, 3).value, ws.cell(r, 5).value, ws.cell(r, 6).value = value, "DEMO LOI and MoU (non-binding)", W.AS_OF
    data = _blob(wb)
    pv = seller.call("POST", f"/api/v1/cost-basis/{project}/workbook/preview", files={"file": ("offtake.xlsx", data)})
    if pv["tabs"]["offtake"]["summary"].get("blocking"):
        raise SeedStop(f"methanol offtake tab blocked: {pv['tabs']['offtake']['report'][:3]}")
    seller.call("POST", f"/api/v1/cost-basis/{project}/workbook/commit", files={"file": ("offtake.xlsx", data)},
                data={"expected_file_sha256": pv["file_sha256"], "tab": "offtake"})
    say(f"  methanol planned output {W.MEOH_T} t/yr and shared terms recorded on the offtake card")


# ── END: the new financial-case version from the offtake terms ─────────────────

def stage_end() -> None:
    ids = project_ids()
    sub = ids[W.SUB_NAME]
    cfo = as_("producer_cfo")
    chain = cfo.call("GET", f"/api/v1/calculation-chain/{sub}")
    if len(chain["returns_versions"]) >= 2:
        return
    contract = as_("buyer_commercial").call("GET", "/api/v1/market/contracts/mine")["contracts"][0]
    stated = _returns_stated("MeOH", float(chain["tea_base_cases"][-1]["capex_eur"]))
    stated["product_price_eur_t"] = {"value": W.MEOH_PRICE_T, "source":
        f"confirmed market contract {contract['id'][:8]} (FCA Kandla, USD {PRICE_KG}/kg) for 603 t/yr; the "
        "remaining 67 t/yr at the same uncontracted target", "verification_status": "DECLARED"}
    r = cfo.c.post(f"/api/v1/calculation-chain/{sub}/returns", json={
        "financing_version_id": chain["financing_cases"][-1]["version_id"], "case_name": "Base case", "stated": stated})
    if r.status_code != 201:
        raise SeedStop(f"new version refused: {r.status_code} {r.text[:400]}")
    n = len(cfo.call("GET", f"/api/v1/calculation-chain/{sub}")["returns_versions"])
    say(f"  methanol Base case v{n} published from the contract terms; v1 and the bank's review of it are kept")


# ── run ────────────────────────────────────────────────────────────────────────

def stage_s1() -> None:
    fixtures(_PW)


# RUNNERS[X] builds what the scenes before X leave behind, on top of RUNNERS[X-1]: the checkpoint X is
# the state at the START of scene X.
RUNNERS = {"S1": stage_s1, "S2": stage_s2, "S3": stage_s3, "S4": stage_s4, "S5": stage_s5, "S6": stage_s6, "S7": stage_s7, "END": stage_end}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--until", choices=STAGES, default="S1",
                    help="seed the state at the START of this scene (END = after the last scene)")
    ap.add_argument("--reset", action="store_true", help="remove every demo record")
    ap.add_argument("--dry-run", action="store_true", help="with --reset: list what would be removed, remove nothing")
    args = ap.parse_args()
    if args.reset:
        reset(execute=not args.dry_run)
        return 0
    _PW.update(credentials())
    try:
        for name in STAGES[:STAGES.index(args.until) + 1]:
            if name not in RUNNERS:
                raise SeedStop(f"checkpoint {name} is not built yet")
            say(f"== checkpoint {name}")
            RUNNERS[name]()
    except SeedStop as stop:
        say(f"STOPPED: {stop}")
        return 2
    say(f"checkpoint {args.until}: ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
