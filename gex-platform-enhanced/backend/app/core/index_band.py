"""The one reading of a TEA run's stored cost-index band (GEX R7, 7 Dec 2026).

A chain TEA run records `tea_inputs.analysis.index_band`: the same plant priced again with every
forward cost-index year at its 5% and then its 95% value, together (TEA engine `run_index_band`,
20 Nov 2026). Two decisions read it and they must read the same figure:

  CAPITAL   `funding.index_exposure`  -- what the plan's remaining need becomes at the top of the band
  RETURNS   `calculation_chain`       -- the UNLEVERED return at that capital (the PF engine's
                                        `index_band_case`; the levered return is left unfilled)

They were built three days apart and a band read two ways is worse than a band read once: the
capital screen would say the plan is short while the returns screen priced a different plant.
So the reading, the refusals and the tolerance live here, and
`test_index_band_returns.py::test_both_decisions_take_the_same_capital_from_the_same_band` pins
that both callers answer with this module's figure.

Nothing here computes a return or a funding need. It reads a stored record and says whether the
band can be used, or why not.
"""
from __future__ import annotations

from typing import Optional

# Two runs are the same run when their fixed capital agrees to within half a currency unit. The
# band is priced on the run's own figure, so anything larger means two different runs and nothing
# is compared: mixing them produces a figure that belongs to neither.
MATCH_TOLERANCE = 0.5


def read(base_case: Optional[dict]) -> Optional[dict]:
    """The band a chain TEA run recorded, or None. The ONLY place this path is walked."""
    analysis = ((base_case or {}).get("tea_inputs") or {}).get("analysis") or {}
    return analysis.get("index_band") or None


def not_covered(band: Optional[dict]) -> list:
    """What the band does not cover, as the engine stated it (power, for one)."""
    return (band or {}).get("not_covered") or []


def capital(band: Optional[dict], *, fci: float, ccy: str) -> tuple[Optional[float], Optional[float],
                                                                    Optional[str]]:
    """`(expected, at_index_high, None)`, or `(None, None, reason)`.

    Four refusals, in this order, each a figure withheld rather than guessed:

      * no band on the run, or the run recorded an error instead of one;
      * a band that says it does not apply -- its OWN reason is carried through verbatim, because
        "no forward year" and "the approved row carries no band" are different facts and a reader
        acts on them differently;
      * a band that records no fixed capital to compare;
      * a band priced on capital that is not this case's, which means two different runs.

    `fci` is the capital the caller is about to price. A caller whose construction figure is not
    the TEA run's fixed capital must refuse before it gets here: the index does not move a figure
    a person stated, and that refusal belongs to the caller, whose words for it differ.
    """
    if not band or band.get("error"):
        return None, None, ("This run records no cost-index band" +
                            (f": {band['error']}" if band and band.get("error") else
                             ". Re-run the TEA run to record one."))
    if not band.get("applies"):
        return None, None, (band.get("reason") or "The run's index band does not apply.")
    expected = float((band.get("base") or {}).get("fixed_capital") or 0.0)
    high = float((band.get("index_high") or {}).get("fixed_capital") or 0.0)
    if not expected or not high:
        return None, None, "The run's index band records no fixed capital to compare."
    if abs(expected - fci) > MATCH_TOLERANCE:
        return None, None, (f"The band was priced on fixed capital {ccy} {expected:,.0f}; this case's "
                            f"construction is {ccy} {fci:,.0f}. They are not the same run, so nothing "
                            f"is compared.")
    return expected, high, None
