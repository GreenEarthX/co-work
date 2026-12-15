"""Choosing the estimation window on the GEX staff console (5 Dec 2026).

What these pin, in order:

  * `index_window.candidates` — every first year the RECORD admits and the points each leaves,
    with the engine's floor of 10 reported rather than assumed, and the last year never a choice;
  * the refusals, all of them taken BEFORE a calibration is spent: a year the record does not
    hold, a window under the floor, an index as its own deflator;
  * **a preview records nothing** — no reference row, no `index_calibration`, no observation.
    This is the guarantee the screen rests on: trying the window that disagrees with you must be
    free, or nobody tries it;
  * `propose` writes `value_base` = the chosen first year and low/high = the years EXAMINED, and
    is refused for exactly the choices `_refusals` names;
  * the console's two routes are GET and the proposal goes to the reference router, because the
    console is GET-only and writes no decision.

One shim connection inside a transaction that is always ROLLED BACK, so the dev database is not
written. The engine is never called: a stub stands in, which is also what makes the
records-nothing test honest — it passes with no PF engine running at all.
"""
from __future__ import annotations

import pytest

from app.core import index_window as iw
from app.core import reference_registry as reg
from pg_support import requires_pg


@pytest.fixture(autouse=True)
def _any_cost_index_is_a_subject(monkeypatch):
    """This file fits THROWAWAY index codes, so rule 1's "the CEPCI and nothing else" has to be
    widened for it. See pg_support.admit_any_cost_index; the rule is owned by
    tests/test_model_subject_rules.py, which runs with it in force."""
    from tests.pg_support import admit_any_cost_index
    admit_any_cost_index(monkeypatch)

IX = "ZZ_TEST_CHOICE_INDEX"
DEF = "ZZ_TEST_CHOICE_DEFLATOR"


@pytest.fixture
def pg():
    requires_pg()
    from app.core.db_backend import fuelref_connection
    conn = fuelref_connection(company_id="PLATFORM_ADMIN")
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


def _register(conn, code, frequency="ANNUAL"):
    conn.execute(
        "INSERT INTO cost_index (index_code, label, publisher, licence, basis, region, "
        "frequency, proposed_by) VALUES (?, 'TEST index', 'TEST publisher', 'TEST licence', "
        "'2020 = 100', 'US', ?, 'TEST') ON CONFLICT (index_code) DO NOTHING", (code, frequency))
    return code


def _history(conn, code, first=1990, last=2025):
    for y in range(first, last + 1):
        conn.execute(
            "INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
            "recorded_by) VALUES (?, ?, ?, 'PUBLISHED', 'TEST', 'TEST')",
            (code, str(y), 100.0 * (1.03 ** (y - first))))


# A calibration shaped exactly as the engine answers one, with sigma_S on its bound and rho
# undistinguished — the real CEPCI fit's shape, so the warnings under test are the real ones.
STUB = {
    "calibration": {
        "observations": 36, "first_year": 1990, "last_year": 2025,
        "loglik": 55.4, "engine_version": "TEST",
        "series_sha256": "f" * 64,
        "params": {"kappa": 0.20, "sigma_S": 0.002, "sigma_L": 0.05, "rho": -0.30,
                   "mu_L": 0.0294},
        "standard_errors": {"kappa": 0.177, "sigma_S": None, "sigma_L": 0.011,
                            "rho": 108.0, "mu_L": 0.008},
        "parameters_on_a_bound": ["sigma_S"],
        "filtered_long_term_level": 820.0,
        "observed_log_growth_per_year": 0.0294,
    },
    "forward": [{"year": 2026, "p05": 1.0, "expected": 2.0, "p95": 3.0}],
    "model": "gabillon-two-factor",
}


class _Resp:
    def __init__(self, payload):
        self._p = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._p


@pytest.fixture
def engine(monkeypatch):
    """Stand in for the PF engine, and record what it was asked to fit."""
    calls = []

    def post(url, **kw):
        calls.append({"url": url, "json": kw.get("json")})
        return _Resp(STUB)

    import httpx
    monkeypatch.setattr(httpx, "post", post)
    return calls


# ── the candidates the record admits ────────────────────────────────────────

def test_the_candidates_are_the_record_s_years_with_the_points_each_leaves(pg):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    c = iw.candidates(pg, IX)
    assert c["last_year"] == 2025
    assert c["total_points"] == 36
    assert c["minimum_points"] == 10
    first = {r["first_year"]: r for r in c["candidates"]}
    assert first[1990]["points"] == 36
    assert first[2025]["points"] == 1
    assert first[2016]["points"] == 10 and first[2016]["admissible"]
    assert first[2017]["points"] == 9 and not first[2017]["admissible"]


def test_the_floor_is_the_engine_s_ten_and_is_reported_not_assumed(pg):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    assert iw.MIN_POINTS == reg.MIN_CALIBRATION_POINTS == 10
    c = iw.candidates(pg, IX)
    assert c["latest_admissible_first_year"] == 2016
    assert all(r["admissible"] == (r["points"] >= 10) for r in c["candidates"])


def test_a_year_added_to_the_record_widens_every_window_without_a_new_approval(pg):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    before = {r["first_year"]: r["points"] for r in iw.candidates(pg, IX)["candidates"]}
    _history(pg, IX, 2026, 2026)
    after = iw.candidates(pg, IX)
    assert after["last_year"] == 2026
    # The window stores its FIRST year only, so each one gains the new point.
    assert all(after_n == before[y] + 1
               for y in before
               for after_n in [next(r["points"] for r in after["candidates"]
                                    if r["first_year"] == y)])


def test_a_real_window_is_offered_only_for_years_both_series_hold(pg):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    _register(pg, DEF)
    _history(pg, DEF, 2000, 2025)
    c = iw.candidates(pg, IX, deflator=DEF)
    assert c["total_points"] == 26
    assert min(r["first_year"] for r in c["candidates"]) == 2000


def test_an_index_with_no_observations_is_refused_not_answered_empty(pg):
    _register(pg, IX)
    with pytest.raises(iw.WindowChoiceError) as e:
        iw.candidates(pg, IX)
    assert "no annual observations" in str(e.value)


# ── the refusals, before a calibration is spent ─────────────────────────────

def test_a_year_the_record_does_not_hold_is_refused(pg):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    out = iw.preview(pg, IX, 1963)
    assert out["calibration"] is None
    assert any("not a year" in r for r in out["refusals"])


def test_a_window_under_the_floor_is_refused_without_asking_the_engine(pg, engine):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    out = iw.preview(pg, IX, 2020)
    assert out["calibration"] is None
    assert any("at least 10" in r for r in out["refusals"])
    assert engine == [], "a window below the floor must not spend a calibration"


def test_an_index_cannot_be_its_own_deflator(pg, engine):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    out = iw.preview(pg, IX, 1990, deflator=IX)
    assert any("own deflator" in r for r in out["refusals"])
    assert engine == []


# ── a preview records nothing ───────────────────────────────────────────────

def _counts(conn):
    """Rows in every table a preview could conceivably touch."""
    out = []
    for t in ("reference_parameter", "index_calibration", "cost_index_observation"):
        row = conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()
        out.append(row["n"] if hasattr(row, "keys") else row[0])
    return tuple(out)


def test_a_preview_writes_nothing_at_all(pg, engine):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    before = _counts(pg)
    out = iw.preview(pg, IX, 1990)
    assert out["records_nothing"] is True
    assert out["calibration"]["observations"] == 36
    assert _counts(pg) == before


def test_a_preview_says_which_parameters_the_window_does_not_support(pg, engine):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    out = iw.preview(pg, IX, 1990)
    ident = out["identification"]["parameters"]
    assert ident["sigma_S"]["on_a_bound"] is True
    assert ident["sigma_S"]["identified"] is False
    # kappa 0.20 +- 0.177 is estimated but not distinguished from zero: both must be said.
    assert ident["kappa"]["identified"] is True
    assert ident["kappa"]["distinguishable_from_zero"] is True
    assert ident["rho"]["distinguishable_from_zero"] is False
    assert any("on a bound" in w for w in out["warnings"])
    assert any("rho" in w for w in out["warnings"])
    # And the driver-level reading the approver reads first.
    assert out["identification"]["all_drivers_identified"] is True
    assert out["identification"]["drivers_unidentified"] == []


def test_a_short_window_is_called_short_in_words(pg, engine):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    assert any("short sample" in w for w in iw.preview(pg, IX, 2010)["warnings"])
    assert not any("short sample" in w for w in iw.preview(pg, IX, 1990)["warnings"])


def test_the_window_previewed_is_the_series_sent(pg, engine):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    iw.preview(pg, IX, 2000)
    sent = engine[-1]["json"]["series"]
    assert [p["year"] for p in sent] == list(range(2000, 2026))


def test_an_engine_that_cannot_answer_is_a_refusal_never_an_empty_preview(pg, monkeypatch):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)

    def boom(*a, **kw):
        raise RuntimeError("connection refused")

    import httpx
    monkeypatch.setattr(httpx, "post", boom)
    with pytest.raises(iw.WindowChoiceError) as e:
        iw.preview(pg, IX, 1990)
    assert "could not calibrate" in str(e.value)


# ── proposing ───────────────────────────────────────────────────────────────

def test_a_proposal_records_the_chosen_year_and_the_years_examined(pg):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    row = iw.propose(pg, IX, 1990, actor="TEST_ADMIN", examined=[2000, 2010, 1990])
    assert row["parameter_key"] == f"index_window_{IX}"
    assert row["state"] == "proposed"
    assert float(row["value_base"]) == 1990.0
    assert float(row["value_low"]) == 1990.0
    assert float(row["value_high"]) == 2010.0
    assert row["proposed_by"] == "TEST_ADMIN"
    assert "First years examined: 1990, 2000, 2010" in row["source_name"]


def test_the_chosen_year_is_always_among_those_examined(pg):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    row = iw.propose(pg, IX, 2010, actor="TEST_ADMIN", examined=[])
    assert float(row["value_low"]) == float(row["value_high"]) == 2010.0


def test_a_real_window_is_a_study_and_cannot_be_proposed(pg):
    """Replaces a test that asserted the opposite (8 Dec 2026).

    It used to pin that a real-deflated window IS proposed under the deflated key. It was: that
    is how three of them came to be approved on 4 Dec, which deadlocked the production gate
    (see reference_catalog.PRICING_TERMS). A study is now refused as a proposal -- while the key
    shape stays right, because the three already in force have to remain parseable or nothing
    drives their withdrawal.
    """
    from app.core.reference_catalog import index_window_key, parse_index_window
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    _register(pg, DEF)
    _history(pg, DEF, 1990, 2025)
    with pytest.raises(iw.WindowChoiceError) as e:
        iw.propose(pg, IX, 1990, actor="TEST_ADMIN", examined=[1990], deflator=DEF)
    assert "constant money" in str(e.value) and "SENSITIVITY" in str(e.value)

    key = index_window_key(IX, DEF)
    parsed = parse_index_window(key)
    assert parsed and parsed[0] == IX and parsed[1] == DEF


def test_a_real_window_still_previews_and_says_it_cannot_be_proposed(pg):
    """The study must not become harder to run: the four real-deflated CEPCI fits are how anyone
    knows what the nominal window costs in precision."""
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    _register(pg, DEF)
    _history(pg, DEF, 1990, 2025)
    # No engine call: `_refusals` is what gates the preview, and it must stay empty for a study.
    assert iw._refusals(pg, IX, 1990, DEF) == []
    assert iw._proposal_refusal(IX, DEF) is not None
    assert iw._proposal_refusal(IX, None) is None


def test_proposing_is_refused_for_exactly_what_the_preview_refuses(pg):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    for year, fragment in ((2020, "at least 10"), (1963, "not a year")):
        with pytest.raises(iw.WindowChoiceError) as e:
            iw.propose(pg, IX, year, actor="TEST_ADMIN", examined=[])
        assert fragment in str(e.value)


def test_a_proposal_is_not_an_approval(pg):
    _register(pg, IX)
    _history(pg, IX, 1990, 2025)
    row = iw.propose(pg, IX, 1990, actor="TEST_ADMIN", examined=[1990])
    assert row["state"] == "proposed" and not row.get("approved_by")
    # And the proposer may not then approve it: the second pair of eyes is the whole point.
    with pytest.raises(reg.RegistryError):
        reg.approve(pg, row["ref_id"], actor="TEST_ADMIN")


# ── where the routes live ───────────────────────────────────────────────────

def test_the_console_offers_the_window_choice_read_only():
    from app.api.v1 import routes_gex_console as rc
    found = {r.path: sorted(r.methods) for r in rc.router.routes
             if "window" in r.path}
    assert found == {"/cost-indices/{code}/window-candidates": ["GET"],
                     "/cost-indices/{code}/window-preview": ["GET"]}


def test_the_proposal_is_written_by_the_reference_router_not_the_console():
    from app.api.v1 import routes_gex_console as rc
    from app.api.v1 import routes_reference as rr
    assert all("GET" in r.methods for r in rc.router.routes)
    assert any(r.path == "/index-window" and "POST" in r.methods for r in rr.router.routes)


def test_the_body_cannot_name_the_proposer():
    from app.api.v1.routes_reference import IndexWindowProposal
    import pydantic
    with pytest.raises(pydantic.ValidationError):
        IndexWindowProposal(index_code="CEPCI", first_year=1963, examined=[1963],
                            proposed_by="SOMEONE ELSE")
