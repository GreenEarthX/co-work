"""Pydantic contract for the GEX TEA engine (port 8002).

Inputs mirror a GEX pathway's `engineering` layer (process_units + financial
assumptions). Outputs are shaped to (a) populate gex_pf_engine.PlantSummary and
(b) be recorded as truth-stack EVIDENCE — never as a self-verified base case.
The result is always PROVISIONAL: claim_state='submitted'. Promotion to
'verified' happens elsewhere, via an IE/CFO APPROVAL_DECISION.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ProcessUnitSpec(BaseModel):
    """One process unit → one OpenPyTEA Equipment costing."""
    model_config = ConfigDict(extra="ignore")

    id:           str
    category:     str                    # OpenPyTEA cost-correlation category (exact taxonomy)
    material:     str = "Carbon steel"   # OpenPyTEA material
    sizing:       float = Field(gt=0)    # the `param` cost is correlated against
    utilities:    list[str] = Field(default_factory=list)
    # passthrough for the real OpenPyTEA Equipment constructor
    equipment_type: Optional[str] = None   # OpenPyTEA `type` (e.g. "Compressor, centrifugal")
    process_type:   str = "Fluids"         # Fluids | Solids | Mixed


class FinancialAssumptions(BaseModel):
    """The assumption basis — recorded as its own evidence entry (assumption pack).
    Unknown keys are REFUSED (18 Nov 2026): a misspelt assumption used to be dropped
    silently and the run went ahead on the default."""
    model_config = ConfigDict(extra="forbid")

    discount_rate_pct:   float = 8.0
    electricity_eur_mwh: float = 60.0
    capacity_factor:     float = Field(default=0.6, gt=0, le=1)
    project_life_years:  int = 20
    contingency_pct:     float = 15.0
    co2_eur_t:           float = 50.0
    hydrogen_eur_t:      float = 3000.0     # green H2 ≈ 3 EUR/kg
    feedstock_oil_eur_t: float = 1200.0     # waste lipid (UCO/tallow) for HEFA biofuels
    # G1: optional per-field provenance {field: source_class}. A field the caller
    # sets is a sponsor assumption; left at its default it is a model default. This
    # lets a caller UPGRADE the class (vendor_guaranteed / project_document / …); the
    # engine derives the rest. See integrity.ProvenanceClass.
    provenance:          dict = Field(default_factory=dict)


# ── Quote mode (calculation chain, 18 Nov 2026) ────────────────────────────────
# A plant priced from its OWN lines (a saved Cost Basis): each line an installed
# quote, every utility with an explicit unit, and every OpenPyTEA setting that
# would otherwise default stated by the caller. What is still left to OpenPyTEA is
# returned in TEAResult.defaults_used, never applied silently.

STREAM_UNITS = ("MWh/day", "m3/day", "kg/day", "Nm3/day", "t/day")


class QuoteEquipment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name:           str = Field(min_length=1)
    installed_cost: float = Field(gt=0)        # base currency, installed (all OpenPyTEA install factors 0)
    cost_year:      Optional[int] = Field(default=None, ge=2000, le=2100)   # None -> the cost base year, declared
    source:         str = Field(min_length=1)


class StreamInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consumption: float = Field(ge=0)           # per day, in `unit`
    unit:        Literal["MWh/day", "m3/day", "kg/day", "Nm3/day", "t/day"]
    price:       float = Field(ge=0)           # base currency per unit of `unit` (per day stripped)
    source:      str = Field(min_length=1)


FIXED_OPEX_COMPONENT_KEYS = (
    "supervision_costs", "direct_salary_overhead", "laboratory_charges", "maintenance_costs",
    "taxes_insurance_costs", "rent_of_land_costs", "environmental_charges", "operating_supplies",
    "general_plant_overhead", "interest_working_capital", "patents_royalties", "distribution_selling_costs",
    "RnD_costs")


class QuotePlant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    equipment:            list[QuoteEquipment] = Field(min_length=1)
    variable_opex:        dict[str, StreamInput] = Field(default_factory=dict)
    loc_factor:           float = Field(gt=0)
    loc_factor_basis:     str = Field(min_length=1)
    contingency:          float = Field(ge=0, le=1)     # fraction of ISBL+OSBL
    # OSBL as a fraction of ISBL. Stated (with its basis) when the lines already price the
    # outside-battery-limits works, so OpenPyTEA's default (0.3 for Fluids) is not added on
    # top of them (JML, 19 Nov 2026). None: the default applies and is listed.
    osbl_factor:          Optional[float] = Field(default=None, ge=0, le=2)
    osbl_factor_basis:    Optional[str] = None
    # Design & engineering as a fraction of ISBL+OSBL, stated with its basis when the lines already
    # carry engineering (India demo E3, 27 Nov 2026), so OpenPyTEA's default (0.3 for Fluids) is not
    # added on top. None: the default applies and is listed.
    de_factor:            Optional[float] = Field(default=None, ge=0, le=2)
    de_factor_basis:      Optional[str] = None
    operators_hired:      float = Field(gt=0)
    operator_hourly_rate: float = Field(gt=0)           # base currency per hour
    fixed_opex_components: dict[str, float] = Field(default_factory=dict)  # annual, base currency
    # Why each stated component has its value (E3): a component the runner states replaces
    # OpenPyTEA's factor. Every key here must also be in fixed_opex_components.
    fixed_opex_basis:     dict[str, str] = Field(default_factory=dict)
    # Mass feedstocks made or captured on site, t per year at the stated run time, each
    # with its basis. Checked against the molecule's stoichiometry (feedstock_balance).
    on_site_supply:       dict[str, "OnSiteSupply"] = Field(default_factory=dict)


class CepciForward(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value:  float = Field(gt=0)            # E_P[CEPCI] for the year
    low:    Optional[float] = Field(default=None, gt=0)    # 5% band
    high:   Optional[float] = Field(default=None, gt=0)    # 95% band
    ref_id: str = Field(min_length=1)      # the approved reference row it comes from
    basis:  str = Field(min_length=1)


class IndexObservation(BaseModel):
    """One observation of a cost index, from the platform's record (R2, 3 Dec 2026).

    The engine is stateless, so the escalation HISTORY arrives in the request exactly as the
    forwards do -- from `cost_index_observation`, the governed series, rather than from the
    index table that ships inside openpytea. `kind` travels with the value: a level the
    publisher stated is PUBLISHED, one GEX derived from a published change is DERIVED, and
    the run records which it priced with. Nothing here is labelled published by position.
    """
    model_config = ConfigDict(extra="forbid")
    value:  float = Field(gt=0)
    kind:   Literal["PUBLISHED", "DERIVED"]
    source: str = Field(min_length=1)
    obs_id: Optional[str] = None           # the cost_index_observation row
    note:   Optional[str] = None           # required by the record for a DERIVED level
    # A DERIVED level the platform's own record says a person accepted (4 Dec 2026): the ref_id
    # of the approved `index_level_<CODE>_<YEAR>` row. It does NOT make the level published --
    # `kind` stays DERIVED and this engine never relabels it -- it is why a derived year was sent
    # at all, carried so the run records the authority it priced on.
    accepted_ref: Optional[str] = None


class OnSiteSupply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    t_per_year: float = Field(ge=0)
    basis:      str = Field(min_length=1)


class TEAComputeRequest(BaseModel):
    # Unknown keys are REFUSED (18 Nov 2026) — see FinancialAssumptions.
    model_config = ConfigDict(extra="forbid")

    project_id:         str
    pathway_id:         str
    # Optional: if omitted, the molecule's canonical process function (derived from
    # fuel_id) supplies the equipment train. Supplying it overrides the registry.
    process_units:      list[ProcessUnitSpec] = Field(default_factory=list)
    assumptions:        FinancialAssumptions = Field(default_factory=FinancialAssumptions)
    nameplate_capacity: float = Field(gt=0)
    nameplate_unit:     str = "t_per_year"
    fuel_id:            str = "E_METHANOL"
    # G5: working base currency (per-project; caller-set). OpenPyTEA's correlations are
    # USD — GEX converts to this currency with a fixed dated rate. fx_usd_to_eur is an
    # explicit USD->base override (CFO/authorised); omitted → the dated default.
    base_currency:      str = "EUR"
    fx_usd_to_eur:      Optional[float] = None
    # The GOVERNED benchmark, resolved from reference_parameter.tea_fx_usd_to_eur by the
    # backend bridge and passed in because tea_engine is stateless. It lands in
    # cost_basis_hash (which hashes the request), so a four-eye change to the rate
    # changes the hash — the gap measured on 2026-09-24, when the rate moved capex
    # -4.8% under a byte-identical hash. Absent -> the engine's dated default.
    fx_benchmark_usd_to_eur: Optional[float] = None
    fx_benchmark_ref_id:     Optional[str] = None
    # Same mechanism for the rest of the governed engine policy (migration 073). Each is
    # the registry's value, resolved by the bridge; absent -> the engine's own constant,
    # reported as engine_default. All of them are inside cost_basis_hash because the
    # hash hashes the request.
    lcop_band_low:        Optional[float] = None   # tea_lcop_plausible_band value_low
    lcop_band_high:       Optional[float] = None   # ... value_high
    lcop_band_unit:       Optional[str]   = None   # must be EUR/kg or the engine refuses
    lcop_band_ref_id:     Optional[str]   = None
    mc_default_rel_std:   Optional[float] = None   # tea_mc_default_rel_std
    mc_max_rel_std:       Optional[float] = None   # tea_mc_max_rel_std
    mc_sigma_ref_ids:     Optional[dict]  = None   # {key: ref_id} for the artefact
    # The GOVERNED equipment train (migration 075), resolved by the bridge from the
    # approved rows in tea_equipment_spec. The engine is stateless, so it arrives in the
    # request — which also means cost_basis_hash covers it, so an approved change to a
    # base_param or a scale_exp reprices visibly instead of silently.
    # Absent -> the code registry in process_functions.py, reported as `canonical`.
    governed_train:         Optional[list] = None   # [{role,node,category,equipment_type,material,base_param,scale_exp}]
    governed_train_version: Optional[str]  = None   # content hash of the approved set
    # The cost base of this run (JML, 20 Nov 2026): every cost is escalated to this year. A year
    # after the last published CEPCI needs its approved Gabillon forward in `cepci_forward`, as
    # does any quote dated such a year; a published value always wins over a forward. The bridge
    # sends both; absent -> the engine default (escalation.target_year()), declared.
    cost_base_year:        Optional[int] = Field(default=None, ge=2000, le=2100)
    cepci_forward:         dict[int, CepciForward] = Field(default_factory=dict)
    # The escalation HISTORY of this run (R2, 3 Dec 2026), from the platform's
    # `cost_index_observation`. Absent -> the engine prices with the series openpytea ships
    # (plus `cepci_extension`'s years), as before. Sent, it is the authority for the years it
    # covers and may restate one of them; a restatement moves `cost_basis_hash`, which is the
    # point: a different escalation basis must never price a basis silently.
    cost_index_history:    dict[int, IndexObservation] = Field(default_factory=dict)
    cost_index_code:       Optional[str] = Field(default=None, min_length=1)
    # passthrough for the real OpenPyTEA Plant constructor
    country:               str = "Netherlands"      # drives OpenPyTEA location factors
    plant_process_type:    str = "Fluids"
    variable_opex_inputs:  dict = Field(default_factory=dict)  # {stream:{consumption,price}}
    # Quote mode: price THESE lines instead of the canonical train (no feedstock is
    # bought unless listed in quote_plant.variable_opex).
    quote_plant:           Optional[QuotePlant] = None


class PlantSummaryExtract(BaseModel):
    """The exact subset gex_pf_engine.PlantSummary consumes (verification_state
    deliberately UNVERIFIED — a raw run is never trusted)."""
    capex_eur:          float
    opex_eur_per_year:  float
    nameplate_capacity: float
    nameplate_unit:     str
    verification_state: Literal["UNVERIFIED"] = "UNVERIFIED"


class EvidenceEntryProposal(BaseModel):
    """Shape of the CanonicalLedgerEntry the backend will append to the ledger.
    Returned as data (not appended here) so tea_engine takes no ledger write
    authority it shouldn't have."""
    kind:        Literal["derived"] = "derived"
    entry_type:  Literal["projection_snapshot"] = "projection_snapshot"
    produced_by: Literal["tea_engine"] = "tea_engine"
    payload:     dict


class TEAResult(BaseModel):
    engine:           str                 # "openpytea" | "stub"
    engine_version:   Optional[str] = None  # priced numbers move with it → part of the cost basis
    cost_basis_hash:  str                 # deterministic hash of the request config AND the engine
    lcop:             float               # levelized cost of product (per nameplate unit)
    plant_summary:    PlantSummaryExtract
    run_evidence:     EvidenceEntryProposal
    process_function: Optional[dict] = None  # molecule process-function meta (None ⇒ caller-supplied train)
    regime:           Optional[dict] = None  # regulatory-regime fork (cert / GHG / subsidy) by pathway_class
    model_claim_state: Literal["submitted"] = "submitted"   # PROVISIONAL, never verified here
    # G1/G2 input-integrity layer (integrity.py):
    result_status:    str = "SCREENING"      # SCREENING | PROVISIONAL | IMPLAUSIBLE (evidence quality of the result)
    input_provenance: Optional[dict] = None  # {field: {value, unit, source_class}} — model-default vs project input
    plausibility:     list[str] = Field(default_factory=list)  # physically-implausible-output flags (unit/scale errors)
    # G5/G6 output-integrity: cost basis (currency/base-date, NOT FX-normalised) and
    # the calculation boundary (canonical battery limits vs an unverified caller train).
    # The declared mass balance and what does not add up, reported SEPARATELY from
    # `plausibility` on purpose: result_status turns any plausibility flag into
    # IMPLAUSIBLE, and the undeclared reaction water is a known data gap on every
    # pathway, not a per-project unit error. Marking every basis implausible would
    # make the gate meaningless. Reported, visible, and not silently reclassifying.
    mass_balance:         Optional[dict] = None
    cost_basis:           Optional[dict] = None
    calculation_boundary: Optional[dict] = None
    # The exact config OpenPyTEA received (equipment as Equipment(**kwargs)) and every
    # OpenPyTEA default that still applied — so a reader can list them as assumptions.
    openpytea_config:     Optional[dict] = None
    defaults_used:        list[dict] = Field(default_factory=list)
    # Quote mode: each mass feedstock of the molecule, required vs supplied on site vs
    # bought (a stated variable_opex stream). A shortfall is reported, never filled.
    feedstock_balance:    list[dict] = Field(default_factory=list)
    # What the run priced, read from the calculated plant (20 Nov 2026): capital build-up,
    # equipment lines, each operating cost, the cost per kg by component (it adds back to
    # the LCOP) and the cost by year. None on the stub.
    breakdown:            Optional[dict] = None
    note:             str = ("Provisional cost basis. Promote to model_base_case "
                             "only via IE/CFO approval_decision; no release-gated "
                             "compute until then.")


class SensitivityVar(BaseModel):
    parameter: str
    low_lcop:  float
    high_lcop: float
    # The range moved and why that range (20 Nov 2026): a rate moves in points, a price
    # by a fraction, and each says whether its range is sourced or a screening convention.
    label:       Optional[str] = None
    unit:        Optional[str] = None
    base_input:  Optional[float] = None
    low_input:   Optional[float] = None
    high_input:  Optional[float] = None
    range_basis: Optional[str] = None


class TEASensitivityResult(BaseModel):
    engine:          str
    cost_basis_hash: str
    base_lcop:       float
    tornado:         list[SensitivityVar]
    run_evidence:    EvidenceEntryProposal


class TEAMonteCarloRequest(TEAComputeRequest):
    """Monte Carlo over the SAME inputs as /tea/compute (OpenPyTEA analysis.monte_carlo,
    headless). Answers attack L: a single deterministic LCOP is precise arithmetic, not
    precise knowledge — this returns the distribution the assumptions actually imply."""
    num_samples: int = Field(default=2000, ge=200, le=20000)   # OpenPyTEA defaults to 1e6 — unusable per request
    seed:        int = 42                                       # fixed → reproducible, like the dated FX rate
    target_lcop: Optional[float] = None                         # → P(LCOP ≤ target), in the base currency
    # GEX default uncertainty: 10% relative σ, truncated at ±2σ (the ±20% tornado band),
    # on every variable-OPEX price and on capacity factor. OpenPyTEA varies neither by
    # default, which would make the band falsely narrow. Override per stream / for CF.
    price_rel_std:           dict = Field(default_factory=dict)   # {stream: relative σ}
    capacity_factor_rel_std: Optional[float] = Field(default=None, ge=0, le=0.5)
    # Passthrough to OpenPyTEA project_uncertainties (fixed_capital_factor,
    # fixed_opex_factor, project_lifetime, interest_rate, plant_utilization, tax_rate).
    project_uncertainties:   dict = Field(default_factory=dict)


class LcopStats(BaseModel):
    mean: float
    std:  float
    p5:   float
    p10:  float
    p50:  float
    p90:  float
    p95:  float
    min:  float
    max:  float


class TEAMonteCarloResult(BaseModel):
    engine:             str
    engine_version:     Optional[str] = None
    cost_basis_hash:    str          # == /tea/compute on the same inputs (links the two)
    mc_hash:            str          # cost basis + samples + seed + uncertainty spec
    seed:               int
    num_samples:        int
    num_valid:          int          # finite samples actually summarised
    currency:           str
    base_lcop:          float        # the deterministic point estimate (/tea/compute)
    lcop:               LcopStats
    target_lcop:        Optional[float] = None
    p_lcop_le_target:   Optional[float] = None
    histogram:          dict         # {bin_edges: [...], counts: [...]}
    uncertainty_basis:  list[dict]   # every varied input: sampled range + provenance
    held_fixed:         list[str]    # what the distribution does NOT reflect
    base_result_status: str          # carried from the point estimate
    plausibility:       list[str] = Field(default_factory=list)
    note: str = ("Distribution of LCOP implied by the stated screening assumptions — not "
                 "a probability of the real project outcome. Its width is only as good as "
                 "the uncertainty basis; inputs marked model_default are GEX/OpenPyTEA "
                 "defaults, not project evidence.")

QuotePlant.model_rebuild()
