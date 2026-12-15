"""The CEPCI history file: what it holds, and the one thing it must not leak into.

`data/reference/cepci_annual.csv` is the authoritative GEX history of the index
(R5, 3 Dec 2026). These tests pin its shape, and pin the separation that keeps a
DERIVED level from being reported as a published one.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.core import cepci_history as hist

TEA_ENGINE = Path(__file__).resolve().parents[2] / "tea_engine"


def test_the_file_parses_and_covers_the_supplied_history():
    h = hist.read()
    assert h["index"] == "CEPCI"
    assert h["first_year"] == 1963 and h["last_year"] == 2025
    assert h["observations"] == 63 == len(h["rows"])
    assert h["basis"].startswith("1957-59")


def test_every_observation_is_sourced_positive_and_unique():
    rows = hist.read()["rows"]
    years = [r["year"] for r in rows]
    assert years == sorted(years), "rows must be ordered by year"
    assert len(set(years)) == len(years), "a year may appear once"
    for r in rows:
        assert r["source"], f"{r['year']} has no source"
        assert r["value"] > 0, f"{r['year']} is not a positive index level"
        assert r["kind"] in {"PUBLISHED", "DERIVED"}, f"{r['year']} kind {r['kind']!r}"


def test_a_derived_level_is_labelled_and_excluded_from_the_published_series():
    h = hist.read()
    assert h["derived_years"], "2025 is derived; if the publisher states a level, update this test"
    assert h["last_published_year"] < h["last_year"]
    derived = set(h["derived_years"])
    published_only = {r["year"] for r in hist.series(kinds=("PUBLISHED",))}
    assert not (derived & published_only), "series(kinds=('PUBLISHED',)) leaked a derived year"
    assert derived <= {r["year"] for r in hist.series()}, "the full series must still carry it"
    for r in h["rows"]:
        if r["kind"] == "DERIVED":
            assert r["note"], f"{r['year']} is derived and must say how it was derived"


def test_the_window_the_calibration_uses_is_the_whole_file():
    assert len(hist.series(first_year=1963)) == 63
    assert len(hist.series(first_year=1990)) == 36        # the stated sensitivity window
    assert hist.series(first_year=2025) == [{"year": 2025, "value": 813.1}]


def _supplied_cepci_years() -> set[int]:
    """The years tea_engine/cepci_extension.py injects, read from the AST.

    Parsed, not imported: importing mutates openpytea's shared in-memory frame.
    """
    tree = ast.parse((TEA_ENGINE / "cepci_extension.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", None) == "GEX_SUPPLIED_CEPCI":
            return {int(ast.literal_eval(k)) for k in node.value.keys}
    pytest.fail("GEX_SUPPLIED_CEPCI not found in tea_engine/cepci_extension.py")


def test_no_derived_year_is_injected_into_openpyteas_index():
    """A derived level must never reach CEPCI_DF.

    `/tea/cepci` serves everything in that frame and `core/tea_escalation.py` tags
    the whole series PUBLISHED, so a derived year injected there is recorded on a
    TEA run as a published index. It converts through an approved
    `cepci_forward_<year>` row instead. See cepci_extension's own docstring.
    """
    derived = set(hist.read()["derived_years"])
    injected = _supplied_cepci_years()
    assert not (derived & injected), (
        f"years {sorted(derived & injected)} are DERIVED in {hist.read()['source_file']} but are "
        "injected into openpytea's CEPCI_DF, where they would be reported as PUBLISHED")


def test_every_injected_year_is_published_in_the_history_or_absent_from_it():
    """An injected year that the history calls PUBLISHED must agree with it, or say it does not."""
    rows = {r["year"]: r for r in hist.read()["rows"]}
    for year in _supplied_cepci_years():
        row = rows.get(year)
        if row is None:
            continue                                      # outside the supplied history
        assert row["kind"] == "PUBLISHED", f"{year} is injected but {row['kind']} in the history"


# ── the GEX staff routes ───────────────────────────────────────────────────────
# They read the file and nothing else, so they need no database and no pg_store.

STAFF = {"user_id": "u_cepci_staff", "company_id": "greenearthx", "is_platform_admin": True}
CLIENT = {"user_id": "u_cepci_client", "company_id": "some_client", "is_platform_admin": False}


@pytest.fixture(scope="module")
def console():
    import json

    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient

    from app.api.v1 import routes_gex_console

    app = FastAPI()

    @app.middleware("http")
    async def bind(request: Request, call_next):
        raw = request.headers.get("x-test-payload")
        request.state.user_payload = json.loads(raw) if raw else None
        return await call_next(request)

    app.include_router(routes_gex_console.router, prefix="/api/v1/gex-console")
    return TestClient(app)


def _get(console, path, payload=STAFF):
    import json
    headers = {"x-test-payload": json.dumps(payload)} if payload else {}
    return console.get(f"/api/v1/gex-console{path}", headers=headers)


@pytest.mark.parametrize("path", ["/cepci-history", "/cepci-history.csv"])
def test_only_gex_staff_read_the_history(console, path):
    assert _get(console, path, None).status_code == 401
    r = _get(console, path, CLIENT)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "GEX_STAFF_ONLY"


def test_the_route_serves_the_file_contents_and_its_provenance(console):
    body = _get(console, "/cepci-history").json()
    h = hist.read()
    assert body["observations"] == h["observations"] == 63
    assert body["sha256"] == h["sha256"]
    assert body["derived_years"] == h["derived_years"]
    assert body["notes"], "the screen must be told what a DERIVED level means"
    assert {r["year"] for r in body["rows"]} == {r["year"] for r in h["rows"]}


def test_the_csv_route_serves_the_file_byte_for_byte(console):
    r = _get(console, "/cepci-history.csv")
    assert r.status_code == 200
    assert r.content == hist.PATH.read_bytes()
    assert r.headers["content-type"].startswith("text/csv")
    assert hist.PATH.name in r.headers["content-disposition"]
    assert r.headers["cache-control"] == "no-store"


# ── JML's provenance decision of 8 Dec 2026 ───────────────────────────────────

def test_the_history_names_its_three_upstream_sources_and_not_the_publisher():
    """Decision 3: one collapsed attribution replaced by the spans that actually apply.

    Until 8 Dec every row said "JML 2026-12-03", which hid that three different upstream
    sources supplied the levels and that none of them is the PUBLISHER -- the CEPCI is
    published by Chemical Engineering. That matters for licence (the same reason the European
    components came from Eurostat and not the PCD) and for how much weight a reader gives a
    level. Taken from the v0.2 calibration package's own history_snapshot.
    """
    rows = {r["year"]: r for r in hist.read()["rows"]}
    spans = {(1963, 2000): "vatavuk", (2001, 2010): "dtu", (2011, 2023): "towering skills"}
    for (lo, hi), needle in spans.items():
        for y in range(lo, hi + 1):
            s = rows[y]["source"].lower()
            assert needle in s, f"{y}: source is {rows[y]['source']!r}, expected {needle}"
            assert "not the publisher" in s or "not a publication" in s, \
                f"{y}: {needle} is presented as the publisher of the index"
    # 2024 is the last PUBLISHED level and the anchor of the TEA deflator. The v0.2 package
    # labels it "Await official value"; GEX does not accept that.
    assert rows[2024]["kind"] == "PUBLISHED"
    assert hist.read()["last_published_year"] == 2024
    assert "last published" in rows[2024]["note"].lower() + rows[2024]["source"].lower()
    # 2025 stays DERIVED. Accepting a derived level for pricing is a reference row, not a
    # relabelling: its kind must not move.
    assert rows[2025]["kind"] == "DERIVED"
    assert hist.PUBLISHER.startswith("Chemical Engineering")


def test_the_drift_reconciliation_reports_a_source_difference_as_its_own_thing():
    """The levels can agree while the claim about where they came from does not.

    `_cepci_drift` compared value and kind only, so the provenance correction above would have
    diverged from the recorded `cost_index_observation` rows in SILENCE: the table is
    append-only and the loader skips a period it already holds, so neither a reload nor the
    console would have shown it. A source difference must be reported, and must not be dressed
    up as a value difference -- they call for different actions.
    """
    from app.api.v1.routes_gex_console import _cepci_drift
    f = [{"year": 2020, "value": 596.2, "kind": "PUBLISHED", "source": "Towering Skills"},
         {"year": 2021, "value": 708.8, "kind": "PUBLISHED", "source": "Towering Skills"}]
    rec = {"rows": [{"year": 2020, "value": 596.2, "kind": "PUBLISHED", "source": "JML"},
                    {"year": 2021, "value": 708.8, "kind": "PUBLISHED",
                     "source": "Towering Skills"}]}
    d = _cepci_drift(f, rec)
    assert d["checked"] is True and d["agrees"] is False
    assert d["value_differs"] == [] and d["kind_differs"] == []
    assert [x["year"] for x in d["source_differs"]] == [2020]
    assert d["source_differs"][0] == {"year": 2020, "file": "Towering Skills", "recorded": "JML"}
    assert "revision_of" in (d["source_note"] or ""), "the note does not say how to correct it"
    # Agreement is still agreement.
    same = _cepci_drift(f, {"rows": [dict(r) for r in f]})
    assert same["agrees"] is True and same["source_differs"] == [] and same["source_note"] is None
