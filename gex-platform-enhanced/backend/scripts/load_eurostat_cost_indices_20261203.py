"""
Load the Eurostat cost-index components into the cost index record (R3, 3 Dec 2026).
===================================================================================================
R3 said: adopt Eurostat first, not the PCD. The reason is licensing, not quality. Measured on
3 Dec 2026:

  * Eurostat STS data is the Commission's own, reusable commercially with attribution under
    CC BY 4.0 / Decision 2011/833/EU, and served by an open JSON API with no key and no account.
    A lender can reproduce every number in this record from the dataset code and the dimensions.
  * The CEPCI cannot be reproduced that way: its annual level sits behind a paywall, and on
    3 Dec 2026 the publisher's own public text gave only the 2025 CHANGE (1.6%), not the level.
  * The PCD (Preisindex Chemieanlagen Deutschland, formerly the ProcessNet Chemieanlagenindex)
    is licensed, German-only and low-frequency. It belongs here as the CHALLENGER a composite is
    compared against -- which needs no redistribution right -- not as the production series.

WHAT IS LOADED, AND WHAT IT IS NOT
    These are the COMPONENTS, not a plant cost index. Nothing here is a substitute for the CEPCI
    on its own. CEPCI is a weighted composite -- currently about 50.7% equipment, machinery and
    supports, 29% construction labour, 4.6% buildings and 15.8% engineering and supervision, the
    equipment group itself being seven sub-indices. A European analogue has to be built the same
    way, from published parts with published weights. That is why this script registers each part
    separately and blends nothing: the weights are a judgement, they move the answer, and so they
    belong in the reference registry for a person to approve -- exactly like the estimation window.

    The construction series is the honest weak link and says so in its own note: Eurostat
    publishes construction INPUT COST only for new RESIDENTIAL buildings (CPA F41001). It is a
    proxy for a chemical plant's construction labour and materials, not a measurement of it.

HISTORY. The annual datasets (sts_inpp_a, sts_copi_a) start in 2000. The MONTHLY and QUARTERLY ones
carry the same span for these activities but at 321 and 96 observations instead of 26. For a
two-factor fit that is the point: the CEPCI calibration leaves sigma_S on its floor because annual
data carries no sub-annual information at all. So the monthly and quarterly series are what is
recorded. Do not "simplify" this to the annual datasets to save rows -- it would throw away the
only information that identifies the short factor.

    Measured 3 Dec 2026, EU27_2020: C24, C25, C28 all 2000-01 -> 2026-09 (321 months). Germany
    runs one month further. The earliest C28 anywhere is Sweden, 1990-01 -- not used: a composite
    on one small member state is not a European index.

NO ANNUAL COLLAPSE HAPPENS HERE, deliberately. `cost_index.annual_series` refuses to collapse a
non-annual index rather than guess, and a Gabillon fit needs annual input. Choosing the collapse
(calendar-year mean of months, or the Q4 print, and what to do with a part year) is a stated rule
and a recorded DERIVED observation, not an arithmetic detail. It is the next step, not this one.

DETERMINISM. `--fetch` writes a CSV snapshot under data/reference/ and records its sha256; the load
reads the snapshot, never the network. This is the CEPCI lesson applied: a calibration must not
depend on what a live API happened to answer. Re-running after an Alembic rebuild reloads the same
rows offline.

Idempotent. The observation table is append-only, so a period already recorded is left alone and
reported. A genuine revision is a new row with `revision_of` -- a deliberate act, not this script's.

**Re-run after an Alembic rebuild.** A dump restore already carries the rows.

    cd backend && set -a && source .env && set +a
    ./venv/bin/python scripts/load_eurostat_cost_indices_20261203.py --fetch     # refresh snapshot
    ./venv/bin/python scripts/load_eurostat_cost_indices_20261203.py [--execute]
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SNAPSHOT = Path(__file__).resolve().parents[1] / "data" / "reference" / "eurostat_cost_indices.csv"
API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
ACTOR = "EUROSTAT_COST_INDEX_LOAD_20261203 (Claude, on JML's instruction of 3 Dec)"
PUBLISHER = "Eurostat (European Commission), Short-term business statistics"
LICENCE = ("CC BY 4.0 / Commission Decision 2011/833/EU: reuse for commercial and non-commercial "
           "purposes permitted with the source credited; modifications must be flagged. Eurostat's "
           "own data, not third-party material, so redistribution to a lender is permitted.")
BASIS = "2021=100"

# Each entry: the index row to register, plus the Eurostat query that fills it.
INDICES = [
    {"index_code": "EU_PPI_C28", "region": "EU", "frequency": "MONTHLY",
     "label": "Producer prices, machinery and equipment n.e.c. (NACE C28), EU27",
     "dataset": "sts_inpp_m", "dims": {"nace_r2": "C28", "geo": "EU27_2020",
                                       "indic_bt": "PRC_PRR", "unit": "I21", "s_adj": "NSA"},
     "note": "The closest published European analogue of the CEPCI's process-machinery group. An "
             "OUTPUT price index (what producers charge), not an input cost index."},
    {"index_code": "EU_PPI_C25", "region": "EU", "frequency": "MONTHLY",
     "label": "Producer prices, fabricated metal products (NACE C25), EU27",
     "dataset": "sts_inpp_m", "dims": {"nace_r2": "C25", "geo": "EU27_2020",
                                       "indic_bt": "PRC_PRR", "unit": "I21", "s_adj": "NSA"},
     "note": "Stands against the CEPCI's fabricated-equipment and pipe/valves/fittings "
             "sub-indices, which together are the largest part of its equipment group."},
    {"index_code": "EU_PPI_C24", "region": "EU", "frequency": "MONTHLY",
     "label": "Producer prices, basic metals (NACE C24), EU27",
     "dataset": "sts_inpp_m", "dims": {"nace_r2": "C24", "geo": "EU27_2020",
                                       "indic_bt": "PRC_PRR", "unit": "I21", "s_adj": "NSA"},
     "note": "Upstream material cost. Included because it leads C25 and C28 and explains them; it "
             "is NOT a plant cost component in its own right and must not be weighted as one."},
    {"index_code": "EU_CCI_RES", "region": "EU", "frequency": "QUARTERLY",
     "label": "Construction input costs, new residential buildings (CPA F41001), EU27",
     "dataset": "sts_copi_q", "dims": {"cpa2_1": "CPA_F41001_X_410014", "geo": "EU27_2020",
                                       "indic_bt": "COST", "unit": "I21", "s_adj": "NSA"},
     "note": "A PROXY, and the weakest series here. Eurostat publishes construction input cost "
             "only for new RESIDENTIAL buildings. It is not a measurement of industrial "
             "construction labour or materials. Do not present it as one to a lender."},
    {"index_code": "DE_PPI_C28", "region": "DE", "frequency": "MONTHLY",
     "label": "Producer prices, machinery and equipment n.e.c. (NACE C28), Germany",
     "dataset": "sts_inpp_m", "dims": {"nace_r2": "C28", "geo": "DE",
                                       "indic_bt": "PRC_PRR", "unit": "I21", "s_adj": "NSA"},
     "note": "The German view, recorded so the PCD can be used as a challenger without "
             "redistributing it. Germany is where the PCD is published."},
    {"index_code": "DE_CCI_RES", "region": "DE", "frequency": "QUARTERLY",
     "label": "Construction input costs, new residential buildings (CPA F41001), Germany",
     "dataset": "sts_copi_q", "dims": {"cpa2_1": "CPA_F41001_X_410014", "geo": "DE",
                                       "indic_bt": "COST", "unit": "I21", "s_adj": "NSA"},
     "note": "German construction input cost, same residential caveat as EU_CCI_RES."},
]


def _url(spec: dict) -> str:
    q = {"format": "JSON", "lang": "EN", **spec["dims"]}
    return f"{API}/{spec['dataset']}?{urllib.parse.urlencode(q)}"


def _browser_url(spec: dict) -> str:
    return (f"https://ec.europa.eu/eurostat/databrowser/view/{spec['dataset']}/default/table"
            f"?lang=en  [{', '.join(f'{k}={v}' for k, v in sorted(spec['dims'].items()))}]")


def _fetch_one(spec: dict) -> tuple[dict[str, float], str]:
    """Return {period: value} and the dataset's 'updated' stamp. One series per call, so the
    JSON-stat positional decoding below cannot mix series up."""
    with urllib.request.urlopen(_url(spec), timeout=90) as r:
        d = json.load(r)
    times = {i: p for p, i in d["dimension"]["time"]["category"]["index"].items()}
    ids, size = d["id"], d["size"]
    non_time = [n for i, n in enumerate(ids) if ids[i] != "time" and size[i] != 1]
    if non_time:
        raise SystemExit(f"{spec['index_code']}: query is not a single series (free: {non_time})")
    stride = 1
    for i in range(ids.index("time") + 1, len(ids)):
        stride *= size[i]
    out = {}
    for pos, v in (d.get("value") or {}).items():
        if v is None:
            continue
        out[times[int(pos) // stride]] = float(v)
    return out, (d.get("updated") or "")[:10]


def fetch() -> int:
    rows = []
    for spec in INDICES:
        series, updated = _fetch_one(spec)
        if not series:
            print(f"  {spec['index_code']}: NO DATA returned — not written")
            return 2
        periods = sorted(series)
        src = (f"Eurostat {spec['dataset']}, "
               f"{', '.join(f'{k}={v}' for k, v in sorted(spec['dims'].items()))}; "
               f"basis {BASIS}; dataset updated {updated}")
        for p in periods:
            rows.append({"index_code": spec["index_code"], "period": p,
                         "value": f"{series[p]:.3f}".rstrip("0").rstrip("."),
                         "source": src, "published_at": updated})
        print(f"  {spec['index_code']}: {len(periods)} obs {periods[0]} -> {periods[-1]}"
              f"  (dataset updated {updated})")
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    with SNAPSHOT.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["index_code", "period", "value", "source",
                                           "published_at"])
        w.writeheader()
        w.writerows(rows)
    print(f"\nwrote {len(rows)} rows to {SNAPSHOT}")
    print(f"sha256 {hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest()}")
    return 0


def read_snapshot() -> tuple[list[dict], str]:
    if not SNAPSHOT.exists():
        raise SystemExit(f"no snapshot at {SNAPSHOT} — run with --fetch first")
    rows = list(csv.DictReader(SNAPSHOT.open()))
    for r in rows:
        r["value"] = float(r["value"])
    return rows, hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest()


def main(execute: bool) -> int:
    from app.core import cost_index as ci
    from app.core.db_backend import fuelref_connection

    rows, sha = read_snapshot()
    by_code: dict[str, list[dict]] = {}
    for r in rows:
        by_code.setdefault(r["index_code"], []).append(r)
    print(f"{SNAPSHOT.name} sha256 {sha[:12]}: {len(rows)} observations over {len(by_code)} indices")
    unknown = set(by_code) - {s["index_code"] for s in INDICES}
    if unknown:
        print(f"ERROR: snapshot holds indices this script does not define: {sorted(unknown)}")
        return 3

    conn = fuelref_connection(company_id="PLATFORM_ADMIN")   # curating GEX-held reference data
    try:
        registered = written = skipped = 0
        for spec in INDICES:
            code = spec["index_code"]
            obs_rows = by_code.get(code) or []
            if not obs_rows:
                print(f"  {code}: not in the snapshot — skipped")
                continue
            ix = ci.index(conn, code)
            if ix is None:
                if execute:
                    conn.execute(
                        "INSERT INTO cost_index (index_code, label, publisher, licence, basis, "
                        "region, frequency, currency, source_url, note, proposed_by) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)",
                        (code, spec["label"], PUBLISHER, LICENCE, BASIS, spec["region"],
                         spec["frequency"], _browser_url(spec), spec["note"], ACTOR))
                registered += 1
                print(f"  {code}: {'registered' if execute else 'would register'} "
                      f"({spec['frequency']}, region {spec['region']}, state proposed)")
                have: dict = {}
            else:
                if ix["frequency"] != spec["frequency"]:
                    print(f"  ERROR: {code} is registered {ix['frequency']}, snapshot is "
                          f"{spec['frequency']}. Refusing — fix the record, not this script.")
                    return 4
                have = ci.in_force(conn, code)
                print(f"  {code}: registered ({ix['frequency']}, state {ix['state']}), "
                      f"{len(have)} period(s) already recorded")

            for r in sorted(obs_rows, key=lambda x: x["period"]):
                if r["period"] in have:
                    skipped += 1
                    continue
                if execute:
                    ci.record(conn, {"index_code": code, "period": r["period"],
                                     "value": r["value"], "kind": "PUBLISHED",
                                     "source": r["source"],
                                     "published_at": r["published_at"] or None}, actor=ACTOR)
                written += 1

        print(f"\n{'registered' if execute else 'would register'} {registered} index row(s); "
              f"{'wrote' if execute else 'would write'} {written} observation(s), "
              f"left {skipped} already recorded")
        if execute:
            conn.commit()
            for spec in INDICES:
                s = ci.in_force(conn, spec["index_code"])
                if s:
                    p = sorted(s)
                    print(f"  {spec['index_code']}: {len(p)} in force, {p[0]} -> {p[-1]}")
            print("\nEvery index is state 'proposed'. Approving a cost_index row is NOT yet an "
                  "action on the GEX staff console and nothing gates on the state — see the note "
                  "in load_cost_index_observations_20261203.py. These series price NOTHING today: "
                  "only the CEPCI reaches a TEA run (routes_tea._cost_index_history). Blending "
                  "them into a composite needs weights approved by a person first.")
        else:
            print("\nDRY RUN -- nothing written. Add --execute.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        sys.exit(fetch())
    sys.exit(main("--execute" in sys.argv))
