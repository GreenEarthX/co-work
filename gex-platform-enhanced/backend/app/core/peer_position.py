"""Peer position (TEA results brief B5, 17 Dec 2026): where a project's run sits among comparable GEX projects.

INTERNAL ONLY (Q9). Never put this in the committee report or any export that leaves GEX.

What it does: reads every project's latest live TEA run on a PLATFORM_ADMIN connection (JML, 17 Dec 2026:
clarity and auditing), reduces them to statistics, and returns ONLY statistics. No peer's project id, name,
run id or figure ever leaves this module; the snapshot hash covers them but is one-way.

What it does not do:
- It computes no cost, return or engine figure. A peer metric is a field a run already stored (lcop; fixed
  capital divided by the nameplate in t/year). Percentiles and quartile position are the only arithmetic.
- It converts nothing. A cohort is one currency; a run in another currency is not a peer.
- It makes no verdict. Sentences state where a figure lies, never whether it is good.

Metrics the stored runs do not carry (installed capital per kW, electricity per kg, operating cost as one
figure, unlevered IRR and minimum DSCR from the returns versions, completion rate, TIE) are listed in
`metrics_unavailable` with the reason, never estimated. Below MIN_COHORT comparable projects the answer is
NO_COMPARISON and the open-market yardstick takes the place.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any, Optional

MIN_COHORT = 5                       # brief B5: below five comparable projects there is no comparison
NO_COMPARISON = "No available comparison."
# A peer is in the project's scale band when its nameplate is within this factor of the project's, either way.
# A cohort-definition choice, stated in every payload (`cohort.scale_band`); change it here, nowhere else.
SCALE_BAND_FACTOR = 3.0
DEAD_STATES = ("superseded", "rejected", "expired", "failed", "withdrawn")

METRICS = {
    "levelized_cost": {"label": "Levelized cost", "per": "kg"},
    "fixed_capital_per_annual_tonne": {"label": "Fixed capital per annual tonne", "per": "t/yr"},
    # From the returns version that cites the run (chain-traced, same currency), never from another version.
    "unlevered_irr": {"label": "Unlevered IRR", "fmt": "pct"},
    "min_dscr": {"label": "Minimum DSCR", "fmt": "x"},
}
UNAVAILABLE = {
    "installed_capital_per_kw": "A stored run carries no electrolyser power, so no capital per kW can be read from it.",
    "operating_cost_per_kg": "A run states fixed and variable operating cost by line, not as one figure (see the metric set).",
    "specific_electricity": "A stored run carries no electricity consumption per kg.",
    "completion_rate": "As in the adjacency card; no completed-project record exists to count.",
    "tie": "As in the adjacency card; no debt-service record exists to count.",
}


def _norm(s: Any) -> str:
    return "".join(ch for ch in str(s or "").lower() if ch.isalnum())


def percentile(sorted_values: list[float], q: float) -> float:
    """Linear interpolation between closest ranks (the common 'inclusive' definition)."""
    n = len(sorted_values)
    if n == 1:
        return sorted_values[0]
    pos = (n - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def quartile_position(value: float, p25: float, p50: float, p75: float) -> str:
    """Where `value` lies. Lowest to highest figure, no judgement about which is better."""
    if value < p25:
        return "below the 25th percentile"
    if value < p50:
        return "between the 25th and 50th percentiles"
    if value < p75:
        return "between the 50th and 75th percentiles"
    return "at or above the 75th percentile"


def returns_figures(version: Optional[dict]) -> dict[str, Optional[float]]:
    """What a returns version states for the cohort: its unlevered IRR, and its minimum DSCR only where the
    PF engine computed debt metrics (no debt, no DSCR). Read as stored; a missing field is None, never 0."""
    res = (version or {}).get("results") or {}
    dm = res.get("debt_metrics") or {}
    dscr = dm.get("dscr_min") if dm.get("llcr_status", "COMPUTED") == "COMPUTED" else None
    irr = res.get("unlevered_irr")
    return {"unlevered_irr": float(irr) if irr is not None else None,
            "min_dscr": float(dscr) if dscr is not None else None}


def metrics_of(row: dict, returns: Optional[dict] = None) -> dict[str, Optional[float]]:
    """The cohort metrics a stored run carries, or None where it does not. `row` is a model_base_case row
    with `nameplate_capacity`, `nameplate_unit`, `lcop` and `tea_inputs`; `returns` is `returns_figures(...)`
    of the latest live returns version that cites this run."""
    ti = row.get("tea_inputs") or {}
    caps = ((ti.get("analysis") or {}).get("breakdown") or {}).get("capital_costs") or {}
    lcop = row.get("lcop")
    fixed = caps.get("fixed_capital")
    cap, unit = row.get("nameplate_capacity"), row.get("nameplate_unit")
    per_t = (float(fixed) / float(cap)) if (fixed is not None and cap and unit == "t_per_year") else None
    r = returns or {}
    return {"levelized_cost": float(lcop) if lcop is not None else None,
            "fixed_capital_per_annual_tonne": per_t,
            "unlevered_irr": r.get("unlevered_irr"), "min_dscr": r.get("min_dscr")}


def _currency(row: dict) -> str:
    from app.core.calculation_chain import run_currency
    return run_currency(row)


def _tonnes_per_year(row: dict) -> Optional[float]:
    cap = row.get("nameplate_capacity")
    return float(cap) if cap and row.get("nameplate_unit") == "t_per_year" else None


def select_cohort(me: dict, candidates: list[dict]) -> dict[str, Any]:
    """Narrow the candidates one dimension at a time and keep the narrowest stage that still holds MIN_COHORT.

    Each candidate: {"project", "run", "molecule", "country", "benchmark_only", "test_fixture"}. Order of
    narrowing (brief B5): molecule (and currency, since nothing is converted), then region, then scale band.
    The production pathway is not a recorded field of a project or a run, so it is reported as not matched.
    """
    ccy = _currency(me["run"])
    tonnes = _tonnes_per_year(me["run"])
    pool = [c for c in candidates
            if c["project"] != me["project"] and not c.get("test_fixture")
            and _norm(c["molecule"]) == _norm(me["molecule"]) and _currency(c["run"]) == ccy]
    stages = [("molecule", pool)]
    region = [c for c in pool if c.get("country") and c["country"] == me.get("country")]
    stages.append(("region", region))
    band = [c for c in region if tonnes and _tonnes_per_year(c["run"])
            and tonnes / SCALE_BAND_FACTOR <= _tonnes_per_year(c["run"]) <= tonnes * SCALE_BAND_FACTOR]
    stages.append(("scale band", band))
    matched: list[str] = []
    chosen: list[dict] = []
    for name, members in stages:
        if len(members) < MIN_COHORT:
            break
        matched.append(name)
        chosen = members
    return {"members": chosen, "matched": matched, "currency": ccy,
            "pool_after_each_dimension": {n: len(m) for n, m in stages}}


def snapshot_hash(members: list[dict]) -> str:
    """One-way: a hash of the figures used, so a statement can be re-checked without naming any project."""
    rows = sorted((c["run"]["claim_id"], *(metrics_of(c["run"], c.get("returns"))[k] for k in METRICS))
                  for c in members)
    return "sha256:" + hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()


def _fmt(x: float, fmt: Optional[str]) -> str:
    return f"{x * 100:,.2f}%" if fmt == "pct" else f"{x:,.2f}"


def sentence(label: str, value: float, n: int, matched: list[str], unit: str, p: dict, position: str,
             fmt: Optional[str] = None) -> str:
    dims = " and ".join(matched) if matched else "molecule"
    u = "" if fmt == "pct" else (f" {unit}" if unit else "")
    return (f"Against {n} comparable GEX projects (same {dims}), the {label.lower()} of {_fmt(value, fmt)}{u} lies "
            f"{position} (P25 {_fmt(p['p25'], fmt)}, P50 {_fmt(p['p50'], fmt)}, P75 {_fmt(p['p75'], fmt)}).")


def compute(me: dict, candidates: list[dict], *, now: Optional[datetime] = None) -> dict[str, Any]:
    """The peer position of `me` among `candidates`. Statistics only; never a peer's identity or figure."""
    sel = select_cohort(me, candidates)
    members, ccy = sel["members"], sel["currency"]
    benchmark_only = sum(1 for c in members if c.get("benchmark_only"))
    cohort = {"molecule": me["molecule"], "matched_dimensions": sel["matched"],
              "production_pathway": "not recorded on a project or run; not matched",
              "currency": ccy, "scale_band": f"nameplate within a factor of {SCALE_BAND_FACTOR:g} of this project's",
              "size_after_each_dimension": sel["pool_after_each_dimension"],
              "includes_benchmark_only": benchmark_only, "min_cohort": MIN_COHORT}
    base = {"internal_only": True, "cohort": cohort, "metrics_unavailable": UNAVAILABLE,
            "computed_at": (now or datetime.now(timezone.utc)).isoformat()}
    if len(members) < MIN_COHORT:
        return {**base, "status": "NO_COMPARISON", "message": NO_COMPARISON, "n": len(members), "metrics": []}
    mine = metrics_of(me["run"], me.get("returns"))
    out = []
    for key, meta in METRICS.items():
        vals = sorted(m[key] for m in (metrics_of(c["run"], c.get("returns")) for c in members) if m[key] is not None)
        if len(vals) < MIN_COHORT:
            out.append({"key": key, "label": meta["label"], "status": "NO_COMPARISON", "message": NO_COMPARISON,
                        "n": len(vals)})
            continue
        p = {"p25": percentile(vals, .25), "p50": percentile(vals, .50), "p75": percentile(vals, .75)}
        unit = {"pct": "fraction", "x": "x"}[meta["fmt"]] if meta.get("fmt") else f"{ccy}/{meta['per']}"
        row = {"key": key, "label": meta["label"], "unit": unit, "n": len(vals), **p, "value": mine[key]}
        if mine[key] is None:
            row.update(status="NOT_COMPUTED", position=None,
                       message=f"This run does not carry a {meta['label'].lower()}.")
        else:
            pos = quartile_position(mine[key], p["p25"], p["p50"], p["p75"])
            row.update(status="SHOWN", position=pos,
                       message=sentence(meta["label"], mine[key], len(vals), sel["matched"], unit, p, pos, meta.get("fmt")))
        out.append(row)
    return {**base, "status": "SHOWN", "n": len(members), "snapshot_hash": snapshot_hash(members), "metrics": out}


def latest_live(rows: list[dict]) -> dict[str, dict]:
    """{claim_id: the latest version that is not withdrawn}. Withdrawn versions never count, even if newest."""
    latest: dict[str, dict] = {}
    for r in sorted((r for r in rows if not r.get("withdrawn")), key=lambda r: str(r["published_at"])):
        latest[r["claim_id"]] = r
    return latest


def _returns_by_claim(conn, claim_ids: list[str]) -> dict[str, dict]:
    """{claim_id: returns_figures} from the latest returns version that cites the run and is not withdrawn.
    A version in another currency than its run is skipped: GEX converts nothing."""
    if not claim_ids:
        return {}
    marks = ",".join("?" for _ in claim_ids)
    rows = conn.execute(
        f"SELECT v.version_id, v.results, v.input_versions, v.published_at, w.version_id IS NOT NULL AS withdrawn, "
        f"v.input_versions->'chain'->'source_versions'->'tea_base_case'->>'claim_id' AS claim_id "
        f"FROM returns_case_version v LEFT JOIN returns_case_withdrawal w ON w.version_id = v.version_id "
        f"WHERE "
        f"v.input_versions->'chain'->'source_versions'->'tea_base_case'->>'claim_id' IN ({marks}) "
        f"ORDER BY v.published_at", list(claim_ids)).fetchall()
    from app.core.returns_cases import currency_of
    latest = latest_live([dict(r) for r in rows])
    return {cid: {**returns_figures(v), "_currency": currency_of(v)} for cid, v in latest.items()}


def _same_currency(returns: Optional[dict], run: dict) -> Optional[dict]:
    """A returns version in another currency than the run it cites is not used: nothing is converted."""
    if not returns:
        return None
    return {k: v for k, v in returns.items() if k != "_currency"} if returns["_currency"] == _currency(run) else None


def my_returns(run: dict) -> Optional[dict]:
    """The subject's own returns figures, read the same way as a peer's (so the two are comparable)."""
    from app.core.db_backend import PLATFORM_ADMIN, domain_connection
    conn = domain_connection(company_id=PLATFORM_ADMIN)
    try:
        return _same_currency(_returns_by_claim(conn, [run["claim_id"]]).get(run["claim_id"]), run)
    finally:
        conn.close()


def read_candidates() -> list[dict]:
    """Every project's latest live run, on a PLATFORM_ADMIN connection. Statistics are all that leaves.

    A bootstrap call site like the ten in CLAUDE.md: the cohort crosses every tenant by definition, and it
    returns no row. `_tenant_context` logs the use."""
    from app.core.db_backend import PLATFORM_ADMIN, domain_connection
    conn = domain_connection(company_id=PLATFORM_ADMIN)
    try:
        marks = ",".join("?" for _ in DEAD_STATES)
        rows = conn.execute(
            f"SELECT DISTINCT ON (r.project_id) r.claim_id, r.project_id, r.lcop, r.nameplate_capacity, "
            f"r.nameplate_unit, r.tea_inputs, p.molecule, p.country, p.metadata_json "
            f"FROM model_base_case r JOIN projects p ON p.project_id = r.project_id "
            f"WHERE r.state NOT IN ({marks}) AND r.tea_inputs IS NOT NULL AND r.lcop IS NOT NULL "
            f"ORDER BY r.project_id, r.created_at DESC", list(DEAD_STATES)).fetchall()
        by_claim = _returns_by_claim(conn, [r["claim_id"] for r in rows])
    finally:
        conn.close()
    out = []
    for r in rows:
        d = dict(r)
        meta = d.pop("metadata_json") or {}
        out.append({"returns": _same_currency(by_claim.get(d["claim_id"]), d), "project": d["project_id"], "molecule": d["molecule"], "country": d["country"],
                    "benchmark_only": bool(meta.get("benchmark_only")), "test_fixture": bool(meta.get("test_fixture")),
                    "run": d})
    return out


def for_run(project_id: str, run: dict, molecule: str, country: Optional[str]) -> dict[str, Any]:
    me = {"project": project_id, "molecule": molecule, "country": country, "run": run, "returns": my_returns(run)}
    return compute(me, read_candidates())


_CATALOGUE_PATHWAY = {"h2": "H2", "nh3": "NH3", "emethanol": "E_METHANOL", "eng": "E_NG", "saf": "SAF"}


def exposure(project_id: str, run: dict, *, internal: bool) -> Optional[dict]:
    """What the TEA results payload carries under the feature flag, or None when the flag is off.

    The peer position goes to INTERNAL readers only (Q9). The open-market yardstick shows only while the
    cohort is below five, directly under "No available comparison", and may be seen externally."""
    from app.core.config import settings
    if not settings.PEER_POSITION_ENABLED:
        return None
    from app.core import open_market_yardstick as ym
    from app.core.db_backend import PLATFORM_ADMIN, domain_connection
    conn = domain_connection(company_id=PLATFORM_ADMIN)
    try:
        p = conn.execute("SELECT molecule, country FROM projects WHERE project_id = ?", [project_id]).fetchone()
    finally:
        conn.close()
    if p is None:
        return None
    peer = for_run(project_id, run, p["molecule"], p["country"])
    out: dict[str, Any] = {"peer_position": peer if internal else None}
    if peer["status"] == "NO_COMPARISON":
        out["peer_position"] = ({"status": "NO_COMPARISON", "message": NO_COMPARISON, "internal_only": True}
                                if internal else None)
        pathway = _CATALOGUE_PATHWAY.get(_norm(p["molecule"]), "ANY")
        out["open_market_yardstick"] = {"label": ym.LABEL, "marker": ym.MARKER, "no_comparison": NO_COMPARISON,
                                        "figures": ym.read_all(pathway, p["country"] or "ANY")}
    return out
