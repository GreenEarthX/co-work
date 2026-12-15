"""The TEA deflator prices with the GOVERNED index record, not with openpytea's table.

R2's second half (3 Dec 2026). `cost_index_observation` (migration 136) is GEX's own CEPCI
history. The engine is stateless, so the bridge sends it with each run as `cost_index_history`
— the same seam the Gabillon forwards use — and it is in force for that one run.

Three properties these tests pin, each of which was a defect or a risk:

1. **A run that carries no record prices exactly as before.** The record is an improvement on
   the fallback, not a new requirement.
2. **The record may RESTATE a year, and a restatement moves `cost_basis_hash`.** Three years
   differ from openpytea's rounding of the same publication (1987, 2003, 2024). Restating them
   silently is the one thing the escalation seam exists to prevent.
3. **A DERIVED level never reaches the deflator.** GEX's 2025 level was derived from a
   publisher-reported rate of change. It is neither published nor approved, so the engine's rule
   for that year stands: refuse, and name the row to approve. The model carries DERIVED so that
   confirming a level later is a change to the record alone.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tea_engine import cepci_extension                  # noqa: E402  (applies at import)
from tea_engine import correlation_set, escalation      # noqa: E402
from tea_engine.models.tea import IndexObservation      # noqa: E402

CEPCI = "CEPCI"
# GEX's record against the table openpytea ships. 1987 was a THIRD disagreement (324.0 against
# the record's 323.8) until 9 Dec 2026, when `cepci_extension` stopped supplying a CEPCI value
# of its own -- one CEPCI dataset. The shipped table begins at 1990, so 1987 is now a year the
# record ADDS rather than one it restates, and `_restated()` / `_added()` derive which is which
# instead of naming years: a year that leaves or joins the shipped table then moves category by
# itself, rather than failing a hardcoded set.
RECORD = {1987: 323.8, 2003: 401.7, 2024: 800.3}
SHIPPED = {2003: 402.0, 2024: 800.0}


def _frame():
    from openpytea.equipment import CEPCI_DF
    return CEPCI_DF


def _value(year: int) -> float:
    return float(_frame().loc[year, "cepci"])


class _Req:
    """The two request fields the escalation scope reads. Not a TEAComputeRequest: these tests
    are about the scope, and a full request drags the whole compute in."""

    def __init__(self, history=None, cost_base_year=2024, forwards=None):
        self.cost_base_year = cost_base_year
        self.cepci_forward = forwards or {}
        self.quote_plant = None
        self.cost_index_code = CEPCI
        self.cost_index_history = history or {}


def _obs(value, kind="PUBLISHED", **kw):
    return IndexObservation(value=value, kind=kind, source="test record", **kw)


def _record(years=RECORD):
    return {y: _obs(v) for y, v in years.items()}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("GEX_ESCALATION_PROVIDER", raising=False)
    monkeypatch.delenv("GEX_TEA_TARGET_YEAR", raising=False)
    escalation.apply()                      # make sure 1987 is loaded before we read it
    yield
    assert not escalation._RECORDED, "a scope left record years in force"


# ── the fallback is unchanged ──────────────────────────────────────────────────

def test_a_run_with_no_record_prices_with_the_engine_series_and_says_so():
    req = _Req()
    with escalation.request_scope(req):
        h = escalation.history_record(req)
        assert h["basis"] == "ENGINE_SERIES"
        assert _value(2024) == SHIPPED[2024]
    assert "cost_index_observation" in h["note"]


def test_an_unreadable_record_is_simply_absent_not_an_error():
    # The bridge sends nothing when it cannot read; the engine must not require the field.
    class Bare:
        cost_base_year, cepci_forward, quote_plant = 2024, {}, None
    with escalation.request_scope(Bare()) as target:
        assert target == 2024
        assert escalation.history_sent(Bare()) == {}


# ── the record is the authority for the years it covers ────────────────────────

def _in_shipped() -> set:
    """Years openpytea's own table holds. Read OUTSIDE a scope: inside one the record has
    already been applied, and every year would look shipped."""
    return {int(y) for y in _frame().index}


def _restated() -> dict:
    """Years both series hold and disagree on."""
    return {y: v for y, v in RECORD.items() if y in _in_shipped()}


def _added() -> dict:
    """Years only the record holds, so there is nothing to restate."""
    return {y: v for y, v in RECORD.items() if y not in _in_shipped()}


def test_the_record_restates_the_years_openpytea_rounds_differently():
    restated, added = _restated(), _added()
    assert set(restated) == set(SHIPPED), "the shipped series is not what this test assumed"
    assert set(added) == {1987}, "1987 should be the record's own year since 9 Dec 2026"
    req = _Req(_record())
    with escalation.request_scope(req):
        for y, v in RECORD.items():          # every record year prices at the record's level,
            assert _value(y) == v, f"{y} not at the record's level"   # restated or added
        h = escalation.history_record(req)
        assert h["basis"] == "RECORD" and h["index_code"] == CEPCI
        # A RESTATEMENT names what it replaced; a year the record adds is not one.
        assert {r["year"] for r in h["restated"]} == set(restated)
        assert {(r["from"], r["to"]) for r in h["restated"]} == {
            (SHIPPED[y], RECORD[y]) for y in restated}


def test_the_scope_restores_every_year_it_restated():
    before = {y: _value(y) for y in _restated()}
    assert before == SHIPPED, "the shipped series is not what this test assumed"
    added = _added()
    with escalation.request_scope(_Req(_record())):
        pass
    assert {y: _value(y) for y in _restated()} == before
    # And a year the record ADDED is gone again, not left behind as a second dataset.
    assert not (set(added) & _in_shipped())


def test_a_year_the_record_adds_is_removed_again():
    hist = {1963: _obs(102.4)}
    assert 1963 not in _frame().index
    with escalation.request_scope(_Req(hist)):
        assert _value(1963) == 102.4
    assert 1963 not in _frame().index


def test_an_observation_the_engine_already_agrees_with_is_not_a_restatement():
    req = _Req({2010: _obs(float(_value(2010)))})
    with escalation.request_scope(req):
        assert escalation.history_record(req)["restated"] == []


def test_a_restatement_moves_the_cost_basis_hash():
    """The property the seam exists for: a different escalation basis cannot price silently."""
    outside = correlation_set.fingerprint()["hash"]
    with escalation.request_scope(_Req(_record())):
        inside = correlation_set.fingerprint()["hash"]
    assert inside != outside
    assert correlation_set.fingerprint()["hash"] == outside


def test_a_nested_scope_changes_nothing_and_removes_nothing():
    """Monte Carlo runs the point estimate inside its own scope."""
    req = _Req(_record())
    with escalation.request_scope(req):
        with escalation.request_scope(req):
            assert _value(2024) == RECORD[2024]
        assert _value(2024) == RECORD[2024], "the inner scope undid the outer scope's record"
    assert _value(2024) == SHIPPED[2024]


def test_a_record_year_needs_no_forward():
    """A year the record states is history: the forward rule must not demand a row for it."""
    hist = {2025: _obs(813.1)}
    with escalation.request_scope(_Req(hist, cost_base_year=2025)) as target:
        assert target == 2025 and _value(2025) == 813.1


def test_a_year_with_neither_an_observation_nor_a_forward_is_still_refused_by_name():
    with pytest.raises(ValueError) as e:
        with escalation.request_scope(_Req(_record(), cost_base_year=2031)):
            pass
    assert "2031" in str(e.value) and "approve" in str(e.value).lower()


def test_a_refused_year_leaves_the_series_exactly_as_it_found_it():
    """The record is injected before the forward rule runs, so a refusal unwinds it. Found by
    the autouse check in this file: the first draft injected outside the try and leaked."""
    before = {y: _value(y) for y in _restated()}   # 1987 is the record's own year
    with pytest.raises(ValueError):
        with escalation.request_scope(_Req(_record(), cost_base_year=2031)):
            pass
    assert {y: _value(y) for y in _restated()} == before
    assert not escalation._RECORDED


# ── the kind travels with the value ───────────────────────────────────────────

def test_a_derived_observation_is_labelled_derived_not_published():
    req = _Req({2025: _obs(813.1, kind="DERIVED", note="derived from a reported change")})
    with escalation.request_scope(req):
        h = escalation.history_record(req)
        assert h["derived_years"] == [2025]
        rec = escalation._RECORDED[2025]
        assert rec["kind"] == "DERIVED" and rec["source"] == "test record"


def test_a_year_the_shipped_series_agrees_with_is_still_labelled_from_the_record():
    """A kind must come from the observation, never from where the value was found. Otherwise a
    DERIVED level that happened to match the shipped table would read as published."""
    agreed = float(_value(2010))
    req = _Req({2010: _obs(agreed, kind="DERIVED", note="derived")})
    with escalation.request_scope(req):
        rec = escalation._RECORDED[2010]
        assert rec["kind"] == "DERIVED" and rec["restated_from"] is None
        assert escalation.history_record(req)["derived_years"] == [2010]


def test_a_failure_part_way_through_the_record_leaves_the_series_as_it_found_it():
    before = {y: _value(y) for y in _restated()}   # 1987 is the record's own year
    bad = _record()
    class Boom:
        kind, source, obs_id, note = "PUBLISHED", "x", None, None
        @property
        def value(self):
            raise RuntimeError("unreadable observation")
    bad[2003] = Boom()
    with pytest.raises(RuntimeError):
        with escalation.request_scope(_Req(bad)):
            pass
    assert {y: _value(y) for y in _restated()} == before
    assert not escalation._RECORDED


def test_a_record_year_carries_its_provenance_into_the_run():
    req = _Req({1987: _obs(323.8, obs_id="obs-1")})
    with escalation.request_scope(req):
        assert escalation._RECORDED[1987]["obs_id"] == "obs-1"


def test_the_observation_model_refuses_a_kind_it_does_not_know():
    with pytest.raises(Exception):
        IndexObservation(value=800.0, kind="ESTIMATED", source="x")


# ── the bridge sends the record, published only ───────────────────────────────

def _bridge():
    from app.api.v1 import routes_tea
    return routes_tea


def _fake_conn(monkeypatch, rows, accepted=None):
    from app.core import cost_index as ci
    monkeypatch.setattr("app.core.db_backend.fuelref_connection",
                        lambda **kw: type("C", (), {"close": lambda self: None})())
    monkeypatch.setattr(ci, "accepted_years", lambda conn, code: dict(accepted or {}))
    # `priced_series` is the real one: it decides which rows reach the deflator, and that is the
    # behaviour under test. Only the series it reads is faked.
    monkeypatch.setattr(ci, "annual_series", lambda conn, code, **kw: rows)


def test_the_bridge_sends_the_whole_series_with_its_provenance(monkeypatch):
    _fake_conn(monkeypatch, [
        {"year": 1987, "value": 323.8, "kind": "PUBLISHED", "source": "pub", "obs_id": "a", "note": "n"},
        {"year": 2024, "value": 800.3, "kind": "PUBLISHED", "source": "pub", "obs_id": "b", "note": None},
    ])
    sent = _bridge()._cost_index_history()
    assert sent["cost_index_code"] == CEPCI
    assert sent["cost_index_history"]["1987"] == {
        "value": 323.8, "kind": "PUBLISHED", "source": "pub", "obs_id": "a", "note": "n"}
    assert "note" not in sent["cost_index_history"]["2024"], "a blank note is omitted, not sent null"


def test_a_derived_level_nobody_accepted_cannot_price(monkeypatch):
    """A DERIVED level is neither published nor authorised, so by default it does not reach the
    deflator and its year is refused by name. Pinned on the bridge's output, not on which helper
    it calls: what matters is that the year is absent."""
    _fake_conn(monkeypatch, [
        {"year": 2024, "value": 800.3, "kind": "PUBLISHED", "source": "pub", "obs_id": "b", "note": None},
        {"year": 2025, "value": 813.1, "kind": "DERIVED", "source": "gex", "obs_id": "c", "note": "x1.6%"},
    ])
    sent = _bridge()._cost_index_history()["cost_index_history"]
    assert set(sent) == {"2024"}, "a derived level priced a run with nobody's authority"


def test_an_accepted_derived_level_prices_and_carries_the_row_that_accepted_it(monkeypatch):
    """JML accepted the CEPCI's 2025 provenance on 4 Dec 2026. The acceptance is an approved
    `index_level_<CODE>_<YEAR>` row, and it authorises use -- it does not make the level
    published, so `kind` must still read DERIVED wherever the run reports it."""
    _fake_conn(monkeypatch, [
        {"year": 2024, "value": 800.3, "kind": "PUBLISHED", "source": "pub", "obs_id": "b", "note": None},
        {"year": 2025, "value": 813.1, "kind": "DERIVED", "source": "gex", "obs_id": "c", "note": "x1.6%"},
    ], accepted={2025: "ref-abc"})
    sent = _bridge()._cost_index_history()["cost_index_history"]
    assert set(sent) == {"2024", "2025"}
    assert sent["2025"]["kind"] == "DERIVED"
    assert sent["2025"]["accepted_ref"] == "ref-abc"
    assert "accepted_ref" not in sent["2024"], "a published level needs no acceptance"


def test_an_acceptance_of_one_year_does_not_authorise_another(monkeypatch):
    _fake_conn(monkeypatch, [
        {"year": 2025, "value": 813.1, "kind": "DERIVED", "source": "gex", "obs_id": "c", "note": "a"},
        {"year": 2026, "value": 830.0, "kind": "DERIVED", "source": "gex", "obs_id": "d", "note": "b"},
    ], accepted={2025: "ref-abc"})
    assert set(_bridge()._cost_index_history()["cost_index_history"]) == {"2025"}


def test_an_unreadable_record_sends_nothing_rather_than_failing_the_run(monkeypatch):
    monkeypatch.setattr("app.core.db_backend.fuelref_connection",
                        lambda **kw: (_ for _ in ()).throw(RuntimeError("no database")))
    assert _bridge()._cost_index_history() == {}


def test_an_empty_record_sends_nothing(monkeypatch):
    _fake_conn(monkeypatch, [])
    assert _bridge()._cost_index_history() == {}


# ── the construction disclosure honours the kind ──────────────────────────────

def test_the_construction_disclosure_uses_a_derived_level_and_labels_it():
    """It filtered on kind == PUBLISHED, so a derived year read as 'no index at all'."""
    from app.core import tea_escalation as te
    breakdown = {
        "escalation": {"cost_base_year": 2024,
                       "series": [{"year": 2024, "value": 800.3, "kind": "PUBLISHED"},
                                  {"year": 2025, "value": 813.1, "kind": "DERIVED", "basis": "RECORD"}],
                       "lines": [{"name": "x"}]},
        "years": [{"year": 0, "capital": 100.0}, {"year": 1, "capital": 100.0}],
        "capital_costs": {"fixed_capital": 200.0, "working_capital": 0.0},
    }
    out = te.construction(breakdown, "2024-06-30", None, {})
    assert out["construction"] is not None, out["reason"]
    kinds = {r["calendar_year"]: r["index"]["kind"] for r in out["construction"]["years"]}
    assert kinds == {2024: "PUBLISHED", 2025: "DERIVED"}


def test_the_disclosure_still_refuses_a_year_with_no_observation_and_no_forward():
    from app.core import tea_escalation as te
    breakdown = {
        "escalation": {"cost_base_year": 2024,
                       "series": [{"year": 2024, "value": 800.3, "kind": "PUBLISHED"}],
                       "lines": [{"name": "x"}]},
        "years": [{"year": 0, "capital": 100.0}, {"year": 1, "capital": 100.0}],
        "capital_costs": {"fixed_capital": 200.0, "working_capital": 0.0},
    }
    out = te.construction(breakdown, "2024-06-30", None, {})
    assert out["construction"] is None
    assert "2025" in out["reason"] and "index_forward_CEPCI_2025" in out["reason"]


# ── against the live record ───────────────────────────────────────────────────

def test_the_live_record_reaches_the_deflator_and_only_an_accepted_derived_level_does():
    """Against the live record, so it asserts the RULE and not the day's state.

    It first read `kinds == {"PUBLISHED"}`, which was true only until a person approved an
    `index_level_<CODE>_<YEAR>` row -- JML approved CEPCI 2025 on 4 Dec 2026 and this test
    went red for the correct behaviour. A test on live data has to be written as the
    invariant: a DERIVED year reaches the deflator only when it carries the acceptance that
    let it, and a year carrying no acceptance is PUBLISHED.
    """
    from tests.pg_support import requires_pg
    requires_pg()
    sent = _bridge()._cost_index_history()
    hist = sent.get("cost_index_history")
    if not hist:
        pytest.skip("no CEPCI observations recorded (migration 136 not loaded)")
    for year, o in sorted(hist.items()):
        if o["kind"] == "DERIVED":
            assert o.get("accepted_ref"), (
                f"{year} is DERIVED and reached the deflator with no accepted_ref: nobody "
                f"approved its use, so it must have been withheld")
        else:
            assert o["kind"] == "PUBLISHED", f"{year}: unexpected kind {o['kind']}"
            assert not o.get("accepted_ref"), (
                f"{year} is published and needs no acceptance; carrying one would imply a "
                f"person had to permit a publication")
    assert all(o["obs_id"] and o["source"] for o in hist.values())
    req = _Req({int(y): IndexObservation(**o) for y, o in hist.items()})
    with escalation.request_scope(req):
        h = escalation.history_record(req)
        assert h["basis"] == "RECORD"
        for r in h["restated"]:
            assert r["year"] in SHIPPED, f"unexpected restatement of {r['year']}"


# ── the series hash, mirrored from the engine (R4, 4 Dec 2026) ───────────────

def test_the_platform_hashes_a_series_exactly_as_the_engine_does():
    """`cost_index.series_sha256` mirrors `pf_engine/pricing/gabillon/history.series_sha256`.

    It exists so a caller that DERIVES a series -- a real-terms series, divided by a deflator --
    can hash what it is about to send and check the engine hashed the same thing. A golden value
    is the only way to pin the algorithm here: sorted by year, each value through json at full
    double precision, no whitespace, NO ROUNDING. If this fails after an engine change, the
    engine is authoritative and this mirror follows it.
    """
    from app.core.cost_index import series_sha256
    pts = [{"year": 2000, "value": 394.1}, {"year": 1999, "value": 390.6}]
    golden = "27c780645b1eae671af4a373ac148177d5293aeb2badc34dde17d40ff5602fa5"
    assert series_sha256(pts) == golden
    assert series_sha256(list(reversed(pts))) == golden, "order of the input must not matter"


def test_a_restated_level_moves_the_series_hash():
    """The whole reason the hash exists: a window's first and last year stay the same while the
    fit changes. 1987, 2003 and 2024 were restated on 3 Dec."""
    from app.core.cost_index import series_sha256
    a = [{"year": 1987, "value": 324.0}, {"year": 1988, "value": 343.0}]
    b = [{"year": 1987, "value": 323.8}, {"year": 1988, "value": 343.0}]
    assert series_sha256(a) != series_sha256(b)


def test_the_hash_is_not_rounded_away():
    """Rounding here would make two different inputs hash alike, which defeats the field."""
    from app.core.cost_index import series_sha256
    assert series_sha256([{"year": 2000, "value": 100.0}]) != \
        series_sha256([{"year": 2000, "value": 100.000001}])
