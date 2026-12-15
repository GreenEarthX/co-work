"""
Load the BEA price deflators, so a cost index can be fitted in REAL terms (R4, 4 Dec 2026).
===================================================================================================
R4 said: "Do not fit on 1963-2025 nominal. Use 1990-2025 for production, OR model *real* escalation
against the matching deflator and carry an inflation view separately."

The first branch was reversed on measurement (3 Dec): every window shorter than the full history
leaves a forward driver on a bound, so 1990-2025's band is not a band. This script is the data the
SECOND branch needs, and the second branch is the better answer, because it dissolves the dispute
rather than settling it. Measured 4 Dec 2026, CEPCI escalation per year:

    deflator                                1963-25   1980-25   1990-25   2000-25   spread
    (nominal, no deflator)                    3.40%     2.56%     2.37%     2.94%    1.02pp
    A191RD  GDP implicit price deflator      -0.02%    -0.11%     0.13%     0.61%    0.72pp
    A008RD  Nonresidential fixed investment   1.17%     1.45%     1.69%     1.99%    0.82pp
    A009RD  Nonresidential structures        -1.23%    -1.18%    -1.39%    -1.14%    0.25pp
    Y033RD  Equipment                         2.22%     2.56%     2.92%     3.01%    0.80pp

Read that table before choosing anything. Two findings in it:

  * The window matters in NOMINAL terms (1.02pp of drift, about 8.5% on the 2030 forward) and
    barely matters against nonresidential structures (0.25pp across windows from 26 to 63 years).
    So the window sensitivity R4 objected to is mostly an artefact of fitting an inflation regime,
    not a property of plant costs.
  * Against the GDP deflator the CEPCI has not escalated at all over 62 years (-0.02%/yr). The
    whole nominal drift is the general price level.

WHICH DEFLATOR IS "MATCHING" IS A JUDGEMENT, AND IT MOVES THE ANSWER -- so this script registers
every candidate and blends nothing, exactly as the Eurostat loader registers components and
declines to weight them. The choice belongs in the reference registry for a person to approve
(`index_window_<CODE>`, whose `pathway` carries the terms). Nothing here is approved, and none of
these series prices anything: only the CEPCI reaches a TEA run.

    The economy-wide GDP deflator is the standard for real-terms conversion and is what a lender
    will expect. Nonresidential STRUCTURES is the closest published match to a process plant's
    civil and construction content, and it is the most window-stable. EQUIPMENT is quality-adjusted
    (hedonic), which is why the CEPCI appears to outrun it by 2-3%/yr: that is a measurement
    convention, not a procurement fact. None of the four is a plant cost index.

WHY BEA AND NOT THE WORLD BANK -- a licence conflict worth recording.
    The World Bank's WDI series NY.GDP.DEFL.ZS is annual 1960-2025 for the United States, keyless
    JSON, and its Data Catalog licenses datasets under CC BY 4.0, which permits commercial use. But
    the World Bank's own site and API Terms and Conditions state that "you may not in any event use
    the APIs to facilitate commercial uses of the Materials, including without limitation reselling
    them, charging to access them, charging to redistribute them, or charging to create derivative
    works based on them" (read 4 Dec 2026). The DATA licence and the API licence disagree. GEX
    charges for access, so that route was rejected -- the same reason the PCD is a challenger and
    not a production series.

    BEA is the primary source and has no such conflict: a work of the United States Government,
    not subject to copyright protection in the United States (17 U.S.C. 105). A lender can
    reproduce every number here from the table number and the line.

DETERMINISM, as for the CEPCI and Eurostat. `--fetch` downloads BEA's own Section 1 workbook and
writes `data/reference/bea_deflators.csv`; the load reads that snapshot and never the network. A
calibration must not depend on what a live download happened to answer.

    The workbook is a download, so it is read as untrusted data: openpyxl in read-only mode, by
    absolute path, into its own directory, and nothing from it is executed.

Usage:
    python scripts/load_bea_deflators_20261204.py --fetch      # refresh the snapshot
    python scripts/load_bea_deflators_20261204.py              # dry run against the snapshot
    python scripts/load_bea_deflators_20261204.py --execute
"""
from __future__ import annotations

import csv
import hashlib
import io
import pathlib
import sys
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

ACTOR = "BEA_DEFLATOR_LOAD_20261204"
SNAPSHOT = pathlib.Path(__file__).resolve().parents[1] / "data" / "reference" / "bea_deflators.csv"

# BEA's own keyless download of every Section 1 NIPA table. Table 1.1.9 is the deflators.
WORKBOOK = "https://apps.bea.gov/national/Release/XLS/Survey/Section1All_xls.xlsx"
SHEET = "T10109-A"                      # Table 1.1.9, ANNUAL
TABLE = "BEA NIPA Table 1.1.9, Implicit Price Deflators for Gross Domestic Product (annual)"
PUBLISHER = "U.S. Bureau of Economic Analysis, National Income and Product Accounts"
LICENCE = (
    "A work of the United States Government: not subject to copyright protection in the United "
    "States (17 U.S.C. 105). Free to redistribute, including to a lender and including "
    "commercially; attribution to the Bureau of Economic Analysis is requested, not required. "
    "Reproducible from the table number and line number without an account or a key."
)
BASIS = "2017 = 100"
REGION = "US"

# The candidates. `line` is BEA's own line number in Table 1.1.9; `bea_series` its series code.
DEFLATORS = [
    {"index_code": "US_GDPDEF", "bea_series": "A191RD", "line": 1,
     "label": "US GDP implicit price deflator",
     "note": "The economy-wide general price level, and the standard deflator for stating a cost "
             "index in real terms. Not a plant cost index and not matched to plant content: it is "
             "what you divide by to remove general inflation, nothing more."},
    {"index_code": "US_PIDEF_NRFI", "bea_series": "A008RD", "line": 9,
     "label": "US price deflator, nonresidential fixed investment",
     "note": "Structures plus equipment plus intellectual property. Closer to capital goods than "
             "the GDP deflator, but it carries the hedonic treatment of equipment and software, "
             "so it understates what a procurement team pays for steel and labour."},
    {"index_code": "US_PIDEF_STRUCT", "bea_series": "A009RD", "line": 10,
     "label": "US price deflator, nonresidential structures",
     "note": "The closest published match to a process plant's civil, structural and construction "
             "content, and the most window-stable: CEPCI against it is -1.1 to -1.4%/yr across "
             "every window from 26 to 63 years. It is still a US all-structures average, not a "
             "chemical plant, and using it as the deflator means a forward needs a view on US "
             "nonresidential construction prices rather than on general inflation."},
    {"index_code": "US_PIDEF_EQUIP", "bea_series": "Y033RD", "line": 11,
     "label": "US price deflator, equipment",
     "note": "Quality-adjusted (hedonic). The CEPCI outruns it by 2-3%/yr, which is a measurement "
             "convention rather than a procurement fact: do not read that gap as real equipment "
             "cost escalation. Registered so the comparison can be made, not recommended."},
]
BY_SERIES = {d["bea_series"]: d for d in DEFLATORS}


def fetch() -> int:
    """Download BEA's workbook and write the snapshot. The only step that touches the network."""
    from openpyxl import load_workbook

    print(f"GET {WORKBOOK}")
    req = urllib.request.Request(WORKBOOK, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=180) as r:
        blob = r.read()
    print(f"  {len(blob):,} bytes")

    wb = load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    if SHEET not in wb.sheetnames:
        print(f"ERROR: {SHEET} is not in the workbook. BEA changed its layout; fix this script.")
        return 4
    rows = [list(r) for r in wb[SHEET].iter_rows(values_only=True)]
    title = str(rows[0][0] or "")
    basis = str(rows[1][0] or "")
    published = next((str(r[0]) for r in rows[:8] if str(r[0] or "").startswith("Data published")), "")
    print(f"  {title.strip()}\n  {basis.strip()}\n  {published.strip()}")
    if "1.1.9" not in title or "2017=100" not in basis.replace(" ", ""):
        print("ERROR: the sheet is not Table 1.1.9 on a 2017=100 basis. Refusing.")
        return 4

    # The year header is the row whose cells past column C are four-digit years.
    hdr = next(i for i, r in enumerate(rows)
               if sum(str(x).strip().isdigit() and 1900 < int(str(x)) < 2100
                      for x in r[3:] if x is not None) > 20)
    years = [int(str(x)) for x in rows[hdr][3:] if x is not None and str(x).strip().isdigit()]
    print(f"  years {years[0]}-{years[-1]} ({len(years)})")

    out: list[list] = []
    for r in rows[hdr + 1:]:
        code = str(r[2] or "").strip()
        spec = BY_SERIES.get(code)
        if not spec:
            continue
        if int(str(r[0] or 0)) != spec["line"]:
            print(f"ERROR: {code} is on line {r[0]}, this script expects {spec['line']}. "
                  "BEA renumbered the table; check before trusting it.")
            return 4
        for y, v in zip(years, r[3:]):
            if v is None or str(v).strip() in ("", "...", "---"):
                continue
            out.append([code, spec["index_code"], y, f"{float(v):.3f}", published.strip()])
    missing = set(BY_SERIES) - {r[0] for r in out}
    if missing:
        print(f"ERROR: these series were not found in the sheet: {sorted(missing)}")
        return 4

    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    with SNAPSHOT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["bea_series", "index_code", "year", "value", "published"])
        w.writerows(sorted(out, key=lambda r: (r[1], r[2])))
    sha = hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest()
    print(f"\nwrote {SNAPSHOT} — {len(out)} observations, sha256 {sha[:12]}")
    print("Commit the snapshot. The load reads it, never the network.")
    return 0


def read_snapshot() -> tuple[list[dict], str]:
    if not SNAPSHOT.exists():
        print(f"ERROR: {SNAPSHOT} is missing. Run with --fetch first.")
        sys.exit(2)
    with SNAPSHOT.open() as f:
        rows = list(csv.DictReader(f))
    return rows, hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest()


def main(execute: bool) -> int:
    from app.core import cost_index as ci
    from app.core.db_backend import fuelref_connection

    rows, sha = read_snapshot()
    by_code: dict[str, list[dict]] = {}
    for r in rows:
        by_code.setdefault(r["index_code"], []).append(r)
    print(f"{SNAPSHOT.name} sha256 {sha[:12]}: {len(rows)} observations over {len(by_code)} series")
    unknown = set(by_code) - {d["index_code"] for d in DEFLATORS}
    if unknown:
        print(f"ERROR: the snapshot holds series this script does not define: {sorted(unknown)}")
        return 3

    conn = fuelref_connection(company_id="PLATFORM_ADMIN")   # curating GEX-held reference data
    try:
        registered = written = skipped = 0
        for spec in DEFLATORS:
            code = spec["index_code"]
            obs = by_code.get(code) or []
            if not obs:
                print(f"  {code}: not in the snapshot — skipped")
                continue
            ix = ci.index(conn, code)
            if ix is None:
                if execute:
                    conn.execute(
                        "INSERT INTO cost_index (index_code, label, publisher, licence, basis, "
                        "region, frequency, currency, source_url, note, proposed_by) "
                        "VALUES (?, ?, ?, ?, ?, ?, 'ANNUAL', NULL, ?, ?, ?)",
                        (code, spec["label"], PUBLISHER, LICENCE, BASIS, REGION, WORKBOOK,
                         f"{TABLE}, line {spec['line']} ({spec['bea_series']}). {spec['note']}",
                         ACTOR))
                registered += 1
                print(f"  {code}: {'registered' if execute else 'would register'} "
                      f"(ANNUAL, {REGION}, state proposed) — {spec['label']}")
                have: dict = {}
            else:
                if ix["frequency"] != "ANNUAL":
                    print(f"  ERROR: {code} is registered {ix['frequency']}, this is ANNUAL. "
                          "Refusing — fix the record, not this script.")
                    return 4
                have = ci.in_force(conn, code)
                print(f"  {code}: registered (state {ix['state']}), "
                      f"{len(have)} period(s) already recorded")

            for r in sorted(obs, key=lambda x: x["year"]):
                if r["year"] in have:
                    skipped += 1
                    continue
                if execute:
                    ci.record(conn, {
                        "index_code": code, "period": r["year"], "value": float(r["value"]),
                        "kind": "PUBLISHED",
                        "source": f"{TABLE}, line {spec['line']} ({r['bea_series']}); "
                                  f"snapshot {SNAPSHOT.name} sha256 {sha[:12]}. {r['published']}",
                    }, actor=ACTOR)
                written += 1

        print(f"\n{'registered' if execute else 'would register'} {registered} index row(s); "
              f"{'wrote' if execute else 'would write'} {written} observation(s), "
              f"left {skipped} already recorded")
        if execute:
            conn.commit()
            print("\nEvery index is `proposed`. Approving a cost index is not yet an action on the "
                  "staff console, and nothing gates on an index's state.")
            print("These series price NOTHING. Only the CEPCI reaches a TEA run. Whether a cost "
                  "index is fitted in real terms, and against which of these, is a person's "
                  "decision recorded as an approved `index_window_<CODE>` row.")
        else:
            print("\nDRY RUN — nothing written. Add --execute.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        sys.exit(fetch())
    sys.exit(main("--execute" in sys.argv))
