"""
Re-propose the Gabillon CEPCI forward on the full published history (JML, 3 Dec 2026).  [R5]
===================================================================================================
Supersedes `propose_cepci_forward_20261120.py`. Two things were wrong with the approved rows:

  1. they were calibrated WITHOUT the 2025 observation, so the last point the model saw was 2024;
  2. the fit was not identified. On 1990-2024 the optimiser put kappa AND rho on their bounds with
     null standard errors, and the filtered long-term level came out at 1660 against a spot of 800
     -- the model believed the index would roughly double, which is what drove the forward.

JML supplied 63 annual observations (1963-2025) on 3 Dec 2026; they live in
`data/reference/cepci_annual.csv` and are read here through `app.core.cepci_history`.

WHY THE WINDOW IS THE WHOLE HISTORY. Every window leaves at least one parameter on a bound, so the
choice is which ones. Measured 3 Dec on the supplied series:

    window      n   kappa          sigma_L        mu_L           on bound     latent vs spot  2030 E
    1963-2025  63   1.92 +-0.71    0.063 +-0.011  3.57% +-0.80   sigma_S      822 vs 813       964.7
    1980-2025  46   1.46 +-2.08    0.052 +-0.015  2.35% +-0.81   rho          825 vs 813       912.8
    1990-2025  36   0.20 +-0.18    ON BOUND       2.77% +-0.55   sigma_L      918 vs 813       922.7
    2000-2025  26   0.18 +-0.26    ON BOUND       2.84% +-1.00   sigma_L, rho  943 vs 813      931.8

On the full history the three parameters that generate the forward -- kappa, sigma_L, mu_L -- are
all identified, and the filtered long-term level sits on the spot. sigma_S pinned at its floor (and
rho's useless standard error with it) is structural, not a failure: annual observations carry no
sub-annual information, so the short factor cannot be separated from the long one. Every shorter
window instead pins sigma_L at zero and leaves kappa unidentified, so its band is not a real band.

The cost of the long window is that mu_L (3.57%/yr) carries the 1973-81 shock, where the index ran
at 9.5%/yr. The 1990-2025 fit is quoted on every proposal as the stated sensitivity so that the
person approving sees both numbers. The window is a judgement, and it is theirs, not this script's.

It PROPOSES only. No script approves -- a person approves each row on the GEX staff console, and a
published CEPCI value always wins over a forward for its year (core/tea_escalation.py).

    cd backend && set -a && source .env && set +a
    ./venv/bin/python scripts/propose_cepci_forward_20261203.py [--execute]
"""
from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import cepci_history as hist  # noqa: E402
from app.core import reference_registry as reg  # noqa: E402
from app.services.engine_auth import engine_auth_headers  # noqa: E402

PF = os.getenv("PF_ENGINE_URL", os.getenv("GEX_ENGINE_URL", "http://localhost:8001"))
PROPOSER = "CEPCI_FORWARD_GABILLON_20261203 (Claude, on JML's instruction of 3 Dec)"
WINDOW_FIRST_YEAR = 1963      # the whole supplied history -- see the module docstring
SENSITIVITY_FIRST_YEAR = 1990  # quoted on every proposal, not proposed
LAST_KEY_YEAR = 2030


def _calibrate(first_year: int, horizon: int, headers: dict) -> dict:
    series = hist.series(first_year=first_year)
    r = httpx.post(f"{PF}/pf/index/forward", headers=headers, timeout=180,
                   json={"index_name": hist.INDEX_CODE,
                         "source": f"{hist.PUBLISHER}; {hist.read()['source_file']}",
                         "series": series, "horizon_years": horizon})
    r.raise_for_status()
    return r.json()


def _basis(h: dict, cal: dict, sens: dict) -> str:
    p, se = cal["params"], (cal.get("standard_errors") or {})
    onb = cal.get("parameters_on_a_bound") or []

    def q(k: str, dp: int = 3) -> str:
        s = se.get(k)
        tail = " ON BOUND" if k in onb else (f" +-{s:.{dp}f}" if isinstance(s, (int, float)) else "")
        return f"{k} {p[k]:.{dp}f}{tail}"

    sp = sens["calibration"]["params"]
    return (
        f"Gabillon two-factor P-forward (PF engine, pricing/gabillon/history.py), Kalman ML with exact "
        f"Van Loan discretisation, on the CEPCI annual history {cal['first_year']}-{cal['last_year']} "
        f"({cal['observations']} observations; {h['source_file']} sha256 {h['sha256'][:12]}, basis "
        f"{h['basis']}). Realised {100 * cal['observed_log_growth_per_year']:.2f}%/yr. "
        f"{q('kappa')}, {q('sigma_S')}, {q('sigma_L')}, {q('rho')}, {q('mu_L', 4)}. "
        f"Filtered long-term level {cal['filtered_long_term_level']:.0f} against a last observation of "
        f"{hist.series(first_year=cal['last_year'])[0]['value']:.1f}. lambda_S fixed 0 (a cost index is "
        f"not traded, so it carries no market price of risk). "
        f"STATED SENSITIVITY, not proposed: the same model on {SENSITIVITY_FIRST_YEAR}-"
        f"{sens['calibration']['last_year']} gives mu_L {sp['mu_L']:.4f}/yr and 2030 E "
        f"{[f['expected'] for f in sens['forward'] if f['year'] == LAST_KEY_YEAR][0]:.1f}; it is quoted "
        f"because the long window's mu_L carries the 1973-81 shock, and rejected as the basis because it "
        f"leaves sigma_L on a bound and kappa unidentified."
    )


def main(execute: bool) -> int:
    headers = engine_auth_headers()
    h = hist.read()
    horizon = LAST_KEY_YEAR - h["last_year"]
    if horizon < 1:
        print(f"nothing to propose: the history already reaches {h['last_year']}")
        return 0

    print(f"CEPCI history: {h['observations']} observations {h['first_year']}-{h['last_year']} "
          f"({h['source_file']}, sha256 {h['sha256'][:12]})")
    if h["derived_years"]:
        print(f"  NOTE: {h['derived_years']} are DERIVED, not published levels. The calibration's last "
              f"observation is one of them -- confirm it with the publisher before approving.")
    print(f"  calibrating {WINDOW_FIRST_YEAR}-{h['last_year']}, horizon {horizon} yr "
          f"-> {h['last_year'] + 1}..{LAST_KEY_YEAR}")

    f = _calibrate(WINDOW_FIRST_YEAR, horizon, headers)
    sens = _calibrate(SENSITIVITY_FIRST_YEAR, horizon, headers)
    cal = f["calibration"]
    basis = _basis(h, cal, sens)
    print(f"\n{basis}\n")

    derived = ", ".join(str(y) for y in h["derived_years"]) or "none"
    note = ("A MODEL forward, not a published index: E_P[CEPCI] with a 90% band. Replaced by the "
            "published value for its year as soon as one exists, automatically "
            "(core/tea_escalation.py). lambda_S fixed 0 (a cost index has no market price of risk). "
            f"Supersedes the rows proposed on 20 Nov 2026, which were calibrated on 1990-2024 -- "
            f"without the {h['last_year']} observation and on a fit whose kappa and rho both sat on "
            f"their bounds with null standard errors and whose filtered long-term level was 1660 "
            f"against a spot of 800. Observations carrying a DERIVED level: {derived}.")

    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")   # curating GEX-held reference data
    try:
        for row in f["forward"]:
            key = f"cepci_forward_{row['year']}"
            proposal = {"parameter_key": key, "pathway": "ANY", "region": "ANY",
                        "value_low": round(row["p05"], 1), "value_base": round(row["expected"], 1),
                        "value_high": round(row["p95"], 1), "unit": "-",
                        "source_class": "gex_assumption", "source_name": basis,
                        "retrieved_at": date.today().isoformat(),
                        "valid_from": date.today().isoformat(), "note": note}
            reg.validate_proposal(proposal)
            print(f"  {key}: {proposal['value_low']} / {proposal['value_base']} / {proposal['value_high']}")
            if execute:
                exists = conn.execute(
                    "SELECT ref_id FROM reference_parameter WHERE parameter_key = ? AND state = "
                    "'proposed' AND proposed_by = ?", (key, PROPOSER)).fetchone()
                if exists:
                    print(f"    already proposed: {exists['ref_id']}")
                    continue
                print(f"    proposed {reg.propose(conn, proposal, actor=PROPOSER)['ref_id']}")
        if execute:
            conn.commit()
            print("\nProposed. A PERSON approves each row on the GEX staff console "
                  "(Reference values awaiting approval). No script approves.")
        else:
            print("\nDRY RUN -- nothing written. Add --execute.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main("--execute" in sys.argv))
