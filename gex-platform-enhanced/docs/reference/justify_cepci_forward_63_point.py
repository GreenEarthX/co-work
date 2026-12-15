"""Reproduce the 63-point CEPCI forward: 2026 = 837.3 and 2030 = 964.7.

The companion of justify_cepci_forward_in_force.py, which reproduces the forward CURRENTLY
approved (a 36-point fit on 1987-2024 from openpytea's shipped data). This one reproduces the
forward PROPOSED under the 1963-2025 window: rows `index_forward_CEPCI_2026..2030`, which are
in state `proposed` and therefore price nothing yet.

Same method: rebuild the input from its authoritative source, then call the engine's own
calibration, so what is printed is the engine's arithmetic and not a re-implementation.

The input here is the GEX record -- `backend/data/reference/cepci_annual.csv`, read through
`cost_index_observation` in production. 63 contiguous annual levels, 1963-2025, of which:
  * 62 are PUBLISHED, including the three levels this record restates against openpytea's
    rounding (1987 323.8, 2003 401.7, 2024 800.3);
  * one, 2025 = 813.1, is DERIVED -- the publisher reported +1.6 % on 2024 but printed no
    level. It reaches a run only because a named person approved its acceptance on 4 Dec 2026.
    It is the anchor of this forward, which is worth saying out loud.

Unlike the 36-point window this one has NO gaps and the fit has a recorded calibration, so the
script also checks `series_sha256` against what `index_calibration` stored. A matching hash is
the proof that this is the same input, which naming a first and last year cannot give: a
restated level inside the window moves the fit while leaving both years identical.

Run with the PF ENGINE's interpreter and its package on the path:

    cd files/gex_pf_engine/backend
    PYTHONPATH=$PWD ../micro_service/bin/python \
        ../../gex-platform-enhanced/docs/reference/justify_cepci_forward_63_point.py

Measured 5 December 2026: reproduces all five proposed rows, worst difference 0.049 index
points, which is the rounding of the stored value to one decimal place.
"""
from __future__ import annotations

import csv
import pathlib
import sys

RECORD = "data/reference/cepci_annual.csv"

# The five rows this is meant to reproduce, read from reference_parameter on 5 Dec 2026.
# All `proposed`: nothing reads them. The forward in force is the 36-point one.
PROPOSED = {2026: (778.2, 837.3, 899.2), 2027: (765.0, 866.9, 976.9),
            2028: (762.2, 898.3, 1048.7), 2029: (764.7, 930.9, 1118.1),
            2030: (770.5, 964.7, 1187.1)}

# index_calibration, the BASIS row for CEPCI. The hash is the load-bearing field.
RECORDED = {"series_sha256": "cbf025bf616ce454", "observations": 63,
            "loglik": 103.92754028761134,
            "params": {"kappa": 1.9197648552034037, "sigma_S": 0.002,
                       "sigma_L": 0.06271555902357771, "rho": -0.3010960551722207,
                       "mu_L": 0.03566797197172542},
            "on_a_bound": ["sigma_S"]}


def read_record(backend: pathlib.Path) -> dict[int, tuple[float, str]]:
    path = backend / RECORD
    if not path.exists():
        sys.exit(f"the CEPCI record is not at {path}\n"
                 "Pass the platform backend directory as the first argument.")
    out: dict[int, tuple[float, str]] = {}
    with path.open() as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            c = next(csv.reader([line]))
            if c[0].strip() == "year":
                continue
            out[int(c[0])] = (float(c[1]), c[2])
    return out


def main() -> int:
    here = pathlib.Path(__file__).resolve()
    backend = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else here.parents[2] / "backend"
    rec = read_record(backend)
    years = sorted(rec)
    values = [rec[y][0] for y in years]

    kinds: dict[str, int] = {}
    for y in years:
        kinds[rec[y][1]] = kinds.get(rec[y][1], 0) + 1
    gaps = [y for y in range(years[0], years[-1] + 1) if y not in rec]
    print(f"input series: {len(years)} points, {years[0]}-{years[-1]}, kinds {kinds}")
    print(f"  missing years inside the window: {gaps or 'none'}")
    for y in (1987, 2003, 2024, 2025):
        print(f"  {y} = {rec[y][0]}  {rec[y][1]}")
    print("  (openpytea ships 324.0, 402.0 and 800.0 for the first three, and nothing for 2025)")

    from pf_engine.pricing.gabillon.history import history_forward, series_sha256
    got_hash = series_sha256(years, values)
    ok_hash = got_hash.startswith(RECORDED["series_sha256"])
    print(f"\n  series_sha256 = {got_hash[:16]}  "
          f"{'MATCHES' if ok_hash else 'DOES NOT MATCH'} the recorded calibration "
          f"({RECORDED['series_sha256']})")
    if not ok_hash:
        print("  -> the input differs from what was fitted; everything below is a different fit")

    out = history_forward([{"year": y, "value": rec[y][0]} for y in years],
                          horizon_years=5, index_name="CEPCI",
                          source=f"GEX record {RECORD} (63 rows, 1963-2025)")
    cal = out["calibration"]
    dll = cal["loglik"] - RECORDED["loglik"]
    print(f"\ncalibration: n={cal['observations']} {cal['first_year']}-{cal['last_year']}  "
          f"logL={cal['loglik']:.9f}  (recorded {RECORDED['loglik']:.9f}, diff {dll:+.2e})")
    print(f"  engine: {cal['engine_version']}")
    se = cal["standard_errors"] or {}
    bound = cal["parameters_on_a_bound"] or []
    for k, v in cal["params"].items():
        s = se.get(k)
        ref = RECORDED["params"].get(k)
        mark = "  ON A BOUND" if k in bound else ""
        delta = f"  vs recorded {ref:+.6f} ({v - ref:+.2e})" if ref is not None else ""
        t = f"  t={v / s:6.2f}" if isinstance(s, (int, float)) and s else "  t=   n/a"
        print(f"    {k:9s} {v: .6f}" +
              (f"  +/- {s:.6f}" if isinstance(s, (int, float)) else "  +/- n/a") +
              t + mark + delta)
    print(f"  on a bound: {bound or 'none'}  (recorded {RECORDED['on_a_bound']})")
    print(f"  filtered long-term level = {cal['filtered_long_term_level']:.1f} "
          f"against a last observation of {values[-1]}")
    print(f"  observed log growth = {cal['observed_log_growth_per_year']*100:.3f} %/yr")

    print(f"\n{'year':>6} {'p05':>9} {'expected':>10} {'p95':>9} | "
          f"{'proposed low/central/high':>27} {'worst diff':>11}")
    worst = 0.0
    for row in out["forward"]:
        y = row["year"]
        p = PROPOSED.get(y)
        if p:
            d = max(abs(row["p05"] - p[0]), abs(row["expected"] - p[1]),
                    abs(row["p95"] - p[2]))
            worst = max(worst, d)
            cmp_, dd = f"{p[0]} / {p[1]} / {p[2]}", f"{d:+.3f}"
        else:
            cmp_, dd = "-", "-"
        print(f"{y:>6} {row['p05']:>9.1f} {row['expected']:>10.4f} {row['p95']:>9.1f} | "
              f"{cmp_:>27} {dd:>11}")

    print(f"\nlargest difference against the proposed rows: {worst:.4f} index points")
    print("2026 central 837.3 and 2030 central 964.7 are the `expected` column, rounded to 1 dp."
          if worst < 0.06 else
          "NOTE: this did NOT reproduce the proposed rows -- see the diff column.")
    print("\nThese five rows are PROPOSED. A TEA run today still uses the 36-point forward "
          "(cepci_forward_*);\nsee justify_cepci_forward_in_force.py.")
    return 0 if (ok_hash and worst < 0.06) else 1


if __name__ == "__main__":
    sys.exit(main())
