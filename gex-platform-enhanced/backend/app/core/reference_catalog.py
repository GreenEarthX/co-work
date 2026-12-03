"""
The closed catalog of reference parameters — what may be stored, not what it is.
================================================================================
This module holds no reference NUMBERS. It says which parameter keys exist, which
unit family each belongs to, and which units that family accepts. The numbers live
in `reference_parameter` (migration 061).

Why closed: two quantities that share a name must not share a key. 041 records the
case that matters most — fuel LHV and electrolyser consumption are both "kWh/kg"
and both have been called "specific energy". Here they are distinct by KEY and by
FAMILY: `electrolyser_system_sec` is SPECIFIC_POWER (energy per kg PRODUCED), and
anything describing a fuel's energy content would be ENERGY_PER_MASS. A unit string
alone cannot tell them apart, so the family is fixed per key and a proposal cannot
choose it.

UNIT_FAMILIES mirrors `frontend/src/engine/registry/unitFamilies.ts`. Every family
and unit named here must exist there; a test reads that file and enforces it.
"""
from __future__ import annotations

import re

from typing import NamedTuple

# Subset of the frontend's unit families that the registry uses.
UNIT_FAMILIES: dict[str, tuple[str, ...]] = {
    "COST_PER_POWER":    ("EUR/kW", "USD/kW"),
    "COST_PER_MASS":     ("EUR/kg", "EUR/t", "USD/t", "USD/kg"),
    "COST_PER_ENERGY":   ("EUR/MWh", "EUR/kWh", "USD/MWh"),
    "SPECIFIC_POWER":    ("kWh/kg",),
    "ENERGY_PER_MASS":   ("kWh/kg", "MJ/kg"),
    "LIFETIME":          ("year", "h", "month"),
    "AVAILABILITY":      ("fraction",),
    "FRACTION_OF_TOTAL": ("fraction",),
    "RATE_PER_YEAR":     ("fraction/yr",),
    # Not monetary: an FX rate is a ratio of two currencies, so a row in it carries
    # no `currency` / `price_base_date` (see MONETARY_FAMILIES below). The frontend
    # allows USD/EUR, EUR/USD and GBP/EUR; only the pair GEX prices in is used here.
    "EXCHANGE_RATE":     ("EUR/USD",),
    # A relative standard deviation is a ratio of a quantity to itself, so it carries no
    # unit. Deliberately NOT FRACTION_OF_TOTAL: these are not a share of any total.
    "DIMENSIONLESS":     ("-",),
    # A gas density is only meaningful at stated reference conditions; the KEY names them
    # (the frontend family requires temperature and pressure as context).
    "DENSITY_MASS":      ("kg/m3",),
    # Rates as fractions: hurdles, premiums, WACC targets (decision tests, task 6).
    "DISCOUNT_RATE":     ("fraction",),
}

# Families whose values are money: a row in one must carry currency + price date.
MONETARY_FAMILIES = frozenset({"COST_PER_POWER", "COST_PER_MASS", "COST_PER_ENERGY"})

PATHWAYS = ("H2", "H2_PEM", "H2_ALK", "NH3", "E_METHANOL", "E_NG", "SAF", "ANY")
SOURCE_CLASSES = ("public_source", "gex_cohort", "gex_assumption")

# Pathway fallback: a technology falls back to its product, then to ANY.
_PATHWAY_PARENT = {"H2_PEM": "H2", "H2_ALK": "H2"}

EU27 = frozenset({
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
    "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"})


class ParameterDef(NamedTuple):
    family: str
    description: str


PARAMETERS: dict[str, ParameterDef] = {
    # G-22 (GreenMesh Phase 2, Step 1): converts a hydrogen meter's Nm3 to kg. Only at these
    # conditions — an ISO 13443 "standard" m3 (15 °C) or an actual m3 is a different quantity.
    "h2_density_normal_0c_101325pa": ParameterDef(
        "DENSITY_MASS", "Mass density of hydrogen gas at DIN 1343 normal conditions "
        "(0 °C, 101.325 kPa); converts a meter's Nm3 of hydrogen to kg"),
    "electrolyser_installed_capex": ParameterDef(
        "COST_PER_POWER", "Installed electrolyser system capex per kW of electrical input"),
    "electrolyser_system_sec": ParameterDef(
        "SPECIFIC_POWER", "Electrolyser SYSTEM electricity per kg H2 PRODUCED (stack + "
        "balance of plant). Not the fuel's LHV — see fuel_catalog.specific_energy_value"),
    "stack_life_hours": ParameterDef(
        "LIFETIME", "Stack replacement interval, operating hours"),
    "stack_replacement_pct_capex": ParameterDef(
        "FRACTION_OF_TOTAL", "Cost of one stack replacement as a fraction of installed capex"),
    "output_degradation_pct_per_year": ParameterDef(
        "RATE_PER_YEAR", "Output loss per year at constant power, reset at stack replacement"),
    "h2_price_rfnbo": ParameterDef("COST_PER_MASS", "RFNBO (renewable) hydrogen price"),
    "h2_price_grey": ParameterDef("COST_PER_MASS", "Conventional (SMR) hydrogen price"),
    "ppa_price_solar": ParameterDef("COST_PER_ENERGY", "Solar PPA price"),
    # Purchased CO2 for a CO2-to-fuel plant (JML 2026-11-18: HamburgOne buys North Sea's CO2
    # shortfall). Merchant liquid CO2 delivered to site; on-site capture is priced by its own
    # equipment lines, not by this key.
    "co2_feedstock_price": ParameterDef(
        "COST_PER_MASS", "Purchased CO2 feedstock price (merchant liquid CO2, delivered)"),
    "ehb_premium": ParameterDef(
        "COST_PER_MASS", "European Hydrogen Bank fixed premium per kg"),
    "subsidy_45v_max": ParameterDef(
        "COST_PER_MASS", "45V clean hydrogen production credit, top tier"),
    "debt_gearing": ParameterDef(
        "FRACTION_OF_TOTAL", "Senior debt as a fraction of total capex"),
    # ── Decision-test thresholds (handoff v4, task 6). Each row names its policy
    # party and context (migration 121). Proposed only: JML approves GEX defaults;
    # an institution's value is established only with its own reference.
    "dscr_floor_p50": ParameterDef(
        "DIMENSIONLESS", "Minimum base-case (P50) DSCR a senior lender requires"),
    "dscr_floor_p90": ParameterDef(
        "DIMENSIONLESS", "Minimum downside (P90) DSCR a senior lender requires"),
    "dscr_covenant_floor": ParameterDef(
        "DIMENSIONLESS", "DSCR below which a lock-up covenant applies"),
    "dscr_default_floor": ParameterDef(
        "DIMENSIONLESS", "DSCR below which a senior lender would treat debt service as failed (event of default)"),
    "wacc_target_max": ParameterDef(
        "DISCOUNT_RATE", "Highest after-tax WACC at which equity investors are expected to proceed"),
    "offtake_coverage_min": ParameterDef(
        "FRACTION_OF_TOTAL", "Minimum share of output under offtake a lender requires"),
    "regulatory_premium_max": ParameterDef(
        "DISCOUNT_RATE", "Largest jurisdiction regulatory risk premium compatible with investment-grade pricing"),
    "project_risk_premium": ParameterDef(
        "DISCOUNT_RATE", "Premium over after-tax WACC giving the project hurdle rate"),
    "technology_risk_premium": ParameterDef(
        "DISCOUNT_RATE", "Premium added to the cost of equity for technology risk"),
    "llcr_floor": ParameterDef(
        "DIMENSIONLESS", "Minimum LLCR a senior lender requires"),
    "sponsor_equity_hurdle": ParameterDef(
        "DISCOUNT_RATE", "Equity return a commercial sponsor requires (cost of equity)"),
    "dfi_irr_hurdle": ParameterDef(
        "DISCOUNT_RATE", "A DFI's project IRR hurdle, used as ONE input to its additionality assessment"),
    "dfi_catalytic_ratio_min": ParameterDef(
        "DIMENSIONLESS", "A DFI's minimum ratio of commercial to DFI money mobilised"),
    # Capital-bridge fuel defaults. No seed rows: until an analyst proposes one,
    # these resolve to the code fallback, marked model_default.
    "offtake_price_base": ParameterDef(
        "COST_PER_MASS", "Commercial offtake base price of the final product"),
    "green_premium": ParameterDef(
        "COST_PER_MASS", "Green premium over the grey equivalent of the final product"),
    "plant_availability": ParameterDef("AVAILABILITY", "Plant availability factor"),
    "capex_contingency": ParameterDef(
        "FRACTION_OF_TOTAL", "Capex contingency as a fraction of capex"),
    "dsra_months": ParameterDef("LIFETIME", "Debt service reserve, months of debt service"),
    # Market spot reference per molecule (Marketplace). Seeded 2026-10-23 as
    # `proposed` from the values the screen used to hard-code — provenance
    # unknown, so not in force until approved. Two keys because one key has one
    # unit family: mass-priced molecules, and e-NG priced per MWh.
    "market_spot_price": ParameterDef("COST_PER_MASS", "Market spot reference price of the molecule"),
    "market_spot_price_energy": ParameterDef(
        "COST_PER_ENERGY", "Market spot reference price of an energy-priced molecule (e-NG)"),
    # TEA engine cost basis. OpenPyTEA's correlations are USD; this is the multiplier
    # that puts a capex into the project's base currency, and it sets the midpoint of
    # the +/-5% band a CFO override must sit inside. It was a hardcoded constant in
    # tea_engine/integrity.py (USD_TO_BASE) until 2026-10-26, so changing the rate
    # moved every priced capex with nothing proposing or approving it.
    # DEPRECATED (R1, 3 Dec 2026) — superseded by index_forward_<CODE>_<PERIOD>, below. These keys
    # bake both the index and the period into the name, so they could only ever describe the CEPCI
    # and only the six years someone happened to list. Rows already proposed or in force under
    # these keys stay readable and keep working; propose nothing new under them, and do not widen
    # the range. The readers prefer index_forward_CEPCI_<year> and fall back to these.
    **{f"cepci_forward_{y}": ParameterDef(
        "DIMENSIONLESS", f"DEPRECATED, use index_forward_CEPCI_{y}. CEPCI {y} forward (Gabillon "
        "P-expectation calibrated on the published CEPCI history); replaced by the published value "
        "as soon as one exists") for y in range(2025, 2031)},
    "tea_fx_usd_to_eur": ParameterDef(
        "EXCHANGE_RATE", "USD->EUR multiplier applied to OpenPyTEA's USD cost "
        "correlations, and the benchmark a CFO FX override is bounded against"),
    # A BAND, not a point: consumers read value_low / value_high. An LCOP outside it is
    # flagged implausible and the result is downgraded to IMPLAUSIBLE, which blocks
    # promotion to a verified model_base_case — so widening it loosens a release gate,
    # which is exactly why it should take two people.
    "tea_lcop_plausible_band": ParameterDef(
        "COST_PER_MASS", "Plausible levelised cost of product. An LCOP outside "
        "[value_low, value_high] is flagged as a likely unit or scale error"),
    # Monte Carlo sampling policy. The default sigma sets the width of every band GEX
    # reports; the max is the refusal ceiling for a caller-supplied sigma.
    "tea_mc_default_rel_std": ParameterDef(
        "DIMENSIONLESS", "Default relative standard deviation applied to variable-OPEX "
        "prices, capacity factor and project lifetime in a TEA Monte Carlo run"),
    "tea_mc_max_rel_std": ParameterDef(
        "DIMENSIONLESS", "Largest relative standard deviation a caller may request "
        "before the Monte Carlo run is refused"),
    # Certification premium per regime, per tonne of product, ADDITIONAL to the base
    # commodity price; the pathway is the molecule. One key per regime because a row has
    # no regime dimension. Ported 2026-11-12 from a retired engine's table (G-12; provenance in
    # scripts/data/certification_premiums_20261112.json). INDICATIVE: rows come from scripts/load_certification_premiums_20261112.py
    # as `proposed`, so none is in force until someone confirms its source and approves it.
    "certification_premium_rfnbo": ParameterDef(
        "COST_PER_MASS", "INDICATIVE certification premium for RFNBO-compliant product "
        "over the uncertified base price"),
    "certification_premium_red_iii": ParameterDef(
        "COST_PER_MASS", "INDICATIVE certification premium for RED III-compliant product "
        "over the uncertified base price"),
    "certification_premium_45v": ParameterDef(
        "COST_PER_MASS", "INDICATIVE effective premium from the US 45V credit, per tonne "
        "of product. Not the credit itself: that is subsidy_45v_max"),
    "certification_premium_certifhy": ParameterDef(
        "COST_PER_MASS", "INDICATIVE certification premium for CertifHy-certified product "
        "over the uncertified base price"),
    "certification_premium_corsia": ParameterDef(
        "COST_PER_MASS", "INDICATIVE certification premium for CORSIA-eligible fuel "
        "over the uncertified base price"),
}


# ── index forwards: the index is part of the key, not baked into its name ─────────────────────
# R1 (3 Dec 2026). `index_forward_<CODE>_<PERIOD>` — CODE is an `index_code` registered in
# `cost_index` (migration 136), PERIOD is YYYY, YYYY-Qn or YYYY-MM to match that index's declared
# frequency. So `index_forward_CEPCI_2030`, and a German chemical-plant index would be
# `index_forward_PCD_2030` with no change here at all. That is the point: adding an index must not
# mean editing this catalogue.
#
# This is the one family the catalogue admits by SHAPE rather than by name, so the closed-catalogue
# guarantee (two quantities never share a key) is kept by the shape instead: the code and the period
# are both in the key, so two forwards can only collide if they are the same forward. Whether CODE
# names a real index is not knowable here -- this module must import without a database -- so it is
# checked in `reference_registry.propose`, which has a connection.
INDEX_FORWARD_RE = re.compile(
    r"^index_forward_([A-Z][A-Z0-9_]{1,39})_(\d{4}(?:-Q[1-4]|-(?:0[1-9]|1[0-2]))?)$")


def index_forward_key(index_code: str, period: str | int) -> str:
    """The registry key for one index's forward in one period."""
    return f"index_forward_{index_code}_{period}"


def parse_index_forward(parameter_key: str) -> tuple[str, str] | None:
    """`index_forward_CEPCI_2030` -> ('CEPCI', '2030'); anything else -> None.

    Also recognises the DEPRECATED `cepci_forward_<year>` shape, so a reader can treat both
    through one path while rows proposed under the old key are still in force.
    """
    m = INDEX_FORWARD_RE.match(parameter_key or "")
    if m:
        return m.group(1), m.group(2)
    m = re.match(r"^cepci_forward_(\d{4})$", parameter_key or "")
    return ("CEPCI", m.group(1)) if m else None


def index_forward_def(parameter_key: str) -> ParameterDef | None:
    """The ParameterDef for a well-shaped index forward key, or None."""
    m = INDEX_FORWARD_RE.match(parameter_key or "")
    if not m:
        return None
    code, period = m.group(1), m.group(2)
    return ParameterDef(
        "DIMENSIONLESS",
        f"{code} {period} forward: the Gabillon P-expectation calibrated on that index's published "
        f"history (value_base = E_P[index], value_low / value_high = the 90% band). Used only for a "
        f"period with no published observation -- a published value always wins.")


def family_of(parameter_key: str) -> str | None:
    pdef = PARAMETERS.get(parameter_key) or index_forward_def(parameter_key)
    return pdef.family if pdef else None


def describe(parameter_key: str) -> str | None:
    """The catalogue's description of a key, generated for an index forward."""
    pdef = PARAMETERS.get(parameter_key) or index_forward_def(parameter_key)
    return pdef.description if pdef else None


def pathway_chain(pathway: str) -> list[str]:
    """`H2_PEM` -> [H2_PEM, H2, ANY]; `NH3` -> [NH3, ANY]; `ANY` -> [ANY]."""
    chain = [pathway]
    while chain[-1] in _PATHWAY_PARENT:
        chain.append(_PATHWAY_PARENT[chain[-1]])
    if chain[-1] != "ANY":
        chain.append("ANY")
    return chain


def region_chain(region: str) -> list[str]:
    """`DE` -> [DE, EU, ROW, ANY]; `CN` -> [CN, ANY]; `EU` -> [EU, ROW, ANY].

    ROW is "outside China" as the IEA uses it, so CN never falls back to ROW.
    """
    if region == "ANY":
        return ["ANY"]
    chain = [region]
    if region in EU27:
        chain.append("EU")
    if region != "CN":
        chain.append("ROW")
    chain.append("ANY")
    return list(dict.fromkeys(chain))
