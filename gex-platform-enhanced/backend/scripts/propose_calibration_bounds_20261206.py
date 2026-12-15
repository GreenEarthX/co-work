"""
Propose the Gabillon calibration bounds as reference rows (6 Dec 2026).
=======================================================================
`BOUNDS` in `gex_pf_engine/backend/pf_engine/pricing/gabillon/history.py` was written as a guard
against a degenerate optimum, and its comment says so: "without them the likelihood runs to a
degenerate corner (kappa -> 0: the latent level stops influencing the index, and sigma_L, rho,
mu_L become unidentified)".

Measuring the parameter envelope (6 Dec 2026, migration 140) changed what those five intervals
are. On the CEPCI's 63 annual points BOTH edges of the widened 2030 band are produced by
parameter vectors sitting on THREE declared bounds at once -- kappa on its 0.05 floor, rho at
-0.95, mu_L at its 15% ceiling. At that corner the index is barely coupled to the latent level
and the model has stopped being two-factor. So the WIDTH of the band is set by these endpoints
and not by the series:

    2030, conditional on the fitted parameters      770.5 .. 1187.1
    2030, over the region the data admits           661.3 .. 1317.1    (-16.5% / +11.0%)

`funding.index_exposure` prices construction AT the top of that band. Five numbers with no
recorded provenance were therefore setting a capital figure, which is exactly the class of thing
this registry exists to hold: a judgement a named person takes, on the record, revisable.

This script proposes them UNCHANGED, one row per endpoint, with honest provenance -- "declared in
the engine since the module was written, no recorded source". Approving them does not endorse the
numbers as right; it puts the status quo on the record so that CHANGING it is a decision with a
before and an after. Tightening them would narrow the band and lower the capital exposure, which
is precisely why it must not happen quietly.

ONE ROW PER ENDPOINT, not one per parameter: `value_base` is required and must be a number
somebody decided, and the midpoint of an admissible interval is not a decision.

    cd backend && set -a && source .env && set +a
    ./venv/bin/python scripts/propose_calibration_bounds_20261206.py [--model GABILLON2F] [--execute]

It PROPOSES only. A person approves each row on the GEX staff console; the server refuses the
proposer as approver. Idempotent -- re-run it after an Alembic rebuild, then approve on screen.

The LBW reduced model's bounds are deliberately NOT proposed by default: nothing calls that model
and nothing can record a calibration from it (`index_calibration.one_per_input` refuses a second
model on the same series at the same horizon), so approving a region for it would be a decision
about a thing that does not run. `--model LBW` is there for the day it does.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import index_bounds as ib          # noqa: E402
from app.core import reference_catalog as cat    # noqa: E402
from app.core import reference_registry as reg   # noqa: E402

PROPOSER = "CALIBRATION_BOUNDS_20261206"

# The values as they stand in the engine today, and WHY each endpoint is where it is as far as
# anybody has written it down. The third element is the honest provenance: where the number came
# from. "declared, no recorded source" is the truth for every one of them and is said as such --
# a plausible-sounding citation invented now would be worse than no citation.
CURRENT: dict[str, dict[str, tuple[float, float, str]]] = {
    "GABILLON2F": {
        "KAPPA": (0.05, 5.0,
                  "A floor keeps the second factor alive: at kappa = 0 the published index stops "
                  "being pulled towards the latent level, and sigma_L, rho and mu_L stop being "
                  "identified at all. The ceiling of 5/yr is a reversion half-life of about 50 "
                  "days, far faster than an annual series can resolve. MEASURED CONSEQUENCE: on "
                  "the CEPCI's 63 points the 95% profile admits kappa anywhere in this whole "
                  "range, and the floor is one of the three bounds the envelope's edges sit on."),
        "SIGMA_S": (0.002, 0.5,
                    "The floor equals MEASUREMENT_SD (0.2% log noise on a published annual "
                    "average): below it the transient factor is indistinguishable from the "
                    "measurement error. MEASURED: the CEPCI fit puts sigma_S ON this floor, "
                    "because annual data carries no sub-annual information -- a structural "
                    "property of the sample, not a bad fit."),
        "SIGMA_L": (0.002, 0.5,
                    "Same floor as the transient volatility, same reason. The ceiling of 0.5 is "
                    "50% annual log volatility in the permanent level, which no cost index has "
                    "shown. MEASURED: sigma_L alone sets the band's width -- floor it and the "
                    "2030 band narrows from 43.2% to 8.7% with the central path unmoved."),
        "RHO": (-0.95, 0.95,
                "Kept strictly inside -1..1 because the optimiser works in atanh(rho), which is "
                "undefined at either end; 0.95 is where that transform was cut. MEASURED: rho is "
                "FLAT on this series -- pinned anywhere in +-0.90 the likelihood moves less than "
                "0.001 and no other parameter moves -- yet -0.95 is one of the three bounds both "
                "envelope edges rest on."),
        "MU_L": (-0.05, 0.15,
                 "A plant cost index falling 5%/yr or rising 15%/yr in the LONG RUN is outside "
                 "anything in the 63-year record (realised 3.34%/yr). MEASURED: the ceiling is "
                 "the binding one -- mu_L = 15% is admitted by the 95% profile (delta logL "
                 "-1.511) and the upper edge of the 2030 envelope sits on it, so this single "
                 "number carries most of the +11% widening that funding.index_exposure prices."),
    },
    "LBW": {
        "ALPHA": (0.02, 5.0, "Declared in pf_engine/pricing/cost_index_lbw.py; no recorded "
                             "source. Nothing calls that model."),
        "H1": (0.001, 1.0, "Declared in pf_engine/pricing/cost_index_lbw.py; no recorded source."),
        "H2": (-0.5, 0.5, "Declared in pf_engine/pricing/cost_index_lbw.py; no recorded source."),
    },
}

_UNIT = {"DIMENSIONLESS": "-", "RATE_PER_YEAR": "fraction/yr"}


def _proposal(model: str, param: str, side: str, value: float, why: str) -> dict:
    key = cat.index_bound_key(model, param, side)
    family = cat.family_of(key)
    return {
        "parameter_key": key, "pathway": "ANY", "region": "ANY",
        # low = base = high: this proposes the endpoint AS IT STANDS, and nothing else was
        # considered. A future proposal that did compare alternatives records the range it looked
        # at, the way an estimation window records the first years it examined.
        "value_low": value, "value_base": value, "value_high": value,
        "unit": _UNIT[family], "source_class": "gex_assumption",
        "source_name": (
            f"The {side} of {param}'s admissible interval in the {model} calibration, DECLARED in "
            f"the PF engine since the module was written and with no recorded source. Proposed "
            f"unchanged on 6 Dec 2026 so that the status quo is on the record and changing it is "
            f"a decision. Reason as the engine states it, and what has been measured since: "
            f"{why}"),
        "retrieved_at": "2026-12-06", "valid_from": "2026-12-06",
        "note": ("Approving this does not certify the number is right. It records that this is "
                 "the region calibrations are run in, so a tighter or looser one has a before "
                 "and an after. The width of the forward band depends on these endpoints and "
                 "funding.index_exposure prices construction at the top of that band, so a "
                 "change here moves a capital figure: see docs/reference/"
                 "FORWARD_MODEL_IN_PLAIN_WORDS.md. A parameter a fit leaves ON a bound is not an "
                 "estimate from the data and is reported as such."),
    }


def main(execute: bool, model: str) -> int:
    from app.core.db_backend import fuelref_connection
    if model not in CURRENT:
        print(f"REFUSED: {model!r} has no declared bounds here ({sorted(CURRENT)})")
        return 2
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")   # curating GEX-held reference data
    try:
        proposals = [_proposal(model, p, side, v, why)
                     for p, (lo, hi, why) in CURRENT[model].items()
                     for side, v in (("min", lo), ("max", hi))]
        for p in proposals:
            reg.validate_proposal(p)             # shape and units, before anything is written
        print(f"{model}: {len(proposals)} endpoints")
        written = skipped = 0
        for p in proposals:
            key = p["parameter_key"]
            live = [dict(r) for r in conn.execute(
                "SELECT ref_id, state, value_base FROM reference_parameter "
                "WHERE parameter_key = ? AND state IN ('proposed', 'approved')", (key,)).fetchall()]
            if live:
                for r in live:
                    print(f"  {key} = {p['value_base']}: already on record "
                          f"{r['ref_id']} ({r['state']}, {r['value_base']})")
                skipped += 1
                continue
            if not execute:
                print(f"  {key} = {p['value_base']}  (would propose)")
                continue
            row = reg.propose(conn, p, actor=PROPOSER)
            print(f"  proposed {row['ref_id']}: {key} = {row['value_base']}")
            written += 1
        if not execute:
            print("DRY RUN — valid; nothing written. Add --execute.")
            return 0
        conn.commit()
        print(f"\n{written} proposed, {skipped} already on record.")
        policy = ib.bounds_policy(conn, model)
        print(f"region in force: {policy['state']}"
              + (f" — {policy['message']}" if policy.get("message") else ""))
        if written:
            print("APPROVE THEM ON THE STAFF CONSOLE — /gex-console, \"Reference values awaiting "
                  "approval\". No script approves. Until every endpoint of the set is approved "
                  "the engine's own declared defaults apply, and each run records that they did.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--model", default="GABILLON2F")
    a = ap.parse_args()
    raise SystemExit(main(a.execute, a.model))
