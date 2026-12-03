"""Phase 1: map each input_register.json record to the GEX field that would hold it.

Read-only. Writes input_register.mapped.json beside this file. Mapping verified 26 Nov 2026 against
main dd47ff0 (head 130): POST /api/v1/projects schema, cost_workbook.FIELDS / BOUNDARY_FIELDS / own-line
columns, calculation_chain.tea_request, PF engine compute_returns, offtake commitment-card fields,
core/requirements.KEYS. Run:  python3 -I demo/india_h2_meoh/map_register.py

status:
  MAPPED              a GEX field holds the value as-is
  CONVERT             a GEX field holds it after a stated unit/currency conversion
  PARTIAL             only as free text, or the field holds part of the meaning
  DERIVED             GEX computes it from other entries; nothing is typed
  NO_FIELD            no GEX field; the value stays in the pack (or a document)
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "inputs" / "GEX_India_Demo" / "input_register.json"

NP = "Projects > New project (/projects/new) POST /api/v1/projects"
CB = "Cost Basis workbook (Calculation chain step 1) POST /api/v1/cost-basis/{p}/workbook/*"
CBL = CB + " - own line (kind QUOTE|AGGREGATE)"
TEA = "Calculation chain step 2 - TEA run POST /api/v1/cost-basis/{p}/{v}/tea (stated inputs)"
FIN = "Calculation chain step 3 - financing case POST /api/v1/calculation-chain/{p}/financing"
RET = "Calculation chain step 4 - returns publication POST /api/v1/calculation-chain/{p}/returns (stated terms)"
OFF = "Offtake commitment card PUT /api/v1/contract-tokens/{p}/offtake (via bankability proxy save_card)"
SCH = "Schedule commitment card (same route, kind schedule)"
MKT = "Market: listing wizard /listings/new + RFQ requirements (core/requirements.KEYS)"
NONE = None

# key: (status, screen, field, unit, enum, note)
M = {
 "parent_project": ("MAPPED", NP, "name", "text", None, ""),
 "subproject": ("NO_FIELD", NONE, None, None, None,
   "GEX has no parent/sub-project link. Workaround: a second project of the same owner; nothing links them."),
 "country": ("CONVERT", NP + "; " + CB, "country; location_jurisdiction", "ISO 3166-1 alpha-2", None, "India -> IN"),
 "region": ("PARTIAL", NP, "location", "free text", None, "e.g. 'Kandla area, Kutch, Gujarat'"),
 "reference_port": ("PARTIAL", NP, "location", "free text", None, "No port field; fold into location text"),
 "latitude": ("NO_FIELD", "projects.metadata_json.lat (read by /projects/visible)", "lat", "degrees", None,
   "No create or edit screen writes it; Project Profile Save persists nothing (pre-existing, flagged 25 Nov)."),
 "longitude": ("NO_FIELD", "projects.metadata_json.lng", "lng", "degrees", None, "As latitude"),
 "timezone": ("NO_FIELD", NONE, None, None, None, "Not needed: meter intervals carry UTC offsets"),
 "electrolyser_rating": ("PARTIAL", CBL, "description, quantity, annual_power_mwh", "-", None,
   "Smallest catalogue PEM is 10 MW (PEM_ELEC_10MW); a 5 MW package must be an own line. Own lines carry no MW field."),
 "pv_rating": ("PARTIAL", CBL, "description (scope POWER_INFRASTRUCTURE)", "-", None, "Catalogue has no PV item"),
 "pv_tilt": ("NO_FIELD", NONE, None, None, None, "Dispatch input; keep in pack / attach as document"),
 "pv_system_loss": ("NO_FIELD", NONE, None, None, None, "Dispatch input"),
 "bess_power": ("PARTIAL", CBL, "description", "-", None, "Catalogue BESS_20MWH is EUR 8.0m vs pack USD 5.0m; use own line"),
 "bess_capacity": ("PARTIAL", CBL, "description", "-", None, ""),
 "electrolyser_specific_electricity": ("CONVERT", CBL, "annual_power_mwh (PEM line)", "MWh/yr", None,
   "55 kWh/kg x 268.02 t = 14,741 MWh/yr; no SEC field on own lines"),
 "minimum_electrolyser_load": ("NO_FIELD", NONE, None, None, None, "Dispatch input"),
 "hydrogen_buffer": ("PARTIAL", CBL, "description (scope STORAGE_LOGISTICS)", "-", None, ""),
 "h2_storage_pressure": ("PARTIAL", CBL, "description", "-", None, ""),
 "raw_water_intensity": ("NO_FIELD", CB, "(own lines have no water column)", None, None,
   "TEA water volume comes only from catalogue items; 4,020 m3/yr cannot be entered on an own line"),
 "site_baseload": ("CONVERT", CBL, "annual_power_mwh", "MWh/yr", None, "30 kW x 8,760 h = 262.8 MWh/yr (cost-neutral at power price 0)"),
 "methanol_nameplate": ("CONVERT", CB + " (methanol project)", "nameplate_t_per_year", "t/yr", None, "0.15 t/h x 8,760 = 1,314 t/yr"),
 "h2_to_methanol": ("CONVERT", TEA + " (methanol project)", "feedstocks.hydrogen", "t/yr", None,
   "134.01 t/yr H2. Boundary offers ON_SITE | PURCHASED only: no 'internal transfer from parent' route."),
 "co2_to_methanol": ("CONVERT", TEA + " (methanol project)", "feedstocks.co2.consumption_per_day", "t/day", None,
   "971.57 t/yr / (365 x capacity factor 0.5099) = 5.22 t/day; boundary.co2 = PURCHASED"),
 "methanol_specific_electricity": ("CONVERT", CBL + " (methanol project)", "annual_power_mwh", "MWh/yr", None,
   "1.111 MWh/t x 670.05 t = 744.5 MWh/yr"),
 "methanol_product_storage": ("PARTIAL", CBL, "description", "-", None, "Catalogue MEOH_STORAGE_5KT is 50x too large"),
 "liquid_co2_storage": ("PARTIAL", CBL, "description", "-", None, ""),
 "electrolyser_water_treatment": ("PARTIAL", CBL, "description", "-", None, "Catalogue water plants start at 500 m3/day"),
 "land_area": ("NO_FIELD", NONE, None, None, None, ""),
 "weather_years": ("NO_FIELD", NONE, None, None, None, "Attach dispatch as supporting document"),
 "annual_pv_generation": ("NO_FIELD", NONE, None, None, None, "No PV generation field; RFNBO PPA_GENERATION is metered data, not a forecast"),
 "annual_h2_production": ("DERIVED", CB + " (parent)", "nameplate_t_per_year x capacity_factor", "t/yr", None,
   "796.36 t/yr x 0.33655 = 268.02. Also offtake card planned_output_tonnes_per_year; project capacity_mtpd 0.734 t/d"),
 "annual_external_h2": ("CONVERT", OFF + " (parent)", "contracted_tonnes_per_year", "t/yr", None, "134.01; coverage 50% against planned output 268.02"),
 "annual_internal_h2": ("NO_FIELD", NONE, None, None, None, "No link carries parent output into the methanol project"),
 "annual_methanol": ("DERIVED", CB + " (methanol)", "nameplate_t_per_year x capacity_factor", "t/yr", None, "1,314 x 0.50993 = 670.05"),
 "annual_co2": ("DERIVED", TEA, "feedstocks.co2 (consumption x 365 x CF)", "t/yr", None, ""),
 "electrolyser_full_load_hours": ("CONVERT", CB + " (parent)", "capacity_factor", "fraction", None, "2,948.2 h / 8,760 = 0.33655"),
 "annual_raw_water": ("NO_FIELD", NONE, None, None, None, "See raw_water_intensity"),
 "reporting_currency": ("CONVERT", "all money fields", "*_eur", "EUR", None,
   "GEX money is EUR only (cost basis, TEA, returns, offtake card, market EUR/kg). Pack is USD: needs one stated USD->EUR rate."),
 "usd_inr": ("NO_FIELD", NONE, None, None, None, "No INR anywhere; the H2 price must be converted INR->USD->EUR outside GEX"),
 "hydrogen_sale_price": ("CONVERT", RET + " (parent)", "revenue_y1_eur (stated, with source)", "EUR/yr", None,
   "product_price_eur_t would price ALL 268 t; parent sells 134 t, so revenue_y1_eur = 134.01 t x price must be stated. Offtake card has price_mechanism only, no price."),
 "methanol_sale_price": ("CONVERT", RET + " (methanol); " + MKT, "product_price_eur_t; listing price_eur_kg", "EUR/t; EUR/kg", None, "USD 1,200/t target, UNCONTRACTED"),
 "co2_delivered_price": ("CONVERT", TEA + " (methanol)", "feedstocks.co2.price_eur_per_unit + source", "EUR/t", None,
   "No IN registry row (co2_feedstock_price exists for DE only); free-text source, DECLARED"),
 "raw_water_price": ("CONVERT", CB, "water_price_eur_m3", "EUR/m3", None, "Has no volume to price (see raw_water_intensity)"),
 "h2_external_fraction": ("PARTIAL", OFF + " (parent)", "contracted / planned_output_tonnes_per_year", "%", None, "No allocation field; 50% appears only as offtake coverage"),
 "h2_take_or_pay_tenor": ("MAPPED", OFF + " (parent)", "tenor_years", "years", None, "15"),
 "h2_take_or_pay_floor": ("MAPPED", OFF + " (parent)", "take_or_pay_pct + commitment_form", "%", "TAKE_OR_PAY|TAKE_IF_TENDERED|...", "90"),
 "methanol_rfq_quantity": ("CONVERT", MKT, "volume (MTPD)", "t/day", None, "603.0 t/yr / 365 = 1.652 t/d; parcels (25 t ISO tanks) have no field"),
 "methanol_rfq_tenor": ("CONVERT", MKT, "delivery_start / delivery_end", "dates", None, "2029-01-01 .. 2038-12-31"),
 "methanol_delivery": ("MAPPED", MKT, "incoterm + named_place; RFQ incoterms/named_place", "Incoterms 2020", "FCA ...", ""),
 "external_h2_delivery": ("PARTIAL", "Contract record typed delivery clause (trade only)", "incoterm/named_place", None, None,
   "Offtake card has no delivery field; 'ex-plant tube trailer' stays document text"),
 "h2_grade": ("PARTIAL", OFF, "product_spec_standard", "text", None, "e.g. 'ISO 14687 / 99.999 %vol target'"),
 "methanol_grade": ("MAPPED", MKT, "requirements.quality_limits", "wt%", None, "purity >= 99.85; not a full specification"),
 "capex_parent": ("CONVERT", CBL + " (parent, 9 lines)", "installed_cost_eur, estimate_class, source", "EUR", "estimate_class 1-5",
   "USD 24.0m -> EUR at stated rate; status SCREENING_ALLOWANCE_NOT_QUOTATION as kind AGGREGATE, estimate_class 5. Project record capex_eur is 'declared at onboarding'."),
 "capex_methanol": ("CONVERT", CBL + " (methanol, 9 lines)", "installed_cost_eur", "EUR", None, "USD 5.5m"),
 "devex": ("CONVERT", RET, "pre_fid_spend_eur (stated)", "EUR", None, "Also DEVEX brief packages (pre-FID, owner-only by default)"),
 "working_capital_opening": ("NO_FIELD", RET, None, None, None,
   "Returns model holds no working capital. Funding plan 'uses' can list it; TEA adds its own 15% default."),
 "construction_start": ("MAPPED", SCH, "fid_target_date", "date", None, "2027-01-01"),
 "cod": ("MAPPED", SCH + "; " + RET, "forecast_cod_date; cod_months_after_fid", "date; months", None, "2029-01-01; 24"),
 "construction_spend_year1": ("CONVERT", RET, "construction_schedule_eur[0]", "EUR", None, "30% of FCI; DEVEX goes in pre_fid_spend_eur"),
 "construction_spend_year2": ("CONVERT", RET, "construction_schedule_eur[1]", "EUR", None, "70%"),
 "operating_life": ("MAPPED", CB, "project_life_years", "years", None, "20 (chain field)"),
 "tax_rate": ("MAPPED", RET, "tax_rate", "fraction", None, "0.25168; no loss carry-forward"),
 "discount_rate": ("PARTIAL", CB + "; " + RET, "wacc_pct (TEA); cost_of_equity (returns)", "fraction", None,
   "Returns NPV is at its own WACC hurdle, not a fixed 10%"),
 "inflation": ("MAPPED", RET, "revenue_growth, opex_growth", "fraction", None, ""),
 "pv_output_degradation": ("PARTIAL", RET, "revenue_growth (combined)", "fraction", None, "1.02 x 0.995 - 1 = 0.0149; no separate volume decline"),
 "debt_share": ("CONVERT", FIN, "debt_eur", "EUR", None, "Share is derived: 0.40 x 30.55m"),
 "debt_interest": ("MAPPED", FIN, "interest_rate", "fraction", None, "0.095"),
 "debt_tenor": ("PARTIAL", FIN, "debt_tenor_years", "years", None, "GEX repays as a level annuity; pack uses level principal"),
 "grant": ("MAPPED", FIN, "grant_eur", "EUR", None, "0 (a stated zero, sourced)"),
 "oxygen_revenue": ("NO_FIELD", NONE, None, None, None, "Nothing assumed; nothing to enter"),
 "carbon_credit_revenue": ("NO_FIELD", NONE, None, None, None, "Nothing assumed; nothing to enter"),
 "bess_replacement_year": ("NO_FIELD", RET, "(maintenance_capex_eur is one constant per year)", None, None, "Year-12 USD 2.0m cannot be dated"),
 "stack_replacement_year": ("NO_FIELD", RET, None, None, None, "Year-15 USD 1.2m cannot be dated"),
}

GEX_REQUIRED_WITHOUT_PACK_VALUE = [
 ("POST /api/v1/projects", "capacity_mtpd", "t/day of product; for H2 use 0.734 (mean) or 2.18 (nameplate) - choose"),
 ("POST /api/v1/projects", "capex_eur", "required >= 0; EUR; no pack value in EUR"),
 ("POST /api/v1/projects", "phase / financing_model / power_model", "development / PROJECT_FINANCE / OFF_GRID_BTM"),
 ("Cost basis", "detail_level", "EARLY_ESTIMATE fits a screening allowance"),
 ("Cost basis", "contingency_pct", "0 with basis 'contingency is line H2-9 / MeOH-9'"),
 ("Cost basis", "labour_count, labour_cost_eur_year", "pack gives lump sums (USD 180k+60k, 100k+30k), no FTE count"),
 ("Cost basis", "power_price_eur_mwh", "0 with basis 'owned PV, cost in CAPEX'; plausibility not yet tried"),
 ("Cost basis", "boundary.hydrogen/co2/nitrogen, scope.* (9 answers)", "parent: H2 ON_SITE; methanol: H2 has no internal-transfer answer"),
 ("Cost basis own lines", "scope, price_year, estimate_class, source", "pack has source/status; price_year 2026; class 5"),
 ("TEA run", "process_type, loc_factor", "Fluids; 1.0 'priced locally' (no Indian registry row)"),
 ("TEA run (not stateable)", "OpenPyTEA DE factor 0.30, fixed-OPEX defaults", "see GAP_AUDIT section 5"),
 ("Returns", "cost_of_equity, depreciation_years, ramp_up", "10% (pack hurdle); 20; [0.7, 0.9]"),
 ("Market", "physical_form, regimes, accepted_schemes, max_ci_gco2e_mj", "liquid; RFNBO target; buyer CI 18 g/MJ DEMO requirement"),
]

recs = json.loads(SRC.read_text())
assert len(recs) == 73, len(recs)
missing = [r["key"] for r in recs if r["key"] not in M]
assert not missing, missing
for r in recs:
    st, screen, fld, unit, enum, note = M[r["key"]]
    r["actual_gex_field"] = {"status": st, "screen": screen, "field": fld, "gex_unit": unit,
                             "enum": enum, "note": note, "verified": "2026-11-26, main dd47ff0, head 130"}
(HERE / "input_register.mapped.json").write_text(json.dumps(
    {"records": recs, "gex_required_fields_without_pack_value":
     [dict(zip(("surface", "field", "note"), x)) for x in GEX_REQUIRED_WITHOUT_PACK_VALUE]},
    indent=2, ensure_ascii=False))
from collections import Counter
print(Counter(M[r["key"]][0] for r in recs))
