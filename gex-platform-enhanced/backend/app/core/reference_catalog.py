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

from typing import Iterable, NamedTuple, Optional

# Subset of the frontend's unit families that the registry uses.
UNIT_FAMILIES: dict[str, tuple[str, ...]] = {
    "COST_PER_POWER":    ("EUR/kW", "USD/kW"),
    # Fixed capital per tonne of ANNUAL capacity (open-market yardstick, B5, 18 Dec 2026).
    "COST_PER_ANNUAL_MASS": ("EUR/(t/yr)", "USD/(t/yr)"),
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
MONETARY_FAMILIES = frozenset({"COST_PER_POWER", "COST_PER_MASS", "COST_PER_ENERGY",
                               "COST_PER_ANNUAL_MASS"})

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
    # Open-market yardstick (TEA results brief B5, JML 2026-12-18). The temporary comparison shown
    # while GEX holds fewer than five comparable projects. KEYS ONLY: no figure is in the tree. A
    # person proposes each figure on the GEX staff console, a second person approves it, and the
    # screen labels it "Open market numbers, compiled by GEX". The pathway column is the molecule
    # and the region column the region; low/base/high are the range and the figure shown.
    "open_market_levelized_cost": ParameterDef(
        "COST_PER_MASS", "Open market: levelized cost of the product"),
    "open_market_installed_capital_per_kw": ParameterDef(
        "COST_PER_POWER", "Open market: installed capital per kW of electrolyser input"),
    "open_market_fixed_capital_per_annual_tonne": ParameterDef(
        "COST_PER_ANNUAL_MASS", "Open market: fixed capital per tonne of annual capacity"),
    "open_market_operating_cost_per_kg": ParameterDef(
        "COST_PER_MASS", "Open market: operating cost per kg of product"),
    "open_market_specific_electricity": ParameterDef(
        "SPECIFIC_POWER", "Open market: electricity consumed per kg of product"),
    "open_market_unlevered_irr": ParameterDef(
        "DISCOUNT_RATE", "Open market: unlevered project IRR"),
    "open_market_min_dscr": ParameterDef(
        "DIMENSIONLESS", "Open market: minimum debt service cover ratio"),
    "open_market_completion_rate": ParameterDef(
        "FRACTION_OF_TOTAL", "Open market: share of projects reaching completion"),
    "open_market_tie": ParameterDef(
        "DIMENSIONLESS", "Open market: times interest earned"),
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


# ── index estimation windows: the window is a decision, so it is an approvable row ───────────
# R4 (4 Dec 2026). A Gabillon fit has no window parameter -- the window IS which points are sent --
# and the window moves the answer: the CEPCI's nominal escalation runs 2.37%/yr on 1990-2025
# against 3.40%/yr on 1963-2025, about 8.5% on the 2030 forward. That is a judgement about which
# past is evidence for the future, not a calculation, so it belongs where every other judgement
# of its kind lives: a reference row a named person approves.
#
# TWO keys, because there are two different decisions:
#   index_window_CEPCI                      fit the index in NOMINAL terms
#   index_window_CEPCI_real_US_GDPDEF       fit it in REAL terms against that deflator,
#                                           and carry the inflation view separately
# `_real_` is lowercase and an index code is not, so the split point is unambiguous however many
# underscores either code carries.
#
# value_base is the window's FIRST year; value_low / value_high are the range of first years
# examined, so the row records what was considered and rejected as well as what was chosen. The
# last year is not a choice -- a fit always runs to the last observation in the record.
#
# As with the forwards, whether CODE and the deflator name real indices, and whether the chosen
# year exists in the record, cannot be answered here (this module must import without a database):
# `reference_registry._check_index_window` asks, where there is a connection.
INDEX_WINDOW_RE = re.compile(
    r"^index_window_([A-Z][A-Z0-9_]{1,39})(?:_real_([A-Z][A-Z0-9_]{1,39}))?$")

# ── which terms can be a DECISION, and which are a STUDY (8 Dec 2026) ────────────────────────
# The shape above admits both, and it has to: three REAL rows were approved on 4 Dec and the
# screens that drive their withdrawal must still be able to read, parse and describe them.
# Proposing a fourth is a different matter.
#
# A REAL fit prices in constant money. `propose_cepci_forward_20261203.py` refuses to build a
# forward from one, because nothing in the platform carries an inflation view to turn it back
# into a nominal index -- so a REAL window, standing alone, can never price anything. That makes
# it a sensitivity study, and `index_calibration` already has the right word for one: a run is
# BASIS or SENSITIVITY, and `for_key` never answers from a SENSITIVITY row. All four real-deflated
# CEPCI fits are on record there, correctly marked SENSITIVITY.
#
# What went wrong is that the same studies were ALSO written into `reference_parameter`, which
# has no such axis -- its only axis is `state` -- and `index_calibration.require_window` reads
# the registry, not the calibration record. So a study marked "not the decision" one layer down
# arrived as `approved` one layer up, and the production gate read the upper layer. Three
# approved studies then deadlocked the gate (CONFLICT), which is why no forward can be proposed
# and the band in force is still the narrow one.
#
# The fix is that a study must not be PROPOSABLE as a decision. It stays previewable on the
# console and recordable as a SENSITIVITY calibration; it simply cannot occupy an approval slot.
# This is the ONE declaration of the rule: `reference_registry` enforces it at propose and at
# approve, and the forward script asks it rather than repeating the comparison. A second literal
# `!= "NOMINAL"` anywhere is a second rule that can drift from this one.
PRICING_TERMS = ("NOMINAL",)


def terms_can_price(terms: Optional[str]) -> bool:
    """Can a window in these terms produce a forward that prices a TEA run?"""
    return (terms or "").strip().upper() in PRICING_TERMS


def window_terms(parameter_key: str) -> Optional[str]:
    """NOMINAL or REAL for a well-shaped window key, else None."""
    parsed = parse_index_window(parameter_key)
    if not parsed:
        return None
    return "REAL" if parsed[1] else "NOMINAL"


def why_terms_cannot_price(terms: Optional[str], deflator_code: Optional[str] = None) -> str:
    """The refusal, in the words a person acting on it needs."""
    against = f" against {deflator_code}" if deflator_code else ""
    return (
        f"a {(terms or 'REAL').upper()} window{against} prices in constant money, and nothing in "
        f"the platform carries an inflation view to turn its forward back into a nominal index, "
        f"so it can never price a TEA run. That makes it a sensitivity study, not a decision: "
        f"run it on the console and record it with index_calibration.record(standing="
        f"'SENSITIVITY'), where it is comparable with every other window examined. Only "
        f"{' / '.join(PRICING_TERMS)} terms may be proposed as the window in force.")


def index_window_key(index_code: str, deflator_code: str | None = None) -> str:
    """The registry key for one index's estimation window, in nominal or real terms."""
    return (f"index_window_{index_code}_real_{deflator_code}" if deflator_code
            else f"index_window_{index_code}")


def parse_index_window(parameter_key: str) -> tuple[str, str | None] | None:
    """`index_window_CEPCI` -> ('CEPCI', None); `..._real_US_GDPDEF` -> ('CEPCI', 'US_GDPDEF')."""
    m = INDEX_WINDOW_RE.match(parameter_key or "")
    return (m.group(1), m.group(2)) if m else None


def index_window_def(parameter_key: str) -> ParameterDef | None:
    """The ParameterDef for a well-shaped index window key, or None."""
    parsed = parse_index_window(parameter_key)
    if not parsed:
        return None
    code, deflator = parsed
    terms = f"REAL, deflated by {deflator}" if deflator else "NOMINAL"
    return ParameterDef(
        "DIMENSIONLESS",
        f"{code} estimation window ({terms}): value_base = the FIRST year of the window a "
        f"calibration may be fitted on, value_low / value_high = the range of first years "
        f"examined. The window always runs to the last observation in the record. Approving one "
        f"of these rows chooses the terms as well as the window; two approved at once is a "
        f"conflict, not a choice.")


# ── a DERIVED level a person accepts ─────────────────────────────────────────────────────────
# JML, 4 Dec 2026: "Accept the CEPCI 2025 provenance, allow the input revision. accept the
# 1963-2025 historical as true."
#
# The record holds 2025 at 813.1 with kind DERIVED: the publisher stated a CHANGE (+1.6% on 2024)
# and not a level, so 800.3 x 1.016 is GEX's arithmetic, not a publication. `kind` is a fact about
# provenance and does not become PUBLISHED because somebody accepts the number -- the publisher
# still has not printed it. What acceptance settles is a different question: whether the year may
# be USED. Today the bridge sends PUBLISHED levels only, so a derived year prices nothing and a
# quote dated in it is refused by name.
#
# So the acceptance is its own row, and it goes where every other judgement about a number lives:
#
#   index_level_CEPCI_2025     value_base = the level accepted, which must EQUAL the level in the
#                              record. Approving this does not restate the number -- it authorises
#                              the one already recorded. A restatement is a new observation with
#                              `revision_of`, by whoever can show the publication.
#
# Low and high are the same number: a level is not a range. Approving one of these lets exactly
# that year's derived level price a run, and the run records that it did (kind DERIVED travels
# with the value into the engine, which labels it).
INDEX_LEVEL_RE = re.compile(r"^index_level_([A-Z][A-Z0-9_]{1,39})_(\d{4})$")


def index_level_key(index_code: str, year: str | int) -> str:
    """The registry key accepting one index's DERIVED level for one year."""
    return f"index_level_{index_code}_{year}"


def parse_index_level(parameter_key: str) -> tuple[str, str] | None:
    """`index_level_CEPCI_2025` -> ('CEPCI', '2025'); anything else -> None."""
    m = INDEX_LEVEL_RE.match(parameter_key or "")
    return (m.group(1), m.group(2)) if m else None


def index_level_def(parameter_key: str) -> ParameterDef | None:
    """The ParameterDef for a well-shaped accepted-level key, or None."""
    parsed = parse_index_level(parameter_key)
    if not parsed:
        return None
    code, year = parsed
    return ParameterDef(
        "DIMENSIONLESS",
        f"{code} {year}: acceptance of a level the record carries as DERIVED -- GEX computed it "
        f"from a publisher-reported change, nobody published it. value_base must equal the level "
        f"in force in the record; approving this authorises that level to price a run for this "
        f"one year, and does not make it published. A FORWARD is a forecast; this is not.")


# ── the calibration bounds: a declared judgement that sets the width of a priced band ───────
# 6 Dec 2026. `BOUNDS` in the engine's `pricing/gabillon/history.py` was written as a guard
# against a degenerate optimum ("without them the likelihood runs to a degenerate corner"). It is
# no longer only that. `parameter_envelope` reports the widest band any parameter vector inside
# the 95% profile-likelihood region produces, and on the CEPCI's 63 points BOTH edges of that
# band are produced by vectors sitting on three declared bounds at once (kappa on its 0.05 floor,
# rho at -0.95, mu_L at its 15% ceiling). `funding.index_exposure` prices construction at the top
# of the band. So these five intervals set a capital figure, and they were five numbers in a
# source file with no recorded provenance.
#
#   index_bound_GABILLON2F_KAPPA_min       value_base = the floor, in the parameter's own units
#   index_bound_GABILLON2F_KAPPA_max       value_base = the ceiling
#
# ONE ROW PER ENDPOINT, not one per parameter, because `value_base` is required and must be a
# number somebody decided: the midpoint of an admissible interval is not a decision, and the
# fitted value is not a bound. Each side is also its own judgement -- raising a floor is not
# loosening a ceiling -- and the registry supersedes within a key, so a new floor replaces the
# floor alone.
#
# This family is CLOSED, not admitted by shape, which is the opposite choice from the index
# forwards and windows. The difference is real: an index code names a row in `cost_index`, so the
# catalogue cannot know the codes and must admit them by shape. A model is CODE -- adding one
# means writing an engine module anyway, so editing this table is proportionate, and closing the
# set removes the shape ambiguity that `<MODEL>_<PARAM>` would otherwise carry (both are uppercase
# with underscores, so `..._GABILLON2F_SIGMA_S_min` has two readings and a greedy regex would pick
# one silently).
#
# NOT every constant in the model: MEASUREMENT_SD, PRIOR_L_SD and lambda_S = 0 are declared and
# fixed, and a bound on them is not a bound -- changing one changes the model, not its admissible
# region. They stay in the engine, stated in the run's `provenance.fixed`.

# A bound's own units and what it means. The engine is the authority on the model; this table is
# the authority on what a reader is shown and which unit family the value is stored in.
_BOUND_UNITS: dict[str, tuple[str, str, str]] = {
    # parameter -> (unit family, description of the quantity, its unit in words)
    "KAPPA": ("DIMENSIONLESS",
              "speed at which the published index is pulled towards the latent long-run level",
              "per year"),
    "SIGMA_S": ("DIMENSIONLESS",
                "volatility of the transient (short-factor) shock to the published index",
                "log units per square root of a year"),
    "SIGMA_L": ("DIMENSIONLESS",
                "volatility of the permanent shock to the latent long-run level",
                "log units per square root of a year"),
    "RHO": ("DIMENSIONLESS",
            "correlation between the transient and permanent shocks",
            "a correlation, between -1 and 1"),
    "MU_L": ("RATE_PER_YEAR",
             "drift of the latent long-run level: the long-run escalation the forward extrapolates",
             "a fraction per year"),
    "ALPHA": ("DIMENSIONLESS",
              "speed at which annual log growth reverts towards its long-run rate",
              "per year"),
    "H1": ("DIMENSIONLESS",
           "volatility of the shock to annual log growth",
           "log units per square root of a year"),
    "H2": ("RATE_PER_YEAR",
           "long-run log growth TIMES alpha; only the ratio H2/alpha is identified",
           "a fraction per year, times alpha"),
}

# Which model has which parameters. A model code names engine code, never a database row.
CALIBRATION_MODELS: dict[str, tuple[str, tuple[str, ...]]] = {
    "GABILLON2F": ("Gabillon two-factor on log levels (pf_engine.pricing.gabillon.history), the "
                   "model that calibrates the CEPCI forward curve",
                   ("KAPPA", "SIGMA_S", "SIGMA_L", "RHO", "MU_L")),
    "LBW": ("reduced mean-reverting log-growth model (pf_engine.pricing.cost_index_lbw), the "
            "model for a renewable fuel's price curve",
            ("ALPHA", "H1", "H2")),
}

# ── WHICH MODEL MAY BE APPLIED TO WHAT (JML, 9 December 2026) ────────────────
#
# Two standing rules:
#
#   1. The Gabillon two-factor model is for the CEPCI forward curve calibration
#      and for nothing else.
#   2. The reduced LBW log-growth model is for each renewable fuel curve and for
#      nothing else.
#
# They are a SWAP of what the tree had grown into, so read them against it:
#
#   · Gabillon was doing TWO jobs. `pricing/gabillon/history.py` calibrates the
#     CEPCI forward — rule 1, correct, and all six calibrations on record are
#     that. But `pricing/gabillon/engine.py` + `core/gabillon.py` also drew a
#     price curve for each MOLECULE (H2, SAF, e-methanol ...) from a hardcoded
#     SEED_PARAMS table, and `core/tea_market_reference.py` put that curve on
#     every chain TEA run's report. Rule 1 takes Gabillon off the fuel.
#   · LBW was applied to the COST INDEX — it was built on 5 Dec as a second
#     CEPCI model, it is what `/pf/index/forward-lbw` and the weighted
#     calibration workbench fit, and `docs/reference/cost_index_lbw_model.py`
#     is the reference for that use. Rule 2 takes LBW off the cost index.
#
# A SUBJECT is what a model is applied to. A deflator is NOT a subject: a
# real-terms study of the CEPCI divides the CEPCI by US_GDPDEF and the subject
# is still the CEPCI, which is why `deflator_code` is checked separately.
#
# THE RULE IS ONE DECLARATION. Do not restate it as a literal anywhere: a
# comparison against "GABILLON2F" or "CEPCI" spelled out in a script or a route
# is how the terms rule came to be enforced in one script and unknown to the
# registry (8 Dec). Call `model_for_subject` / `model_may_be_applied`.
#
#: The one cost index whose forward curve Gabillon calibrates.
CEPCI_CODE = "CEPCI"
#: subject kind -> the model that may be applied to it. Nothing else may be.
MODEL_FOR_SUBJECT: dict[str, str] = {
    "COST_INDEX": "GABILLON2F",
    "FUEL_CURVE": "LBW",
}
SUBJECT_KINDS = tuple(MODEL_FOR_SUBJECT)


def model_for_subject(kind: str) -> Optional[str]:
    """The only model that may be applied to this subject kind, or None if unknown."""
    return MODEL_FOR_SUBJECT.get((kind or "").strip().upper())


def model_may_be_applied(model: str, kind: str, code: Optional[str] = None) -> bool:
    """May `model` be applied to a subject of this kind (and, for a cost index, this code)?

    `code` is the subject's identifier: a cost index code, or a fuel id. For a cost
    index only the CEPCI qualifies — rule 1 names the CEPCI forward curve, not cost
    indices in general, so a Eurostat component or a BEA deflator is not a subject
    Gabillon may be applied to even though both are recorded cost indices.
    """
    model = (model or "").strip().upper()
    if model_for_subject(kind) != model:
        return False
    if model == "GABILLON2F":
        return (code or "").strip().upper() == CEPCI_CODE
    return True


def model_from_parameters(parameter_names: Iterable[str]) -> Optional[str]:
    """Which declared model reported THESE parameters, or None if no declared model did.

    Identification from the fit's own evidence, so a model that does not name itself is still
    recognised and -- the point -- still cannot be MIStaken. Taking the subject's declared model
    as the fallback was not safe: it could not tell an old Gabillon build that predates
    `model_code` from an LBW fit that failed to state one, and would have recorded the second as
    the first. The parameter sets are disjoint and already declared in `CALIBRATION_MODELS`
    (kappa / sigma_S / sigma_L / rho / mu_L against alpha / H1 / H2), so the fit says which
    model made it whether or not the engine was polite enough to.

    Exact match on purpose: a response carrying a superset or a subset is not a fit of a model
    this platform knows, and None sends it to a refusal rather than to a guess.
    """
    from app.core.index_bounds import ENGINE_NAMES
    got = {str(n) for n in parameter_names}
    for model, names in ENGINE_NAMES.items():
        if got == set(names.values()):
            return model
    return None


def why_model_cannot_be_applied(model: str, kind: str, code: Optional[str] = None) -> str:
    """The refusal, in words, naming the rule and what to use instead."""
    model = (model or "").strip().upper()
    kind = (kind or "").strip().upper()
    allowed = model_for_subject(kind)
    subject = f"{code}" if code else f"a {kind.lower().replace('_', ' ')}"
    if model == "GABILLON2F" and kind == "COST_INDEX" and allowed == model:
        return (f"the Gabillon two-factor model calibrates the {CEPCI_CODE} forward curve and "
                f"nothing else, and {subject} is not the {CEPCI_CODE}. A recorded index other "
                f"than the {CEPCI_CODE} is kept and shown as history; it may serve as the "
                f"deflator of a real-terms {CEPCI_CODE} study, which leaves the {CEPCI_CODE} "
                f"the subject. It is not itself a subject for this model.")
    if allowed and allowed != model:
        return (f"the {model} model may not be applied to {subject}: {allowed} is the model for "
                f"a {kind.lower().replace('_', ' ')}. Gabillon calibrates the {CEPCI_CODE} "
                f"forward curve; LBW calibrates a renewable fuel's price curve. Neither crosses.")
    return (f"{model!r} is not a model this platform applies to "
            f"{subject}: the subject kinds are {' / '.join(SUBJECT_KINDS)}.")


SIDES = ("min", "max")

# Every key this family admits, built once. A lookup, so there is nothing to parse ambiguously.
INDEX_BOUND_KEYS: dict[str, tuple[str, str, str]] = {
    f"index_bound_{model}_{param}_{side}": (model, param, side)
    for model, (_, params) in CALIBRATION_MODELS.items()
    for param in params for side in SIDES}


def index_bound_key(model: str, parameter: str, side: str) -> str:
    """The registry key for one endpoint of one model parameter's admissible interval."""
    return f"index_bound_{model}_{parameter}_{side}"


def parse_index_bound(parameter_key: str) -> tuple[str, str, str] | None:
    """`index_bound_GABILLON2F_KAPPA_min` -> ('GABILLON2F', 'KAPPA', 'min'); else None."""
    return INDEX_BOUND_KEYS.get(parameter_key or "")


def index_bound_def(parameter_key: str) -> ParameterDef | None:
    """The ParameterDef for a declared calibration-bound key, or None."""
    parsed = parse_index_bound(parameter_key)
    if not parsed:
        return None
    model, param, side = parsed
    family, what, unit = _BOUND_UNITS[param]
    edge = "lowest" if side == "min" else "highest"
    return ParameterDef(
        family,
        f"{model} {param} {side}: the {edge} value a calibration of this model may return for "
        f"{what} ({unit}). value_base is that endpoint; low and high are the range considered. "
        f"A fit that ends ON this bound is reported and is not an estimate from the data, and the "
        f"width of the forward band depends on these endpoints -- the band GEX prices capital at.")


def family_of(parameter_key: str) -> str | None:
    pdef = (PARAMETERS.get(parameter_key) or index_forward_def(parameter_key)
            or index_window_def(parameter_key) or index_level_def(parameter_key)
            or index_bound_def(parameter_key))
    return pdef.family if pdef else None


def describe(parameter_key: str) -> str | None:
    """The catalogue's description of a key, generated for an index forward or window."""
    pdef = (PARAMETERS.get(parameter_key) or index_forward_def(parameter_key)
            or index_window_def(parameter_key) or index_level_def(parameter_key)
            or index_bound_def(parameter_key))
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
