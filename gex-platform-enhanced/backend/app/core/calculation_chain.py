"""
The calculation chain — plant -> economics -> financing -> returns (JML, 2026-11-18).
====================================================================================
Four records, each citing the exact version before it by id AND hash:

  1. cost_basis_version      the Cost Basis the OWNER saved: its configuration and
                             the result the SERVER recomputed from it (never the
                             client's figures).
  2. model_base_case         a TEA run priced FROM one saved cost basis (TEA inputs
                             derived here, not typed), then REVIEWED by someone other
                             than the person who ran it.
  3. financing_case_version  debt, rate, tenor and grant, each with its source, on
                             ONE reviewed TEA base case.
  4. returns_case_version    published by the owner; the chain fields of its inputs
                             (FCI, OPEX, output, life, debt) are set from 1-3 here,
                             and the version stores the source versions, every
                             reconciliation check and every remaining assumption.

Rules held here, as pure functions:

  * A figure that comes from the chain is never accepted from the caller; a caller
    value that contradicts it is refused (CHAIN_CONFLICT), not silently replaced.
  * Product output counts only the lines that produce the cost basis's molecule.
    The Cost Basis screen's "annual output" adds every line's output, so a
    120 MW electrolyser's hydrogen and the reactor's methanol were summed into one
    tonnage. The chain reports that figure beside the product output; it never
    feeds it forward.
  * No reconciliation tolerance has been agreed. A difference between two
    sources is REPORTED with its size, never judged PASS by a number nobody set.
    Checks that are identities (the same figure carried forward) are PASS/FAIL.
  * Review standing is stated, never implied: an appointed INDEPENDENT_ENGINEER
    of another company reviews as INDEPENDENT; the owner's own finance or
    executive function reviews as OWNER_INTERNAL, labelled "not independent".
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import asdict
from typing import Iterable, Optional, Protocol

COST_BASIS_FUNCTIONS = frozenset({"ENGINEERING", "FINANCE_TREASURY", "EXECUTIVE"})
OWNER_REVIEW_FUNCTIONS = frozenset({"FINANCE_TREASURY", "EXECUTIVE"})
REVIEW_OUTCOMES = ("approve", "approve_with_conditions", "reject")

# The returns inputs the chain sets. Anything else in a ReturnsRequest is an
# assumption the owner states, with its source.
CHAIN_FIELDS = ("fci_eur", "opex_y1_eur", "operating_years", "debt_eur", "interest_rate",
                "debt_tenor_years", "grant_eur", "currency", "discount_rate",
                # R7 (7 Dec 2026): the capital at the top of the run's own cost-index band. It comes
                # from the TEA run's recorded band and nowhere else -- typing it would be stating a
                # capital overrun by hand and publishing it as the index's measurement.
                "index_high_fci")


class ChainError(ValueError):
    """A request that would break the chain. `code` is the API's refusal code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# ── The evaluation basis on the cost basis (D1/D2, JML 29 Nov 2026; core/evaluation_basis.py, alembic 134) ──
# A cost basis saved under a stated basis carries `currency` in its configuration (hashed with it) and the basis's
# rate as `wacc_pct`. A configuration without `currency` predates the basis and is EUR (its `_eur` field names were
# literal then). The `_eur` names stay as stored field names: they mean "in this cost basis's currency".
LEGACY_CURRENCY = "EUR"


def cost_basis_currency(cost_basis: dict) -> str:
    cfg = cost_basis.get("configuration", cost_basis) or {}
    return str(cfg.get("currency") or LEGACY_CURRENCY).upper()


def apply_evaluation_basis(configuration: dict, basis: Optional[dict], *, rate_stated: bool = True) -> dict:
    """The configuration to save under the owner's basis, or ChainError. No basis: unchanged (legacy, EUR).

    `rate_stated` is False when the form left wacc_pct at its default: the basis's rate is then taken, never the
    form's default. A stated currency or rate that differs from the basis is refused, not overwritten."""
    if basis is None:
        return configuration
    ccy, rate = basis["currency"], float(basis["rate"])
    stated_ccy = configuration.get("currency")
    if stated_ccy and str(stated_ccy).upper() != ccy:
        raise ChainError("CURRENCY_CONFLICT", f"This cost basis is stated in {stated_ccy}; the project's evaluation "
                         f"basis is {ccy}. GEX converts nothing: restate it in {ccy}.")
    wacc = configuration.get("wacc_pct")
    if rate_stated and wacc is not None and abs(float(wacc) - rate) > 1e-9:
        raise ChainError("RATE_CONFLICT", f"This cost basis discounts at {float(wacc):.4%}; the project's evaluation "
                         f"basis states {rate:.4%} (version {basis.get('version')}). Use the project's rate.")
    if ccy != LEGACY_CURRENCY:
        catalogued = [e.get("equipment_id") for e in configuration.get("equipment") or [] if e.get("quantity", 1)]
        catalogued += [l.get("line_ref") for l in configuration.get("own_lines") or [] if l.get("kind") == "CATALOGUE"]
        if catalogued:
            raise ChainError("CATALOGUE_CURRENCY", f"GEX's equipment catalogue is priced in EUR and this project is "
                             f"evaluated in {ccy}; GEX converts nothing. State {', '.join(map(str, catalogued[:5]))} "
                             f"as QUOTE or AGGREGATE lines in {ccy}, with their sources.")
    return {**configuration, "currency": ccy, "wacc_pct": rate}


def run_currency(base_case: Optional[dict]) -> str:
    """The currency a TEA run priced in, as the run recorded it; a run that recorded none is legacy EUR."""
    ti = (base_case or {}).get("tea_inputs") or {}
    ccy = ((ti.get("analysis") or {}).get("cost_basis") or {}).get("currency") or (ti.get("request") or {}).get(
        "base_currency")
    return str(ccy or LEGACY_CURRENCY).upper()


def with_currency(kind: str, record: Optional[dict]) -> Optional[dict]:
    """The record as an API returns it: with the currency of its amounts (D1 guardrail, 29 Nov 2026).
    kind: cost_basis | tea_run | financing. A record from before D1 states none and is EUR."""
    if record is None:
        return None
    ccy = {"cost_basis": cost_basis_currency, "tea_run": run_currency,
           "financing": lambda r: str(r.get("currency") or LEGACY_CURRENCY).upper()}[kind](record)
    return {**record, "currency": ccy}


def chain_currency(*, cost_basis: dict, base_case: dict, financing: Optional[dict] = None) -> str:
    """The one currency of a chain, or CURRENCY_MISMATCH: GEX converts nothing, so a mix is refused, not netted."""
    found = {"cost basis": cost_basis_currency(cost_basis), "TEA run": run_currency(base_case)}
    if financing is not None:
        found["financing case"] = str(financing.get("currency") or LEGACY_CURRENCY).upper()
    if len(set(found.values())) > 1:
        raise ChainError("CURRENCY_MISMATCH", "The chain mixes currencies (" + ", ".join(
            f"{k} {v}" for k, v in found.items()) + "). GEX converts nothing: price every step in one currency.")
    return found["cost basis"]


def check_evaluation_basis(cost_basis: dict, basis: Optional[dict]) -> None:
    """Before a TEA run: the cost basis must be in the basis in force (it may have been restated since)."""
    if basis is None:
        return
    cfg = cost_basis.get("configuration") or {}
    ccy = cost_basis_currency(cost_basis)
    if ccy != basis["currency"] or cfg.get("wacc_pct") is None or abs(float(cfg["wacc_pct"]) - float(basis["rate"])) > 1e-9:
        raise ChainError("BASIS_CHANGED", f"Cost basis v{cost_basis.get('version_number')} is in {ccy} at "
                         f"{float(cfg.get('wacc_pct') or 0):.4%}; the evaluation basis in force (version "
                         f"{basis.get('version')}) is {basis['currency']} at {float(basis['rate']):.4%}. Save a new "
                         "cost basis version under it.")


def sha256(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def catalogue_sha256(catalogue: Iterable) -> str:
    """The equipment catalogue a cost basis was priced from: a catalogue change
    reprices visibly instead of silently."""
    return sha256(sorted((asdict(i) for i in catalogue), key=lambda d: d["id"]))


# ── 1. Cost basis ────────────────────────────────────────────────────────────

def product_output(configuration: dict, catalogue: dict) -> dict:
    """Nameplate and annual output of the configured MOLECULE only.

    A derived converter (rated MW and SEC) runs at the capacity factor; its
    nameplate is the full-year figure. A literal line states its capacity, which
    the Cost Basis counts as annual output without a run time.
    """
    molecule = configuration["molecule"]
    cf = configuration.get("capacity_factor")
    nameplate = annual = 0.0
    lines, derived = [], False
    for line in configuration.get("equipment", []):
        item = catalogue.get(line["equipment_id"])
        if item is None or item.molecule_output != molecule:
            continue
        qty = int(line.get("quantity", 1))
        if item.rated_mw > 0 and item.sec_kwh_per_kg > 0:
            full = item.rated_mw * 8760 * qty * 1000 / item.sec_kwh_per_kg / 1000
            nameplate += full
            annual += full * (cf or 0)
            derived = True
        elif item.capacity_tonnes_year > 0:
            nameplate += item.capacity_tonnes_year * qty
            annual += item.capacity_tonnes_year * qty
        else:
            continue                         # e.g. product storage: no output of its own
        lines.append(line["equipment_id"])
    stated = configuration.get("stated_nameplate") or {}
    if stated.get("value"):
        # Workbook (19 Nov): the CFO states the nameplate when no catalogue line makes the product.
        # A catalogue line that disagrees is refused at preview; here the stated figure governs.
        return {"molecule": molecule, "nameplate_t_per_year": round(float(stated["value"]), 1),
                "cost_basis_annual_t": round(float(stated["value"]) * (cf or 0), 1),
                "product_lines": lines, "basis": "STATED_NAMEPLATE", "source": stated.get("source")}
    if nameplate <= 0:
        raise ChainError("NO_PRODUCT_LINE", f"No equipment in this configuration produces {molecule}. "
                         "Add the line that makes the product before saving a cost basis.")
    return {"molecule": molecule, "nameplate_t_per_year": round(nameplate, 1),
            "cost_basis_annual_t": round(annual, 1), "product_lines": lines,
            "basis": "DERIVED_AT_CAPACITY_FACTOR" if derived else "LITERAL_CAPACITY_NO_RUN_TIME"}


def cost_basis_record(*, project_id: str, owner_tenant: str, configuration: dict, result: dict,
                      product: dict, catalogue_hash: str, previous: Optional[dict], saved_by: str,
                      saved_by_function: Optional[str], open_issues: Optional[list] = None) -> dict:
    """A DRAFT carries `open_issues` (an open plant boundary, a conflict): it is kept, shown,
    and no TEA runs from it until a version without them (READY) is saved (127)."""
    record = {
        "version_id": str(uuid.uuid4()),
        "project_id": project_id,
        "owner_tenant_id": owner_tenant,
        "version_number": (previous["version_number"] + 1) if previous else 1,
        "molecule": configuration["molecule"],
        "configuration": configuration,
        "result": {**result, "product": product},
        "catalogue_sha256": catalogue_hash,
        "supersedes_version_id": previous["version_id"] if previous else None,
        "saved_by": saved_by,
        "saved_by_function": saved_by_function,
        "status": "DRAFT" if open_issues else "READY",
        "open_issues": list(open_issues or []),
    }
    record["content_sha256"] = sha256({k: record[k] for k in (
        "project_id", "version_number", "molecule", "configuration", "result", "catalogue_sha256",
        "supersedes_version_id", "status", "open_issues")})
    return record


# ── 2. TEA from a saved cost basis, and its review ─────────────────────────────

# OSBL (outside battery limits: offsites and utilities) vs ISBL, for the OSBL rule (JML, 19 Nov 2026).
# Units that make the plant's own feedstock (CO2 capture, DAC, ASU, N2 PSA) are process units: ISBL.
OSBL_CATEGORIES = frozenset({"INFRASTRUCTURE", "STORAGE", "SAFETY", "UTILITIES"})
FEED_UNIT_PREFIXES = ("CO2_", "DAC_", "ASU_", "N2_")
OSBL_SCOPES = frozenset({"POWER_INFRASTRUCTURE", "SITE_CIVIL", "STORAGE_LOGISTICS", "UTILITIES"})
OSBL_BOUNDARY_SCOPES = ("scope.power_infrastructure", "scope.site_civil", "scope.storage_logistics")


def osbl_kind(line: dict, catalogue: Optional[dict] = None) -> Optional[str]:
    """The OSBL kind of a cost basis line, or None for ISBL."""
    if line.get("kind") in ("QUOTE", "AGGREGATE"):
        return line.get("scope") if line.get("scope") in OSBL_SCOPES else None
    cat = line.get("category") or getattr((catalogue or {}).get(line.get("equipment_id")), "category", None)
    if cat in OSBL_CATEGORIES and not str(line.get("equipment_id", "")).startswith(FEED_UNIT_PREFIXES):
        return cat
    return None


def osbl_rule(cost_basis: dict) -> Optional[dict]:
    """{factor: 0, basis} when the cost basis prices OSBL itself, else None (OpenPyTEA's default
    applies and is listed). Never both: that is the double count this rule removes."""
    lines = cost_basis["result"].get("equipment_lines") or []
    n = cost_basis["version_number"]
    osbl = [l for l in lines if osbl_kind(l)]
    if osbl:
        total = sum(float(l["installed_cost_eur"]) for l in osbl)
        return {"factor": 0.0, "basis": f"OSBL priced line by line in cost basis v{n}: "
                f"{', '.join(l['equipment_id'] for l in osbl)} ({cost_basis_currency(cost_basis)} {total:,.0f})"}
    pb = cost_basis["configuration"].get("plant_boundary") or {}
    whole = [l for l in lines if l.get("kind") == "AGGREGATE" and l.get("scope") == "WHOLE_PLANT"]
    answers = {k: (pb.get(k) or {}).get("value") for k in OSBL_BOUNDARY_SCOPES}
    # A whole-plant total settles OSBL when EVERY OSBL scope is answered: INCLUDED is inside the total; EXCLUDED or
    # NOT_APPLICABLE is outside the plant's CAPEX altogether (a grid-powered plant buys its power through the tariff).
    # OpenPyTEA's generic factor would then price offsites the boundary says are either counted or absent (found on
    # Hydreen Punjab 1, 10 Dec 2026: +30 % on the IM's whole-plant figure). An unanswered or UNKNOWN scope keeps the
    # default, as before.
    if whole and all(a in ("INCLUDED", "EXCLUDED", "NOT_APPLICABLE") for a in answers.values()):
        inside = [k.split(".", 1)[1].replace("_", " ") for k, a in answers.items() if a == "INCLUDED"]
        outside = [k.split(".", 1)[1].replace("_", " ") for k, a in answers.items() if a != "INCLUDED"]
        return {"factor": 0.0, "basis": f"the whole-plant aggregate in cost basis v{n} settles OSBL: "
                + (f"{', '.join(inside)} INCLUDED in it" if inside else "nothing OSBL included")
                + (f"; {', '.join(outside)} outside the plant's CAPEX by the plant boundary" if outside else "")}
    return None


HOURS_PER_OPERATOR_YEAR = 1960   # OpenPyTEA: 49 weeks x 5 shifts x 8 h (plant.py defaults, pinned by test)
PROCESS_TYPES = ("Fluids", "Solids", "Mixed")
# The fixed-OPEX components a TEA runner may STATE (OpenPyTEA's names; India demo E3, 27 Nov 2026).
# Maintenance and insurance come from the cost basis and are not stated here; working-capital interest
# stays OpenPyTEA's (0 since 3.1). Each stated value needs its basis; the rest keep OpenPyTEA's factor,
# listed as a default.
FIXED_OPEX_STATEABLE = ("supervision_costs", "direct_salary_overhead", "laboratory_charges", "rent_of_land_costs",
                        "environmental_charges", "operating_supplies", "general_plant_overhead",
                        "patents_royalties", "distribution_selling_costs", "RnD_costs")


def outputs_by_molecule(cost_basis: dict, catalogue: dict) -> dict:
    """What the saved plant makes, by catalogue molecule (t/yr at its run time), from the
    stored equipment lines. A hint for stating on-site feedstock supply; never applied silently."""
    out: dict = {}
    for line in cost_basis["result"].get("equipment_lines", []):
        t = float(line.get("annual_output_tonnes") or 0)
        item = catalogue.get(line.get("equipment_id"))
        mol = getattr(item, "molecule_output", None)
        if t > 0 and mol:
            out[mol] = out.get(mol, 0.0) + t
    return out


class Registry(Protocol):
    """The reference registry as the chain reads it (the route passes core/reference_registry)."""
    def in_force(self, key: str, region: str, pathway: str = "ANY") -> Optional[dict]: ...
    def row(self, ref_id: str) -> Optional[dict]: ...


_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_CITE = re.compile(r"\bregistry\s+([a-z][a-z0-9_]*)(?:\s+([A-Z]{2}|ANY)\b)?")


def cite_registry(stream: str, source: str, price: float, unit: str, registry: Optional[Registry],
                  currency: str = "EUR") -> str:
    """A purchased stream's price source, tied to the registry row it cites (F3, 26 Nov 2026).

    A source that names a registry row - by its id, or as "registry <key> [REGION]" - must point at
    the APPROVED row in force, at the stated price and in the stream's unit; the row's id is then
    carried in the source, so the run's inputs check and its report read that row's state. A source
    that cites no registry row is the stater's own and is kept as written. Refused, never guessed:
    a row not approved, another value, another unit, or no registry to read.
    """
    from app.core.reference_catalog import PARAMETERS
    m_id, m_key = _UUID.search(source), _CITE.search(source)
    if not m_id and not (m_key and m_key.group(1) in PARAMETERS):
        return source
    if registry is None:
        raise ChainError("REGISTRY_UNAVAILABLE", f"{stream}: the price cites the reference registry, which "
                         "could not be read. Try again, or state the price with its own source.")
    if m_id:
        row = registry.row(m_id.group(0))
        now = row and registry.in_force(row["parameter_key"], row["region"], row.get("pathway") or "ANY")
        if row is None or not now or str(now["ref_id"]) != str(row["ref_id"]):
            raise ChainError("REGISTRY_ROW_NOT_IN_FORCE", f"{stream}: the price cites registry row "
                             f"{m_id.group(0)[:8]}, which is {'unknown' if row is None else row.get('state') + ', not the row in force'}. "
                             "Cite the row in force, or state the price with its own source.")
    else:
        key, region = m_key.group(1), (m_key.group(2) or "ANY")
        row = registry.in_force(key, region)
        if row is None:
            raise ChainError("REGISTRY_ROW_NOT_IN_FORCE", f"{stream}: the price cites registry {key} {region}, "
                             "which has no approved row in force. Approve it on the GEX staff console, or state "
                             "the price with its own source.")
    if row.get("value_base") is None or abs(float(row["value_base"]) - float(price)) > 1e-9:
        raise ChainError("REGISTRY_PRICE_MISMATCH", f"{stream}: the stated price {price:g} is not the cited "
                         f"registry row's {row.get('value_base')} {row.get('unit') or ''} "
                         f"({str(row['ref_id'])[:8]}).".replace("  ", " "))
    row_ccy = str(row.get("unit") or "").split("/")[0].strip().upper()
    if len(row_ccy) == 3 and row_ccy.isalpha() and row_ccy != currency:
        raise ChainError("REGISTRY_CURRENCY_MISMATCH", f"{stream}: the cited row is in {row_ccy}; this cost basis is "
                         f"in {currency}. GEX converts nothing: state the price in {currency} with its own source.")
    per = str(row.get("unit") or "").split("/")[-1].strip()
    if per and per != str(unit).split("/")[0].strip():
        raise ChainError("REGISTRY_UNIT_MISMATCH", f"{stream}: the cited row is per {per}; the stream is "
                         f"bought in {unit}.")
    return source if m_id else f"{source} ({row['ref_id']})"


def tea_request(cost_basis: dict, *, fuel_id: str, pathway_id: str, stated: dict,
                registry: Optional[Registry] = None) -> dict:
    """The /tea/compute body in QUOTE mode: the saved plant's own lines, priced by OpenPyTEA.

    `stated` (by the person who runs the TEA, each with its basis):
      process_type   {value: Fluids|Solids|Mixed, basis}
      loc_factor     {value: float > 0, basis}
      feedstocks     {stream: {on_site_t_per_year, basis} | {price_eur_per_unit, unit, consumption_per_day, source}}
    Everything else is derived from the saved version; nothing is taken from a model default unseen.
    """
    cfg, res = cost_basis["configuration"], cost_basis["result"]
    if cost_basis.get("status") == "DRAFT":
        raise ChainError("COST_BASIS_DRAFT", f"Cost basis v{cost_basis['version_number']} is a draft: "
                         + "; ".join(i.get("detail", str(i)) for i in cost_basis.get("open_issues") or [])
                         + ". Save a version without open issues to run the TEA.")
    cf = cfg.get("capacity_factor")
    if not cf:
        raise ChainError("CAPACITY_FACTOR_REQUIRED", "The saved cost basis states no run time; the TEA "
                         "cannot be priced from it. Save a cost basis that states the run time.")
    for key in ("process_type", "loc_factor"):
        term = stated.get(key) or {}
        if term.get("value") in (None, "") or not str(term.get("basis") or "").strip():
            raise ChainError("TEA_INPUT_REQUIRED", f"State {key} with its basis.")
    if stated["process_type"]["value"] not in PROCESS_TYPES:
        raise ChainError("TEA_INPUT_INVALID", f"process_type must be one of {list(PROCESS_TYPES)}.")
    lines = res.get("equipment_lines") or []
    if not lines:
        raise ChainError("NO_EQUIPMENT", "The saved cost basis has no equipment lines.")
    de = stated.get("de_factor")
    if de is not None:
        if de.get("value") in (None, "") or not str(de.get("basis") or "").strip():
            raise ChainError("TEA_INPUT_REQUIRED", "State de_factor with its basis.")
        if not 0 <= float(de["value"]) <= 2:
            raise ChainError("TEA_INPUT_INVALID", "de_factor must be within 0..2 (a fraction of ISBL+OSBL).")
    fixed_stated = {}
    for name, term in (stated.get("fixed_opex") or {}).items():
        if name not in FIXED_OPEX_STATEABLE:
            raise ChainError("TEA_INPUT_INVALID", f"fixed_opex.{name} cannot be stated; stateable: "
                             f"{list(FIXED_OPEX_STATEABLE)} (maintenance and insurance come from the cost basis).")
        if (term or {}).get("value") in (None, "") or not str((term or {}).get("basis") or "").strip():
            raise ChainError("TEA_INPUT_REQUIRED", f"State fixed_opex.{name} with its basis.")
        if float(term["value"]) < 0:
            raise ChainError("TEA_INPUT_INVALID", f"fixed_opex.{name} cannot be negative.")
        fixed_stated[name] = (float(term["value"]), str(term["basis"]).strip())
    n = cost_basis["version_number"]
    equipment = []
    for l in lines:
        own = l.get("kind") in ("QUOTE", "AGGREGATE")
        e = {"name": f"{l['equipment_id']} x{l['quantity']}", "installed_cost": float(l["installed_cost_eur"]),
             "source": (f"cost basis v{n}: {l['kind'].lower()} {l['equipment_id']}, {l.get('source')}" if own
                        else f"cost basis v{n}: catalogue {l['equipment_id']} x{l['quantity']}")}
        if own and l.get("price_year"):
            e["cost_year"] = int(l["price_year"])
        equipment.append(e)
    variable_opex = {}
    days = 365.0 * cf                                    # OpenPyTEA: per-day x 365 x utilisation
    power = float(res["output"].get("total_annual_power_mwh") or 0)
    if power > 0:
        variable_opex["electricity"] = {"consumption": power / days, "unit": "MWh/day",
                                        "price": float(cfg["power_price_eur_mwh"]),
                                        "source": f"cost basis v{n}: power use and price"}
    water = float(res["output"].get("total_annual_water_m3") or 0)
    if water > 0:
        variable_opex["water"] = {"consumption": water / days, "unit": "m3/day",
                                  "price": float(cfg["water_price_eur_m3"]),
                                  "source": f"cost basis v{n}: water use and price"}
    on_site = {}
    for stream, f in (stated.get("feedstocks") or {}).items():
        on, buy = "on_site_t_per_year" in f, "price_eur_per_unit" in f
        if not (on or buy):
            raise ChainError("TEA_INPUT_INVALID", f"{stream}: state an on-site supply with its basis, a "
                             "purchase with unit, daily consumption, price and source, or both.")
        if on:
            if not str(f.get("basis") or "").strip():
                raise ChainError("TEA_INPUT_REQUIRED", f"State the basis of the on-site {stream}.")
            on_site[stream] = {"t_per_year": float(f["on_site_t_per_year"]), "basis": f["basis"]}
        if buy:
            if stream in variable_opex or not str(f.get("source") or "").strip() or not f.get("unit"):
                raise ChainError("TEA_INPUT_INVALID", f"{stream}: a purchase needs unit, daily consumption, "
                                 "price and source.")
            variable_opex[stream] = {"consumption": float(f["consumption_per_day"]), "unit": f["unit"],
                                     "price": float(f["price_eur_per_unit"]),
                                     "source": cite_registry(stream, str(f["source"]), float(f["price_eur_per_unit"]),
                                                             f["unit"], registry, cost_basis_currency(cost_basis))}
    stated_ccy = (cost_basis.get("configuration") or {}).get("currency")
    return {
        # A cost basis saved under an evaluation basis prices in its own currency; an older one leaves the run to
        # the legacy default (the project's `project_currency` row, else EUR), so its runs reproduce exactly.
        **({"base_currency": str(stated_ccy).upper()} if stated_ccy else {}),
        "pathway_id": pathway_id,
        "fuel_id": fuel_id,
        "nameplate_capacity": cost_basis["result"]["product"]["nameplate_t_per_year"],
        "nameplate_unit": "t_per_year",
        "assumptions": {
            "capacity_factor": cf,
            "project_life_years": cfg["project_life_years"],
            "discount_rate_pct": round(cfg["wacc_pct"] * 100, 6),
            "provenance": {k: "project_document" for k in ("capacity_factor", "project_life_years",
                                                           "discount_rate_pct")},
        },
        "quote_plant": {
            "equipment": equipment,
            "variable_opex": variable_opex,
            "loc_factor": float(stated["loc_factor"]["value"]),
            "loc_factor_basis": stated["loc_factor"]["basis"],
            "contingency": float(cfg["contingency_pct"]),
            "operators_hired": float(cfg["labour_count"]),
            "operator_hourly_rate": float(cfg["labour_cost_eur_year"]) / HOURS_PER_OPERATOR_YEAR,
            # A STATED zero is zero; only an unstated figure (None) leaves OpenPyTEA's default to apply. `if v` dropped a
            # stated 0 and the engine then charged its 5 % maintenance default on top (Hydreen, 10 Dec 2026: +Rs 3.1 Cr/yr).
            "fixed_opex_components": {**{k: float(v) for k, v in (
                ("maintenance_costs", res["opex"].get("annual_om_eur")),
                ("taxes_insurance_costs", res["opex"].get("annual_insurance_eur"))) if v is not None},
                **{k: v for k, (v, _) in fixed_stated.items()}},
            **({"fixed_opex_basis": {k: b for k, (_, b) in fixed_stated.items()}} if fixed_stated else {}),
            "on_site_supply": on_site,
            **({"osbl_factor": rule["factor"], "osbl_factor_basis": rule["basis"]}
               if (rule := osbl_rule(cost_basis)) else {}),
            **({"de_factor": float(de["value"]), "de_factor_basis": str(de["basis"]).strip()} if de else {}),
        },
        "plant_process_type": stated["process_type"]["value"],
    }


def tea_stated_assumptions(base_case: dict) -> list[dict]:
    """What the TEA run relied on that nobody verified: the stated inputs and every OpenPyTEA default."""
    ti = base_case.get("tea_inputs") or {}
    req = ti.get("request") or {}
    q = req.get("quote_plant") or {}
    out = []
    if q:
        out.append({"name": "tea.loc_factor", "value": q.get("loc_factor"), "source": q.get("loc_factor_basis"),
                    "verification_status": "STATED"})
        out.append({"name": "tea.process_type", "value": req.get("plant_process_type"),
                    "source": "stated with the TEA run", "verification_status": "STATED"})
        for stream, s in (q.get("on_site_supply") or {}).items():
            out.append({"name": f"tea.on_site.{stream}", "value": s.get("t_per_year"), "source": s.get("basis"),
                        "verification_status": "STATED"})
        for stream, v in (q.get("variable_opex") or {}).items():
            out.append({"name": f"tea.purchase.{stream}", "value": v.get("price"),
                        "source": f"{v.get('source')} ({v.get('consumption'):.3f} {v.get('unit')})",
                        "verification_status": "DECLARED"})
    for d in ti.get("defaults_used") or []:
        # The engine lists a value the runner STATED (OSBL, D&E, fixed OPEX) beside its defaults, with
        # a basis starting "STATED:" — the same rule as the workbook export (_default_standing).
        stated_here = str(d.get("basis") or "").startswith("STATED")
        out.append({"name": f"tea.{d['name']}", "value": d.get("value"), "source": d.get("basis"),
                    "verification_status": "STATED" if stated_here else "OPENPYTEA_DEFAULT"})
    return out


_SIDE = {"project_record_eur": "project record", "tea_eur": "reviewed TEA", "cost_basis_eur": "cost basis"}


def _diff(name: str, a_label: str, a: Optional[float], b_label: str, b: Optional[float], unit: str) -> dict:
    if a is None or b is None:                 # in words and the chain's currency, never the raw keys (India film)
        side = lambda label, v: f"{_SIDE.get(label, label)}: {'not stated' if v is None else f'{unit} {v:,.0f}'}"  # noqa: E731
        return {"check": name, "result": "MISSING", "detail": f"{side(a_label, a)}; {side(b_label, b)}"}
    pct = (b - a) / a if a else None
    return {"check": name, "result": "REPORTED", a_label: a, b_label: b, "difference": b - a,
            "difference_pct": round(pct, 4) if pct is not None else None, "unit": unit,
            "detail": "No reconciliation tolerance has been agreed: the difference is reported, not judged."}


def _identity(name: str, ok: bool, detail: str) -> dict:
    return {"check": name, "result": "PASS" if ok else "FAIL", "detail": detail}


def cost_basis_vs_tea(cost_basis: dict, base_case: dict) -> list[dict]:
    """What a reviewer sees before deciding: identity checks, cost coverage, the feedstock
    balance, and the differences that remain (OpenPyTEA's factors on the same lines)."""
    res, product = cost_basis["result"], cost_basis["result"]["product"]
    ti = base_case.get("tea_inputs") or {}
    ccy, run_ccy = cost_basis_currency(cost_basis), run_currency(base_case)
    checks = [
        _identity("Cost basis and TEA in one currency", ccy == run_ccy,
                  ccy if ccy == run_ccy else f"cost basis {ccy}, TEA run {run_ccy}: GEX converts nothing"),
        _identity("TEA priced from this saved cost basis",
                  base_case.get("cost_basis_version_id") == cost_basis["version_id"]
                  and base_case.get("cost_basis_sha256") == cost_basis["content_sha256"],
                  f"cost basis v{cost_basis['version_number']} {cost_basis['content_sha256'][:12]}"),
        _identity("Nameplate carried forward", abs((base_case.get("nameplate_capacity") or 0)
                                                    - product["nameplate_t_per_year"]) < 0.05,
                  f"{product['nameplate_t_per_year']} t/yr {product['molecule']}"),
    ]
    boundary = (ti.get("calculation_boundary") or {}).get("basis")
    checks.append(_identity("TEA priced the cost basis's own lines (quote mode)", boundary == "QUOTE_LINES",
                            "QUOTE_LINES" if boundary == "QUOTE_LINES" else
                            "No: the TEA priced its own generic train (no recorded inputs, or canonical mode)"))
    if boundary == "QUOTE_LINES":
        priced = {e["name"]: float(e["purchased_cost"]) for e in (ti.get("openpytea_config") or {}).get("equipment", [])}
        lines = {f"{l['equipment_id']} x{l['quantity']}": float(l["installed_cost_eur"])
                 for l in res.get("equipment_lines", [])}
        missing = sorted(k for k in lines if k not in priced or abs(priced[k] - lines[k]) > 0.5)
        extra = sorted(k for k in priced if k not in lines)
        checks.append(_identity("Every cost basis line priced in the TEA, at its installed cost",
                                not missing and not extra,
                                f"{len(lines)} lines, {ccy} {sum(lines.values()):,.0f}" if not (missing or extra)
                                else f"missing or different: {missing}; not in the cost basis: {extra}"))
        for f in ti.get("feedstock_balance") or []:
            st = f.get("status")
            if st == "UNKNOWN_MOLECULE":
                # India demo, JML 27 Nov 2026: the TEA has no process function for this product (e.g. hydrogen),
                # so nothing was balanced. That is "not checked", reported as such: never PASS, and not a FAIL
                # that would block every project of that product.
                checks.append({"check": "Feedstock balance", "result": "REPORTED", "not_checked": True,
                               "detail": f"{f.get('detail') or 'No process function for this product.'} Not checked: "
                                         "the inputs (power, water) are priced from the cost basis as stated."})
                continue
            result = {"COVERED": "PASS", "COVERED_WITH_PURCHASE": "PASS", "PURCHASED": "REPORTED"}.get(st, "FAIL")
            detail = _feed_detail(f)
            checks.append({"check": f"Feedstock balance: {f.get('feedstock')}", "result": result, "detail": detail})
    checks += [
        _diff("CAPEX: Cost Basis vs TEA fixed capital", "cost_basis_eur", res["capex"]["total_capex_eur"],
              "tea_eur", base_case.get("capex_eur"), ccy),
        _diff("OPEX per year: Cost Basis vs TEA", "cost_basis_eur", res["opex"]["total_annual_opex_eur"],
              "tea_eur", base_case.get("opex_eur_per_year"), f"{ccy}/yr"),
    ]
    checks += boundary_vs_tea(cost_basis, ti)
    checks.append(osbl_check(cost_basis, ti))
    agg = [l for l in res.get("equipment_lines", []) if l.get("kind") == "AGGREGATE"]
    if agg:
        checks.append({"check": "Cost detail", "result": "REPORTED",
                       "detail": f"{len(agg)} AGGREGATE estimate(s), {ccy} {sum(l['installed_cost_eur'] for l in agg):,.0f} "
                                 f"(class {', '.join(str(l.get('estimate_class')) for l in agg)}): this TEA prices an "
                                 "aggregate CAPEX estimate, not an equipment list."})
    if res["opex"].get("om_unknown_lines"):
        checks.append({"check": "O&M stated", "result": "REPORTED",
                       "detail": f"O&M unknown on {res['opex']['om_unknown_lines']}: the TEA applies OpenPyTEA's "
                                 "maintenance default to the whole plant (listed under defaults)."})
    summed = res["output"]["annual_output_tonnes"]
    if res.get("basis") != "WORKBOOK" and abs(summed - product["cost_basis_annual_t"]) > 0.5:
        checks.append({"check": "Cost Basis screen output", "result": "REPORTED",
                       "screen_annual_t": summed, "product_annual_t": product["cost_basis_annual_t"],
                       "detail": "The Cost Basis screen adds every line's output (other molecules included). "
                                 "The chain uses the product lines only."})
    if product["basis"] == "LITERAL_CAPACITY_NO_RUN_TIME":
        checks.append({"check": "Run time on product output", "result": "REPORTED",
                       "detail": "The Cost Basis counts the product line at its stated capacity with no run "
                                 "time; the TEA applies the capacity factor to the nameplate."})
    return checks


def osbl_check(cost_basis: dict, tea_inputs: dict) -> dict:
    """OSBL counted once: by the lines, or by OpenPyTEA's factor, never both (JML, 19 Nov 2026)."""
    lines = cost_basis["result"].get("equipment_lines") or []
    kinds = sorted({k for l in lines if (k := osbl_kind(l))})
    q = ((tea_inputs.get("request") or {}).get("quote_plant") or {})
    factor = q.get("osbl_factor")
    if not tea_inputs.get("request"):
        return {"check": "OSBL counted once", "result": "MISSING", "detail": "The TEA run recorded no request."}
    if kinds and factor not in (0, 0.0):
        return {"check": "OSBL counted once", "result": "FAIL",
                "detail": f"The cost basis prices OSBL ({', '.join(kinds)}) and the TEA added OpenPyTEA's OSBL "
                          "factor on top: run the TEA again from this cost basis."}
    if kinds:
        missing = sorted({"INFRASTRUCTURE", "STORAGE", "UTILITIES", "SAFETY"} - set(kinds)) if all(
            l.get("kind", "CATALOGUE") == "CATALOGUE" for l in lines) else []
        return {"check": "OSBL counted once", "result": "REPORTED",
                "detail": f"OSBL priced by the lines ({', '.join(kinds)}); OpenPyTEA's factor set to 0."
                          + (f" Not priced as lines: {', '.join(missing)}." if missing else "")}
    return {"check": "OSBL counted once", "result": "REPORTED" if factor is None else "PASS",
            "detail": "No OSBL line: OpenPyTEA's OSBL factor applies (listed under defaults)." if factor is None
            else f"OSBL factor {factor}: {q.get('osbl_factor_basis')}"}


BOUNDARY_ROUTES = {"ON_SITE": (True, False), "PURCHASED": (False, True), "BOTH": (True, True),
                   "NOT_USED": (False, False), "INTERNAL_TRANSFER": (True, False)}   # E1: from the parent, no purchase


def boundary_vs_tea(cost_basis: dict, tea_inputs: dict) -> list[dict]:
    """The plant boundary stated with the cost basis against what the TEA actually priced:
    a stream made on site must be supplied on site, a bought one bought (v1's defect)."""
    pb = cost_basis["configuration"].get("plant_boundary")
    if not pb:
        return [{"check": "Plant boundary", "result": "REPORTED",
                 "detail": "This cost basis states no plant boundary (saved before the workbook, 19 Nov)."}]
    q = (tea_inputs.get("request") or {}).get("quote_plant") or {}
    out = []
    for key, b in sorted(pb.items()):
        if not key.startswith("boundary."):
            continue
        stream, route = key.split(".", 1)[1], b.get("value")
        if route not in BOUNDARY_ROUTES:
            continue
        got = (stream in (q.get("on_site_supply") or {}), stream in (q.get("variable_opex") or {}))
        ok = got == BOUNDARY_ROUTES[route]
        out.append({"check": f"Plant boundary: {stream}", "result": "PASS" if ok else "FAIL",
                    "detail": f"stated {route}; the TEA has {'on-site supply' if got[0] else 'no on-site supply'} "
                              f"and {'a purchase' if got[1] else 'no purchase'}"})
    open_scopes = sorted(k.split(".", 1)[1] for k, b in pb.items()
                         if k.startswith("scope.") and b.get("value") == "UNKNOWN")
    scopes = ", ".join(f"{k.split('.', 1)[1]} {b.get('value')}" for k, b in sorted(pb.items()) if k.startswith("scope."))
    out.append({"check": "Plant boundary: CAPEX scope", "result": "REPORTED",
                "detail": scopes + (f". Not settled: {open_scopes}" if open_scopes else "")})
    return out


def _feed_detail(f: dict) -> str:
    def t(key):
        v = f.get(key)
        return "?" if v is None else f"{v:,.0f}"
    st = f.get("status")
    if st == "COVERED":
        return f"required {t('required_t_per_year')} t/yr, on site {t('on_site_t_per_year')} ({f.get('on_site_basis')})"
    if st == "COVERED_WITH_PURCHASE":
        return (f"required {t('required_t_per_year')} t/yr = on site {t('on_site_t_per_year')} ({f.get('on_site_basis')}) "
                f"+ bought {t('purchased_t_per_year')}")
    if st == "PURCHASED":
        return f"required {t('required_t_per_year')} t/yr; bought at a stated price" + (
            f", plus {t('on_site_t_per_year')} on site" if f.get("on_site_t_per_year") else "")
    if st == "SHORTFALL":
        return (f"required {t('required_t_per_year')} t/yr, on site {t('on_site_t_per_year')}: short "
                f"{t('shortfall_t_per_year')} t/yr, neither bought nor priced")
    if st == "NOT_COVERED":
        return f"required {t('required_t_per_year')} t/yr: neither on site nor bought"
    return f.get("detail") or str(st)


def failed(checks: list[dict]) -> list[str]:
    return [c["check"] for c in checks if c.get("result") == "FAIL"]


TEST_WORLD_LABEL = ("TEST review on a TEST project: a demonstration fixture's engineer reviewed a demonstration "
                    "fixture's project. Not an independent review.")


def review_counts(base_case: Optional[dict], *, test_world: bool = False) -> bool:
    """Whether a TEA run's review lets it feed an ELIGIBLE financing case and a published version.

    An appointed independent engineer's review always counts. A TEST review (a TEST fixture account) counts
    ONLY in a TEST world: a project whose owner is itself a TEST fixture company (JML 27 Nov 2026, India demo).
    It is then labelled TEST wherever it reaches. On any other project a TEST review unlocks nothing (19 Nov)."""
    basis = (base_case or {}).get("review_basis")
    return basis == "INDEPENDENT" or (test_world and basis == "TEST")


def review_standing(*, reviewer: dict, run_by: Optional[str], cost_basis_saved_by: Optional[str],
                    owner_tenant: str, appointed_ie: bool, test_account: bool = False) -> str:
    """INDEPENDENT, OWNER_INTERNAL or TEST, or ChainError. `reviewer` is the token payload.
    A test fixture account's review is TEST whatever its role: recorded and shown, never
    independent, so it promotes and publishes nothing (19 Nov 2026)."""
    uid = reviewer.get("user_id")
    if not uid:
        raise ChainError("NO_REVIEWER", "Sign in to review a TEA base case.")
    if uid in {run_by, cost_basis_saved_by}:
        raise ChainError("SELF_REVIEW", "The person who saved the cost basis or ran the TEA cannot review it.")
    company = reviewer.get("company_id") or reviewer.get("tenant_id")
    if appointed_ie and company and company != owner_tenant:
        return "TEST" if test_account else "INDEPENDENT"
    if company == owner_tenant and reviewer.get("business_function") in OWNER_REVIEW_FUNCTIONS:
        return "TEST" if test_account else "OWNER_INTERNAL"
    raise ChainError("NOT_A_REVIEWER", "A TEA base case is reviewed by an independent engineer appointed on "
                     "this project, or by the owner's finance or executive function.")


# ── 3. Financing case ──────────────────────────────────────────────────────────

FINANCING_TERMS = ("debt_eur", "interest_rate", "debt_tenor_years", "grant_eur")


def financing_record(*, project_id: str, owner_tenant: str, base_case: dict, terms: dict,
                     previous: Optional[dict], saved_by: str, case_id: Optional[str] = None,
                     supersedes: Optional[dict] = None, funding_plan: Optional[dict] = None,
                     gearing_policy: Optional[dict] = None) -> dict:
    """An ELIGIBLE financing case: may feed a returns version.
    `terms`: {name: {value, source, verification_status}} for FINANCING_TERMS.
    `previous`: the project's latest version (numbering); `supersedes`: the version of the
    SAME case this one replaces (a promoted draft), else `previous` when it is that case."""
    if base_case.get("state") != "verified":
        raise ChainError("TEA_NOT_REVIEWED", f"TEA base case {base_case.get('claim_id')} is "
                         f"{base_case.get('state')}: a financing case needs a reviewed (verified) base case.")
    if not base_case.get("cost_basis_version_id"):
        raise ChainError("TEA_NOT_FROM_COST_BASIS", "This TEA base case was not priced from a saved cost basis.")
    if ((base_case.get("tea_inputs") or {}).get("calculation_boundary") or {}).get("basis") != "QUOTE_LINES":
        raise ChainError("TEA_NOT_FROM_QUOTE_MODE", "This TEA priced a generic train, not the cost basis's own "
                         "lines (the v1 defect). Run the TEA again from the saved cost basis.")
    missing = [t for t in FINANCING_TERMS if t != "grant_eur" and t not in terms]
    if missing:
        raise ChainError("TERMS_MISSING", f"State {', '.join(missing)} with a source.")
    for name, term in terms.items():
        if name not in FINANCING_TERMS:
            raise ChainError("UNKNOWN_TERM", f"'{name}' is not a financing term.")
        if not str(term.get("source") or "").strip():
            raise ChainError("SOURCE_REQUIRED", f"'{name}' needs a source.")
    fci = float(base_case["capex_eur"])
    v = {t: (terms[t]["value"] if t in terms else 0) for t in FINANCING_TERMS}
    plan = funding_plan or {}
    uses_total = None
    if plan:
        from app.core import funding
        rec = funding.reconcile(plan, base_case=base_case, terms=terms, gearing_policy=gearing_policy)
        if rec["limitations"]:
            raise ChainError("FUNDING_UNRECONCILED", "; ".join(l["detail"] for l in rec["limitations"]))
        uses_total = rec["total_uses_eur"]
    ceiling = uses_total if uses_total else fci
    if float(v["debt_eur"]) + float(v["grant_eur"]) > ceiling:
        raise ChainError("DEBT_EXCEEDS_USES" if uses_total else "DEBT_EXCEEDS_FCI",
                         "Debt plus grant exceed the case's defined uses." if uses_total else
                         "Debt plus grant exceed the reviewed CAPEX.")
    record = {
        "version_id": str(uuid.uuid4()),
        "project_id": project_id,
        "owner_tenant_id": owner_tenant,
        "version_number": (previous["version_number"] + 1) if previous else 1,
        "tea_claim_id": base_case["claim_id"],
        "tea_cost_basis_hash": base_case["cost_basis_hash"],
        "fci_eur": fci,
        "debt_eur": float(v["debt_eur"]),
        "interest_rate": float(v["interest_rate"]),
        "debt_tenor_years": int(v["debt_tenor_years"]),
        "grant_eur": float(v["grant_eur"]),
        "terms": _terms(terms),
        "supersedes_version_id": (supersedes or previous or {}).get("version_id"),
        "saved_by": saved_by,
        "case_id": case_id or (supersedes or {}).get("case_id") or str(uuid.uuid4()),
        "status": "ELIGIBLE",
        "limitations": [],
        "funding_plan": plan,
        "uses_total_eur": uses_total,
        "currency": run_currency(base_case),        # the amounts above are in the run's currency (alembic 135)
    }
    record["content_sha256"] = _financing_hash(record)
    return record


def _terms(terms: dict) -> dict:
    # the workbook's date and standing (TERM_SHEET, ...): what the CFO declared, not a verification
    return {t: {"value": terms[t]["value"], "source": terms[t]["source"],
                "verification_status": terms[t].get("verification_status") or "ASSUMPTION",
                **{k: terms[t][k] for k in ("as_of", "standing") if terms[t].get(k)}}
            for t in terms}


def _financing_hash(record: dict) -> str:
    return sha256({k: record.get(k) for k in (
        "project_id", "version_number", "tea_claim_id", "tea_cost_basis_hash", "fci_eur", "debt_eur",
        "interest_rate", "debt_tenor_years", "grant_eur", "terms", "supersedes_version_id", "case_id",
        "status", "limitations", "funding_plan", "uses_total_eur")}
                  # a case saved before alembic 135 has no currency (EUR): its hash is the one it was saved with
                  | ({"currency": record["currency"]} if record.get("currency") else {}))


def financing_draft_record(*, project_id: str, owner_tenant: str, case_id: Optional[str],
                           base_case: Optional[dict], terms: dict, previous: Optional[dict],
                           case_latest: Optional[dict], saved_by: str,
                           extra_limitations: Iterable = (), funding_plan: Optional[dict] = None,
                           gearing_policy: Optional[dict] = None, test_world: bool = False) -> dict:
    """A DRAFT financing case: recorded with its limitations stated, used by nothing until promoted.
    A draft may lack a TEA run, terms and fixed capital, and may exceed it; it may not hold a
    term without a source or a term GEX does not know."""
    for name, term in terms.items():
        if name not in FINANCING_TERMS:
            raise ChainError("UNKNOWN_TERM", f"'{name}' is not a financing term.")
        if not str(term.get("source") or "").strip():
            raise ChainError("SOURCE_REQUIRED", f"'{name}' needs a source.")
    record = {
        "version_id": str(uuid.uuid4()),
        "project_id": project_id,
        "owner_tenant_id": owner_tenant,
        "version_number": (previous["version_number"] + 1) if previous else 1,
        "tea_claim_id": (base_case or {}).get("claim_id"),
        "tea_cost_basis_hash": (base_case or {}).get("cost_basis_hash"),
        "fci_eur": float(base_case["capex_eur"]) if base_case and base_case.get("capex_eur") else None,
        "debt_eur": _val(terms, "debt_eur", float),
        "interest_rate": _val(terms, "interest_rate", float),
        "debt_tenor_years": _val(terms, "debt_tenor_years", int),
        "grant_eur": _val(terms, "grant_eur", float) or 0.0,
        "terms": _terms(terms),
        "supersedes_version_id": (case_latest or {}).get("version_id"),
        "saved_by": saved_by,
        "case_id": case_id or (case_latest or {}).get("case_id") or str(uuid.uuid4()),
        "status": "DRAFT",
        "currency": run_currency(base_case) if base_case else None,
        "limitations": draft_limitations(base_case, terms, test_world=test_world) + list(extra_limitations),
        "funding_plan": funding_plan or {},
        "uses_total_eur": None,
    }
    if funding_plan:
        from app.core import funding
        rec = funding.reconcile(funding_plan, base_case=base_case, terms=terms, gearing_policy=gearing_policy)
        known = {l["code"] for l in record["limitations"]}
        record["limitations"] += [l for l in rec["limitations"] if l["code"] not in known]
        record["uses_total_eur"] = rec["total_uses_eur"] or None
    record["content_sha256"] = _financing_hash(record)
    return record


def _val(terms: dict, name: str, cast):
    return cast(terms[name]["value"]) if name in terms else None


def draft_limitations(base_case: Optional[dict], terms: dict, *, test_world: bool = False) -> list[dict]:
    """What stops a draft from being ELIGIBLE, each stated (re-checked again at promotion)."""
    out = []
    if not base_case:
        out.append({"code": "NO_TEA_RUN", "detail": "No TEA run is named: fixed capital is unknown."})
    else:
        if base_case.get("state") != "verified" or not review_counts(base_case, test_world=test_world):
            out.append({"code": "TEA_NOT_INDEPENDENTLY_REVIEWED",
                        "detail": f"TEA run {base_case.get('claim_id')} is {base_case.get('state')}, review "
                                  f"{base_case.get('review_basis') or 'none'}."})
        if ((base_case.get("tea_inputs") or {}).get("calculation_boundary") or {}).get("basis") != "QUOTE_LINES":
            out.append({"code": "TEA_NOT_FROM_QUOTE_MODE", "detail": "The TEA run did not price the cost basis's own lines."})
    missing = [t for t in FINANCING_TERMS if t != "grant_eur" and t not in terms]
    if missing:
        out.append({"code": "TERMS_MISSING", "detail": f"Not stated: {', '.join(missing)}."})
    return out


def promotion_record(*, draft: dict, base_case: Optional[dict], previous: dict, saved_by: str,
                     gearing_policy: Optional[dict] = None, test_world: bool = False) -> dict:
    """Promote a DRAFT to ELIGIBLE: a new version of the same case, on the 124 rules. A limitation
    the draft carries that only a new draft can clear (unreconciled grants) refuses it."""
    if draft.get("status") != "DRAFT":
        raise ChainError("NOT_A_DRAFT", "Only a draft is promoted.")
    sticky = [l for l in draft.get("limitations") or [] if l["code"] in STICKY_LIMITATIONS]
    if sticky:
        raise ChainError("DRAFT_HAS_OPEN_LIMITATIONS", "; ".join(l["detail"] for l in sticky)
                         + " Save a corrected draft first.")
    if not base_case:
        raise ChainError("NO_TEA_RUN", "Name the independently reviewed TEA run in a new draft first.")
    if not review_counts(base_case, test_world=test_world):
        raise ChainError("REVIEW_NOT_INDEPENDENT", f"TEA run {base_case.get('claim_id')} has review "
                         f"{base_case.get('review_basis') or 'none'}: promotion needs an independent review.")
    terms = {t: {k: v for k, v in term.items()} for t, term in (draft.get("terms") or {}).items()}
    return financing_record(project_id=draft["project_id"], owner_tenant=draft["owner_tenant_id"],
                            base_case=base_case, terms=terms, previous=previous, saved_by=saved_by,
                            case_id=draft["case_id"], supersedes=draft, funding_plan=draft.get("funding_plan") or {},
                            gearing_policy=gearing_policy)


STICKY_LIMITATIONS = ("GRANTS_UNRECONCILED", "STACK_DEBT_UNRECONCILED")


# ── 4. Returns inputs from the chain ───────────────────────────────────────────

def _index_band_capital(base_case: dict, fci: float, ccy: str) -> tuple[Optional[float], Optional[str]]:
    """The capital at the top of this run's cost-index band, or the reason there is none.

    Read through `core.index_band`, the one reading, so the returns decision and the funding
    decision (`funding.index_exposure`) cannot price two different plants from one band.
    """
    from app.core import index_band as ibm
    expected, high, refusal = ibm.capital(ibm.read(base_case), fci=fci, ccy=ccy)
    return (high, None) if refusal is None else (None, refusal)


def returns_inputs(*, cost_basis: dict, base_case: dict, financing: dict, stated: dict,
                   project_capex_eur: Optional[float], approved_gearing: Optional[dict],
                   previous: Optional[dict] = None, test_world: bool = False,
                   evaluation_basis: Optional[dict] = None) -> dict:
    """Engine inputs, source versions, checks and remaining assumptions.

    `stated`: {field: {value, source, verification_status}} for every ReturnsRequest
    field that is NOT a chain field (revenue price, tax, depreciation, hurdle ...).
    """
    if financing.get("status", "ELIGIBLE") != "ELIGIBLE":
        raise ChainError("FINANCING_DRAFT", "This financing case is a draft: promote it (an independently "
                         "reviewed TEA run, every term with a source) before a returns version uses it.")
    if financing["tea_claim_id"] != base_case["claim_id"]:
        raise ChainError("CHAIN_BROKEN", "The financing case cites another TEA base case.")
    if base_case.get("state") != "verified":
        raise ChainError("TEA_NOT_REVIEWED", "The TEA base case is no longer verified.")
    if base_case.get("cost_basis_version_id") != cost_basis["version_id"]:
        raise ChainError("CHAIN_BROKEN", "The TEA base case was priced from another cost basis.")
    # JML, 18 Nov 2026: a version is published as reviewed only after the designated review,
    # i.e. by an independent engineer appointed on the project. An owner's own review is recorded
    # and shown, but publishes nothing.
    if not review_counts(base_case, test_world=test_world):
        raise ChainError("REVIEW_NOT_INDEPENDENT", "Only a TEA base case reviewed by an appointed independent "
                         "engineer can be published to readers. This one is "
                         f"{base_case.get('review_basis') or 'unreviewed'}.")
    tea_checks = cost_basis_vs_tea(cost_basis, base_case)
    if failed(tea_checks):
        raise ChainError("CHECKS_FAILED", "These checks fail: " + "; ".join(failed(tea_checks))
                         + ". Correct the cost basis or the TEA inputs and run the TEA again.")
    conflicts = sorted(set(stated) & set(CHAIN_FIELDS))
    if conflicts:
        raise ChainError("CHAIN_CONFLICT", f"{', '.join(conflicts)} come from the chain and cannot be stated.")
    for name, term in stated.items():
        if not str(term.get("source") or "").strip():
            raise ChainError("SOURCE_REQUIRED", f"'{name}' needs a source.")

    ccy = chain_currency(cost_basis=cost_basis, base_case=base_case, financing=financing)
    check_evaluation_basis(cost_basis, evaluation_basis)       # the cost basis is still on the basis in force
    cfg, product = cost_basis["configuration"], cost_basis["result"]["product"]
    annual_t = product["nameplate_t_per_year"] * cfg["capacity_factor"]
    chain = {
        "fci_eur": float(base_case["capex_eur"]),
        "opex_y1_eur": float(base_case["opex_eur_per_year"]),
        "operating_years": int(cfg["project_life_years"]),
        "debt_eur": financing["debt_eur"],
        "interest_rate": financing["interest_rate"],
        "debt_tenor_years": financing["debt_tenor_years"],
        "grant_eur": financing["grant_eur"],
    }
    if evaluation_basis is not None:
        # D1/D2: the engine echoes the currency and discounts the project at the owner's rate (the same rate the
        # TEA used); the WACC it derives from the capital stack is reported beside it, not used for the NPV.
        chain["currency"] = ccy
        chain["discount_rate"] = float(evaluation_basis["rate"])
    # R7, the returns half (7 Dec 2026): the run's own cost-index band reaches the return, not only
    # the capital decision. The engine prices the same plant at the band's top and reports the
    # UNLEVERED figures; the levered ones are withheld there, with their reason. A band that cannot
    # be used sends nothing and says why in the checks below -- never a figure, never a silent omission.
    band_high, band_refusal = _index_band_capital(base_case, chain["fci_eur"], ccy)
    if band_high is not None:
        chain["index_high_fci"] = band_high
    values = {k: v["value"] for k, v in stated.items()}
    price = values.pop("product_price_eur_t", None)
    if price is None and "revenue_y1_eur" not in values:
        raise ChainError("PRICE_REQUIRED", f"State the product price ({ccy}/t) with its source.")
    if price is not None:
        values["revenue_y1_eur"] = float(price) * annual_t
    inputs = {**values, **chain}

    checks = [
        _identity("TEA base case reviewed", base_case.get("state") == "verified",
                  f"{base_case['claim_id']} {base_case.get('review_basis') or ''}".strip()),
        _identity("TEA priced from the cited cost basis",
                  base_case.get("cost_basis_sha256") == cost_basis["content_sha256"],
                  f"cost basis v{cost_basis['version_number']}"),
        _identity("Financing case on this TEA base case", financing["tea_cost_basis_hash"] ==
                  base_case["cost_basis_hash"], f"financing v{financing['version_number']}"),
        _identity("FCI = reviewed TEA CAPEX", inputs["fci_eur"] == float(base_case["capex_eur"]),
                  f"{ccy} {inputs['fci_eur']:,.0f}"),
        _identity("OPEX year 1 = reviewed TEA OPEX", inputs["opex_y1_eur"] == float(base_case["opex_eur_per_year"]),
                  f"{ccy} {inputs['opex_y1_eur']:,.0f}/yr"),
        _identity("Operating years = cost basis project life", inputs["operating_years"] == cfg["project_life_years"],
                  f"{inputs['operating_years']} years"),
        _identity("Debt + grant within FCI", inputs["debt_eur"] + inputs["grant_eur"] <= inputs["fci_eur"],
                  f"{ccy} {inputs['debt_eur'] + inputs['grant_eur']:,.0f} of {inputs['fci_eur']:,.0f}"),
        {"check": "Revenue volume", "result": "REPORTED",
         "detail": f"{product['nameplate_t_per_year']:,.0f} t/yr nameplate x capacity factor "
                   f"{cfg['capacity_factor']} = {annual_t:,.0f} t/yr sold"
                   + ("" if price is not None else " (revenue stated directly, not from price x volume)")},
        # the project record's CapEx is EUR (projects.capex_eur): compared only with a EUR chain (D1)
        _diff("Project record CAPEX vs reviewed TEA CAPEX", "project_record_eur", project_capex_eur,
              "tea_eur", inputs["fci_eur"], ccy) if ccy == "EUR" or project_capex_eur is None else
        {"check": "Project record CAPEX vs reviewed TEA CAPEX", "result": "REPORTED",
         "detail": f"Not compared: the project record states CapEx in EUR, this chain is in {ccy}."},
    ]
    checks.append({"check": "Returns at the top of the cost-index band", "result": "REPORTED",
                   "detail": (f"Priced at {ccy} {band_high:,.0f} construction "
                              f"({(band_high / inputs['fci_eur'] - 1):+.2%} on the reviewed TEA capital); "
                              f"the unlevered return only -- the levered return needs the overrun's "
                              f"funding decided."
                              if band_high is not None else
                              f"Not priced: {band_refusal} The published return is at the expected "
                              f"capital alone.")})
    if base_case.get("review_basis") == "TEST":
        checks.insert(0, {"check": "Review basis", "result": "REPORTED", "test_fixture": True, "detail": TEST_WORLD_LABEL})
    gearing = inputs["debt_eur"] / inputs["fci_eur"]
    if approved_gearing:
        checks.append({"check": "Gearing vs approved reference", "result": "REPORTED",
                       "case_gearing": round(gearing, 4), "reference": approved_gearing.get("value"),
                       "reference_id": approved_gearing.get("ref_id"),
                       "detail": f"Case {gearing:.1%} vs reference {approved_gearing.get('value'):.1%} "
                                 f"({approved_gearing.get('source')}). Reported, not a limit."})

    source_versions = {
        "cost_basis": {"version_id": cost_basis["version_id"], "version_number": cost_basis["version_number"],
                       "content_sha256": cost_basis["content_sha256"],
                       "catalogue_sha256": cost_basis["catalogue_sha256"],
                       "saved_by": cost_basis["saved_by"], "saved_at": str(cost_basis.get("saved_at"))},
        "tea_base_case": {"claim_id": base_case["claim_id"], "cost_basis_hash": base_case["cost_basis_hash"],
                          "engine": base_case.get("engine"), "engine_version": base_case.get("engine_version"),
                          "result_status": base_case.get("result_status"), "run_by": base_case.get("run_by"),
                          "reviewed_by": base_case.get("approved_by"),
                          "review_basis": base_case.get("review_basis"),
                          "reviewed_at": base_case.get("reviewed_at"),
                          "review_conditions": base_case.get("review_conditions")},
        "financing_case": {"version_id": financing["version_id"], "version_number": financing["version_number"],
                           "content_sha256": financing["content_sha256"], "saved_by": financing["saved_by"]},
    }
    remaining = [{"name": k, "value": v["value"], "source": v["source"],
                  "verification_status": v.get("verification_status") or "ASSUMPTION"} for k, v in sorted(stated.items())]
    remaining += [{"name": f"financing.{k}", **v} for k, v in sorted(financing["terms"].items())
                  if (v.get("verification_status") or "ASSUMPTION") != "VERIFIED"]
    remaining += tea_stated_assumptions(base_case)
    remaining += [{"name": f"cost_basis.{k}", "value": cfg[k], "source": f"cost basis v{cost_basis['version_number']}",
                   "verification_status": "DECLARED"} for k in (
                       "power_price_eur_mwh", "capacity_factor", "contingency_pct", "wacc_pct", "project_life_years")]
    checks += [{**c, "check": f"TEA: {c['check']}"} for c in tea_checks
               if not c["check"].startswith("TEA priced from this saved cost basis")]
    out = {"inputs": inputs, "source_versions": source_versions, "checks": checks, "remaining_assumptions": remaining,
           "currency": ccy}
    ref = idc_reference(financing)
    if ref:
        out["idc_reference"] = ref
    if previous is not None:
        out["reconciliation_vs_previous"] = versus_previous(previous, inputs)
    return out


IDC_AUTHORITY = ("Interest during construction has two views and each is labelled. The financing case's Sources and "
                 "Uses carries it as a USE: quarterly, on each tranche's opening balance, capitalised and funded by the "
                 "plan's sources. The returns engine carries it as EQUITY CASH: annual, on each year's opening debt before "
                 "COD, paid by equity. They are different measures of different things and are not expected to agree; "
                 "Sources and Uses is the authority for what must be funded.")


def idc_reference(financing: dict) -> Optional[dict]:
    """The case's IDC use as the funding plan states it (calculated by the engine, or typed), for comparison."""
    for u in (financing.get("funding_plan") or {}).get("uses") or []:
        if u.get("kind") == "FINANCING_COSTS" and u.get("component") == "IDC":
            return {"amount": float(u["amount_eur"]), "standing": u.get("standing") or "STATED", "source": u.get("source")}
    return None


def idc_check(ref: dict, result: dict, ccy: str) -> dict:
    """Sources and Uses against the returns engine, both stated, neither passed or failed (a disclosure, not a verdict)."""
    theirs = result.get("idc_eur")
    out = {"check": "Interest during construction: Sources and Uses vs returns engine", "result": "REPORTED",
           "unit": ccy,
           "detail": (f"Sources and Uses {ref['amount']:,.0f} ({ref['standing'].lower()}); "
                      + (f"returns engine {float(theirs):,.0f}. " if theirs is not None else
                         "the returns engine states none for this case (screening case). ") + IDC_AUTHORITY)}
    if theirs is not None:
        out["difference"] = round(float(theirs) - ref["amount"], 2)
        out["difference_pct"] = round((float(theirs) - ref["amount"]) / ref["amount"], 4) if ref["amount"] else None
    return out


def versus_previous(previous: dict, inputs: dict) -> dict:
    """What changed against the version this one supersedes (stored figures only, nothing recomputed)."""
    prev_in, prev_res = previous.get("inputs") or {}, previous.get("results") or {}
    rows = [{"item": k, "previous": prev_in.get(k), "this": inputs.get(k)}
            for k in ("fci_eur", "opex_y1_eur", "revenue_y1_eur", "operating_years", "debt_eur",
                      "interest_rate", "debt_tenor_years", "grant_eur", "tax_rate", "cost_of_equity")
            if prev_in.get(k) != inputs.get(k)]
    w = previous.get("withdrawal")
    return {"previous_version_id": previous["version_id"], "previous_version_number": previous["version_number"],
            "previous_content_sha256": previous["content_sha256"],
            "previous_withdrawn": bool(w), "previous_withdrawal_reason": (w or {}).get("reason"),
            "previous_results": {k: prev_res.get(k) for k in ("unlevered_irr", "levered_irr", "npv_unlevered_eur",
                                                              "npv_levered_eur")},
            "inputs_changed": rows}


# ── The Returns page sandbox (JML, 24 Nov 2026) ─────────────────────────────────
# Returns are published from the chain only. The Returns page keeps a what-if calculator, seeded here
# from the chain so it starts from the same figures a published version would carry, each with its
# source. It never publishes. `publishable` says whether step 4 could publish now, and if not, why.

_DEAD = ("superseded", "rejected", "expired", "failed")


def _run_word(base: dict) -> str:
    if base.get("state") == "verified":
        return f"{base['claim_id']}, reviewed ({(base.get('review_basis') or '').lower() or 'basis not recorded'})"
    return f"{base['claim_id']}, {str(base.get('state') or '').upper()}, not reviewed"


def returns_seed(bases: list[dict], financing: list[dict], cost_bases: list[dict], *,
                 test_world: bool = False) -> dict:
    live = sorted((b for b in bases if b.get("state") not in _DEAD and b.get("cost_basis_version_id")),
                  key=lambda b: str(b.get("created_at")))
    eligible = sorted((f for f in financing if f.get("status") == "ELIGIBLE"
                       and financing_standing(f, bases, financing, test_world=test_world)["standing"] != "SUPERSEDED"),
                      key=lambda f: str(f.get("saved_at")))
    fin = eligible[-1] if eligible else None
    by_claim = {b["claim_id"]: b for b in bases}
    tea = by_claim.get(fin["tea_claim_id"]) if fin else None
    if tea is None or tea.get("state") in _DEAD:
        tea = live[-1] if live else None
    reasons, fields = [], {}
    if tea is None:
        return {"publishable": False, "reasons": ["No TEA run from a saved cost basis."], "fields": {},
                "tea_claim_id": None, "financing_version_id": None}
    cb = next((c for c in cost_bases if c.get("version_id") == tea.get("cost_basis_version_id")), None)
    fields["fci_eur"] = {"value": float(tea["capex_eur"]), "source": f"TEA {_run_word(tea)}: fixed capital"}
    fields["opex_y1_eur"] = {"value": float(tea["opex_eur_per_year"]), "source": f"TEA {_run_word(tea)}: operating cost"}
    if cb:
        fields["operating_years"] = {"value": int(cb["configuration"]["project_life_years"]),
                                     "source": f"cost basis v{cb['version_number']}: project life"}
    if not (tea.get("state") == "verified" and review_counts(tea, test_world=test_world)):
        reasons.append(f"TEA {tea['claim_id']} is not independently reviewed.")
    if fin is None:
        reasons.append("No ELIGIBLE financing case.")
    else:
        stale = fin["tea_claim_id"] != tea["claim_id"]
        tag = (f"financing case v{fin['version_number']} (cites {fin['tea_claim_id']}, not the current TEA run)"
               if stale else f"financing case v{fin['version_number']}")
        if stale:
            reasons.append(f"The ELIGIBLE financing case v{fin['version_number']} cites {fin['tea_claim_id']}, "
                           f"which is no longer the current TEA run.")
        for k in ("debt_eur", "interest_rate", "debt_tenor_years", "grant_eur"):
            if fin.get(k) is not None:
                fields[k] = {"value": float(fin[k]) if k != "debt_tenor_years" else int(fin[k]), "source": tag}
    return {"publishable": not reasons, "reasons": reasons, "fields": fields, "tea_claim_id": tea["claim_id"],
            "financing_version_id": fin["version_id"] if fin else None, "currency": run_currency(tea)}


# ── One standing for a financing case (JML, 24 Nov 2026) ───────────────────────
# A stored case is immutable, so its stored `status` says what it was when saved. Whether it may
# feed a returns version NOW is derived here, once, and every screen shows this word, not the
# stored one: the same rules returns_inputs enforces at publication.

def financing_standing(fin: dict, bases: list[dict], financing: list[dict], *, test_world: bool = False) -> dict:
    by_claim = {b["claim_id"]: b for b in bases}
    reasons = []
    later = [f for f in financing if f.get("case_id") == fin.get("case_id")
             and int(f.get("version_number") or 0) > int(fin.get("version_number") or 0)]
    if later:
        return {"standing": "SUPERSEDED", "reasons": [f"Replaced by v{max(int(f['version_number']) for f in later)} "
                                                      "of the same case."]}
    if fin.get("status") != "ELIGIBLE":
        return {"standing": "DRAFT", "reasons": [l.get("detail", str(l)) for l in fin.get("limitations") or []]
                or ["A draft: promote it before a returns version uses it."]}
    tea = by_claim.get(fin.get("tea_claim_id"))
    if tea is None:
        reasons.append(f"Cites TEA run {fin.get('tea_claim_id')}, which is not on this project's chain.")
    elif tea.get("state") in _DEAD:
        reasons.append(f"Cites TEA run {tea['claim_id']}, which is {tea['state']}.")
    elif tea.get("state") != "verified":
        reasons.append(f"Cites TEA run {tea['claim_id']}, which is {tea.get('state')}, not reviewed.")
    elif not review_counts(tea, test_world=test_world):
        reasons.append(f"TEA run {tea['claim_id']} is reviewed {(tea.get('review_basis') or 'without a basis').lower()}"
                       ", not by an appointed independent engineer.")
    out = {"standing": "NOT_ELIGIBLE" if reasons else "ELIGIBLE", "reasons": reasons}
    if not reasons and (tea or {}).get("review_basis") == "TEST":
        out["test_fixture"] = True
        out["reasons"] = [TEST_WORLD_LABEL]
    return out
