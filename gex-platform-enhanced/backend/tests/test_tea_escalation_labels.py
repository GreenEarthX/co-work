"""TEA results brief B1 and B2 (17 Dec 2026): additive labels on the per-line escalation record,
and the market reference that states why no fuel curve applies.

No database and no engine: the record is assembled from what the run stored.
"""
import asyncio

import pytest

from app.core import tea_escalation as te
from app.core import tea_market_reference as tmr

QUOTE = {"name": "HYD-01 x1", "basis": "QUOTE", "amount": 77200000.0, "factor": 1.0, "fx": None,
         "stated_amount": 77200000.0, "price_year": 2026, "currency": "INR"}
CORR = {"name": "E21", "basis": "CORRELATION", "amount": 1850517.0, "factor": 1.05,
        "fx": {"rate": 0.924, "pair": "USD->EUR"}}
RECORD = {"cost_base_year": 2026, "lines": [QUOTE, CORR], "series": [], "source": "openpytea data/cepci_values.csv",
          "history": {"basis": "RECORD", "years": [1963, 2025], "observations": 63}}


def test_a_quote_line_carries_its_tag_and_quantity_read_from_its_name():
    l = te._label_lines(RECORD)["lines"][0]
    assert (l["tag"], l["quantity"]) == ("HYD-01", 1.0)


def test_a_correlation_line_is_its_own_tag_and_a_quote_name_of_another_shape_is_not_split():
    out = te._label_lines({"lines": [CORR, {**QUOTE, "name": "Electrolyser stack"}]})["lines"]
    assert out[0]["tag"] == "E21" and "quantity" not in out[0]
    assert out[1]["tag"] == "Electrolyser stack" and "quantity" not in out[1]


def test_labels_change_no_figure_the_engine_recorded():
    before = RECORD["lines"]
    after = te._label_lines(RECORD)["lines"]
    for b, a in zip(before, after):
        for k, v in b.items():
            assert a[k] == v, k


def test_fx_is_stated_never_blank_and_no_date_is_invented():
    q, c = te._label_lines(RECORD)["lines"]
    assert q["fx_note"] == te.FX_NONE and c["fx_note"] == te.FX_APPLIED
    assert "date" not in (c["fx"] or {})


def test_the_series_label_names_the_gex_record_when_the_run_priced_on_it():
    out = te._label_source(RECORD)
    assert "openpytea" not in out["source"].lower()
    assert "63 observations" in out["source"] and "1963-2025" in out["source"]
    assert out["source_engine_text"] == RECORD["source"]  # the engine's own text is kept, not lost


def test_the_series_label_is_left_alone_when_the_run_did_not_price_on_the_record():
    esc = {**RECORD, "history": {"basis": "ENGINE_SERIES"}}
    assert te._label_source(esc)["source"] == RECORD["source"]


def test_record_labels_a_run_end_to_end(monkeypatch):
    monkeypatch.setattr(te, "_schedule", lambda project_id: {})
    out = te.record({"escalation": RECORD, "years": []}, "p")
    assert out["lines"][0]["tag"] == "HYD-01" and "openpytea" not in out["source"].lower()
    assert out["construction"] is None  # no FID date: stated, never filled


# --- B2: the market reference states why there is no fuel curve ---------------------------------

@pytest.mark.parametrize("fuel", ["E_METHANOL", "H2", "NH3", "SAF", "E_METHANE", None])
def test_every_fuel_answers_no_curve_with_a_reason(fuel):
    out = asyncio.run(tmr.fetch(fuel, {"years": []}, 5.0, {"eur_t": 4800, "source": "owner"}))
    assert out["applies"] is False and out["reason"] and out["n_observations"] == 0
    assert out["model"] is None
    assert out["entered_price"] == {"price": 4.8, "unit": "EUR/kg", "source": "owner"}
    for k in ("years", "levelised_price", "spot", "capex_floor", "long_term_equilibrium"):
        assert k not in out, f"a price curve key leaked: {k}"
