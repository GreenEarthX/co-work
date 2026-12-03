"""A project's CAPEX and capacity: one figure per reader, with its source (JML, 24 Nov 2026).

The project record (`projects.capex_eur`, `projects.capacity_mtpd`) is what was typed at onboarding,
with no source. It is not a second truth. Every screen that lists or profiles a project reads these
figures from here:

  owner            the latest live TEA run priced from a saved cost basis (fixed capital), and that
                   cost basis's nameplate (t/yr, shown per day as nameplate / 365);
  shared reader    the fixed capital of the latest chain-traced returns version shared with it;
  otherwise        the record's figure, labelled "declared at onboarding, no source".

A live TEA run is one not superseded, rejected, expired or failed: the same rule as the chain's
returns seed. The figure is the run's even when it is not yet reviewed, and the label says so.
"""
from __future__ import annotations

from typing import Optional

DEAD = ("superseded", "rejected", "expired", "failed")
DECLARED = "declared at onboarding (project record), no source"


def _review_word(run: dict) -> str:
    if run.get("state") == "verified":
        return f"reviewed {(run.get('review_basis') or 'basis not recorded').lower()}"
    return f"{run.get('state') or 'state not recorded'}, not reviewed"


def figures(*, record_capex: Optional[float], record_capacity_mtpd: Optional[float],
            runs: list[dict], cost_bases: list[dict], published: Optional[dict]) -> dict:
    """Pure: the shown CAPEX and capacity and their sources. `runs` and `cost_bases` are empty for a
    reader who may not read the chain; `published` is the latest returns version that reader may read."""
    live = sorted((r for r in runs if r.get("state") not in DEAD and r.get("cost_basis_version_id")
                   and r.get("capex_eur") is not None), key=lambda r: str(r.get("created_at")))
    run = live[-1] if live else None
    declared = {"capex_eur": record_capex, "capacity_mtpd": record_capacity_mtpd, "currency": "EUR"}
    if run:
        from app.core.calculation_chain import run_currency
        capex = {"value": float(run["capex_eur"]), "kind": "TEA_RUN", "ref": run["claim_id"],
                 "currency": run_currency(run),           # D1: the run's currency
                 "label": f"TEA {run['claim_id']} fixed capital ({_review_word(run)})"}
    elif published and (published.get("results") or {}).get("fci_eur") is not None:
        from app.core.returns_cases import currency_of
        capex = {"value": float(published["results"]["fci_eur"]), "kind": "PUBLISHED_RETURNS",
                 "currency": currency_of(published),
                 "ref": published["version_id"],
                 "label": f"published returns {published.get('case_name')} v{published.get('version_number')}: FCI"}
    else:
        # The onboarding form asks for CapEx in EUR (projects.capex_eur): the record's figure is EUR.
        capex = {"value": record_capex, "kind": "PROJECT_RECORD", "ref": None, "currency": "EUR",
                 "label": DECLARED if record_capex is not None else "not recorded"}
    cb = next((c for c in cost_bases if run and c.get("version_id") == run.get("cost_basis_version_id")), None)
    product = ((cb or {}).get("result") or {}).get("product") or {}
    if product.get("nameplate_t_per_year"):
        t_yr = float(product["nameplate_t_per_year"])
        capacity = {"value": round(t_yr / 365, 1), "kind": "COST_BASIS", "ref": cb["version_id"],
                    "t_per_year": t_yr,
                    "label": f"cost basis v{cb['version_number']} nameplate {t_yr:,.0f} t/yr {product.get('molecule', '')}"
                             .strip() + " (/ 365)"}
    else:
        capacity = {"value": record_capacity_mtpd, "kind": "PROJECT_RECORD", "ref": None,
                    "label": DECLARED if record_capacity_mtpd else "not recorded"}
    return {"capex": capex, "capacity": capacity, "declared": declared}


def read(project_id: str, *, owner_tenant: str, viewer_is_owner: bool, record_capex: Optional[float],
         record_capacity_mtpd: Optional[float], published: Optional[dict] = None) -> dict:
    """Reads the chain for the owner only (the chain is the owner's). A read failure falls back to the
    record WITH its 'declared' label, never silently to a chain figure."""
    runs, cbs = [], []
    if viewer_is_owner:
        try:
            from app.api.v1.routes_calculation_chain import _chain_bases, _read
            runs = _chain_bases(owner_tenant, project_id)
            cbs = _read("cost_basis_version", project_id, owner_tenant)
        except Exception:  # noqa: BLE001 — unreadable chain: the declared figure, labelled as such
            runs, cbs = [], []
    return figures(record_capex=record_capex, record_capacity_mtpd=record_capacity_mtpd,
                   runs=runs, cost_bases=cbs, published=published)
