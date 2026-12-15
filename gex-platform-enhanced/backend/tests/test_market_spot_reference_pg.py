"""The market reference against the LIVE registry (read-only; writes nothing).

These are the figures that replaced the literals, and they are asserted as RELATIONS to the
registry rather than as numbers: the rows are reference data a person may supersede, so a test
that hard-codes 5500 goes stale the day somebody approves a better source. What must stay true
is that the figure a plant builder uses IS the row in force.
"""
import pytest

from app.core import market_spot_reference as msr
from pg_support import requires_pg

#: What `routes_plant_builder` carried as literals until 9 Dec 2026, and the measured
#: disagreement with the rows a person had approved. Kept so the cost of the hardcode stays
#: on record, not as an expectation about today's values.
RETIRED_LITERALS = {"H2": 5_000, "NH3": 700, "SAF": 1_500, "E_METHANOL": 800, "E_NG": 1_200}


def _rows():
    from app.core.db_backend import fuelref_connection
    with fuelref_connection(company_id="PLATFORM_ADMIN") as c:
        cur = c.cursor()
        cur.execute("SELECT pathway, value_base, unit, state FROM reference_parameter "
                    "WHERE parameter_key IN (%s, %s) AND region = 'ANY' AND state = 'approved'",
                    msr.SPOT_KEYS)
        return {r["pathway"]: r for r in cur.fetchall()}


def test_every_approved_row_reaches_a_plant_builder_run():
    requires_pg()
    rows = _rows()
    assert rows, "no approved market spot reference at all: this test has nothing to check"
    for pathway, row in rows.items():
        r = msr.for_molecule(pathway)
        assert r["applies"], f"{pathway} is approved at {row['value_base']} {row['unit']} " \
                             f"but no market reference reached the run: {r['reason']}"
        assert r["state"] == "approved"
        if row["unit"] == "EUR/t":                       # already per tonne: the same number
            assert r["eur_per_t"] == pytest.approx(float(row["value_base"]))
        else:                                            # converted, and it says how
            assert r["eur_per_t"] and "specific energy" in (r["basis"] or "")


def test_a_per_energy_row_is_not_read_as_a_per_tonne_one():
    """e-NG's row is EUR/MWh. Reading `value_base` directly put a displayed margin at
    -1694 EUR/MT against about +1668 (23 Oct 2026, proj_lehavre_eng)."""
    requires_pg()
    rows = _rows()
    energy = {p: r for p, r in rows.items() if r["unit"] != "EUR/t"}
    if not energy:
        pytest.skip("no approved per-energy spot row to check")
    for pathway, row in energy.items():
        r = msr.for_molecule(pathway)
        assert r["eur_per_t"] != pytest.approx(float(row["value_base"])), \
            f"{pathway}: a {row['unit']} figure is being used as EUR/t"


def test_the_retired_literals_disagreed_with_the_registry_which_is_why_they_went():
    """Not a value assertion: a record of the cost. Measured 9 Dec 2026 -- H2 -9.1 %,
    e-methanol -33.3 %, e-NG not even the same quantity."""
    requires_pg()
    disagreed = []
    for pathway, literal in RETIRED_LITERALS.items():
        r = msr.for_molecule(pathway)
        if r["applies"] and abs(r["eur_per_t"] - literal) > 0.5:
            disagreed.append((pathway, literal, r["eur_per_t"]))
    assert disagreed, ("every retired literal now equals the row in force, so this test can no "
                       "longer show why they were removed -- re-read the note above before "
                       "deleting it")


def test_a_molecule_the_registry_does_not_price_is_withheld_live():
    requires_pg()
    r = msr.for_molecule("HVO")                 # a real catalogue fuel with no approved row
    if r["applies"]:
        pytest.skip("HVO now has an approved market spot reference")
    assert r["eur_per_t"] is None and "no approved market spot reference" in r["reason"]


def test_the_quick_endpoint_withholds_the_subsidy_where_nothing_is_recorded():
    """End to end through the route, because the withholding has to survive the response
    shape -- a None that a serialiser turns into 0 is the whole defect back again."""
    requires_pg()
    import asyncio
    from app.api.v1.routes_plant_builder import (quick_levelised_cost, LevelisedCostRequest,
                                                 EquipmentLineRequest)
    eq = [EquipmentLineRequest(equipment_id="pem_electrolyser", quantity=1)]

    out = asyncio.run(quick_levelised_cost(LevelisedCostRequest(
        molecule="HVO", equipment=eq, capacity_factor=0.5)))
    if out["market_reference"]["applies"]:
        pytest.skip("HVO now has an approved market spot reference")
    assert out["market_reference_eur_t"] is None
    assert out["competitive_gap_eur_t"] is None
    assert out["subsidy_needed_eur_t"] is None
    assert set(out["withheld"]) == {"competitive_gap_eur_t", "subsidy_needed_eur_t",
                                    "subsidy_needed_total_eur_yr"}

    priced = asyncio.run(quick_levelised_cost(LevelisedCostRequest(
        molecule="H2", equipment=eq, capacity_factor=0.5)))
    assert priced["withheld"] == []
    assert priced["market_reference"]["state"] == "approved"
    assert priced["market_reference_eur_t"] == msr.for_molecule("H2")["eur_per_t"]
    assert priced["competitive_gap_eur_t"] is not None


def test_a_stated_price_is_labelled_as_the_callers_own_through_the_route():
    requires_pg()
    import asyncio
    from app.api.v1.routes_plant_builder import (quick_levelised_cost, LevelisedCostRequest,
                                                 EquipmentLineRequest)
    out = asyncio.run(quick_levelised_cost(LevelisedCostRequest(
        molecule="H2", equipment=[EquipmentLineRequest(equipment_id="pem_electrolyser", quantity=1)],
        capacity_factor=0.5, target_market_price_eur_t=4_321.0)))
    assert out["market_reference_eur_t"] == 4_321.0
    assert out["market_reference"]["state"] == "STATED"
    assert "not a recorded reference value" in out["market_reference"]["source_name"]
