"""A purchased stream's price that cites the reference registry (F3, JML 26 Nov 2026).

The TEST run CLM-MBC-fce7592753 carried its CO2 price as the text "registry co2_feedstock_price DE
(proposed re-approval)": no row id, so its inputs check could not read the row's state. A citation
now resolves to the row in force at the stated price and unit, and the run carries the row's id.
No database: a fake registry.
"""
from __future__ import annotations

import pytest

from app.core import calculation_chain as cc
from app.core import tea_report

APPROVED = {"ref_id": "fd2aaca2-0b53-418a-a8e7-874c07b5caea", "parameter_key": "co2_feedstock_price",
            "pathway": "ANY", "region": "DE", "state": "approved", "value_base": 208.0, "unit": "EUR/t"}
PROPOSED = {**APPROVED, "ref_id": "23698c26-05be-4919-97af-32775913bfa2", "state": "proposed"}


class Fake:
    def __init__(self, in_force=APPROVED, rows=(APPROVED, PROPOSED)):
        self._in, self._rows = in_force, {r["ref_id"]: r for r in rows}

    def in_force(self, key, region, pathway="ANY"):
        i = self._in
        return i if i and (i["parameter_key"], i["region"]) == (key, region) else None

    def row(self, ref_id):
        return self._rows.get(ref_id)


def cite(source, price=208.0, unit="t/day", reg=Fake()):
    return cc.cite_registry("co2", source, price, unit, reg)


def test_a_citation_by_key_resolves_to_the_row_in_force_and_carries_its_id():
    out = cite("registry co2_feedstock_price DE (proposed re-approval)")
    assert out.endswith(f"({APPROVED['ref_id']})")


def test_a_citation_by_id_of_the_row_in_force_is_kept_as_written():
    s = f"at registry co2_feedstock_price DE EUR 208/t, approved ({APPROVED['ref_id']})"
    assert cite(s) == s


@pytest.mark.parametrize("source,kw,code", [
    (f"registry row ({PROPOSED['ref_id']})", {}, "REGISTRY_ROW_NOT_IN_FORCE"),          # proposed, not in force
    ("registry co2_feedstock_price NL", {}, "REGISTRY_ROW_NOT_IN_FORCE"),               # no row for that region
    ("registry co2_feedstock_price DE", {"price": 210.0}, "REGISTRY_PRICE_MISMATCH"),   # another value
    ("registry co2_feedstock_price DE", {"unit": "kg/day"}, "REGISTRY_UNIT_MISMATCH"),  # per t vs kg
    ("registry co2_feedstock_price DE", {"reg": None}, "REGISTRY_UNAVAILABLE"),         # registry unreadable
])
def test_a_citation_that_does_not_hold_is_refused(source, kw, code):
    with pytest.raises(cc.ChainError) as e:
        cite(source, **kw)
    assert e.value.code == code


def test_a_source_that_cites_no_registry_row_is_the_stater_s_own():
    assert cite("supplier quote SQ-9, 2026", reg=None) == "supplier quote SQ-9, 2026"
    assert cite("registry of contracts, buyer letter", reg=None) == "registry of contracts, buyer letter"


def test_the_inputs_check_now_reads_the_cited_row():
    base = {"tea_inputs": {"request": {"quote_plant": {"variable_opex": {
        "co2": {"source": cite("registry co2_feedstock_price DE")}}}}}}
    assert tea_report.cited_refs(base) == {APPROVED["ref_id"]: "price of co2"}
    status = tea_report.inputs_status(base, [], {APPROVED["ref_id"]: "superseded"}, None)
    assert {"check": "price of co2", "result": "CHANGED", "detail": "Row fd2aaca2 is now superseded."} in status["checks"]


def test_the_engine_s_refusal_reaches_the_person_in_its_own_words(monkeypatch):
    """A 422 from the TEA engine becomes {code, message} for the screen, not the raw response text."""
    import asyncio
    import httpx
    from fastapi import HTTPException
    from app.api.v1 import routes_tea

    said = "PURCHASE_NOT_NEEDED: co2: made on site 50,000 t/yr covers the 41,250 t/yr required. Nothing was priced."

    class Client:
        def __init__(self, *a, **k): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **k): return httpx.Response(422, json={"detail": said})

    monkeypatch.setattr(routes_tea.httpx, "AsyncClient", Client)
    with pytest.raises(HTTPException) as e:
        asyncio.run(routes_tea._call_tea("/compute", {}, None))
    assert e.value.status_code == 422
    assert e.value.detail == {"code": "PURCHASE_NOT_NEEDED", "message": said.split(": ", 1)[1]}   # no code in the words
