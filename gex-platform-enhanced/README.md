# GreenEarthX (GEX) platform

GEX takes green-fuel projects (hydrogen, ammonia, e-methanol, SAF and biofuels) from
concept to committed capital and then to traded, delivered product. It keeps one
evidence record per project. Independent reviewers verify it, the PF engine judges
it against twelve bankability gates (G0–G11), and the market, contracts and custody
ledger build on the same record.

**State on 29 Dec 2026:**

| | |
|---|---|
| Branch | `main` |
| Migration head | 145 |
| Evidence rules | 4.9.0 |
| Database | PostgreSQL only: 190 tables, 183 under forced row-level security |
| Platform tests | 3021 pass / 15 skip / 3 fail (29 Dec, full run). One failure was fixed afterwards; the other two are checks on demo data in the development database |
| Frontend tests | 668 (29 Dec) |
| PF engine tests | 566 pass / 1 skip (29 Dec) |

Counts move, so re-measure before quoting them.

---

## Services

```text
Browser ──► Frontend :3000  (Vite + React + TypeScript; /api proxied to :8000)
               │
               ▼
          Platform API :8000  (FastAPI) ──► PostgreSQL :55432  (role gex_app, RLS applies)
               │
               ├──► PF engine :8001   gates, project finance, Gabillon  (sibling repo gex_pf_engine)
               └──► TEA engine :8002  techno-economic assessment, OpenPyTEA 3.2.3 (stateless)
```

## Repository layout

| Path | What it is |
|---|---|
| `backend/app/` | Platform API. Routes are in `api/v1/`, rules in `core/`, the contract record in `trading_book/`. |
| `backend/alembic/` | Migrations. Upgrade with `auth_slice@head` (`docs/OPERATIONS.md` §6). |
| `backend/tests/` | Platform tests. Export both database URLs before running. |
| `backend/scripts/` | Operational and one-off data scripts. |
| `frontend/src/` | React app. Navigation is in `config/menuArchitecture.ts`; every API call goes through `lib/fetchAuthBridge` / `api.ts`. |
| `tea_engine/` | TEA service. |
| `deal_engine/` | Deal computation. Dormant: no caller. Not a copy of `gex_pf_engine`. |
| `efuel_truth_stack/` | Event-sourced reference core (in-memory, tests only). |
| `docs/` | See below. |

## Start here

| To… | Read |
|---|---|
| set up a development stack | `docs/SETUP.md` |
| run, back up, restore, migrate, deploy | `docs/OPERATIONS.md` |
| answer a security questionnaire, or prepare the public server | `docs/SECURITY.md` |
| work on the code (agents load this) | `.claude/CLAUDE.md` |
| know the current state, open defects and decisions | `docs/CLAUDE_HANDOFF.md` (§8 known defects, §10 current task, §12 decisions) |
| see the commercial gaps | `docs/COMMERCIAL_PLATFORM_GAP_REGISTER.md` |
| explain the twelve gates to a client | `docs/GEX-12Gates-Multi-Party-Review_Good.docx` |

The document register of 29 Dec 2026 (`files/DOCUMENT_REGISTER_2026-12-29.md`,
outside this repository) lists which documents are current. The ones it retired are
in `files/_retired_docs_2026-12-29/`.

## Rules that are easy to break

- **Never point `DATABASE_URL` at `gex_user`, the superuser.** It switches off tenant isolation.
- **Migrations:** run them with `ALEMBIC_DATABASE_URL` exported, and upgrade to `auth_slice@head`.
- **No SQLite path, and no Supabase.** Do not add either back; guard tests fail if you do.
- **Gate figures come only from the PF engine.** Reference values are approved by a person on the GEX staff console, never by a script.
- **The `co-work` mirror on GitHub is public.** No client data and no real secret go into this tree.
  It takes only the documents its `.gitignore` allows (`files/PUBLISH_PROMPT.md`).

## License

Proprietary — GreenEarthX.
