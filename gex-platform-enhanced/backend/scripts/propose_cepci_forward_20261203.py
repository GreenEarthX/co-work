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
window instead pins sigma_L at zero, and its kappa comes back with a standard error nearly as
large as itself (1990-2025: 0.20 +-0.18, t = 1.1). Be exact about the difference: sigma_L on a bound
is not estimated at all, which is why a band resting on it is not a band; kappa there IS estimated,
imprecisely. Do not state the weaker objection as the stronger one.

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
from app.core import index_bounds as ib  # noqa: E402
from app.core import index_calibration as ical  # noqa: E402
from app.core.reference_catalog import index_forward_key  # noqa: E402
from app.services.engine_auth import engine_auth_headers  # noqa: E402

PF = os.getenv("PF_ENGINE_URL", os.getenv("GEX_ENGINE_URL", "http://localhost:8001"))
PROPOSER = "CEPCI_FORWARD_GABILLON_20261203 (Claude, on JML's instruction of 3 Dec)"
# The window is NOT a constant here any more (R4, 4 Dec 2026): it is read from the approved
# `index_window_CEPCI` reference row. The value below is only what this script measured and
# recommended on 3 Dec, kept so the docstring's table can be read against it.
RECOMMENDED_FIRST_YEAR = 1963
SENSITIVITY_FIRST_YEAR = 1990  # quoted on every proposal, not proposed
LAST_KEY_YEAR = 2030


def _calibrate(first_year: int, horizon: int, headers: dict, envelope: bool = False,
               bounds: list[dict] | None = None) -> dict:
    series = hist.series(first_year=first_year)
    r = httpx.post(f"{PF}/pf/index/forward", headers=headers, timeout=300,
                   json={"index_name": hist.INDEX_CODE,
                         "source": f"{hist.PUBLISHER}; {hist.read()['source_file']}",
                         "series": series, "horizon_years": horizon,
                         # The band that goes in the registry is the one widened for the
                         # uncertainty in the FITTED PARAMETERS (6 Dec 2026). `p_forward`'s band
                         # is conditional on the five parameters being exact, and
                         # `funding.index_exposure` prices construction AT its 95th percentile --
                         # so proposing the conditional band understates capital exposure by
                         # about 11% at 2030. Costs ~70 s; this script runs once.
                         "parameter_envelope": envelope,
                         # The admissible region (141). Both edges of the envelope sit on bounds
                         # on this series, so the band this script proposes is as wide as the
                         # bounds let it be. Sending the approved set is what makes the proposed
                         # value_high a figure a person chose rather than a constant in a source
                         # file. Omitted where none is approved, and the run records that.
                         **({"bounds": bounds} if bounds else {})})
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
        f"pins sigma_L on its bound, so the band around its forward does not rest on an estimated "
        f"volatility (its kappa, {sp['kappa']:.2f} +-{sens['calibration']['standard_errors']['kappa']:.2f}, "
        f"is estimated with a standard error nearly as large as itself)."
    )


def _window_from_policy() -> tuple[int, str]:
    """The approved estimation window, or a refusal (R4, 4 Dec 2026).

    This script used to carry the window as a constant, which is exactly R4's objection: the
    window moves the 2030 forward by about 8.5% and nothing recorded who chose it. It is now an
    approved reference row, and a script that cannot find one does not fit anything.
    """
    from app.core import index_calibration as _ical
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")
    try:
        policy = _ical.window_policy(conn, hist.INDEX_CODE)
    finally:
        conn.close()
    if policy["state"] != "APPROVED":
        raise SystemExit(
            f"REFUSED: the {hist.INDEX_CODE} estimation window is {policy['state']}. "
            f"{policy.get('message', '')}\n"
            f"Propose the candidates with scripts/propose_index_window_20261204.py, then a person "
            f"approves ONE on the GEX staff console. This script does not choose a window.")
    w = policy["window"]
    # ONE declaration of which terms can price: reference_catalog.PRICING_TERMS. This used to be
    # a literal `!= "NOMINAL"` here, which made it the only statement of the rule in the tree --
    # and the registry, which decides what may be approved, did not know it. Three REAL windows
    # were approved and this script was the first thing to notice.
    from app.core.reference_catalog import terms_can_price, why_terms_cannot_price
    if not terms_can_price(w["terms"]):
        raise SystemExit(
            f"REFUSED: the approved window is {w['parameter_key']} — "
            f"{why_terms_cannot_price(w['terms'], w.get('deflator_code'))}")
    return int(w["window_first"]), w["parameter_key"]


def _bounds_from_policy() -> tuple[list[dict] | None, str, dict]:
    """The approved admissible region, or the engine's own (141).

    Unlike the window this does NOT refuse: the engine has a working default, every calibration
    on record was made under it, and a script that stopped the day these rows existed would stop
    before anybody could approve one. What it does instead is record which region applied, so a
    forward proposed under the engine's defaults says so on its own calibration row.
    """
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")
    try:
        return ib.bounds_for_engine(conn, "GABILLON2F")
    finally:
        conn.close()


def main(execute: bool) -> int:
    headers = engine_auth_headers()
    window_first, window_key = _window_from_policy()
    h = hist.read()
    horizon = LAST_KEY_YEAR - h["last_year"]
    if horizon < 1:
        print(f"nothing to propose: the history already reaches {h['last_year']}")
        return 0
    print(f"estimation window {window_first}-{h['last_year']}, from the approved {window_key}")

    print(f"CEPCI history: {h['observations']} observations {h['first_year']}-{h['last_year']} "
          f"({h['source_file']}, sha256 {h['sha256'][:12]})")
    if h["derived_years"]:
        print(f"  NOTE: {h['derived_years']} are DERIVED, not published levels. The calibration's last "
              f"observation is one of them -- confirm it with the publisher before approving.")
    print(f"  calibrating {window_first}-{h['last_year']}, horizon {horizon} yr "
          f"-> {h['last_year'] + 1}..{LAST_KEY_YEAR}")

    bounds, bounds_basis, bpol = _bounds_from_policy()
    print(f"admissible region: {bounds_basis}"
          + (f" — {bpol.get('message')}" if bpol.get("message") else ""))
    f = _calibrate(window_first, horizon, headers, envelope=True, bounds=bounds)
    sens = _calibrate(SENSITIVITY_FIRST_YEAR, horizon, headers, bounds=bounds)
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
            f"against a spot of 800. Observations carrying a DERIVED level: {derived}. "
            "BAND: the low and high values are the PARAMETER ENVELOPE, not the band conditional "
            "on the fitted parameters -- the widest 90% interval the parameter vectors inside the "
            "95% profile-likelihood region admit. It is deliberately conservative and is NOT a 95% "
            "predictive interval. On this series the edges hold kappa, rho and mu_L at their "
            "declared bounds, so the width is set by those declared bounds and not by the series; "
            "tightening them would narrow this band and is a judgement, not a correction.")

    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")   # curating GEX-held reference data
    try:
        # R6 (4 Dec 2026): the calibration is recorded BEFORE the rows it produces, so every
        # proposal can cite the exact run — window, n, log-likelihood, each parameter with its
        # standard error, which sat on a bound, and the sha256 of the series actually fitted.
        # The rejected window is recorded too, marked SENSITIVITY: the window is the decision,
        # so the alternative that was considered is evidence, not a footnote.
        keys = [index_forward_key(hist.INDEX_CODE, r["year"]) for r in f["forward"]]
        last_value = hist.series(first_year=h["last_year"])[0]["value"]
        cal_id = None
        if execute:
            cal_id = ical.record(
                conn, index_code=hist.INDEX_CODE, response=f,
                window_first=str(window_first), window_last=str(cal["last_year"]),
                produced_keys=keys, horizon_years=horizon, last_observed=last_value,
                actor=PROPOSER, standing="BASIS", band_basis="PARAMETER_ENVELOPE",
                bounds_basis=bounds_basis,
                note=("The basis of the proposed rows. The window is the whole supplied history: "
                      "every shorter window leaves at least one forward driver on a bound. The "
                      "rows carry the PARAMETER ENVELOPE as their band, recorded beside this fit "
                      "in forward_envelope."),
            )["calibration_id"]
            ical.record(
                conn, index_code=hist.INDEX_CODE, response=sens,
                window_first=str(SENSITIVITY_FIRST_YEAR),
                window_last=str(sens["calibration"]["last_year"]),
                produced_keys=keys, horizon_years=horizon, last_observed=last_value,
                actor=PROPOSER, standing="SENSITIVITY", bounds_basis=bounds_basis,
                note=("Quoted on every proposed row, never proposed from: it leaves sigma_L on a "
                      "bound -- so the band around its forward does not rest on an estimated "
                      "volatility. Its kappa is estimated imprecisely, not unidentified."),
            )
            print(f"  calibration recorded: {cal_id} (BASIS) + the {SENSITIVITY_FIRST_YEAR} "
                  f"window (SENSITIVITY)")
        cited = f"{ical.cite(cal_id)} " if cal_id else ""
        # The rows carry the PARAMETER ENVELOPE as their band, and `value_base` stays the point
        # estimate. `env_row` is keyed by year so the two tables cannot be silently misaligned.
        env = f.get("forward_parameter_envelope")
        if not env:
            raise SystemExit("REFUSED: the engine returned no parameter envelope. Proposing the "
                             "conditional band would understate the capital exposure that "
                             "funding.index_exposure takes from value_high.")
        env_row = {r["year"]: r for r in env["forward"]}
        print(f"  band: PARAMETER ENVELOPE ({env['region']}); edges hold "
              f"{', '.join(env['edges_on_declared_bounds']) or 'no parameter'} at a declared bound")
        for row in f["forward"]:
            # R1 (3 Dec 2026): the key names its index. The DEPRECATED `cepci_forward_<year>`
            # is read as a fallback (routes_tea.approved_index_forward) so rows approved under it
            # keep working, but nothing new is proposed under it.
            key = index_forward_key(hist.INDEX_CODE, row["year"])
            e = env_row[row["year"]]
            proposal = {"parameter_key": key, "pathway": "ANY", "region": "ANY",
                        "value_low": round(e["p05_envelope"], 1),
                        "value_base": round(row["expected"], 1),
                        "value_high": round(e["p95_envelope"], 1), "unit": "-",
                        "source_class": "gex_assumption", "source_name": cited + basis,
                        "retrieved_at": date.today().isoformat(),
                        "valid_from": date.today().isoformat(), "note": note}
            reg.validate_proposal(proposal)
            print(f"  {key}: {proposal['value_low']} / {proposal['value_base']} / "
                  f"{proposal['value_high']}   (conditional band was "
                  f"{round(row['p05'], 1)} / {round(row['p95'], 1)}; widened "
                  f"{e['widening_low_pct']:.1f}% / {e['widening_high_pct']:.1f}%)")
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
