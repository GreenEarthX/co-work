"""Reproduce the CEPCI forward values in force: 2026 = 834.6 and 2030 = 914.8.

These two numbers are rows `cepci_forward_2026` and `cepci_forward_2030` in the GEX reference
registry, approved 20 November 2026. Their recorded provenance is a Gabillon two-factor
P-forward, Kalman ML on "CEPCI 1987-2024 (36 points, openpytea data/cepci_values.csv
(Manchester GCED CEPCI table) + GEX-supplied years)".

This script rebuilds that exact 36-point input from the two ORIGINAL sources -- not from the
GEX record, which has since restated 1987, 2003 and 2024 -- and calls the engine's own
calibration, so what is printed is the engine's arithmetic and not a re-implementation of it.

The series is deliberately NOT contiguous: 1987, then 1990-2024. openpytea's file starts at
1990 and 1987 was supplied separately because openpytea's own correlations reference it.
1 + 35 = 36, which is where "36 points" comes from. The engine discretises exactly over each
gap, so the 1988-89 hole is handled rather than interpolated.

Run with the PF ENGINE's interpreter and its package on the path -- the platform venv has no
pf_engine, and micro_service is the only interpreter this engine runs under:

    cd files/gex_pf_engine/backend
    PYTHONPATH=$PWD ../micro_service/bin/python \\
        ../../gex-platform-enhanced/docs/reference/justify_cepci_forward_in_force.py

Measured 5 December 2026: reproduces all six approved rows, worst difference 0.042 index
points, which is the rounding of the stored value to one decimal place.
"""
from __future__ import annotations

import csv
import pathlib
import sys

# ---------------------------------------------------------------- original inputs

# Source 1: openpytea's shipped data file, 1990-2024 inclusive.
#   "These CEPCI Values are based on the values published in:
#    https://www.training.itservices.manchester.ac.uk/public/gced/CEPCI.html
#    (accessed on 7 April 2026)"
OPENPYTEA_CSV = ("venv/lib/python3.14/site-packages/openpytea/data/cepci_values.csv")

# Source 2: tea_engine/cepci_extension.py GEX_SUPPLIED_CEPCI -- the years openpytea's file
# omits but its correlations reference. Same cited source.
GEX_SUPPLIED = {1987: 324.0}

# What the registry rows actually say, for the comparison at the end.
APPROVED = {2025: 816.8, 2026: 834.6, 2027: 853.3, 2028: 872.9, 2029: 893.4, 2030: 914.8}


def openpytea_series(platform_backend: pathlib.Path) -> dict[int, float]:
    path = platform_backend / OPENPYTEA_CSV
    if not path.exists():
        sys.exit(f"openpytea data file not found at {path}\n"
                 "Pass the platform backend directory as the first argument.")
    out: dict[int, float] = {}
    with path.open() as f:
        r = csv.reader(f)
        next(r)                                   # header carries the source citation
        for row in r:
            if row and row[0].strip():
                out[int(row[0])] = float(row[1])
    return out


def main() -> int:
    here = pathlib.Path(__file__).resolve()
    # docs/reference/<this file> -> the platform backend is two levels up.
    backend = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else here.parents[2] / "backend"

    series = dict(GEX_SUPPLIED)
    series.update(openpytea_series(backend))
    series = {y: v for y, v in sorted(series.items()) if y <= 2024}

    print(f"input series: {len(series)} points, {min(series)}-{max(series)}")
    gaps = [y for y in range(min(series), max(series) + 1) if y not in series]
    print(f"  missing years inside the window: {gaps or 'none'}")
    print(f"  1987 = {series[1987]}   2003 = {series[2003]}   2024 = {series[2024]}")
    print("  (the GEX record now carries 323.8, 401.7 and 800.3 for those three years)")

    from pf_engine.pricing.gabillon.history import history_forward, series_sha256
    years = sorted(series)
    values = [series[y] for y in years]
    print(f"  series_sha256 = {series_sha256(years, values)[:16]}")

    out = history_forward([{"year": y, "value": series[y]} for y in years],
                          horizon_years=6, index_name="CEPCI",
                          source="openpytea cepci_values.csv (Manchester GCED) + GEX 1987")
    cal = out["calibration"]
    print(f"\ncalibration: n={cal['observations']} "
          f"{cal['first_year']}-{cal['last_year']}  logL={cal['loglik']:.6f}")
    print(f"  engine: {cal['engine_version']}")
    se = cal["standard_errors"] or {}
    for k, v in cal["params"].items():
        s = se.get(k)
        bound = "  ON A BOUND" if k in (cal["parameters_on_a_bound"] or []) else ""
        print(f"    {k:9s} {v: .6f}" + (f"  +/- {s:.6f}" if isinstance(s, (int, float)) else
                                        "  +/- n/a") + bound)
    print(f"  filtered long-term level = {cal['filtered_long_term_level']:.1f}")
    print(f"  observed log growth = {cal['observed_log_growth_per_year']*100:.3f} %/yr")

    print(f"\n{'year':>6} {'expected':>10} {'p05':>9} {'p95':>9} | {'registry':>9} {'diff':>8}")
    worst = 0.0
    for row in out["forward"]:
        y = row["year"]
        reg = APPROVED.get(y)
        d = f"{row['expected'] - reg:+.2f}" if reg else "-"
        if reg:
            worst = max(worst, abs(row["expected"] - reg))
        print(f"{y:>6} {row['expected']:>10.4f} {row['p05']:>9.1f} {row['p95']:>9.1f} | "
              f"{reg if reg else '-':>9} {d:>8}")
    print(f"\nlargest difference against the approved rows: {worst:.4f} index points")
    print("2026 central 834.6 and 2030 central 914.8 are the `expected` column, rounded to 1 dp."
          if worst < 0.05 else
          "NOTE: this did NOT reproduce the approved rows -- see the diff column.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
