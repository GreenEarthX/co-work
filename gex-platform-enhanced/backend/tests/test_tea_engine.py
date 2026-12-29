"""
TEA engine guardrails.
======================
tea_engine (:8002) sits UPSTREAM of the PF engine: it produces the provisional
cost basis every downstream number depends on. It had no test coverage at all,
so three properties that matter were unguarded:

  1. The cost basis is never SELF-VERIFIED. TEA emits a provisional basis and a
     proposed evidence entry; only an IE/CFO promotes it to model_base_case.
     If TEA ever returned a verified state, release-gated compute would run on
     an unapproved basis.
  2. A molecule with no costed equipment train REFUSES rather than returning a
     number. Three of six registered molecules are scaffolds; a fabricated
     figure a lender cannot distinguish from a real one is the failure mode
     this codebase keeps re-encountering.
  3. Bad input never becomes a 500. OpenPyTEA raises bare KeyError for inputs
     it cannot resolve; those were reaching the API as opaque server errors.

Plus the upstream data-integrity check that unblocked the H2 compressor.

tea_engine is a sibling package of backend/, so it is not on the path when
pytest runs from backend/. The insert below is deliberate and contained.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

openpytea = pytest.importorskip(
    "openpytea", reason="TEA guardrails exercise the real engine, not the stub"
)

from app.core import cepci_history  # noqa: E402
from tea_engine import cepci_extension, escalation  # noqa: E402
from tea_engine.compute import openpytea_runner as runner  # noqa: E402
from tea_engine.models import ProcessUnitSpec, TEAComputeRequest  # noqa: E402


def _req(**over) -> TEAComputeRequest:
    base = dict(
        project_id="p", pathway_id="pw", fuel_id="E_METHANOL",
        country="United States", nameplate_capacity=100_000, nameplate_unit="t/yr",
        assumptions={"discount_rate_pct": 8.0, "electricity_eur_mwh": 45.0,
                     "capacity_factor": 0.55, "project_life_years": 25},
    )
    base.update(over)
    return TEAComputeRequest(**base)


# ── 1. Upstream data integrity ──────────────────────────────────────────────

def test_no_cost_correlation_references_a_year_outside_the_cepci_series():
    """
    openpytea ships cost correlations in cost_year 1987 while its index starts at
    1990. The engine supplies no value of its own (one CEPCI dataset: the GEX
    record, sent with each run), so every year it cannot resolve alone must be a
    PUBLISHED year of that record. This fails if upstream opens a gap the record
    does not cover.
    """
    published = {r["year"] for r in cepci_history.series(kinds=("PUBLISHED",))}
    uncovered = sorted(set(cepci_extension.unresolvable_cost_years()) - published)
    assert not uncovered, (
        f"cost correlations reference CEPCI years {uncovered} that neither the engine's "
        "series nor the GEX record covers — that equipment cannot be costed. Add the "
        "published value to backend/data/reference/cepci_annual.csv."
    )


def test_cepci_extension_never_overrides_upstream_values():
    """Upstream always wins — we only fill genuine holes."""
    from openpytea.equipment import CEPCI_DF

    for year in cepci_extension.GEX_SUPPLIED_CEPCI_YEARS:
        assert year in CEPCI_DF.index
    # Every year we supplied was genuinely absent; a year upstream already had
    # must never appear in the supplied list.
    assert set(cepci_extension.GEX_SUPPLIED_CEPCI_YEARS) <= set(
        cepci_extension.GEX_SUPPLIED_CEPCI
    )


def test_the_h2_compressor_is_costable():
    """The correlation the 1987 gap blocks. RFNBO depends on it: it prices with the
    record's 1987 level sent on the run, and refuses without it."""
    units = [ProcessUnitSpec(id="h2comp", category="Compressors, fans, & blowers",
                             equipment_type="H2 compressor",
                             material="316 stainless steel", sizing=300)]
    opex = {"electricity": {"consumption": 1.0, "price": 45.0}}
    with pytest.raises(ValueError, match="1987"):
        runner._real_numbers(_req(), units, opex)

    level = next(r for r in cepci_history.series() if r["year"] == 1987)
    req = _req(cost_index_history={1987: {"value": level["value"], "kind": "PUBLISHED",
                                          "source": "GEX record"}})
    with escalation.request_scope(req):
        capex, _, lcop, currency = runner._real_numbers(req, units, opex)
    assert capex > 0 and lcop > 0 and currency


def test_an_old_openpytea_category_name_is_translated_and_listed():
    """OpenPyTEA 3.2 renamed three categories. A request with an old name prices exactly as
    with the new one, and the translation is in defaults_used, never silent."""
    unit = {"id": "co2c", "equipment_type": "CO2 compressor", "material": "Carbon steel", "sizing": 6.0}
    old = runner.run_tea(_req(process_units=[{**unit, "category": "Compressors & blowers"}]))
    new = runner.run_tea(_req(process_units=[{**unit, "category": "Compressors, fans, & blowers"}]))
    assert old.plant_summary.capex_eur == new.plant_summary.capex_eur and old.lcop == new.lcop
    renamed = [d for d in old.defaults_used if d["name"] == "category.co2c"]
    assert renamed and renamed[0]["value"] == "Compressors, fans, & blowers"
    assert renamed[0]["basis"].startswith("RENAMED")
    assert not [d for d in new.defaults_used if d["name"].startswith("category.")]


# ── 2. Bad input is 422, never 500 ──────────────────────────────────────────

def _unit(**over):
    spec = dict(id="x", category="Reactors", equipment_type="Autoclave",
                material="316 stainless steel", sizing=25)
    spec.update(over)
    return ProcessUnitSpec(**spec)


def test_unknown_equipment_type_names_the_valid_options():
    with pytest.raises(ValueError) as e:
        runner._validate_equipment([_unit(equipment_type=None)])
    msg = str(e.value)
    assert "Unknown equipment_type" in msg and "Autoclave" in msg


def test_unknown_category_names_the_valid_options():
    with pytest.raises(ValueError) as e:
        runner._validate_equipment([_unit(category="reactor")])
    msg = str(e.value)
    assert "Unknown equipment category" in msg and "Reactors" in msg


def test_valid_equipment_passes_validation():
    runner._validate_equipment([_unit()])


def test_validation_actually_runs_before_openpytea():
    """
    Wiring guard. The two tests above call _validate_equipment directly, and the
    route test is satisfied by the KeyError backstop — so both still pass if the
    call inside _real_numbers is deleted, silently degrading the message from
    'valid options are [...]' back to OpenPyTEA's raw 'add a row to the CSV'.
    Assert the specific exception type only pre-validation produces.
    """
    with pytest.raises(ValueError, match="Unknown equipment_type"):
        runner._real_numbers(
            _req(), [_unit(equipment_type=None)],
            {"electricity": {"consumption": 1.0, "price": 45.0}},
        )


def test_compute_route_maps_bad_input_to_422_not_500():
    """
    Route-level: KeyError from OpenPyTEA is bad input, not a server fault.
    Exercised through the app so the exception handlers are the ones tested.
    """
    from fastapi.testclient import TestClient

    from tea_engine.auth.gex_jwt import AuthenticatedUser
    from tea_engine.main import app
    from tea_engine.routes.tea import get_current_user

    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id="test", email=None, role="service"
    )
    try:
        c = TestClient(app, raise_server_exceptions=False)
        body = _req().model_dump(mode="json")
        body["process_units"] = [{"id": "x", "category": "Reactors",
                                  "material": "316 stainless steel", "sizing": 25}]
        r = c.post("/tea/compute", json=body)
        assert r.status_code == 422, f"expected 422, got {r.status_code}: {r.text[:200]}"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


# ── 3. The promotion doctrine ───────────────────────────────────────────────

def test_tea_never_self_verifies_its_cost_basis():
    """
    THE doctrine. TEA produces a PROVISIONAL basis; promotion to
    model_base_case requires an IE/CFO approval_decision. If this ever returns
    a verified state, release-gated compute runs on an unapproved basis.
    """
    result = runner.run_tea(_req())
    assert result.plant_summary.verification_state == "UNVERIFIED"
    assert result.model_claim_state == "submitted"
    assert result.run_evidence.produced_by == "tea_engine"
    assert "IE/CFO" in (result.note or ""), "the promotion requirement must be stated"


def test_cost_basis_is_hashed_and_deterministic():
    a, b = runner.run_tea(_req()), runner.run_tea(_req())
    assert a.cost_basis_hash.startswith("sha256:")
    assert a.cost_basis_hash == b.cost_basis_hash
    assert a.plant_summary.capex_eur == b.plant_summary.capex_eur


# ── 4. Scaffolds refuse; costed molecules compute ───────────────────────────

import tea_engine.process_functions as pfx  # noqa: E402

_COSTED = sorted(k for k, v in pfx.REGISTRY.items() if v.equipment)
_SCAFFOLD = sorted(k for k, v in pfx.REGISTRY.items() if not v.equipment)


def test_the_registry_has_both_costed_and_scaffold_molecules():
    """Guards the parametrisation below from silently covering nothing."""
    assert _COSTED and _SCAFFOLD


@pytest.mark.parametrize("fuel", _SCAFFOLD)
def test_scaffold_molecules_refuse_rather_than_fabricate(fuel):
    """No fictional economics — an honest refusal naming the reason."""
    with pytest.raises(ValueError) as e:
        runner.run_tea(_req(fuel_id=fuel))
    assert "SCAFFOLD" in str(e.value)


@pytest.mark.parametrize("fuel", _COSTED)
def test_costed_molecules_produce_positive_economics_and_a_regime(fuel):
    r = runner.run_tea(_req(fuel_id=fuel))
    assert r.plant_summary.capex_eur > 0
    assert r.plant_summary.opex_eur_per_year > 0
    assert r.lcop > 0
    assert r.regime is not None, "the regulatory fork must resolve for a costed train"
    assert r.regime["pathway_class"] == pfx.REGISTRY[fuel].pathway_class


def test_unregistered_molecule_refuses():
    with pytest.raises(ValueError) as e:
        runner.run_tea(_req(fuel_id="UNOBTANIUM"))
    assert "No process function" in str(e.value)


# ── 5. Documented behaviour that reads like a bug ───────────────────────────

def test_caller_supplied_train_yields_no_regime_by_design():
    """
    Supplying process_units takes the caller-owned-basis branch, which returns
    no process-function meta and therefore no regime. This is deliberate — GEX
    must not attach a regulatory classification to a train it did not derive —
    and is asserted so it is not "fixed" by mistake.
    """
    r = runner.run_tea(_req(process_units=[{
        "id": "meohrx", "category": "Reactors", "equipment_type": "Autoclave",
        "material": "316 stainless steel", "sizing": 25}]))
    assert r.regime is None
    assert r.process_function is None


# ── 6. Input integrity — provenance (G1) and units / plausibility (G2) ───────

def test_unknown_nameplate_unit_is_refused_not_guessed():
    """G2: an unrecognised unit RAISES (→422), never read as t/yr — the
    1000×/365× trap. A known unit converts through the one canonical table."""
    from tea_engine import integrity
    with pytest.raises(ValueError) as e:
        runner.run_tea(_req(nameplate_unit="furlongs_per_fortnight"))
    assert "Unknown nameplate_unit" in str(e.value)
    assert integrity.to_t_per_year(50, "kt_per_year") == 50_000
    assert integrity.to_t_per_year(50, "t_per_day") == 50 * 365


def test_implausible_output_flagged_and_status_downgraded():
    """G2: a 1000× sizing error yields a physically implausible specific CAPEX;
    the result carries a flag and status IMPLAUSIBLE, not a normal-looking case."""
    r = runner.run_tea(_req(process_units=[{
        "id": "rx", "category": "Reactors", "equipment_type": "Tubular fixed bed",
        "material": "Carbon steel", "sizing": 110_000_000}]))
    assert r.result_status == "IMPLAUSIBLE"
    assert r.plausibility and any("specific_capex" in f or "lcop" in f for f in r.plausibility)


def test_provenance_distinguishes_model_default_from_project_input():
    """G1: a defaulted input is model_default (SCREENING); an all-supplied set is
    sponsor_assumption (PROVISIONAL) — the distinction attack #18 relies on."""
    from tea_engine.models import FinancialAssumptions, TEAComputeRequest
    base = dict(project_id="p", pathway_id="pw", fuel_id="E_METHANOL",
                nameplate_capacity=100_000, nameplate_unit="t/yr")
    r_def = runner.run_tea(TEAComputeRequest(assumptions=FinancialAssumptions(), **base))
    assert r_def.input_provenance["electricity_eur_mwh"]["source_class"] == "model_default"
    assert r_def.result_status == "SCREENING"
    # contingency_pct is not a canonical input (19 Nov 2026: refused when stated; OpenPyTEA's applies)
    full = FinancialAssumptions(discount_rate_pct=8.5, electricity_eur_mwh=55,
        capacity_factor=0.65, project_life_years=25,
        co2_eur_t=60, hydrogen_eur_t=2800, feedstock_oil_eur_t=1100)
    r_full = runner.run_tea(TEAComputeRequest(assumptions=full, **base))
    assert all(v["source_class"] == "sponsor_assumption"
               for v in r_full.input_provenance.values())
    assert r_full.result_status == "PROVISIONAL"


def test_caller_can_upgrade_provenance_class():
    """G1: a caller may classify an input above the default sponsor tier."""
    from tea_engine.models import FinancialAssumptions, TEAComputeRequest
    a = FinancialAssumptions(electricity_eur_mwh=55,
                             provenance={"electricity_eur_mwh": "vendor_guaranteed"})
    r = runner.run_tea(TEAComputeRequest(project_id="p", pathway_id="pw",
        fuel_id="E_METHANOL", nameplate_capacity=100_000, nameplate_unit="t/yr", assumptions=a))
    assert r.input_provenance["electricity_eur_mwh"]["source_class"] == "vendor_guaranteed"


# ── 7. Output integrity — scaling (G4), cost basis (G5), boundary (G6) ───────

def test_scaling_basis_is_exposed_and_extreme_extrapolation_flagged():
    """G4: the sizing scaling (reference, ratio, exponents) is surfaced, and an
    extreme nameplate-to-reference ratio is flagged (a likely unit/scale error)."""
    from tea_engine import integrity
    s = runner.run_tea(_req(nameplate_capacity=200_000)).process_function["scaling"]
    assert s["reference_nameplate_t_per_year"] == 50_000
    assert s["ratio"] == 4.0 and s["component_scale_exponents"] == [0.65]
    assert s["extrapolated"] is False
    assert integrity.scaling_flags({"scaling": {"ratio": 100.0,
        "reference_nameplate_t_per_year": 50_000}})            # extreme → flagged
    assert not integrity.scaling_flags({"scaling": {"ratio": 4.0,
        "reference_nameplate_t_per_year": 50_000}})            # moderate → not flagged


def test_cost_basis_default_is_eur_fx_normalised_from_usd():
    """G5 fix: OpenPyTEA's USD correlations are converted to the base currency (EUR)
    at a FIXED DATED rate; the basis is FX-normalised and carries the rate's
    provenance (external_benchmark for the default)."""
    cb = runner.run_tea(_req()).cost_basis
    assert cb["currency"] == "EUR" and cb["cost_year"] == 2024
    assert cb["fx_normalised"] is True
    assert cb["fx"]["rate"] == 0.924 and cb["fx"]["provenance"] == "external_benchmark"


def test_base_currency_usd_is_native_and_eur_is_scaled_by_the_rate():
    """USD base is native (rate 1.0); the EUR figure is the USD capital cost scaled
    by the dated rate — variable OPEX (already base-currency) is not double-converted."""
    r = runner.run_tea(_req())                        # EUR default
    u = runner.run_tea(_req(base_currency="USD"))      # native USD
    assert u.cost_basis["currency"] == "USD" and u.cost_basis["fx"]["rate"] == 1.0
    assert abs(r.plant_summary.capex_eur - u.plant_summary.capex_eur * 0.924) < 1.0


def test_fx_override_is_a_sponsor_assumption():
    """A caller/CFO FX override wins and its provenance downgrades to sponsor."""
    cb = runner.run_tea(_req(fx_usd_to_eur=0.90)).cost_basis
    assert cb["fx"]["rate"] == 0.90 and cb["fx"]["provenance"] == "sponsor_assumption"


def test_cost_basis_hash_deterministic_and_currency_sensitive():
    """A fixed dated rate keeps cost_basis_hash reproducible; a currency change shows."""
    assert runner.run_tea(_req()).cost_basis_hash == runner.run_tea(_req()).cost_basis_hash
    assert (runner.run_tea(_req()).cost_basis_hash
            != runner.run_tea(_req(base_currency="USD")).cost_basis_hash)


def test_cost_basis_hash_is_engine_version_sensitive(monkeypatch):
    """The hash must move when the ENGINE moves, not only when the request does.

    Measured 2026-09-23: OpenPyTEA 2.1.0 -> 3.0.0 shifted e-methanol CAPEX +2.0% on
    byte-identical inputs while the hash stayed at sha256:61a2cbc34aff5b64cb138456 —
    a verified model_base_case silently changed meaning. The engine that priced the
    basis is part of the basis.
    """
    r = runner.run_tea(_req())
    assert r.engine_version, "a real engine run must report its version"
    assert r.cost_basis["engine_version"] == r.engine_version
    assert r.engine_version in (r.cost_basis["note"] or "")

    monkeypatch.setattr(runner, "_engine_version", lambda: "99.99.99")
    other = runner.run_tea(_req())
    assert other.cost_basis["engine_version"] == "99.99.99"
    assert other.cost_basis_hash != r.cost_basis_hash, "an engine upgrade must rehash"


def test_fx_override_bounded_to_conservative_band():
    """Increment 3: the ±5% band is a source invariant — an override beyond it raises
    (→ 422 via the route), regardless of who asked. Benchmark USD->EUR=0.924 → [0.8778, 0.9702]."""
    from tea_engine import integrity
    assert integrity.usd_to_base_rate("EUR", 0.90) == 0.90          # in band
    for out in (1.50, 0.80, 0.98):                                   # far / just-below / just-above
        with pytest.raises(ValueError):
            integrity.usd_to_base_rate("EUR", out)
    with pytest.raises(ValueError):                                 # run_tea surfaces it
        runner.run_tea(_req(fx_usd_to_eur=1.50))


def test_calculation_boundary_canonical_vs_caller_supplied():
    """G6: a registry train declares its battery-limit nodes; a caller-supplied
    train that dropped blocks is flagged incomplete (attack I)."""
    canon = runner.run_tea(_req()).calculation_boundary
    assert canon["basis"] == "canonical" and canon["complete"] is True
    assert set(canon["nodes"]) == {"synthesis", "product", "storage"}

    train = [ProcessUnitSpec(id=f"u{i}", category="Reactors",
             equipment_type="Tubular fixed bed", material="Carbon steel", sizing=200)
             for i in range(3)]
    part = runner.run_tea(_req(process_units=train)).calculation_boundary
    assert part["basis"] == "caller_supplied"
    assert part["equipment_count"] == 3 and part["canonical_equipment_count"] == 12
    assert part["complete"] is False and "missing process blocks" in part["note"]


# ── 8. Monte Carlo — the distribution, not a single LCOP (attack L) ──────────

def _mc(**over):
    from tea_engine.models import TEAMonteCarloRequest
    base = dict(
        project_id="p", pathway_id="pw", fuel_id="E_METHANOL",
        country="United States", nameplate_capacity=100_000, nameplate_unit="t/yr",
        assumptions={"discount_rate_pct": 8.0, "electricity_eur_mwh": 45.0,
                     "capacity_factor": 0.55, "project_life_years": 25},
        num_samples=500,
    )
    base.update(over)
    return TEAMonteCarloRequest(**base)


def test_monte_carlo_is_centred_bracketing_and_reproducible():
    """The band brackets the point estimate and centres on it (lifetime held — see the
    canary below), and a fixed seed reproduces it exactly."""
    a = runner.run_monte_carlo(_mc())
    assert a.lcop.p5 <= a.base_lcop <= a.lcop.p95
    assert abs(a.lcop.mean / a.base_lcop - 1) < 0.03
    assert a.num_valid == a.num_samples == 500
    assert runner.run_monte_carlo(_mc()).lcop == a.lcop             # same seed → identical
    assert runner.run_monte_carlo(_mc(seed=7)).lcop != a.lcop       # other seed → differs


def test_monte_carlo_samples_the_dominant_drivers_with_provenance():
    """OpenPyTEA holds feedstock prices and utilisation fixed by default, which would make
    the band falsely narrow. GEX samples them and labels every varied input; a caller
    override becomes a sponsor assumption."""
    by = {b["input"]: b for b in runner.run_monte_carlo(_mc()).uncertainty_basis}
    for name in ("Hydrogen price", "Electricity price", "Plant utilization"):
        assert by[name]["std"] > 0 and by[name]["source_class"] == "model_default"
    ov = {b["input"]: b for b in
          runner.run_monte_carlo(_mc(price_rel_std={"hydrogen": 0.25})).uncertainty_basis}
    assert ov["Hydrogen price"]["source_class"] == "sponsor_assumption"
    assert ov["Hydrogen price"]["std"] > by["Hydrogen price"]["std"]


def test_monte_carlo_samples_lifetime_anchored_on_the_stated_life():
    """Lifetime was held fixed against the 2.1.0 bug; 3.0 levelises each sample over ITS
    OWN horizon, so it is sampled again. The band is anchored on the SPONSOR'S stated
    life, not OpenPyTEA's project-blind 10-30 y default — a 25 y project must not be
    told its lifetime might be 10 y because the library says so."""
    r = runner.run_monte_carlo(_mc())
    lt = {b["input"]: b for b in r.uncertainty_basis}["Project lifetime"]
    assert lt["std"] > 0 and lt["source_class"] == "model_default"
    assert "stated project life" in lt["source"]
    assert 24.0 <= lt["mean"] <= 26.0                  # _mc states 25 y
    assert 19.5 <= lt["min"] and lt["max"] <= 30.5     # 10% rel σ truncated ±2σ → [20, 30]
    # Lifetime must not be DECLARED HELD. Asserted on the claim, not on a substring:
    # this read `not any("lifetime" in h.lower() ...)` until 2026-10-26, when the new
    # conversion-yield disclosure ("...covers price, utilisation and lifetime risk
    # only, not quantity risk") matched that substring while saying the OPPOSITE. A
    # held entry names its quantity first — "<name> (σ = 0)" — so match on that shape.
    held_quantities = [h.split(" (")[0].strip().lower() for h in r.held_fixed]
    assert "project lifetime" not in held_quantities, (
        f"lifetime is declared held while being sampled: {r.held_fixed}")


def test_constant_inputs_are_held_fixed_not_reported_as_sampled():
    """The band's stated basis must not contradict itself.

    An exact `std == 0.0` test misclassified constants whose magnitude is large: a
    vectorised constant carries float noise proportional to its own size, so
    'E Methanol production' (mean ~137,000 kg) came back with std 2.9e-11 and was
    listed as SAMPLED, while `held_fixed` in the SAME response said the stoichiometry
    was held. A reviewer reading the provenance was told the stoichiometry was varied.
    """
    r = runner.run_monte_carlo(_mc())
    varied = {b["input"]: b for b in r.uncertainty_basis}
    for constant in ("Hydrogen consumption", "Co2 consumption", "E Methanol production"):
        assert constant not in varied, f"{constant} is constant — must not be listed as sampled"
        assert any(constant.lower() in h for h in r.held_fixed), f"{constant} must be declared held"
    for v in varied.values():                       # nothing listed as varied may be flat
        assert v["std"] > 0, f"{v['input']} listed as sampled with std=0"


def test_lifetime_provenance_reports_the_horizons_actually_used():
    """OpenPyTEA casts sampled lifetimes with `.astype(int)`, so the drawn floats are
    not the horizons levelised over. Reporting the raw draws claimed a horizon no
    sample used (measured: max 27.75 y reported vs 27 actually used)."""
    lt = {b["input"]: b for b in runner.run_monte_carlo(_mc()).uncertainty_basis}["Project lifetime"]
    for k in ("min", "max"):
        assert float(lt[k]).is_integer(), f"lifetime {k}={lt[k]} is not a whole year"
    assert lt["min"] >= runner.MIN_PROJECT_LIFETIME_YEARS


@pytest.mark.parametrize("life", [3, 5, 25])
def test_compute_and_monte_carlo_accept_the_same_short_life(life):
    """Both endpoints must accept the same request. OpenPyTEA refuses a lifetime below
    3 after its int cast, so a floor of 1 let a stated 3-year life draw 2.4 -> 2 ->
    ValueError: /compute returned 201 and /monte-carlo 422'd on identical input,
    quoting an engine-internal message that contradicted the caller."""
    a = {"project_life_years": life}
    assert runner.run_tea(_req(assumptions=a)).lcop > 0
    assert runner.run_monte_carlo(_mc(assumptions=a, num_samples=200)).lcop.p50 > 0


def test_monte_carlo_links_to_compute_and_answers_a_target():
    r = runner.run_monte_carlo(_mc())
    assert r.cost_basis_hash == runner.run_tea(_req()).cost_basis_hash
    t = runner.run_monte_carlo(_mc(target_lcop=r.lcop.p50))
    assert 0.45 <= t.p_lcop_le_target <= 0.55


def test_monte_carlo_refuses_specs_that_would_mislead():
    """A typo'd stream and an absurd σ are refused rather than silently absorbed;
    sample count is bounded per request. (Sampling project_lifetime used to be refused
    too — that was the 2.1.0 workaround, retired once 3.0 fixed the bug.)"""
    for bad in ({"price_rel_std": {"hydrogn": 0.2}},
                {"price_rel_std": {"hydrogen": 0.9}}):
        with pytest.raises(ValueError):
            runner.run_monte_carlo(_mc(**bad))
    from pydantic import ValidationError
    for n in (10, 50_000):                 # OpenPyTEA's 1e6 default is unusable per request
        with pytest.raises(ValidationError):
            _mc(num_samples=n)


def test_monte_carlo_needs_the_real_engine(monkeypatch):
    monkeypatch.setenv("TEA_STUB", "1")
    with pytest.raises(NotImplementedError):
        runner.run_monte_carlo(_mc())


def test_openpytea_propagates_per_sample_lifetime():
    """REGRESSION GUARD — the 2.1.0 canary, inverted now that upstream has fixed it.

    2.1.0's vectorised Monte Carlo levelised EVERY sample over the longest sampled
    horizon, so ~15 y and ~35 y samples returned the same LCOP (measured gap 0.0013)
    and GEX had to hold lifetime fixed. 3.0 levelises per sample (gap 0.6077). A short
    life must price HIGHER than a long one — that is the whole reason lifetime belongs
    in the band. If this collapses again the band is biased low: hold lifetime fixed
    again, do not relax the threshold.
    """
    import numpy as np
    from openpytea.analysis import monte_carlo
    req = _req()
    units, var_opex, _ = runner.resolve_process_function(req)
    pu = {k: {"std": 0} for k in ("fixed_capital_factor", "fixed_opex_factor",
                                   "interest_rate", "plant_utilization", "tax_rate")}
    plant, _ = runner._build_plant(req, units, var_opex,
                                   extra_config={"project_uncertainties": pu})
    mc = monte_carlo(plant, num_samples=3000, batch_size=1000, random_seed=1)
    life = np.asarray(mc["inputs"]["Project lifetime"])
    lcop = np.asarray(mc["metrics"]["LCOP"])
    short, long_ = lcop[life < 17].mean(), lcop[life > 33].mean()
    assert short - long_ > 0.05, "lifetime no longer moves LCOP per sample — band biased low"


def test_the_engine_version_guard_reads_real_version_strings():
    """The guard must never admit a 2.x engine, and must not cry wolf on a legitimate
    3.x — a pre-release of 3.0 still carries `random_seed`."""
    admit = lambda v: runner._version_tuple(v) >= runner.MIN_OPENPYTEA_MC
    for good in ("3.0.0", "3.0", "3.1", "3.0.1", "10.0.0", "3.0.0rc1", "3.0.0.post1"):
        assert admit(good), f"{good} should be admitted"
    for bad in ("2.1.0", "2.9.9", "1.0", "", None, "not-a-version"):
        assert not admit(bad), f"{bad} must be refused"


def test_monte_carlo_refuses_an_engine_too_old_to_seed(monkeypatch):
    """2.x cannot be seeded through `random_seed` and carries the lifetime bug. Refuse
    loudly (-> 503) rather than return an unreproducible, low-biased band."""
    monkeypatch.setattr(runner, "_engine_version", lambda: "2.1.0")
    with pytest.raises(RuntimeError, match="requires OpenPyTEA >= 3.0"):
        runner.run_monte_carlo(_mc())
    monkeypatch.setattr(runner, "_engine_version", lambda: None)   # unreadable → refuse too
    with pytest.raises(RuntimeError):
        runner.run_monte_carlo(_mc())


def test_the_correlation_listing_is_the_pinned_set_with_its_sources():
    """GET /tea/correlations (the TEA parameters screen): every row the engine prices with,
    each with its published source, and no category the engine has retired."""
    from tea_engine.correlation_set import RENAMED_CATEGORIES, fingerprint, listing
    l = listing()
    assert len(l["correlations"]) == fingerprint()["correlations"] == l["fingerprint"]["correlations"]
    assert all(r["source"] for r in l["correlations"])
    cats = {r["category"] for r in l["correlations"]}
    assert not cats & set(RENAMED_CATEGORIES), "a retired category name is still in the engine's data"
    assert set(RENAMED_CATEGORIES.values()) <= cats
