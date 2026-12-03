"""The workbook preview speaks the project's currency (D1 step 7; found recording the India film, 30 Nov 2026).

A USD cost basis's preview said "AGGREGATE EUR 7,200,000": report messages never went through the display currency.
Every message is relabelled; a field key (historical `*_eur` names) never is. Offline."""
from app.core import cost_workbook as cw


def test_a_preview_message_is_in_the_workbook_currency_and_the_key_is_untouched():
    token = cw.DISPLAY_CCY.set("USD")
    try:
        rep = cw._Report()
        rep.add("ACCEPTED", "Cost Basis!G12", "installed_cost_eur", "AGGREGATE EUR 7,200,000 (ELECTROLYSIS)")
    finally:
        cw.DISPLAY_CCY.reset(token)
    row = rep.rows[0]
    assert row["detail"] == "AGGREGATE USD 7,200,000 (ELECTROLYSIS)"
    assert row["field"] == "installed_cost_eur"


def test_a_eur_workbook_is_unchanged():
    rep = cw._Report()
    rep.add("ACCEPTED", "Cost Basis!G12", "installed_cost_eur", "AGGREGATE EUR 7,200,000 (ELECTROLYSIS)")
    assert rep.rows[0]["detail"] == "AGGREGATE EUR 7,200,000 (ELECTROLYSIS)"
