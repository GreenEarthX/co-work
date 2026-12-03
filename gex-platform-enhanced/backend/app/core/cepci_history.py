"""The CEPCI published history GEX holds, read from one file.

`data/reference/cepci_annual.csv` is the authoritative GEX history of the index
(63 annual observations, 1963-2025, basis 1957-59 = 100). openpytea's own
`data/cepci_values.csv` covers 1990-2024 and stays the TEA deflator's working
copy; where the two disagree the CSV's `note` column records it rather than
hiding it.

Read by `scripts/propose_cepci_forward_20261203.py` (the Gabillon calibration)
and by `GET /api/v1/gex-console/cepci-history` (the GEX staff screen). Nothing
writes it: a new observation is a change to the file, under review like any
other. Migration to `cost_index_observation` is R2.

A row's `kind` is PUBLISHED for a published annual average and DERIVED where
only a rate of change was published. A DERIVED value is never presented as
published — callers that need published-only data pass `kinds=("PUBLISHED",)`.
"""
from __future__ import annotations

import csv
import hashlib
from pathlib import Path
from typing import Any, Iterable

PATH = Path(__file__).resolve().parents[2] / "data" / "reference" / "cepci_annual.csv"
INDEX_CODE = "CEPCI"
BASIS = "1957-59 = 100"
PUBLISHER = "Chemical Engineering (CEPCI), annual average"


def _read_rows() -> list[dict[str, Any]]:
    text = PATH.read_text()
    body = "\n".join(ln for ln in text.splitlines() if not ln.startswith("#"))
    rows: list[dict[str, Any]] = []
    for r in csv.DictReader(body.splitlines()):
        rows.append({"year": int(r["year"]), "value": float(r["value"]),
                     "kind": (r.get("kind") or "PUBLISHED").strip().upper(),
                     "source": (r.get("source") or "").strip(),
                     "note": (r.get("note") or "").strip()})
    rows.sort(key=lambda r: r["year"])
    return rows


def read() -> dict[str, Any]:
    """The whole history with its provenance and the file's sha256."""
    rows = _read_rows()
    pub = [r for r in rows if r["kind"] == "PUBLISHED"]
    return {
        "index": INDEX_CODE, "basis": BASIS, "publisher": PUBLISHER,
        "rows": rows, "observations": len(rows),
        "first_year": rows[0]["year"], "last_year": rows[-1]["year"],
        "last_published_year": pub[-1]["year"] if pub else None,
        "derived_years": [r["year"] for r in rows if r["kind"] == "DERIVED"],
        "source_file": f"data/reference/{PATH.name}",
        "sha256": hashlib.sha256(PATH.read_bytes()).hexdigest(),
    }


def series(first_year: int | None = None,
           kinds: Iterable[str] = ("PUBLISHED", "DERIVED")) -> list[dict[str, Any]]:
    """The series as the PF engine's /pf/index/forward takes it: year and value only."""
    keep = {k.upper() for k in kinds}
    return [{"year": r["year"], "value": r["value"]} for r in _read_rows()
            if r["kind"] in keep and (first_year is None or r["year"] >= first_year)]
