"""The market reference is the registry's row, never a constant (JML, 9 Dec 2026).

NO DATABASE. Every refusal and every reading is reachable with a fake connection, and that is
itself an assertion: a plant-builder run must be able to say "no market reference is recorded"
wherever it runs, and a guard that needs PostgreSQL is one that gets skipped where there is none.
The live-registry readings are in `test_market_spot_reference_pg.py`.
"""
import ast
import asyncio
import pathlib

import pytest

from app.core import market_spot_reference as msr
from app.core.plant_builder import PlantConfiguration

REPO = pathlib.Path(__file__).resolve().parents[2]
ROUTES = REPO / "backend/app/api/v1/routes_plant_builder.py"
BUILDER = REPO / "backend/app/core/plant_builder.py"
WORKBOOK = REPO / "backend/app/core/cost_workbook.py"
FRONT = REPO / "frontend/src/features/finance/PlantBuilder.tsx"


class FakeCursor:
    def __init__(self, rows): self._rows = rows
    def fetchall(self): return self._rows


class FakeConn:
    """Answers one SELECT. `rows` None means the registry raises."""
    def __init__(self, rows): self.rows, self.sql, self.params = rows, None, None
    def execute(self, sql, params=()):
        self.sql, self.params = sql, params
        if self.rows is None:
            raise RuntimeError("could not connect")
        return FakeCursor(self.rows)


def _row(**kw):
    r = {"ref_id": "r-1", "value_base": 5500.0, "unit": "EUR/t", "currency": "EUR",
         "state": "approved", "source_name": "a reference row", "note": None}
    r.update(kw)
    return r


# ── what it reads, and what it refuses to invent ───────────────────────────────────────────

def test_an_approved_row_is_the_market_reference():
    r = msr.for_molecule("H2", conn=FakeConn([_row()]))
    assert r["applies"] and r["eur_per_t"] == 5500.0
    assert r["state"] == "approved" and r["ref_id"] == "r-1"


def test_no_recorded_row_means_no_market_reference_not_a_default():
    """The defect this module exists to remove. A dict of literals used to answer here, so a
    molecule nobody had priced still got 1_000 EUR/t and a subsidy derived from it."""
    r = msr.for_molecule("HVO", conn=FakeConn([]))
    assert r["applies"] is False
    assert r["eur_per_t"] is None
    for field in ("value_base", "unit", "state", "ref_id"):
        assert r[field] is None, f"{field} must not carry a figure when nothing is recorded"
    assert "no approved market spot reference is recorded for HVO" in r["reason"]
    assert "does not supply a default" in r["reason"]


def test_a_proposal_is_not_a_price():
    """APPROVED only: a proposal is a value awaiting a person, and this is not that person.
    The query says so, so the assertion is on the query."""
    c = FakeConn([])
    msr.for_molecule("H2", conn=c)
    assert "state = 'approved'" in c.sql
    assert "proposed" not in c.sql


def test_an_unreadable_registry_is_not_an_absent_price():
    """"Nobody has set a price" and "I could not look" lead a reader to opposite conclusions."""
    with pytest.raises(msr.MarketReferenceUnreadable):
        msr.for_molecule("H2", conn=FakeConn(None))


def test_an_empty_molecule_is_refused_by_name():
    r = msr.for_molecule("   ", conn=FakeConn([_row()]))
    assert r["applies"] is False and "no molecule was named" in r["reason"]


def test_the_molecule_is_matched_case_insensitively_and_region_any():
    c = FakeConn([_row()])
    assert msr.for_molecule("h2", conn=c)["applies"]
    assert c.params[-1] == "H2"
    assert "region = 'ANY'" in c.sql


# ── units: the one thing that must never be guessed ────────────────────────────────────────

def test_a_per_energy_row_is_converted_through_the_fuels_specific_energy():
    r = msr.for_molecule("E_NG", conn=FakeConn([_row(value_base=120.0, unit="EUR/MWh")]))
    assert r["applies"] and r["eur_per_t"] == pytest.approx(120.0 * 13.9)
    assert "specific energy" in r["basis"]


def test_a_row_in_a_unit_that_cannot_be_put_per_tonne_is_withheld_not_guessed():
    r = msr.for_molecule("H2", conn=FakeConn([_row(unit="EUR/barrel")]))
    assert r["applies"] is False and r["eur_per_t"] is None
    assert "not guessed at" in r["reason"]


def test_there_is_exactly_one_converter_and_this_module_does_not_hold_a_second():
    """A second copy of the per-energy conversion is the documented hazard: a 120 EUR/MWh e-NG
    price read as 120 EUR/t put a displayed margin at -1694 against about +1668."""
    src = (REPO / "backend/app/core/market_spot_reference.py").read_text()
    tree = ast.parse(src)
    assert "normalise_spot_to_per_tonne" in src
    # No arithmetic on a specific energy in here: it delegates.
    assert "specific_energy" not in src.replace("specific energy", "")
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and getattr(n.func, "attr", getattr(n.func, "id", "")) == "normalise_spot_to_per_tonne"]
    assert len(calls) == 1


# ── the caller's own figure ─────────────────────────────────────────────────────────────────

def test_a_stated_price_wins_and_is_labelled_as_the_callers_own():
    r = msr.stated_or_recorded("H2", 4321.0, conn=FakeConn([_row()]))
    assert r["eur_per_t"] == 4321.0 and r["state"] == "STATED"
    assert "not a recorded reference value" in r["source_name"]


def test_an_unstated_price_falls_to_the_registry_and_no_further():
    assert msr.stated_or_recorded("H2", None, conn=FakeConn([_row()]))["state"] == "approved"
    assert msr.stated_or_recorded("H2", None, conn=FakeConn([]))["applies"] is False


def test_a_stated_zero_is_a_price_and_not_a_missing_one():
    """`or 0` in cost_workbook made a stated 0 and an unstated price the same value. 0 is a
    stated price; absent is absent."""
    r = msr.stated_or_recorded("H2", 0.0, conn=FakeConn([_row()]))
    assert r["applies"] and r["eur_per_t"] == 0.0 and r["state"] == "STATED"


def test_the_rows_unconfirmed_source_travels_with_the_figure():
    note = "UNVERIFIED: approve only once the source of this value is confirmed."
    r = msr.for_molecule("H2", conn=FakeConn([_row(note=note)]))
    assert r["note"] == note, "a figure printed without its caveat looks governed and is not"


# ── the builder withholds rather than invents ──────────────────────────────────────────────

def test_the_configuration_requires_no_market_price():
    assert PlantConfiguration.__dataclass_fields__["target_market_price_eur_t"].default is None


def test_no_market_price_withholds_the_gap_and_the_subsidy_and_never_zeroes_them():
    from app.core.plant_builder import get_plant_builder
    cfg = dict(project_id="t", molecule="H2", location_jurisdiction="FR",
               equipment=[{"equipment_id": "pem_electrolyser", "quantity": 1}],
               power_price_eur_mwh=45.0, water_price_eur_m3=2.5, labour_count=1,
               labour_cost_eur_year=65_000, insurance_pct_capex=0.005, contingency_pct=0.1,
               wacc_pct=0.09, project_life_years=20, capacity_factor=0.5)
    b = get_plant_builder()
    out = b.build(PlantConfiguration(**cfg))                     # no price stated
    assert out.market_price_eur_t is None
    assert out.competitive_gap_eur_t is None, "0 would read as 'no subsidy needed'"
    assert out.subsidy_needed_eur_t is None
    assert out.subsidy_needed_total_eur_yr is None
    priced = b.build(PlantConfiguration(**cfg, target_market_price_eur_t=1_000.0))
    assert priced.competitive_gap_eur_t is not None
    # The levelised cost does not depend on the market price at all.
    assert priced.levelised_cost_eur_t == out.levelised_cost_eur_t


# ── no literal may come back ───────────────────────────────────────────────────────────────

def test_the_route_module_holds_no_market_price_literal():
    """The dict, the 5000.0 default and the 1_000 are gone. An AST check, because this file
    discusses those numbers in its comments."""
    src = ROUTES.read_text()
    tree = ast.parse(src)
    # No dict literal mapping molecule names to numbers.
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict) and node.keys:
            keys = [k.value for k in node.keys if isinstance(k, ast.Constant)]
            if {"H2", "NH3", "SAF"} <= set(map(str, keys)):
                pytest.fail("a per-molecule price dict is back in routes_plant_builder")
    # No keyword argument sets the target price to a number.
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "target_market_price_eur_t":
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, (int, float)):
                pytest.fail(f"target_market_price_eur_t={node.value.value!r} is a literal again")
    # The Field default must be None.
    assert "Field(default=5000.0" not in src


def test_the_request_models_state_no_default_price():
    from app.api.v1.routes_plant_builder import LevelisedCostRequest, PlantConfigRequest
    for model in (LevelisedCostRequest, PlantConfigRequest):
        f = model.model_fields["target_market_price_eur_t"]
        assert f.default is None, f"{model.__name__} still defaults a market price"


def test_the_workbook_no_longer_turns_an_unstated_price_into_zero():
    src = WORKBOOK.read_text()
    assert 'target_market_price_eur_t=cfg.get("target_market_price_eur_t") or 0' not in src
    assert 'target_market_price_eur_t=cfg.get("target_market_price_eur_t")' in src


def test_the_route_reads_the_one_reader():
    """Not a second query of its own: one reader, so one place decides what an approved
    reference is."""
    tree = ast.parse(ROUTES.read_text())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)
              and n.name == "quick_levelised_cost")
    called = {getattr(c.func, "attr", "") for c in ast.walk(fn) if isinstance(c, ast.Call)}
    assert "stated_or_recorded" in called
    assert "reference_parameter" not in ast.dump(fn), "the route must not query the registry itself"


def test_the_screen_holds_no_market_price_literal_and_guards_the_null():
    src = FRONT.read_text()
    assert "useState(5000)" not in src, "the form pre-filled 5_000 EUR/t as the user's own price"
    assert "market_price_eur_t == null" in src, "the null must be branched on, not formatted"
    # The parity sentence must sit INSIDE that branch: `null > 0` is false, so on missing data
    # the old render said "Competitive at market — no subsidy required".
    #
    # Match the JSX STRING, not the prose: this file's own comment at the top quotes the
    # sentence in order to explain why it must be guarded, and `src.index` found that comment
    # instead -- the trap the working notes warn about for every guardrail here.
    i = src.index("market_price_eur_t == null")
    j = src.index("'Competitive at market")              # the rendered string, single-quoted
    k = src.index("market-reference-withheld")
    assert i < k < j, "the withheld branch must come before the parity sentence"
