"""The contracts list carries each contract's currency (D1; found recording the India film, 30 Nov 2026).

`/api/v1/contracts/` returned `price_eur_kg` with no `currency`, so a USD trade showed as "EUR 1.20/kg" on the
Contracts page. The row's currency comes from the record's terms; the price name is historical. Offline."""
from app.api.v1 import contracts_sqlite as cs
from currency_guard import amounts_without_currency


def test_a_contract_row_keeps_its_currency():
    row = {"id": "c1", "price_eur_kg": 1.2, "volume_mtpd": 1.65, "currency": "USD", "status": "confirmed"}
    shaped = cs._shape(row)
    assert shaped["currency"] == "USD"
    assert amounts_without_currency({"contracts": [shaped]}) == []
