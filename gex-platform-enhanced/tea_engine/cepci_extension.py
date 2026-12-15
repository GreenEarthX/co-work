"""cepci_extension — completes OpenPyTEA's CEPCI series for years its cost
correlations reference but its data file omits.

WHY THIS EXISTS
---------------
openpytea 2.1.0 ships two data files that disagree with each other:

  · data/cost_correlations.csv  — 165 correlations, each with a `cost_year`
  · data/cepci_values.csv       — the CEPCI index, covering 1990–2024 only

One correlation declares a `cost_year` outside that range:

    key       h2_compressor_pandolfo_1987
    category  Compressors & blowers (3.2: "Compressors, fans, & blowers")
    type      H2 compressor
    cost_year 1987

Equipment.__init__ escalates purchased cost by CEPCI[target] / CEPCI[cost_year],
so that correlation raises `KeyError: CEPCI not available for year 1987` and the
H2 compressor cannot be costed at all. For an RFNBO pathway that is the single
most relevant piece of equipment, so leaving it unusable is not an option.

WHAT THIS IS — AND IS NOT
-------------------------
This is NOT an invented number and NOT an interpolation. It is the published
annual-average CEPCI for the missing year, taken from the SAME source the
shipped file cites in its own header (Manchester GCED CEPCI table). We are
completing a table from its own stated source, not substituting a guess.

It is applied to the in-memory `openpytea.equipment.CEPCI_DF` at import. It does
NOT edit site-packages, so a reinstall or upgrade cannot leave a silently
patched dependency behind — if upstream fixes the data file, `_apply()` finds
the year already present and does nothing.

Every supplied year is recorded in GEX_SUPPLIED_CEPCI_YEARS and logged at
import, so a cost basis that depended on one is auditable rather than invisible.

WHAT MUST NOT GO IN HERE  (2026-12-03)
--------------------------------------
Only a PUBLISHED annual average. A year whose level was derived rather than
published does NOT belong in this dict, however well sourced the derivation.

The reason is mechanical, not stylistic. `/tea/cepci` serves everything in
CEPCI_DF, and nothing in this dict carries a `kind`, so a derived value injected
here is indistinguishable from a published one. That is the one thing the
escalation path is built not to do.

Concretely: CEPCI 2025 is 813.1 in `backend/data/reference/cepci_annual.csv` and
is marked DERIVED there — the publisher reported +1.6% on 2024 without stating
the level. It is deliberately NOT injected. A 2025-dated quote converts through
the APPROVED `cepci_forward_2025` reference row instead, which is labelled a
model forward and carries a person's approval. Do not "complete the series"
with it.

THIS DICT IS NO LONGER THE AUTHORITY  (R2, 2026-12-03)
------------------------------------------------------
GEX's history is `cost_index_observation` (migration 136), and the platform
bridge sends it with every TEA run as `cost_index_history`. The record carries a
`kind` per observation, so a derived level can at last be labelled — and because
it can be labelled, it is also withheld on purpose: `routes_tea._cost_index_history`
sends PUBLISHED levels only, so a 2025 cost base is still refused by name until
an `index_forward_CEPCI_2025` row is approved. Nothing about the paragraph above
has been relaxed.

THIS DICT IS NOW EMPTY — ONE CEPCI DATASET  (JML, 2026-12-09)
-------------------------------------------------------------
There is one CEPCI historical dataset with published provenance: the record
(`cost_index_observation`, migration 136), loaded from
`backend/data/reference/cepci_annual.csv`. Every other saved CEPCI dataset has
gone, and this dict was one of them.

It held a single point, 1987 = 324.0, attributed to the Manchester GCED table —
the same REPUBLISHER openpytea's shipped file cites. The record's 1987 is 323.8,
attributed to Vatavuk 2002. So this was a second CEPCI dataset, with a different
provenance and a different value, able to price a run that carried no record.
Two datasets is how a figure comes to be checked against the wrong one.

WHAT NOW SUPPLIES 1987. The record does, on every run: 1987 is PUBLISHED, so
`routes_tea._cost_index_history` sends it and `escalation._apply_history` puts
323.8 into CEPCI_DF for the duration of that run. The governed path is unchanged
and prices exactly as it did on 8 December.

WHAT A RUN WITHOUT A RECORD NOW DOES. It raises, as openpytea always did:
`KeyError: CEPCI not available for year 1987`, for the one correlation that
needs it (`h2_compressor_pandolfo_1987`). That is deliberate and it is the whole
point — a run that has lost the record must not quietly cost an H2 compressor
off a training-page series. Check `escalation.basis` on the run: RECORD is the
governed path, ENGINE_SERIES means the record never arrived.

The mechanism below is KEPT with the dict empty, not deleted. `_apply()` is how
a year WOULD be supplied if one ever had to be, and it is still the thing that
reports what it supplied. Adding a year back here means adding a second CEPCI
dataset: a correction goes to `backend/data/reference/cepci_annual.csv`.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("tea_engine.cepci")

# EMPTY ON PURPOSE (JML, 9 Dec 2026): one CEPCI dataset, and it is the record.
# A year added here is a SECOND CEPCI dataset, however well sourced, because
# nothing in this dict carries a `kind`, an `obs_id` or a provenance the record
# can be reconciled against. 1987 reaches a run from the record instead; a run
# that carries no record raises on it, which is the fail-closed answer.
# A correction goes to `backend/data/reference/cepci_annual.csv`.
GEX_SUPPLIED_CEPCI: dict[int, float] = {}

CEPCI_SOURCE = (
    "Chemical Engineering Plant Cost Index. This process supplies no CEPCI "
    "value of its own: the one dataset is the GEX record "
    "(cost_index_observation, from backend/data/reference/cepci_annual.csv), "
    "sent per run as cost_index_history. A run reporting escalation basis "
    "ENGINE_SERIES priced on openpytea's own shipped table, not on the record."
)

# Years this process actually had to supply (i.e. upstream really was missing
# them). Empty once openpytea fixes its data file.
GEX_SUPPLIED_CEPCI_YEARS: list[int] = []


def _apply() -> list[int]:
    """Inject missing CEPCI years into openpytea's in-memory index.

    Idempotent and non-destructive: a year already present upstream is never
    overwritten, so upstream always wins.
    """
    try:
        from openpytea.equipment import CEPCI_DF
    except Exception:  # openpytea absent (TEA_STUB path) — nothing to extend
        return []

    supplied: list[int] = []
    for year, value in sorted(GEX_SUPPLIED_CEPCI.items()):
        if year in CEPCI_DF.index:
            continue  # upstream has it — never override
        CEPCI_DF.loc[year, "cepci"] = value
        supplied.append(year)

    if supplied:
        CEPCI_DF.sort_index(inplace=True)
        logger.info(
            "CEPCI series extended with GEX-supplied published values for %s. %s",
            supplied, CEPCI_SOURCE,
        )
    return supplied


GEX_SUPPLIED_CEPCI_YEARS = _apply()


def unresolvable_cost_years() -> list[int]:
    """Cost years still referenced by correlations but absent from the index.

    A non-empty result means some equipment remains uncostable — surfaced so it
    fails loudly in a test rather than as a 500 at request time.
    """
    try:
        import csv
        import glob
        import os

        import openpytea
        from openpytea.equipment import CEPCI_DF
    except Exception:
        return []

    pkg = os.path.dirname(openpytea.__file__)
    matches = glob.glob(os.path.join(pkg, "**", "cost_correlations.csv"), recursive=True)
    if not matches:
        return []

    with open(matches[0]) as fh:
        years = {
            int(row["cost_year"])
            for row in csv.DictReader(fh)
            if (row.get("cost_year") or "").strip().isdigit()
        }
    return sorted(y for y in years if y not in CEPCI_DF.index)
