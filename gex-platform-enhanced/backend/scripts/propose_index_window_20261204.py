"""
Propose the CEPCI estimation window — and its TERMS — as reference rows (R4, 4 Dec 2026).
===================================================================================================
R4: "Do not fit on 1963-2025 nominal. Use 1990-2025 for production, or model REAL escalation
against the matching deflator and carry an inflation view separately. Then make the estimation
window itself an approved reference row, because it moves the answer by 8.5%."

Measured, the objection is right about the symptom and points at the wrong cure. On the recorded
CEPCI history the NOMINAL escalation moves a long way with the window; against a deflator most of
that movement is an inflation regime, not plant costs (measured 4 Dec, log growth per year):

    terms                                     1963-25   1980-25   1990-25   2000-25   spread
    nominal                                     3.40%     2.56%     2.37%     2.94%    1.02pp
    real vs GDP implicit price deflator        -0.02%    -0.11%     0.13%     0.61%    0.72pp
    real vs nonresidential fixed investment     1.17%     1.45%     1.69%     1.99%    0.82pp
    real vs nonresidential structures          -1.23%    -1.18%    -1.39%    -1.14%    0.25pp
    real vs equipment                           2.22%     2.56%     2.92%     3.01%    0.80pp

So shortening the window is the weakest of the three answers: it does not remove the sensitivity,
it just picks a different point on it. Deflating does remove most of it — and a real fit needs an
inflation view carried separately, which is a second decision, not a free one.

WHAT THIS SCRIPT DOES. For each candidate terms it fits the Gabillon model over four windows,
reads the identification mechanically (`index_calibration.identified`), recommends the longest
window whose three forward drivers are all estimated, records the recommended REAL fits as
SENSITIVITY calibrations, and PROPOSES one `index_window_*` row per terms carrying the whole scan.

It proposes FIVE mutually exclusive rows on purpose. Approving one is the decision; approving two
is a conflict, and `index_calibration.window_policy` refuses to answer rather than pick. The
nominal row's fit is already on record as the BASIS calibration of 3 Dec, so it is not re-recorded
(the same series at the same horizon is one calibration, not two).

It approves nothing. A person approves exactly one row on the GEX staff console.

    cd backend && set -a && source .env && set +a
    ./venv/bin/python scripts/propose_index_window_20261204.py [--execute]
"""
from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import cost_index as ci  # noqa: E402
from app.core import index_bounds as ib
from app.core import index_calibration as ical  # noqa: E402
from app.core import reference_registry as reg  # noqa: E402
from app.core.reference_catalog import (index_forward_key, index_window_key,
                                        terms_can_price, why_terms_cannot_price)  # noqa: E402
from app.services.engine_auth import engine_auth_headers  # noqa: E402

PF = os.getenv("PF_ENGINE_URL", os.getenv("GEX_ENGINE_URL", "http://localhost:8001"))
ACTOR = "INDEX_WINDOW_R4_20261204 (Claude, on JML's instruction of 4 Dec)"
CODE = "CEPCI"
WINDOWS = (1963, 1980, 1990, 2000)
DEFLATORS = ("US_GDPDEF", "US_PIDEF_NRFI", "US_PIDEF_STRUCT", "US_PIDEF_EQUIP")
LAST_KEY_YEAR = 2030
DRIVERS = ("kappa", "sigma_L", "mu_L")


def _real_series(index_pts: list[dict], defl: dict[int, float], base_year: int) -> list[dict]:
    """The index in constant `base_year` money: value_t * D_base / D_t.

    Based on the LAST year of the overlap so the real series ends on the nominal spot — a forward
    off it is then in today's money and directly comparable with the nominal one.
    """
    d_base = defl[base_year]
    return [{"year": p["year"], "value": p["value"] * d_base / defl[p["year"]]}
            for p in index_pts if p["year"] in defl]


def _fit(series: list[dict], horizon: int, name: str, source: str, headers: dict,
         bounds: list[dict] | None = None) -> dict:
    r = httpx.post(f"{PF}/pf/index/forward", headers=headers, timeout=300,
                   json={"index_name": name, "source": source,
                         "series": [{"year": p["year"], "value": p["value"]} for p in series],
                         "horizon_years": horizon,
                         # The admissible region (141). A window is chosen by comparing fits, so
                         # every fit in the comparison must run in the SAME region or the
                         # comparison is between two different models.
                         **({"bounds": bounds} if bounds else {})})
    r.raise_for_status()
    return r.json()


def _scan_line(first: int, answer: dict) -> dict:
    cal = answer["calibration"]
    ident = ical.identified({"params": cal["params"], "standard_errors": cal["standard_errors"],
                             "on_a_bound": cal["parameters_on_a_bound"]})
    e2030 = [f["expected"] for f in answer["forward"] if f["year"] == LAST_KEY_YEAR]
    return {"first": first, "n": cal["observations"],
            "growth": cal["observed_log_growth_per_year"], "loglik": cal["loglik"],
            "mu_L": cal["params"]["mu_L"], "se_mu_L": cal["standard_errors"].get("mu_L"),
            "on_bound": list(cal["parameters_on_a_bound"] or []),
            "unidentified": ident["drivers_unidentified"],
            "all_identified": ident["all_drivers_identified"],
            "e2030": e2030[0] if e2030 else None,
            "series_sha256": cal["series_sha256"], "answer": answer}


def _recommend(scan: list[dict]) -> tuple[int, str]:
    """The longest window whose three forward drivers are all estimated from the data.

    Longest, because a window is only shortened for a reason, and "every driver identified" is
    the one mechanical reason available. If none qualifies, the longest is recommended and the
    reason says so plainly rather than pretending a choice was made on evidence.
    """
    ok = [s for s in scan if s["all_identified"]]
    if ok:
        pick = min(ok, key=lambda s: s["first"])
        return pick["first"], (
            f"the longest window on which all of {', '.join(DRIVERS)} are estimated from the data")
    pick = min(scan, key=lambda s: s["first"])
    return pick["first"], (
        f"NO window identifies all of {', '.join(DRIVERS)} in these terms; the longest is "
        f"recommended on length alone, and the band around its forward rests on a driver the "
        f"optimiser left on a bound ({', '.join(pick['unidentified'])})")


def _table(scan: list[dict]) -> str:
    head = "window      n   realised   mu_L            log L     on bound            2030 E"
    rows = [head]
    for s in scan:
        se = f" +-{100 * s['se_mu_L']:.2f}" if isinstance(s["se_mu_L"], (int, float)) else ""
        e = f"{s['e2030']:.1f}" if s["e2030"] is not None else "-"
        rows.append(f"{s['first']}-2025 {s['n']:4d}   {100 * s['growth']:6.2f}%   "
                    f"{100 * s['mu_L']:6.2f}%{se:8s}  {s['loglik']:8.2f}  "
                    f"{(', '.join(s['on_bound']) or 'none'):18s}  {e}")
    return "\n".join(rows)


def main(execute: bool) -> int:
    headers = engine_auth_headers()
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")   # curating GEX-held reference data
    try:
        nominal = ci.annual_series(conn, CODE)
        if not nominal:
            print(f"ERROR: no {CODE} observations on record. Run "
                  f"scripts/load_cost_index_observations_20261203.py --execute first.")
            return 2
        last_year = nominal[-1]["year"]
        horizon = LAST_KEY_YEAR - last_year
        keys = [index_forward_key(CODE, y) for y in range(last_year + 1, LAST_KEY_YEAR + 1)]
        print(f"{CODE}: {len(nominal)} observations {nominal[0]['year']}-{last_year}; "
              f"horizon {horizon} yr -> {LAST_KEY_YEAR}")

        candidates: list[dict] = [{"terms": "NOMINAL", "deflator": None, "series": nominal,
                                   "label": CODE}]
        for d in DEFLATORS:
            pts = ci.annual_series(conn, d)
            if not pts:
                print(f"ERROR: deflator {d} is not on record. Run "
                      f"scripts/load_bea_deflators_20261204.py --execute first.")
                return 2
            defl = {p["year"]: p["value"] for p in pts}
            real = _real_series(nominal, defl, last_year)
            if len(real) != len(nominal):
                missing = sorted({p["year"] for p in nominal} - set(defl))
                print(f"  {d}: SKIPPED — it does not cover {missing[:5]}{'...' if len(missing) > 5 else ''}; "
                      f"a real fit needs both series in every year of the window.")
                continue
            candidates.append({"terms": "REAL", "deflator": d, "series": real,
                               "label": f"{CODE}_real_{d}",
                               "deflator_sha256": ci.series_sha256(
                                   [{"year": p["year"], "value": defl[p["year"]]} for p in nominal])})

        bounds, bounds_basis, bpol = ib.bounds_for_engine(conn, "GABILLON2F")
        print(f"admissible region: {bounds_basis}"
              + (f" — {bpol.get('message')}" if bpol.get("message") else ""))
        proposed = 0
        for c in candidates:
            key = index_window_key(CODE, c["deflator"])
            terms_words = (f"REAL, deflated by {c['deflator']} and rebased to {last_year}"
                           if c["deflator"] else "NOMINAL")
            print(f"\n=== {key} — {terms_words} ===")
            scan = []
            for first in WINDOWS:
                series = [p for p in c["series"] if p["year"] >= first]
                if len(series) < reg.MIN_CALIBRATION_POINTS:
                    continue
                answer = _fit(series, horizon, c["label"],
                              f"GEX cost index record ({CODE}"
                              + (f" / {c['deflator']}" if c["deflator"] else "") + ")", headers,
                              bounds=bounds)
                line = _scan_line(first, answer)
                # The engine hashes what it actually fitted. If our derived series hashes to
                # something else, we are not looking at the fit we think we are.
                local = ci.series_sha256(series)
                if local != line["series_sha256"]:
                    print(f"  REFUSED: the engine fitted a series hashing {line['series_sha256'][:12]} "
                          f"but the series sent hashes {local[:12]}. Not recorded.")
                    return 3
                scan.append(line)
            print(_table(scan))
            first, why = _recommend(scan)
            print(f"  recommended: {first}-{last_year} — {why}")

            cal_id = None
            chosen = next(s for s in scan if s["first"] == first)
            existing = ical.find_by_input(conn, CODE, chosen["series_sha256"], horizon)
            if existing and c["deflator"]:
                cal_id = existing["calibration_id"]
                print(f"  calibration already on record: {cal_id} "
                      f"({existing['standing']}, {existing['terms']})")
            elif execute and c["deflator"]:
                cal_id = ical.record(
                    conn, index_code=CODE, response=chosen["answer"],
                    window_first=str(first), window_last=str(last_year),
                    produced_keys=keys, horizon_years=horizon,
                    last_observed=chosen["answer"]["calibration"].get("last_observation")
                                  or c["series"][-1]["value"],
                    actor=ACTOR, standing="SENSITIVITY", terms="REAL",
                    bounds_basis=bounds_basis,
                    deflator_code=c["deflator"], deflator_sha256=c["deflator_sha256"],
                    note=(f"R4: {CODE} in real terms, deflated by {c['deflator']} and rebased to "
                          f"{last_year}. SENSITIVITY — it informs the choice of terms and window; "
                          f"nothing is proposed from it unless {key} is the row a person "
                          f"approves."),
                )["calibration_id"]
                print(f"  calibration recorded: {cal_id} (SENSITIVITY, REAL)")
            if c["deflator"] is None:
                print("  calibration NOT re-recorded: the nominal full-history fit is already on "
                      "record as the BASIS run of 3 Dec (same series, same horizon, one "
                      "calibration).")

            cited = f"{ical.cite(cal_id)} " if cal_id else ""
            source = (
                f"{cited}Estimation window for the {CODE} Gabillon calibration, in {terms_words} "
                f"terms. Measured 4 Dec 2026 on the recorded series, log growth per year and the "
                f"2030 expectation by window: "
                + "; ".join(
                    f"{s['first']}-{last_year} n={s['n']} realised {100 * s['growth']:.2f}%/yr, "
                    f"mu_L {100 * s['mu_L']:.2f}%/yr, 2030 E {s['e2030']:.1f}"
                    f"{'' if s['all_identified'] else ', ' + ' and '.join(s['unidentified']) + ' on a bound'}"
                    for s in scan)
                + f". Recommended {first}: {why}. The window always runs to the last observation "
                f"on record ({last_year}); only its first year is a choice. A Gabillon fit takes "
                f"no window parameter — the window IS which points are sent — which is why it "
                f"cannot be read off the engine and has to be decided here.")
            note = (
                f"ONE of {len(candidates)} mutually exclusive rows: approving this one chooses both "
                f"the terms and the window. Two approved at once is a conflict, and "
                f"index_calibration.window_policy refuses to answer rather than choose. "
                + ("A REAL fit prices in constant money, so whoever uses it must carry an "
                   "inflation view separately — the forward it produces is not a nominal index "
                   "and must not be fed to a TEA run as one. " if c["deflator"] else
                   "NOMINAL is what every current TEA run already uses: the forward is directly "
                   "comparable with a published CEPCI level, and no inflation view is needed. ")
                + f"This row GATES: index_calibration.require_window refuses unless exactly one "
                f"is approved, and the forward cannot be proposed until it is. Deflators are US series (BEA NIPA table 1.1.9); the CEPCI is a US "
                f"index, so the match is in the right currency area but is not exact — the index "
                f"is a plant-cost composite and no published deflator is its mirror.")
            # 8 Dec 2026: a REAL window is a STUDY, and the calibration above is where a study
            # belongs. It is no longer proposed as a reference row -- three of these were
            # approved on 4 Dec and deadlocked the production gate. reference_registry refuses
            # it now, so this is not the enforcement; it is this script saying so clearly
            # instead of printing a proposal it knows will be refused.
            if not terms_can_price(c["terms"]):
                print(f"  {key}: NOT PROPOSED — {why_terms_cannot_price(c['terms'], c['deflator'])}")
                if cal_id:
                    print(f"    the study is on record as calibration {cal_id} (SENSITIVITY).")
                continue

            proposal = {"parameter_key": key, "pathway": "ANY", "region": "ANY",
                        "value_low": float(min(s["first"] for s in scan)),
                        "value_base": float(first),
                        "value_high": float(max(s["first"] for s in scan)), "unit": "-",
                        "source_class": "gex_assumption", "source_name": source,
                        "retrieved_at": date.today().isoformat(),
                        "valid_from": date.today().isoformat(), "note": note}
            reg.validate_proposal(proposal)
            print(f"  {key}: window {proposal['value_base']:.0f} "
                  f"(examined {proposal['value_low']:.0f}..{proposal['value_high']:.0f})")
            if execute:
                exists = conn.execute(
                    "SELECT ref_id FROM reference_parameter WHERE parameter_key = ? AND state = "
                    "'proposed' AND proposed_by = ?", (key, ACTOR)).fetchone()
                if exists:
                    print(f"    already proposed: {exists['ref_id']}")
                    continue
                print(f"    proposed {reg.propose(conn, proposal, actor=ACTOR)['ref_id']}")
                proposed += 1

        if execute:
            conn.commit()
            policy = ical.window_policy(conn, CODE)
            print(f"\nProposed {proposed} window row(s). Policy for {CODE} is now "
                  f"{policy['state']}: {policy.get('message', '')}")
            print("A PERSON approves exactly ONE of them on the GEX staff console. No script "
                  "approves, and no script rejects the others.")
        else:
            print("\nDRY RUN — nothing written. Add --execute.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main("--execute" in sys.argv))
