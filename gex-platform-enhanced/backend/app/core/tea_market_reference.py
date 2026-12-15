"""The product's Gabillon price, set beside a TEA run's required price (20 Nov 2026).

The TEA answers "what price recovers the plant's costs" (LCOP). The PF engine's Gabillon
two-factor model answers "what does the market model expect the product to fetch". Both are
recorded WITH the run, on the same basis, so the comparison reprints unchanged:

  · the Gabillon annual price deck in REAL terms (the TEA is in constant cost-base money),
  · levelised over the run's own production years at the run's own discount rate:
        sum(P_t * Q_t * d_t) / sum(Q_t * d_t)
    which is the same arithmetic that makes the LCOP, so the two figures are comparable.

What it is not: a market quote, an offtake price or a forecast GEX stands behind. While the
molecule is SEED (expert priors, no market observations) every figure says so. A molecule
the engine prices per MWh is not converted: no energy content is stated for it here.
"""
from __future__ import annotations

from typing import Any, Optional

MODEL = "Gabillon two-factor (PF engine)"


def levelise(prices: list[float], production: list[float], discount: list[float]) -> Optional[float]:
    den = sum(q * d for q, d in zip(production, discount))
    if den <= 0:
        return None
    return sum(p * q * d for p, q, d in zip(prices, production, discount)) / den


FLOOR_SOURCE = ("The PF engine's seeded parameter (SEED_PARAMS), not this project's cost. Since 26 Nov 2026 "
                "no request can replace it: POST /calibrate answers its caller only (F4).")


def _anchor(floor: Optional[float], lcop: Optional[float]) -> dict[str, Any]:
    """Is the curve's floor this project's own required price? Then it is not independent evidence."""
    same = floor is not None and lcop is not None and abs(floor - lcop) < 0.0005
    return {"floor_source": FLOOR_SOURCE, "circular": same,
            "circular_reason": ("The curve's floor equals this run's required price: the curve is anchored on "
                                "this project's own cost and is not independent evidence of price.") if same else
                               "The floor is the engine's seeded prior, not this run's required price."}


def _entered(entered: Optional[dict]) -> Optional[dict]:
    """The run's stated selling price (EUR/kg) with its source, or None when none was stated."""
    if not entered or entered.get("eur_t") in (None, ""):
        return None
    return {"price": float(entered["eur_t"]) / 1000.0, "unit": "EUR/kg", "source": entered.get("source")}


def _by_products(breakdown: dict) -> dict[str, Any]:
    side = sum(float(y.get("by_product_revenue") or 0) for y in breakdown.get("years") or [])
    return {"by_products": [], "by_products_note": (
        "This run records by-product revenue but names no by-product, so no Gabillon curve is drawn for it."
        if side else "This run records no by-product.")}


def build(breakdown: dict, lcop: Optional[float], molecule: str, params: dict, deck: dict,
          unit: str, entered: Optional[dict] = None) -> dict[str, Any]:
    """Pure: the reference from the run's breakdown and the engine's answers."""
    years = [y for y in breakdown.get("years") or [] if (y.get("production_kg") or 0) > 0]
    status = params.get("calibration_status") or "UNKNOWN"
    p = params.get("params") or {}
    head = {"model": MODEL, "molecule": molecule, "calibration_status": status,
            "n_observations": p.get("n_observations"), "last_calibrated": p.get("last_calibrated")}
    if (breakdown.get("currency") or "").upper() != "EUR":
        return {**head, "applies": False,
                "reason": f"The Gabillon deck is in EUR; this run is in {breakdown.get('currency')}."}
    if not unit.startswith("€/t"):
        return {**head, "applies": False,
                "reason": f"Gabillon prices {molecule} in {unit}; the TEA is per kg and no energy content "
                          "is stated to convert it."}
    annual = deck.get("annual_prices") or []
    if len(annual) < len(years) or not years:
        return {**head, "applies": False, "reason": "The Gabillon deck does not cover the run's production years."}
    real = [a["price_real_eur_t"] / 1000.0 for a in annual[:len(years)]]
    lev = levelise(real, [y["production_kg"] for y in years], [y["discount_factor"] for y in years])
    return {**head, "applies": True, "unit": "EUR/kg",
            "spot": deck.get("spot_eur_t", 0) / 1000.0,
            "long_term_equilibrium": (deck.get("long_term_equilibrium_eur_t") or 0) / 1000.0,
            "capex_floor": (deck.get("capex_floor_eur_t") or 0) / 1000.0,
            **_anchor((deck.get("capex_floor_eur_t") or 0) / 1000.0, lcop),
            "entered_price": _entered(entered), **_by_products(breakdown),
            "half_life_months": deck.get("mean_reversion_half_life_months"),
            "years": [{"year": y["year"], "operating_year": i + 1, "price_real": real[i],
                       "price_nominal": annual[i]["price_eur_t"] / 1000.0} for i, y in enumerate(years)],
            "levelised_price": lev, "required_price": lcop,
            "difference": (lcop - lev) if (lcop is not None and lev is not None) else None,
            "basis": ("Real Gabillon price per operating year (the PF engine deflates its nominal forward at "
                      "2%/yr), levelised over this run's production and discount factors: the LCOP's own "
                      "arithmetic."),
            "standing": ("SEED: expert priors, no market observations. A model reference, not a market quote "
                         "or an offtake price.") if status == "SEED" else
                        f"{status}: fitted to {p.get('n_observations')} market observations."}


async def fetch(fuel_id: Optional[str], breakdown: Optional[dict], lcop: Optional[float],
                entered: Optional[dict] = None) -> dict[str, Any]:
    """The product's model price curve beside the run's required price, or why there is none.

    RULE 1 (JML, 9 December 2026) ends the Gabillon curve here. Gabillon calibrates the CEPCI
    forward curve and nothing else; a renewable fuel's curve is rule 2's, which names the
    reduced LBW model. So this no longer asks the PF engine for a Gabillon deck.

    It does not substitute an LBW curve either, and that is the honest answer rather than a gap:
    LBW is a CALIBRATION model -- it fits a mean-reverting log growth to an observed annual
    series -- and the platform records no price history for any fuel. There is no price series
    table at all; the curve this used to draw came from `SEED_PARAMS`, a hardcoded table of
    expert priors carrying `n_observations=0`, which is why every figure it produced already
    said SEED and why its floor was the engine's own prior rather than a market observation.
    Fitting LBW needs at least ten annual observations of the fuel's price. Nothing in the
    record has one.

    So the run reports that it has no market reference and says what would give it one. Nothing
    that priced anything is lost: this figure was reported beside the LCOP and never entered it,
    no NPV, IRR or published return reads it, and the circularity flag existed precisely because
    the curve's floor could turn out to be this project's own cost.
    """
    return {
        "model": None,
        "applies": False,
        "molecule": fuel_id,
        "reason": _no_curve(fuel_id),
        "n_observations": 0,
        "entered_price": _entered(entered),
        **(_by_products(breakdown) if breakdown else {}),
    }


def _no_curve(fuel_id: Optional[str]) -> str:
    """Why this run carries no market reference, in the words the screen prints."""
    from app.core import reference_catalog as rc
    which = fuel_id or "this product"
    return (rc.why_model_cannot_be_applied("GABILLON2F", "FUEL_CURVE", which)
            + f" The model for a renewable fuel curve is "
              f"{rc.model_for_subject('FUEL_CURVE')}, which is calibrated on an observed annual "
              f"price series, and the platform records no price history for {which} -- the "
              f"curve shown here until 9 December 2026 came from the engine's seeded priors "
              f"(n_observations = 0), not from observations. Record a price series for "
              f"{which} and this run gains a reference it can be checked against.")


async def _fetch_gabillon_unreachable_by_rule_1(
                fuel_id: Optional[str], breakdown: Optional[dict], lcop: Optional[float],
                entered: Optional[dict] = None) -> dict[str, Any]:
    """The body `fetch` had before rule 1 withdrew it. KEPT, not deleted, and unreachable.

    Same reason the weighting workbench's body is kept: deleting it would make a change to the
    one declaration silently drop a working implementation, and this one also documents exactly
    which engine calls produced the figure, which a reader of an old TEA run will want.
    """
    from fastapi import HTTPException

    from app.api.v1.routes_pricing_proxy import _call_pricing
    if not fuel_id or not breakdown:
        return {"model": MODEL, "applies": False, "reason": "No product or breakdown recorded for this run."}
    try:
        cat = await _call_pricing("/molecules")
        units = {c["key"]: c.get("unit", "€/t") for c in cat.get("catalog", [])}
        params = await _call_pricing(f"/params/{fuel_id}")
        molecule = params.get("molecule") or fuel_id
        n = sum(1 for y in breakdown.get("years") or [] if (y.get("production_kg") or 0) > 0)
        deck = await _call_pricing(f"/cfads-integration/{molecule}?project_life_years={max(n, 1)}")
    except HTTPException as e:
        return {"model": MODEL, "applies": False,
                "reason": f"The PF engine gave no Gabillon price for {fuel_id}: {str(e.detail)[:300]}"}
    return build(breakdown, lcop, molecule, params, deck, units.get(molecule, "€/t"), entered)
