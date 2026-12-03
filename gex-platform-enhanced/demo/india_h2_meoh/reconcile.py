"""reconcile.py — compare what GEX computed for the seeded demo with the research pack. Read-only.

Reads the stored cost bases, TEA runs and financing cases through the platform (as the producer's CFO),
and computes returns with the PF engine's own core (pf_engine.core.returns.compute_returns) on exactly
the inputs the chain would send it: FCI, OPEX year 1, life and debt from the chain, the rest as stated by
seed_demo._returns_stated. Nothing is written. While no version is published (see RECONCILIATION.md),
these returns are a computation on the chain's inputs, NOT a published GEX returns version.

    cd backend && set -a && . ./.env && set +a && export DATABASE_URL ALEMBIC_DATABASE_URL
    ./venv/bin/python ../demo/india_h2_meoh/reconcile.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "backend"), str(HERE.parents[2] / "gex_pf_engine" / "backend")]

import demo_world as W  # noqa: E402
import seed_demo as S  # noqa: E402
from pf_engine.core import returns as R  # noqa: E402

TOL = {"h2_t": 0.02, "methanol_t": 0.02, "npv": 0.05}


def main() -> int:
    S._PW.update(S.credentials())
    cfo = S.as_("producer_cfo")
    ids = S.project_ids()
    out = {"currency": W.CURRENCY, "rate": W.RATE, "fx": W.FX_SOURCE, "debt_share": W.DEBT_SHARE, "projects": {}}
    flows_all, first_all = {}, {}
    for name, kind in ((W.PARENT_NAME, "H2"), (W.SUB_NAME, "MeOH")):
        p = ids[name]
        ch = cfo.call("GET", f"/api/v1/calculation-chain/{p}")
        cb, run, fin = ch["cost_bases"][-1], ch["tea_base_cases"][-1], ch["financing_cases"][-1]
        product = cb["result"]["product"]
        annual_t = product["nameplate_t_per_year"] * cb["configuration"]["capacity_factor"]
        stated = {k: v["value"] for k, v in S._returns_stated(kind, float(run["capex_eur"])).items()}
        price = stated.pop("product_price_eur_t", None)
        if price is not None:
            stated["revenue_y1_eur"] = price * annual_t
        inputs = {**stated, "fci_eur": float(run["capex_eur"]), "opex_y1_eur": float(run["opex_eur_per_year"]),
                  "operating_years": int(cb["configuration"]["project_life_years"]), "debt_eur": fin["debt_eur"],
                  "interest_rate": fin["interest_rate"], "debt_tenor_years": fin["debt_tenor_years"],
                  "grant_eur": fin["grant_eur"], "currency": W.CURRENCY, "discount_rate": W.RATE}
        r = R.compute_returns(**inputs)
        fl, fp = r["flows"]["unlevered"], r["flows"]["first_period"]
        flows_all[p], first_all[p] = fl, fp
        out["projects"][name] = {
            "project_id": p, "annual_t": round(annual_t, 2), "tea_claim": run["claim_id"],
            "tea_review_basis": run.get("review_basis"), "capex_eur": run["capex_eur"],
            "opex_eur_per_year": run["opex_eur_per_year"], "lcop_eur_per_kg": run.get("lcop"),
            "revenue_y1_eur": round(inputs["revenue_y1_eur"], 2), "debt_eur": fin["debt_eur"],
            "npv_10pct": round(R.npv(W.RATE, fl, fp), 0), "unlevered_irr": r.get("unlevered_irr"),
            "dscr_min": (r.get("debt_metrics") or {}).get("dscr_min"),
            "dscr_avg": (r.get("debt_metrics") or {}).get("dscr_avg"),
            "y1": {k: round(v) for k, v in r["schedule"][0].items() if isinstance(v, (int, float))}}
    start = min(first_all.values())
    n = max(first_all[p] - start + len(f) for p, f in flows_all.items())
    cons = [0.0] * n
    for p, f in flows_all.items():
        for i, v in enumerate(f):
            cons[first_all[p] - start + i] += v
    ours = round(R.npv(W.RATE, cons, start), 0)
    pack = round(W.FIN["unlevered_npv_10pct"], 0)
    out["consolidated"] = {"currency": W.CURRENCY, "npv_10pct": ours, "pack_npv_10pct": pack,
                           "gap": round(ours - pack, 0), "gap_pct_of_pack": round((ours - pack) / abs(pack), 4),
                           "within_tolerance": abs(ours - pack) <= TOL["npv"] * abs(pack)}
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
