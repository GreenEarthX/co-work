"""Cost indices and their observations — the record (R2, 3 Dec 2026).

`cost_index` is the registry of indices GEX holds (migration 136): code, publisher,
LICENCE, basis, region, frequency, currency. `cost_index_observation` is append-only:
one row per period, a correction being a new row whose `revision_of` names the row it
supersedes.

Two things this module exists to make impossible:

  · **A level that was derived being read as published.** Every observation carries
    `kind` (PUBLISHED or DERIVED). `published_series()` returns only PUBLISHED rows;
    a caller that wants everything asks for it and gets the labels with it.

  · **A silently rewritten history.** `in_force()` follows the revision chain, so the
    value in force for a period is the newest row in that period's chain, and the rows
    it superseded are still there to explain an older figure.

Reads are open to every signed-in tenant (an index is reference data, and a figure's
index is part of the figure). Writes are PLATFORM_ADMIN — GEX curation.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable

KINDS = ("PUBLISHED", "DERIVED")
FREQUENCIES = ("ANNUAL", "QUARTERLY", "MONTHLY")


class CostIndexError(Exception):
    """A cost index was asked for something it cannot answer."""


def _conn(company_id: str | None = None):
    from app.core.db_backend import fuelref_connection
    return fuelref_connection(company_id=company_id) if company_id else fuelref_connection()


def indices(conn, *, state: str | None = None) -> list[dict[str, Any]]:
    """Every registered index, newest proposal first. `state` filters by lifecycle state."""
    sql = ("SELECT index_code, label, publisher, licence, basis, region, frequency, currency, "
           "source_url, note, state, proposed_by, proposed_at, approved_by, approved_at "
           "FROM cost_index")
    params: tuple = ()
    if state:
        sql += " WHERE state = ?"
        params = (state,)
    sql += " ORDER BY index_code"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def index(conn, code: str) -> dict[str, Any] | None:
    rows = conn.execute(
        "SELECT index_code, label, publisher, licence, basis, region, frequency, currency, "
        "source_url, note, state, proposed_by, proposed_at, approved_by, approved_at "
        "FROM cost_index WHERE index_code = ?", (code,)).fetchall()
    return dict(rows[0]) if rows else None


def known_codes(conn, *, approved_only: bool = False) -> set[str]:
    """The index codes that exist. The validator for anything that names an index."""
    return {r["index_code"] for r in indices(conn, state="approved" if approved_only else None)}


def observations(conn, code: str, *, kinds: Iterable[str] = KINDS) -> list[dict[str, Any]]:
    """Every observation of an index, including superseded ones, oldest period first.

    `superseded_by` is filled in so a caller can see which rows are no longer in force
    without walking the chain itself.
    """
    keep = {k.upper() for k in kinds}
    rows = [dict(r) for r in conn.execute(
        "SELECT obs_id, index_code, period, value, kind, source, published_at, revision_of, "
        "note, recorded_by, recorded_at FROM cost_index_observation WHERE index_code = ? "
        "ORDER BY period, recorded_at", (code,)).fetchall()]
    superseded = {r["revision_of"]: r["obs_id"] for r in rows if r["revision_of"]}
    out = []
    for r in rows:
        if r["kind"] not in keep:
            continue
        r["value"] = float(r["value"])
        r["superseded_by"] = superseded.get(r["obs_id"])
        r["in_force"] = r["obs_id"] not in superseded
        out.append(r)
    return out


def in_force(conn, code: str, *, kinds: Iterable[str] = KINDS) -> dict[str, dict[str, Any]]:
    """The observation in force for each period: period -> the row, revisions followed."""
    return {r["period"]: r for r in observations(conn, code, kinds=kinds) if r["in_force"]}


def annual_series(conn, code: str, *, kinds: Iterable[str] = KINDS,
                  first_year: int | None = None) -> list[dict[str, Any]]:
    """The in-force annual series as the PF engine's /pf/index/forward takes it.

    Refuses an index that is not ANNUAL rather than guessing how to collapse periods.
    """
    ix = index(conn, code)
    if ix is None:
        raise CostIndexError(f"no such cost index: {code!r}")
    if ix["frequency"] != "ANNUAL":
        raise CostIndexError(
            f"{code} is {ix['frequency']}; annual_series() does not collapse periods. "
            "Aggregate deliberately, where the rule for doing so is stated.")
    # Carries the provenance, not only the number: a consumer that prices with this series
    # has to be able to say which observation it used and whether the level was published.
    out = [{"year": int(p), "value": r["value"], "kind": r["kind"], "source": r["source"],
            "obs_id": r["obs_id"], "note": r.get("note"), "published_at": r.get("published_at")}
           for p, r in sorted(in_force(conn, code, kinds=kinds).items())]
    return [r for r in out if first_year is None or r["year"] >= first_year]


def published_series(conn, code: str, **kw) -> list[dict[str, Any]]:
    """Only what the publisher published as a level. The series a deflator may treat as fact."""
    return annual_series(conn, code, kinds=("PUBLISHED",), **kw)


def accepted_years(conn, code: str) -> dict[int, str]:
    """Years whose DERIVED level a person has accepted: year -> the approving row's ref_id.

    The acceptance is an approved `index_level_<CODE>_<YEAR>` reference row whose value equals
    the level in force (`reference_registry._check_index_level` enforces that at proposal).
    Unreadable registry -> {} and the caller withholds every derived year, which is the same
    answer it gave before acceptances existed. None of this makes a level published.
    """
    from app.core.reference_catalog import parse_index_level
    rows = conn.execute(
        "SELECT parameter_key, ref_id, value_base FROM reference_parameter "
        "WHERE state = 'approved' AND parameter_key LIKE ?", (f"index_level_{code}_%",)).fetchall()
    out: dict[int, str] = {}
    for r in rows:
        parsed = parse_index_level(r["parameter_key"])
        # The PARSE decides whose rows these are: a prefix LIKE also matches a sibling index whose
        # code begins with this one's, and that index's acceptances are not this index's.
        if parsed and parsed[0] == code:
            out[int(parsed[1])] = str(r["ref_id"])
    return out


def priced_series(conn, code: str, *, accepted: dict[int, str] | None = None,
                  **kw) -> list[dict[str, Any]]:
    """The series a deflator may price with: every PUBLISHED level, plus the DERIVED levels a
    person has accepted (JML, 4 Dec 2026).

    An accepted year carries `accepted_ref` beside its unchanged `kind` of DERIVED, so a run that
    prices on it records that it did. Nothing here relabels a derived level as published.
    """
    accepted = {} if accepted is None else accepted
    out = []
    for row in annual_series(conn, code, kinds=("PUBLISHED", "DERIVED"), **kw):
        if row["kind"] == "PUBLISHED":
            out.append(row)
        elif row["year"] in accepted:
            out.append({**row, "accepted_ref": accepted[row["year"]]})
    return out


def record(conn, obs: dict[str, Any], *, actor: str) -> dict[str, Any]:
    """Record one observation. The database enforces the period/frequency and revision rules."""
    code = obs.get("index_code")
    if index(conn, code) is None:
        raise CostIndexError(f"no such cost index: {code!r} — register it in cost_index first")
    kind = (obs.get("kind") or "PUBLISHED").upper()
    if kind not in KINDS:
        raise CostIndexError(f"kind must be one of {KINDS}, got {kind!r}")
    if kind == "DERIVED" and not (obs.get("note") or "").strip():
        raise CostIndexError("a DERIVED level must say in its note how it was derived")
    rows = conn.execute(
        "INSERT INTO cost_index_observation (index_code, period, value, kind, source, "
        "published_at, revision_of, note, recorded_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "RETURNING obs_id",
        (code, obs["period"], obs["value"], kind, obs["source"], obs.get("published_at"),
         obs.get("revision_of"), obs.get("note"), actor)).fetchall()
    return {"obs_id": rows[0]["obs_id"]}


def series_sha256(points: Iterable[dict[str, Any]]) -> str:
    """The hash of a series as the PF engine hashes the one it fits.

    MIRRORS `pf_engine/pricing/gabillon/history.series_sha256` byte for byte: sorted by year,
    each value through json at full double precision, no whitespace, no rounding. It is here so a
    caller that DERIVES a series -- a real-terms series, divided by a deflator -- can hash what it
    is about to send and check the engine hashed the same thing (migration 138, R4). If the two
    ever disagree, the engine is authoritative: it hashes what it actually fitted.
    """
    pairs = [[int(p["year"]), float(p["value"])] for p in sorted(points, key=lambda p: p["year"])]
    return hashlib.sha256(json.dumps(pairs, separators=(",", ":")).encode()).hexdigest()
