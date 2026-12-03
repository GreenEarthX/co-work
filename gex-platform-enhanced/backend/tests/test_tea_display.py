"""How a stored TEA run is shown (JML's operating-costs review, 24 Nov 2026).

Acceptance of docs/reviews/TEA_opcost_review_findings.md: no forward index value carries the name CEPCI,
people by name, times in the viewer's zone with the UTC value, feedstock lines with all three tonnages,
version notes keyed to the stored version, config keys the installed OpenPyTEA declares, the stored
version = the runtime version, and every variable row reproducible from what the screen shows.
No database.
"""
from __future__ import annotations

import importlib.metadata
import inspect
import sys
from pathlib import Path

import pytest

from app.core import tea_display as td

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

PEOPLE = {"lisa_friedrich_hamburgone_com": {"name": "Lisa Friedrich", "organisation": "HamburgOne.com"},
          "jean-marie_greenearthx_com": {"name": "Jean-Marie Lamay", "organisation": "GreenEarthX"}}
REF = "fd2aaca2-0b53-418a-a8e7-874c07b5caea"
REFS = {REF: {"parameter_key": "co2_feedstock_price", "region": "DE", "value_base": 208.0, "unit": "EUR/t",
              "approved_by": "jean-marie_greenearthx_com", "approved_at": "2026-11-18T16:02:11+00:00"}}
SRC = f"Shortfall 11,875 t/yr bought (HamburgOne, JML 18 Nov 2026) at registry co2_feedstock_price DE EUR 208/t, approved ({REF})"


@pytest.mark.parametrize("basis", ["CEPCI 2026 (Gabillon forward, row 317b8568-9a55-4700-b850-dbbcd004d481)",
                                   "CEPCI 2025 (Gabillon forward)"])
def test_no_forward_index_value_is_called_cepci(basis):
    shown = td.index_label(basis)
    assert "CEPCI" not in shown and shown.startswith("GEX index 20") and "forward" in shown
    assert "317b8568" not in shown                                   # the row stays in the record


def test_a_measured_year_keeps_its_name_and_defaults_are_relabelled():
    assert td.index_label("CEPCI 2024") == "CEPCI 2024"
    assert td.forward_default_name("cepci_forward.2026") == "GEX index forward 2026"
    assert "CEPCI" not in td.forward_basis_text("FORWARD … Kalman ML on CEPCI 1987-2024 …")


def test_people_by_name_and_organisation_never_by_id():
    assert td.person_label(PEOPLE, "lisa_friedrich_hamburgone_com") == "Lisa Friedrich, HamburgOne.com"
    assert td.person_label(PEOPLE, "ghost_example_com") == "unknown user"
    assert td.person_label(PEOPLE, None) == "not recorded"
    assert td.initials("Jean-Marie Lamay") == "JML"


@pytest.mark.parametrize("iso, shown", [
    ("2026-11-20T23:07:30.521835+00:00", "2026-11-21 00:07 CET (UTC+01:00) · 2026-11-20 23:07 UTC"),   # winter
    ("2026-03-29T00:30:00+00:00", "2026-03-29 01:30 CET (UTC+01:00) · 2026-03-29 00:30 UTC"),          # before the switch
    ("2026-03-29T01:30:00+00:00", "2026-03-29 03:30 CEST (UTC+02:00) · 2026-03-29 01:30 UTC"),         # after it
])
def test_utc_round_trips_and_the_viewer_zone_is_right_across_dst(iso, shown):
    assert td.format_time(iso, "Europe/Berlin") == shown
    assert td.parse_utc(iso).utcoffset().total_seconds() == 0          # stored UTC, read back UTC


def test_a_time_without_an_offset_is_never_guessed():
    assert td.format_time("2026-11-20T23:07:30") == "time not recorded"


def test_the_co2_line_states_all_three_tonnages_and_the_registry_row():
    bal = [{"feedstock": "co2", "required_t_per_year": 61875.0, "on_site_t_per_year": 50000.0,
            "purchased_t_per_year": 11875.0}]
    line = td.feed_line("co2", bal, SRC, REFS, PEOPLE)
    assert line == ("required 61,875 t/yr · self-supplied 50,000 · purchased 11,875 (shortfall) · price: "
                    "registry co2_feedstock_price DE 208 EUR/t, approved JML 2026-11-18 (fd2aaca2)")
    full = td.feed_line("co2", [{**bal[0], "on_site_t_per_year": 0.0, "purchased_t_per_year": 61875.0}], SRC, REFS, PEOPLE)
    assert "purchased 61,875 (purchased in full)" in full and "shortfall" not in full
    free = {REF: {**REFS[REF], "approved_by": "JML (instruction in session, 2026-11-18; applied by Claude)"}}
    assert 'approved "JML (instruction in session, 2026-11-18; applied by Claude)" 2026-11-18' in td.feed_line("co2", bal, SRC, free, PEOPLE)
    assert td.feed_line("water", bal, "cost basis v1: water use and price", {}, {}) == "cost basis v1: water use and price"


def test_version_notes_follow_the_stored_version():
    assert td.default_basis_for("openpytea.working_capital_interest", "x working capital (OpenPyTEA 3.1: …)", "3.2.3") \
        == "x working capital (none by default from OpenPyTEA 3.1)"
    assert "3.0 charged" in td.default_basis_for("openpytea.working_capital_interest", "x", "3.0.0")
    assert td.version_label(None) == "OpenPyTEA version not recorded"


def test_config_keys_are_the_installed_librarys_and_an_unknown_one_is_refused():
    from tea_engine.compute.quote_plant import check_config_keys
    check_config_keys({"fixed_capital_factors": {"osbl": 0.0, "contingency": 0.1}})
    with pytest.raises(ValueError, match="osbl_factor"):
        check_config_keys({"fixed_capital_factors": {"osbl_factor": 0.0}})
    with pytest.raises(ValueError):
        check_config_keys({"fixed_opex_components": {"maintenance": 1.0}})    # the library calls it maintenance_costs


def test_every_quote_mode_config_passes_the_key_check_and_the_run_records_the_runtime_version():
    from tests.test_tea_quote_mode import _req
    from tea_engine.compute.openpytea_runner import run_tea
    r = run_tea(_req())
    assert r.engine_version == importlib.metadata.version("openpytea")
    bd = r.breakdown
    q = _req().quote_plant
    for stream, annual in bd["variable_opex"]["streams"].items():
        v = q.variable_opex[stream]
        shown = round(v.consumption, 1) * round(v.price, 3) * 365 * round(bd["plant_utilization"], 3)
        assert abs(shown - annual) / 1e6 <= 0.005, stream          # reproducible from what the screen shows


def test_the_stored_version_is_the_results_version():
    """routes_tea stores result['engine_version'] — what the engine read at execution, never a constant."""
    from app.api.v1 import routes_tea
    src = inspect.getsource(routes_tea.run_compute)
    assert 'result.get("engine_version")' in src


def test_a_test_firm_is_labelled_with_what_its_reviews_count_for():
    people = {"u": {"name": "Demo IE", "organisation": "TEST — IE Demo", "is_test_firm": True}}
    label = td.person_label(people, "u")
    assert label.startswith("Demo IE, TEST — IE Demo") and "count only on TEST projects" in label
    assert "counts for nothing" not in label
