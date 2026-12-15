"""The market spot reference for a molecule: the registry's row, never a constant.

Until 9 December 2026 four places in this tree carried a market price as a literal, and a
fifth pre-filled one into a form:

    routes_plant_builder.quick_levelised_cost   a dict: H2 5_000, NH3 700, SAF 1_500,
                                                E_METHANOL 800, E_NG 1_200, else 1_000
    routes_plant_builder.LevelisedCostRequest   Field(default=5000.0)
    routes_plant_builder.cert_readiness         1_000 (documented as unused; now None)
    cost_workbook._catalogue_lines              `or 0`
    PlantBuilder.tsx                            useState(5000)

Every one of them fed `PlantConfiguration.target_market_price_eur_t`, from which the builder
derives the competitive gap and the subsidy needed. So a plant's headline "subsidy needed" was
arithmetic on a number nobody proposed, approved or sourced.

They were also WRONG against the registry, which is the point rather than a quibble. Measured
9 Dec 2026 against the approved rows:

    molecule      literal       approved row     difference
    H2            5_000 EUR/t   5_500 EUR/t      -9.1 %
    E_METHANOL      800 EUR/t   1_200 EUR/t      -33.3 %
    NH3             700 EUR/t     700 EUR/t      agrees
    SAF           1_500 EUR/t   1_500 EUR/t      agrees
    E_NG          1_200 EUR/t     120 EUR/MWh    not the same quantity

The last row is the dangerous one: e-NG's registry price is per MWh, and the literal was per
tonne, so the two were never comparable and the literal was not a stale copy of anything.

WHAT THIS MODULE WILL NOT DO
----------------------------
It will not invent a price, and it will not fall back to a literal when the registry says
nothing. A molecule with no approved row has no market reference, the gap and the subsidy are
withheld, and the reason names what would give you one -- because a subsidy figure derived from
a guess is worse than no subsidy figure, and a screen cannot tell the two apart once the number
is printed.

It also does not convert per-energy prices itself. That conversion needs the fuel's specific
energy and it already exists, once, in `market_engine.normalise_spot_to_per_tonne`, where the
energy content is reachable. A second copy here is exactly the hazard that module's own comment
records: a 120 EUR/MWh e-NG price read as 120 EUR/t put a displayed margin at -1694 EUR/MT
against about +1668 (measured 23 Oct 2026 on proj_lehavre_eng).

PROVENANCE TRAVELS WITH THE FIGURE
----------------------------------
Every one of the five approved rows carries the note "UNVERIFIED: approve only once the source
of this value is confirmed", and its `source_name` says it came from a frontend constant. They
are approved, so they may price a screen; they are not market observations, and a caller that
prints the number without the note has swapped one unsourced figure for another that merely
looks governed. `state`, `source_name`, `note` and `ref_id` come back with the value.
"""
from __future__ import annotations

from typing import Optional

#: Registry keys holding a molecule's spot reference. Both land in one field with DIFFERENT
#: units (EUR/t and EUR/MWh), which is why nothing may read `value_base` alone.
SPOT_KEYS = ("market_spot_price", "market_spot_price_energy")


class MarketReferenceUnreadable(Exception):
    """The registry could not be read. NOT the same as "no row is approved", and never
    collapsed into it: "nobody has set a price" and "I could not look" lead a reader to
    opposite conclusions, and the second must not be able to pass for the first."""


def for_molecule(molecule: str, *, conn=None) -> dict:
    """The approved spot reference for `molecule`, normalised to EUR per tonne.

    Returns a dict that always carries `applies`. When False, `reason` says why in words and
    every figure is None. Raises `MarketReferenceUnreadable` if the registry cannot be read.
    """
    code = (molecule or "").strip().upper()
    if not code:
        return _none("no molecule was named, so no market reference can be looked up")

    rows = _approved_rows(code, conn=conn)
    if not rows:
        return _none(
            f"no approved market spot reference is recorded for {code}. One is a reference "
            f"row ({' or '.join(SPOT_KEYS)}, region ANY, pathway {code}) proposed and then "
            f"approved by a person on the GEX staff console; this platform does not supply a "
            f"default, because a market price nobody approved is not a market price")

    row = dict(rows[0])
    prices = {code: row}
    _normalise(prices)                       # the one converter, where the energy content is
    row = prices[code]
    if row.get("eur_per_t") is None:
        return _none(
            f"the approved market spot reference for {code} is {row.get('value_base')} "
            f"{row.get('unit')}, which could not be put on a per-tonne basis: "
            f"{row.get('eur_per_t_basis')}. It is not guessed at")

    return {
        "applies": True,
        "molecule": code,
        "eur_per_t": float(row["eur_per_t"]),
        "basis": row.get("eur_per_t_basis"),
        "value_base": row.get("value_base"),
        "unit": row.get("unit"),
        "currency": row.get("currency"),
        "state": row.get("state"),
        "ref_id": str(row.get("ref_id")) if row.get("ref_id") is not None else None,
        "source_name": row.get("source_name"),
        # Carried deliberately: all five rows say their own source is unconfirmed.
        "note": row.get("note"),
        "reason": None,
    }


def _none(reason: str) -> dict:
    return {"applies": False, "molecule": None, "eur_per_t": None, "basis": None,
            "value_base": None, "unit": None, "currency": None, "state": None,
            "ref_id": None, "source_name": None, "note": None, "reason": reason}


def _normalise(prices: dict) -> None:
    from app.core.market_engine import normalise_spot_to_per_tonne
    normalise_spot_to_per_tonne(prices)


def _approved_rows(code: str, *, conn=None) -> list:
    """Approved rows for this pathway, newest `valid_from` first.

    Read through the reference-data connection, which is deliberately open to every caller
    (CLAUDE.md: failing closed must not blackhole reference data). APPROVED only -- a proposal
    is a value awaiting a person, and the plant builder is not that person.
    """
    sql = ("SELECT ref_id, value_base, unit, currency, state, source_name, note "
           "FROM reference_parameter WHERE parameter_key IN (%s, %s) AND pathway = %s "
           "AND region = 'ANY' AND state = 'approved' "
           "ORDER BY valid_from DESC NULLS LAST, approved_at DESC NULLS LAST")
    params = (SPOT_KEYS[0], SPOT_KEYS[1], code)
    try:
        if conn is not None:
            cur = conn.execute(sql, params)
            return list(cur.fetchall())
        from app.core.db_backend import fuelref_connection
        with fuelref_connection(company_id="PLATFORM_ADMIN") as c:
            cur = c.cursor()
            cur.execute(sql, params)
            return list(cur.fetchall())
    except Exception as exc:                                              # noqa: BLE001
        raise MarketReferenceUnreadable(str(exc)) from exc


def stated_or_recorded(molecule: str, stated: Optional[float], *, conn=None) -> dict:
    """What price this run should use: the caller's, else the registry's, else none.

    A figure the caller states wins and is labelled STATED -- it is their assumption, made
    visibly theirs. Nothing is invented at either step.
    """
    if stated is not None:
        return {"applies": True, "molecule": (molecule or "").strip().upper() or None,
                "eur_per_t": float(stated), "basis": "stated by the caller",
                "value_base": float(stated), "unit": "EUR/t", "currency": "EUR",
                "state": "STATED", "ref_id": None,
                "source_name": "stated on this request, not a recorded reference value",
                "note": None, "reason": None}
    return for_molecule(molecule, conn=conn)
