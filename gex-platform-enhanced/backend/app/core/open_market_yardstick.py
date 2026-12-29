"""The open-market yardstick: the comparison shown while GEX holds fewer than five comparable
projects (TEA results brief B5, JML 2026-12-18).

Every figure is an APPROVED row in the reference registry -- a value, a unit, a price date, a
source and the person who approved it. Nothing here holds a number. With no approved row a metric
reads "not recorded", never a default. A proposed or withdrawn row is not read.

Entry is by a person on the GEX staff console ("Open market numbers"), and a second person
approves. Once GEX has five comparable projects, `peer_cohort` replaces these figures for that
metric; the yardstick is the bridge, not the standard.

The label is fixed, and the marker on a screen reads "Open market: <value>" -- never "peers".
"""
from __future__ import annotations

from typing import Optional

from app.core import reference_registry as reg
from app.core.reference_catalog import PARAMETERS

LABEL = "Open market numbers, compiled by GEX"
MARKER = "Open market"
PREFIX = "open_market_"
METRICS = tuple(k for k in PARAMETERS if k.startswith(PREFIX))

_FIELDS = ("value_low", "value_base", "value_high", "unit", "currency", "price_base_date",
           "source_class", "source_name", "source_url", "approved_by", "ref_id", "note")


def read(metric: str, pathway: str = "ANY", region: str = "ANY", *,
         as_of: Optional[str] = None, conn=None) -> dict:
    """The approved figure for one metric, or `{"recorded": False, ...}`. Never a default."""
    if metric not in METRICS:
        raise reg.RegistryError(f"{metric!r} is not an open-market yardstick metric")
    # Reference data is readable by every caller (CLAUDE.md), so no tenant context is needed. An
    # unreadable registry RAISES: "nobody recorded a figure" and "I could not look" are different.
    own = conn is None
    c = conn if conn is not None else reg._connection()
    try:
        row = reg.resolve(c, metric, pathway, region, as_of)
    finally:
        if own:
            c.close()
    if row is None:
        return {"metric": metric, "label": LABEL, "recorded": False,
                "reason": "no approved open-market figure for this metric"}
    out = {k: row.get(k) for k in _FIELDS}
    out.update(metric=metric, label=LABEL, recorded=True,
               matched_pathway=row["matched_pathway"], matched_region=row["matched_region"])
    return out


def read_all(pathway: str = "ANY", region: str = "ANY", *, as_of: Optional[str] = None,
             conn=None) -> dict:
    """Every metric at once; the unrecorded ones say so."""
    return {m: read(m, pathway, region, as_of=as_of, conn=conn) for m in METRICS}
