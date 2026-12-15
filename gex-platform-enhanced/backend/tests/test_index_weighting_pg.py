"""Weighting a cost index's history on the GEX staff console (7 Dec 2026).

What these pin, in order:

  * a weight attaches to a TRANSITION, not a level: the first two years of a window are lag-only
    and carry no weight at all -- they are not zero-weighted, and naming one is refused;
  * every refusal is taken BEFORE the engine is asked, because a configuration the model cannot
    fit must not spend a calibration;
  * a year is whole or it is refused. `int(1990.5)` is 1990 and says nothing, and a year keys
    the weights and the weights hash;
  * **equal weights are not weights of ONE.** All-2 leaves the fit identical, because only the
    RATIOS are a decision, but the objective is then a scaled log-likelihood and must not be
    reported as a likelihood. This is the half of the 5 Dec lesson that lives in the platform;
  * **a preview records nothing** -- no reference row, no calibration, no observation;
  * the cost of a weighting is reported in the SANDWICH standard errors, parameter by parameter,
    and the effective sample size is reported but is never the headline: measured on the CEPCI,
    weighting 2021-2023 three times puts alpha and H2 below two standard errors while N_eff
    still reads 52.8 of 61;
  * both fits come out of ONE preview, so the pair cannot be of two different series;
  * nothing here can be proposed, and the two reasons are stated by name.

One shim connection inside a transaction that is always ROLLED BACK. The engine is stubbed, so
every test passes with no PF engine running -- which is also what makes the records-nothing test
honest.
"""
from __future__ import annotations

import pytest

from app.core import index_weighting as iwt
from pg_support import requires_pg


@pytest.fixture(autouse=True)
def _the_withdrawn_workbench(monkeypatch):
    """`preview` is WITHDRAWN by rule 2 (JML, 9 Dec 2026): it fits the reduced LBW model to a
    COST INDEX, and LBW is now the model for a renewable fuel curve. There is no switching it --
    the Gabillon implementation has no per-year weighting at all, which is the only reason this
    screen was built against LBW.

    The implementation was KEPT rather than deleted (`_preview_unreachable_by_rule_2`), for the
    reason the registry's real-terms validity checks were kept on 8 December: deleting it would
    make widening the one declaration silently drop a working, tested implementation. So these
    tests keep exercising it, through the kept name and with the subject rule widened.

    That the LIVE `preview` refuses, and says why, is asserted in
    tests/test_model_subject_rules.py -- not here, where the fixture would mask it.
    """
    from tests.pg_support import admit_any_cost_index
    admit_any_cost_index(monkeypatch)
    monkeypatch.setattr(iwt, "preview", iwt._preview_unreachable_by_rule_2)

IX = "ZZ_TEST_WEIGHT_INDEX"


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


def _register(conn, code=IX, frequency="ANNUAL"):
    conn.execute(
        "INSERT INTO cost_index (index_code, label, publisher, licence, basis, region, "
        "frequency, proposed_by) VALUES (?, 'TEST index', 'TEST publisher', 'TEST licence', "
        "'2020 = 100', 'US', ?, 'TEST') ON CONFLICT (index_code) DO NOTHING", (code, frequency))
    return code


def _history(conn, code=IX, first=1990, last=2025, skip=()):
    for y in range(first, last + 1):
        if y in skip:
            continue
        conn.execute(
            "INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
            "recorded_by) VALUES (?, ?, ?, 'PUBLISHED', 'TEST', 'TEST')",
            (code, str(y), 100.0 * (1.03 ** (y - first))))


def _stub(params, se, *, likelihood=True):
    """One engine answer, shaped as `lbw_forward` returns one."""
    return {
        "index": IX, "measure": "P", "model": "Reduced LBW (TEST)",
        "calibration": {
            "params": params, "standard_errors": se,
            "standard_errors_basis": "sandwich (A^-1 B A^-1)",
            "loglik": 100.0, "loglik_is_a_likelihood": likelihood,
            "observations": 36, "transitions": 34, "series_sha256": "f" * 64,
        },
        "forward": [{"year": 2030, "expected": 963.9, "p05": 771.0, "p95": 1184.7}],
        "warnings": [] if likelihood else ["a weighted fit: its objective is a quasi-likelihood"],
    }


UNIFORM_T = {"alpha": 1.2, "H1": 0.072, "H2": 0.041}
UNIFORM_SE = {"alpha": 0.529, "H1": 0.0195, "H2": 0.0188}      # t = 2.27, 3.69, 2.16
WEIGHTED_SE = {"alpha": 0.902, "H1": 0.0313, "H2": 0.0323}     # t = 1.33, 2.30, 1.27


# ── the weights themselves ───────────────────────────────────────────────────────────────────

def test_the_first_two_years_of_a_window_are_lag_only_and_carry_no_weight():
    years = list(range(1990, 2026))
    cfg = iwt.weights_for("UNIFORM", years)
    assert cfg["lag_only_years"] == [1990, 1991]
    assert cfg["transition_first"] == 1992 and cfg["transition_last"] == 2025
    assert len(cfg["effective"]) == len(years) - 2
    # Lag-only is not zero-weighted: those years are absent, not present at 0.
    assert 1990 not in {e["year"] for e in cfg["effective"]}


def test_a_weight_may_not_name_a_lag_only_year_and_the_refusal_says_why():
    with pytest.raises(iwt.WeightingError) as e:
        iwt.weights_for("MANUAL", list(range(1990, 2026)), manual={"1990": 3})
    assert "lag-only" in str(e.value) and "1990" in str(e.value)


def test_a_weight_may_not_name_a_year_outside_the_window():
    with pytest.raises(iwt.WeightingError) as e:
        iwt.weights_for("MANUAL", list(range(1990, 2026)), manual={"2030": 2})
    assert "2030" in str(e.value)


@pytest.mark.parametrize("bad", ["1990.5", " 2021x", "2021 2022", "twenty"])
def test_a_year_is_whole_or_it_is_refused_never_truncated(bad):
    with pytest.raises(iwt.WeightingError) as e:
        iwt.weights_for("MANUAL", list(range(1990, 2026)), manual={bad: 2})
    assert "calendar year" in str(e.value)


@pytest.mark.parametrize("bad", [-1.0, float("nan"), float("inf")])
def test_a_weight_is_finite_and_not_negative(bad):
    with pytest.raises(iwt.WeightingError):
        iwt.weights_for("MANUAL", list(range(1990, 2026)), manual={"2021": bad})


def test_equal_weights_are_not_weights_of_one():
    """All-2 is the same DECISION as all-1 and a different OBJECTIVE. Both must be reported."""
    years = list(range(1990, 2026))
    cfg = iwt.weights_for("MANUAL", years, manual={str(y): 2 for y in range(1992, 2026)})
    assert cfg["uniform"] is True
    # The trap: an equally weighted fit whose weights are not 1 has a SCALED objective, so it is
    # not a likelihood and must not be compared with another fit's.
    assert cfg["is_a_likelihood"] is False
    assert iwt.weights_for("UNIFORM", years)["is_a_likelihood"] is True


def test_a_decay_halves_the_weight_at_its_half_life():
    cfg = iwt.weights_for("DECAY", list(range(1990, 2026)), half_life=10)
    w = {e["year"]: e["weight"] for e in cfg["effective"]}
    assert w[2025] == pytest.approx(1.0)
    assert w[2015] == pytest.approx(0.5)
    assert w[2005] == pytest.approx(0.25)


@pytest.mark.parametrize("bad", [0, -5, None])
def test_a_decay_without_a_positive_half_life_is_refused(bad):
    with pytest.raises(iwt.WeightingError) as e:
        iwt.weights_for("DECAY", list(range(1990, 2026)), half_life=bad)
    assert "half-life" in str(e.value)


def test_a_rolling_window_keeps_its_own_years_and_zeroes_the_rest():
    cfg = iwt.weights_for("ROLLING", list(range(1990, 2026)), window_years=10)
    w = {e["year"]: e["weight"] for e in cfg["effective"]}
    assert w[2025] == 1.0 and w[2016] == 1.0
    assert w[2015] == 0.0 and w[1992] == 0.0
    assert cfg["positive_weight_count"] == 10


def test_a_rolling_window_the_model_cannot_fit_is_refused_before_the_engine():
    with pytest.raises(iwt.WeightingError) as e:
        iwt.weights_for("ROLLING", list(range(1990, 2026)), window_years=3)
    assert str(iwt.MIN_POSITIVE_WEIGHTS) in str(e.value)


def test_a_configuration_leaving_too_few_positive_weights_is_refused():
    years = list(range(1990, 2026))
    manual = {str(y): 0 for y in range(1992, 2024)}            # leaves 2 positive
    with pytest.raises(iwt.WeightingError) as e:
        iwt.weights_for("MANUAL", years, manual=manual)
    assert "positive weight" in str(e.value)


def test_an_unknown_methodology_is_refused_by_name():
    with pytest.raises(iwt.WeightingError) as e:
        iwt.weights_for("EXPONENTIAL", list(range(1990, 2026)))
    assert "EXPONENTIAL" in str(e.value) and "UNIFORM" in str(e.value)


# ── the cost of a weighting ──────────────────────────────────────────────────────────────────

def test_the_cost_is_reported_in_the_sandwich_standard_errors_parameter_by_parameter():
    cost = iwt.cost_of_weighting(_stub(UNIFORM_T, WEIGHTED_SE, likelihood=False),
                                 _stub(UNIFORM_T, UNIFORM_SE))
    assert "sandwich" in cost["basis"]
    assert sorted(cost["fell_below_two_se"]) == ["H2", "alpha"]
    assert cost["fell_below_one_se"] == []
    by = {r["parameter"]: r for r in cost["parameters"]}
    assert by["alpha"]["t_uniform"] == pytest.approx(2.268, abs=0.01)
    assert by["alpha"]["t_weighted"] == pytest.approx(1.330, abs=0.01)
    # Reported, not scored: a threshold on an approval screen invites "it passed".
    assert "not scored" in cost["reading"]


def test_a_weighting_that_costs_nothing_names_nothing():
    cost = iwt.cost_of_weighting(_stub(UNIFORM_T, UNIFORM_SE), _stub(UNIFORM_T, UNIFORM_SE))
    assert cost["fell_below_two_se"] == [] and cost["fell_below_one_se"] == []


# ── the preview ──────────────────────────────────────────────────────────────────────────────

def test_a_preview_records_nothing(pg, monkeypatch):
    _register(pg); _history(pg)
    monkeypatch.setattr(iwt, "_fit", lambda *a, **k: _stub(UNIFORM_T, UNIFORM_SE))
    before = [pg.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"]
              for t in ("reference_parameter", "index_calibration", "cost_index_observation")]
    out = iwt.preview(pg, IX, method="MANUAL", manual={"2021": 3})
    after = [pg.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"]
             for t in ("reference_parameter", "index_calibration", "cost_index_observation")]
    assert before == after
    assert out["records_nothing"] is True


def test_the_preview_says_why_nothing_here_can_be_proposed(pg, monkeypatch):
    _register(pg); _history(pg)
    monkeypatch.setattr(iwt, "_fit", lambda *a, **k: _stub(UNIFORM_T, UNIFORM_SE))
    out = iwt.preview(pg, IX)
    blocked = " ".join(out["cannot_be_proposed"])
    assert "key shape" in blocked                              # no registry family yet
    assert "one_per_input" in blocked or "same series" in blocked
    assert out["standing_when_recordable"] == "SENSITIVITY"
    assert "No TEA run is priced by this model" in out["prices_nothing"]


def test_both_fits_come_out_of_one_preview_so_they_cannot_be_of_two_series(pg, monkeypatch):
    _register(pg); _history(pg)
    seen: list[dict] = []

    def fit(code, series, horizon, cfg, headers):
        seen.append({"years": [r["year"] for r in series], "horizon": horizon,
                     "weighted": bool(cfg["overrides"])})
        return _stub(UNIFORM_T, WEIGHTED_SE if cfg["overrides"] else UNIFORM_SE,
                     likelihood=not cfg["overrides"])

    monkeypatch.setattr(iwt, "_fit", fit)
    out = iwt.preview(pg, IX, method="MANUAL", manual={"2021": 3}, horizon_years=7)
    assert len(seen) == 2 and seen[0]["weighted"] and not seen[1]["weighted"]
    assert seen[0]["years"] == seen[1]["years"] and seen[0]["horizon"] == seen[1]["horizon"] == 7
    assert out["cost"]["fell_below_two_se"]


def test_a_uniform_preview_does_not_run_the_same_fit_twice(pg, monkeypatch):
    _register(pg); _history(pg)
    calls = []
    monkeypatch.setattr(iwt, "_fit",
                        lambda *a, **k: calls.append(1) or _stub(UNIFORM_T, UNIFORM_SE))
    iwt.preview(pg, IX, method="UNIFORM")
    assert len(calls) == 1


def test_an_engine_that_cannot_answer_is_a_refusal_with_its_reason_never_an_empty_preview(
        pg, monkeypatch):
    _register(pg); _history(pg)

    def boom(*a, **k):
        raise RuntimeError("connection refused")

    monkeypatch.setattr("httpx.post", boom)
    with pytest.raises(iwt.WeightingError) as e:
        iwt.preview(pg, IX)
    assert "could not calibrate" in str(e.value) and "connection refused" in str(e.value)


def test_a_non_annual_index_is_refused_not_collapsed(pg, monkeypatch):
    code = _register(pg, "ZZ_TEST_WEIGHT_MONTHLY", frequency="MONTHLY")
    pg.execute(
        "INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
        "recorded_by) VALUES (?, '2024-01', 100.0, 'PUBLISHED', 'TEST', 'TEST')", (code,))
    monkeypatch.setattr(iwt, "_fit", lambda *a, **k: _stub(UNIFORM_T, UNIFORM_SE))
    with pytest.raises(Exception) as e:
        iwt.preview(pg, code)
    assert "collapse" in str(e.value) or "MONTHLY" in str(e.value)


def test_a_gap_in_the_record_is_refused_because_the_model_differences_adjacent_years(
        pg, monkeypatch):
    _register(pg); _history(pg, skip=(2010,))
    monkeypatch.setattr(iwt, "_fit", lambda *a, **k: _stub(UNIFORM_T, UNIFORM_SE))
    with pytest.raises(iwt.WeightingError) as e:
        iwt.preview(pg, IX)
    assert "2010" in str(e.value) and "consecutive" in str(e.value)


def test_too_few_levels_is_refused_before_the_engine(pg, monkeypatch):
    _register(pg); _history(pg, first=2021, last=2024)
    called = []
    monkeypatch.setattr(iwt, "_fit", lambda *a, **k: called.append(1))
    with pytest.raises(iwt.WeightingError) as e:
        iwt.preview(pg, IX)
    assert str(iwt.MIN_LEVELS) in str(e.value)
    assert not called


def test_the_preview_carries_each_year_s_own_recorded_note_not_an_invented_label(pg, monkeypatch):
    """The mockup labelled 2020 'Pandemic'. A reason for a weight is a claim, so the screen shows
    the RECORD's own words — kind, source and note — and nothing it made up."""
    _register(pg); _history(pg, skip=(2020,))
    # Inserted WITH its note, not updated into place: `cost_index_observation` is append-only
    # for the runtime role, so an UPDATE here is refused -- which is the guarantee working.
    pg.execute(
        "INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
        "recorded_by, note) VALUES (?, '2020', 180.0, 'PUBLISHED', 'TEST', 'TEST', "
        "'TEST note for 2020')", (IX,))
    monkeypatch.setattr(iwt, "_fit", lambda *a, **k: _stub(UNIFORM_T, UNIFORM_SE))
    out = iwt.preview(pg, IX)
    row = next(r for r in out["observation_notes"] if r["year"] == 2020)
    assert row["note"] == "TEST note for 2020" and row["kind"] == "PUBLISHED"
    assert row["source"] == "TEST"
