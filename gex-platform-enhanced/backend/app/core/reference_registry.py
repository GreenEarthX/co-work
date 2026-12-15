"""
Reference data registry — reading, resolving and curating reference values.
==========================================================================
Schema: alembic 061 (`reference_parameter`, `reference_version`). PostgreSQL only;
no table is created here. The tables belong to the fuel-reference slice, so the
connection is `fuelref_connection()`, and on SQLite the registry is simply absent:
every lookup falls back to the caller's code default, marked `model_default`.

Three rules from the design brief (docs/reference_registry):

  · Code holds no reference numbers. A constant is a last-resort fallback, used
    only when no approved value exists, and every use is logged.
  · Append-only. A value is never edited; approval supersedes the old row, which
    stays readable through `as_of`. The database enforces this (061's trigger).
  · No automatic change to project inputs. Nothing here writes a project.

The curation functions take a connection and never commit: the route commits, so
a test can run the whole lifecycle inside one transaction and roll it back.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import date, datetime, timezone
from typing import Any, NamedTuple, Optional

from app.core.reference_catalog import (
    MONETARY_FAMILIES, PARAMETERS, PATHWAYS, SOURCE_CLASSES, UNIT_FAMILIES,
    family_of, pathway_chain, region_chain,
)

logger = logging.getLogger("gex.reference_registry")

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REGION = re.compile(r"^([A-Z]{2}|EU|ROW|ANY)$")

# One WARNING per (key, pathway, region); every use is still logged at INFO.
_announced_fallback: set[tuple[str, str, str]] = set()


class RegistryError(ValueError):
    """A request the registry refuses. `status` is the HTTP code to answer with."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class Resolved(NamedTuple):
    """A value and where it came from: `reference` (a registry row) or `model_default`."""
    value: Any
    source_class: str
    ref_id: Optional[str] = None
    unit: Optional[str] = None
    value_low: Optional[float] = None
    value_high: Optional[float] = None


def _today() -> str:
    return date.today().isoformat()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def registry_available() -> bool:
    from app.core.db_backend import fuelref_is_postgres
    return fuelref_is_postgres()


def _connection():
    from app.core.db_backend import fuelref_connection
    return fuelref_connection()


def _iso_date(value: Optional[str], field: str) -> Optional[str]:
    if value is None:
        return None
    if not _ISO_DATE.match(value):
        raise RegistryError(f"{field} must be an ISO date (YYYY-MM-DD), got {value!r}")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise RegistryError(f"{field} is not a valid date: {value!r}") from exc
    return value


# ── Reading ─────────────────────────────────────────────────────────────────

def in_force(conn, parameter_key: str, pathway: str, region: str,
             as_of: Optional[str] = None) -> Optional[dict]:
    """The row in force for EXACTLY (key, pathway, region) on `as_of` (default today).

    In force = approved or since superseded, `valid_from <= as_of`, latest
    `valid_from`. Approval requires a later `valid_from` than its predecessor, so
    the latest one on or before a date is the one that was in force on that date.
    """
    as_of = _iso_date(as_of, "as_of") or _today()
    row = conn.execute(
        "SELECT * FROM reference_parameter "
        "WHERE parameter_key = ? AND pathway = ? AND region = ? "
        "AND state IN ('approved', 'superseded') AND valid_from <= ? "
        "ORDER BY valid_from DESC LIMIT 1",
        (parameter_key, pathway, region, as_of)).fetchone()
    return dict(row) if row else None


def list_in_force(conn, parameter_key: Optional[str] = None, pathway: Optional[str] = None,
                  region: Optional[str] = None, as_of: Optional[str] = None) -> list[dict]:
    """Every (key, pathway, region) in force on `as_of`, optionally filtered exactly."""
    as_of = _iso_date(as_of, "as_of") or _today()
    where, params = ["state IN ('approved', 'superseded')", "valid_from <= ?"], [as_of]
    for col, val in (("parameter_key", parameter_key), ("pathway", pathway),
                     ("region", region)):
        if val is not None:
            where.append(f"{col} = ?")
            params.append(val)
    rows = conn.execute(
        "SELECT * FROM reference_parameter WHERE " + " AND ".join(where) +
        " ORDER BY parameter_key, pathway, region, valid_from DESC", tuple(params)).fetchall()
    latest: dict[tuple, dict] = {}
    for r in rows:
        latest.setdefault((r["parameter_key"], r["pathway"], r["region"]), dict(r))
    return list(latest.values())


def resolve(conn, parameter_key: str, pathway: str = "ANY", region: str = "ANY",
            as_of: Optional[str] = None) -> Optional[dict]:
    """The most specific row in force, walking pathway then region toward ANY.

    `H2_PEM`/`DE` tries H2_PEM, H2, ANY against DE, EU, ROW, ANY — pathway first,
    because a technology figure for the wrong region is closer than a generic
    figure for the right one. The returned row carries `matched_pathway` and
    `matched_region` so a caller can see how far it had to fall back.
    """
    for p in pathway_chain(pathway):
        for r in region_chain(region):
            row = in_force(conn, parameter_key, p, r, as_of)
            if row:
                row["matched_pathway"], row["matched_region"] = p, r
                return row
    return None


def resolve_or_default(parameter_key: str, default: Any, pathway: str = "ANY",
                       region: str = "ANY", as_of: Optional[str] = None,
                       conn=None) -> Resolved:
    """The registry value, or `default` marked `model_default` — and logged.

    This is the only sanctioned way for code to use a reference constant.
    """
    if parameter_key not in PARAMETERS:
        raise RegistryError(f"unknown parameter_key {parameter_key!r}")
    row = None
    if registry_available():
        own = conn is None
        c = conn or _connection()
        try:
            row = resolve(c, parameter_key, pathway, region, as_of)
        finally:
            if own:
                c.close()
    if row:
        return Resolved(row["value_base"], "reference", row["ref_id"], row["unit"],
                        row["value_low"], row["value_high"])

    key = (parameter_key, pathway, region)
    msg = ("reference fallback: no approved %s for pathway=%s region=%s; "
           "using code default %r (model_default)")
    if key not in _announced_fallback:
        _announced_fallback.add(key)
        logger.warning(msg, parameter_key, pathway, region, default)
    else:
        logger.info(msg, parameter_key, pathway, region, default)
    return Resolved(default, "model_default")


def list_proposed(conn) -> list[dict]:
    """Rows awaiting a decision, each with the row in force it would supersede (or None)."""
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM reference_parameter WHERE state = 'proposed' ORDER BY proposed_at").fetchall()]
    for r in rows:
        r["in_force"] = in_force(conn, r["parameter_key"], r["pathway"], r["region"])
    return rows


def get_row(conn, ref_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM reference_parameter WHERE ref_id = ?",
                       (ref_id,)).fetchone()
    return dict(row) if row else None


def latest_version(conn) -> Optional[dict]:
    row = conn.execute("SELECT * FROM reference_version "
                       "ORDER BY version_number DESC LIMIT 1").fetchone()
    return _version(row)


def get_version(conn, version_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM reference_version WHERE version_id = ?",
                       (version_id,)).fetchone()
    return _version(row)


def _version(row) -> Optional[dict]:
    if not row:
        return None
    d = dict(row)
    d["ref_ids"] = json.loads(d.pop("ref_ids_json"))
    return d


# ── Curating ────────────────────────────────────────────────────────────────

def validate_proposal(p: dict) -> dict:
    """Check a proposal against the closed catalog. Returns the normalised row."""
    key = p.get("parameter_key")
    family = family_of(key)
    if family is None:
        raise RegistryError(
            f"unknown parameter_key {key!r}: the catalog is closed "
            "(app/core/reference_catalog.py) so that two quantities never share a key")
    pathway = p.get("pathway") or "ANY"
    region = p.get("region") or "ANY"
    if pathway not in PATHWAYS:
        raise RegistryError(f"pathway must be one of {PATHWAYS}, got {pathway!r}")
    if not _REGION.match(region):
        raise RegistryError(f"region must be an ISO country, EU, ROW or ANY, got {region!r}")
    unit = p.get("unit")
    if unit not in UNIT_FAMILIES[family]:
        raise RegistryError(
            f"{key} is {family}; unit must be one of {UNIT_FAMILIES[family]}, got {unit!r}")
    if p.get("source_class") not in SOURCE_CLASSES:
        raise RegistryError(f"source_class must be one of {SOURCE_CLASSES}")
    if not p.get("source_name"):
        raise RegistryError("source_name is required")

    base = p.get("value_base")
    if base is None:
        raise RegistryError("value_base is required")
    low, high = p.get("value_low"), p.get("value_high")
    if (low is not None and low > base) or (high is not None and base > high):
        raise RegistryError("values must satisfy value_low <= value_base <= value_high")

    currency, price_date = p.get("currency"), _iso_date(p.get("price_base_date"),
                                                        "price_base_date")
    if family in MONETARY_FAMILIES:
        prefix = unit.split("/", 1)[0]
        if currency != prefix:
            raise RegistryError(f"{unit} is monetary: currency must be {prefix!r}")
        if not price_date:
            raise RegistryError("price_base_date is required for a monetary value")
    elif currency is not None:
        raise RegistryError(f"{key} is not monetary: currency must be empty")

    return {
        "parameter_key": key, "pathway": pathway, "region": region,
        "value_low": low, "value_base": base, "value_high": high, "unit": unit,
        "currency": currency, "price_base_date": price_date,
        "source_class": p["source_class"], "source_name": p["source_name"],
        "source_url": p.get("source_url"),
        "retrieved_at": _iso_date(p.get("retrieved_at"), "retrieved_at") or _today(),
        "valid_from": _iso_date(p.get("valid_from"), "valid_from") or _today(),
        "note": p.get("note"),
        **_policy_fields(p),
    }


def _policy_fields(p: dict) -> dict:
    """Decision-test attribution (migration 121). Optional: ordinary reference
    data carries none. An institution's policy may cite its establishing
    reference; GEX's own values never do (JML approves them, nothing establishes them)."""
    party = p.get("policy_party")
    context = p.get("policy_context")
    reference = p.get("policy_reference")
    if party is None and context is None and reference is None:
        return {}
    if not party:
        raise RegistryError("policy_party is required when a policy context or reference is given")
    if reference and party == "GEX":
        raise RegistryError("a GEX value has no establishing reference: JML approves GEX defaults")
    if context is not None and not isinstance(context, dict):
        raise RegistryError("policy_context must be an object (instrument, stage, scenario)")
    return {"policy_party": party, "policy_context": json.dumps(context, sort_keys=True) if context else None,
            "policy_reference": reference}


# The PF engine's `IndexForwardRequest` requires at least this many annual points. Named here
# because a window that leaves fewer cannot be fitted, so it must not be proposed either.
MIN_CALIBRATION_POINTS = 10


def _check_index_forward(conn, parameter_key: str) -> None:
    """An `index_forward_<CODE>_<PERIOD>` key must name a registered index, at its own frequency.

    The catalogue admits this family by shape and cannot check the code: it must import without a
    database. Here there is a connection, so this is where the question is asked. Without it,
    `index_forward_TYPO_2030` would validate and sit in the registry describing nothing.
    """
    from app.core.reference_catalog import INDEX_FORWARD_RE
    m = INDEX_FORWARD_RE.match(parameter_key or "")
    if not m:
        return                                   # not this family (the deprecated key included)
    code, period = m.group(1), m.group(2)
    # Rule 1 (JML, 9 Dec 2026): Gabillon calibrates the CEPCI forward curve and nothing else.
    # A forward row IS that calibration's output, so its index must be the CEPCI. Asked here,
    # before the probe, because it reads the KEY only -- a refusal that needs a database is one
    # that gets skipped wherever there isn't one, which is how the terms rule went unenforced.
    from app.core.reference_catalog import (model_for_subject, model_may_be_applied,
                                            why_model_cannot_be_applied)
    _model = model_for_subject("COST_INDEX") or ""
    if not model_may_be_applied(_model, "COST_INDEX", code):
        raise RegistryError(
            f"{parameter_key}: {why_model_cannot_be_applied(_model, 'COST_INDEX', code)}")
    # Probe for the table with a query that CANNOT fail. Selecting from a missing table would
    # raise, and on PostgreSQL that leaves the whole transaction aborted -- so swallowing the
    # exception would turn a pre-136 database into "every later statement fails", which is far
    # worse than not checking. to_regclass returns NULL instead of raising.
    probe = conn.execute("SELECT to_regclass('public.cost_index') IS NOT NULL AS present").fetchall()
    if not probe or not probe[0]["present"]:
        return                                   # pre-136 database: nothing to check against
    rows = conn.execute("SELECT frequency FROM cost_index WHERE index_code = ?", (code,)).fetchall()
    if not rows:
        raise RegistryError(
            f"{parameter_key}: no cost index {code!r} is registered. Register it in cost_index "
            "(migration 136) before proposing a forward for it.")
    freq = rows[0]["frequency"]
    shape = {"ANNUAL": r"^\d{4}$", "QUARTERLY": r"^\d{4}-Q[1-4]$",
             "MONTHLY": r"^\d{4}-(0[1-9]|1[0-2])$"}.get(freq)
    if shape and not re.match(shape, period):
        raise RegistryError(f"{parameter_key}: {code} is {freq}; its period must match {shape}")


def _cost_index_present(conn) -> bool:
    """Whether migration 136's `cost_index` exists, asked so it cannot abort a transaction.

    Selecting from a missing table raises, and on PostgreSQL that leaves every later statement
    in the transaction failing -- far worse than not checking. to_regclass returns NULL instead.
    """
    probe = conn.execute("SELECT to_regclass('public.cost_index') IS NOT NULL AS present").fetchall()
    return bool(probe and probe[0]["present"])


def _index_frequency(conn, code: str) -> Optional[str]:
    rows = conn.execute("SELECT frequency FROM cost_index WHERE index_code = ?", (code,)).fetchall()
    return rows[0]["frequency"] if rows else None


def _check_index_window(conn, row: dict) -> None:
    """An `index_window_<CODE>` row must be in terms that can price, and name real years.

    The window is the decision R4 objects to being made silently, so the row carrying it has to
    be checkable: a year nobody published, a deflator at another frequency, or a window leaving
    too few points for the engine are all ways of recording a window that cannot be fitted.

    Since 8 December 2026 it also refuses a REAL window outright. That is not a validity check --
    a real-deflated fit is perfectly valid, and four are on record -- it is the separation of
    three claims the registry used to run together: whether the mathematics admits a row
    (the checks below), whether a person approved it (`state`), and whether the result can reach
    production (the terms). Only the last one is decided here, and it is decided before any
    database read.
    """
    from app.core.reference_catalog import (parse_index_window, terms_can_price,
                                            why_terms_cannot_price, window_terms)
    parsed = parse_index_window(row.get("parameter_key") or "")
    if not parsed:
        return                                   # not this family
    key, (code, deflator) = row["parameter_key"], parsed
    if deflator == code:
        raise RegistryError(f"{key}: an index cannot be its own deflator")
    # Rule 1, as on the forward key: the window is a Gabillon fit, so its SUBJECT must be the
    # CEPCI. The deflator is not the subject -- a real-terms study divides the CEPCI by
    # US_GDPDEF and the CEPCI is still what is being fitted -- so only `code` is asked about.
    from app.core.reference_catalog import (model_for_subject, model_may_be_applied,
                                            why_model_cannot_be_applied)
    _model = model_for_subject("COST_INDEX") or ""
    if not model_may_be_applied(_model, "COST_INDEX", code):
        raise RegistryError(f"{key}: {why_model_cannot_be_applied(_model, 'COST_INDEX', code)}")

    # A study must not be PROPOSABLE as a decision (8 Dec 2026). Taken FIRST, and taken without
    # reading the database: the terms are in the key, so this refusal must not depend on a
    # connection or on which rows happen to exist. See reference_catalog.PRICING_TERMS for why
    # this family admits the shape but refuses the proposal.
    if not terms_can_price(window_terms(key)):
        raise RegistryError(f"{key}: {why_terms_cannot_price(window_terms(key), deflator)}")
    if not _cost_index_present(conn):
        return                                   # pre-136 database: nothing to check against
    freq = _index_frequency(conn, code)
    if freq is None:
        raise RegistryError(
            f"{key}: no cost index {code!r} is registered. Register it in cost_index "
            "(migration 136) before proposing a window for it.")
    # The REAL branches below are reached only if PRICING_TERMS is widened to admit REAL terms.
    # They are KEPT, not deleted, for exactly that reason: the day somebody builds the inflation
    # view and widens the rule, a real window must still name a registered deflator at the same
    # frequency covering every year. Deleting them would make widening one constant silently drop
    # four validity checks. The study path validates independently (`index_window._refusals`).
    if deflator is not None:
        dfreq = _index_frequency(conn, deflator)
        if dfreq is None:
            raise RegistryError(
                f"{key}: no cost index {deflator!r} is registered, so nothing deflates "
                f"{code}. Load the deflator into the record first.")
        if dfreq != freq:
            # Deflating an annual index by a monthly one needs a collapse rule nobody has
            # stated, and `cost_index.annual_series` refuses to guess one.
            raise RegistryError(
                f"{key}: {code} is {freq} and {deflator} is {dfreq}. A real fit needs both "
                "series at one frequency; no collapse rule has been recorded.")
    if freq != "ANNUAL":
        raise RegistryError(
            f"{key}: {code} is {freq}. A Gabillon calibration takes annual points, and no "
            "collapse rule has been recorded, so a non-annual index has no window to approve yet.")

    # The years. A window's first year must be a year somebody published (or the record derived),
    # for this index and -- in real terms -- for its deflator too.
    def _years(c: str) -> set[int]:
        rows = conn.execute(
            "SELECT period FROM cost_index_observation WHERE index_code = ? "
            "AND kind IN ('PUBLISHED', 'DERIVED')", (c,)).fetchall()
        return {int(r["period"]) for r in rows}

    held, dheld = _years(code), (_years(deflator) if deflator else None)
    for field in ("value_low", "value_base", "value_high"):
        v = row.get(field)
        if v is None:
            continue
        if float(v) != int(v):
            raise RegistryError(f"{key}: {field} is a YEAR, got {v!r}")
        year = int(v)
        if year not in held:
            raise RegistryError(
                f"{key}: {field} is {year}, which {code} does not hold. The window may only "
                "start at a year in the record.")
        if dheld is not None and year not in dheld:
            raise RegistryError(
                f"{key}: {field} is {year}, which {deflator} does not hold. A real fit needs "
                "both series in every year of the window.")

    first = int(row["value_base"])
    points = len([y for y in held if y >= first])
    if dheld is not None:
        points = len([y for y in held if y >= first and y in dheld])
    if points < MIN_CALIBRATION_POINTS:
        raise RegistryError(
            f"{key}: a window from {first} leaves {points} point(s); the engine needs at least "
            f"{MIN_CALIBRATION_POINTS}.")


def _check_index_level(conn, row: dict) -> None:
    """An `index_level_<CODE>_<YEAR>` row accepts the level the record already holds.

    Three refusals, and each is a way the row would otherwise say something untrue:
      * the year's level in the record is PUBLISHED -- then there is nothing to accept, and a row
        saying otherwise would imply a publication needed GEX's permission to be used;
      * the record holds no level for that year -- acceptance of what?
      * the value differs from the recorded level -- that is a RESTATEMENT dressed as an
        acceptance. A restatement is a new observation citing the one it revises, recorded by
        whoever can show the publication, not an approval on a console.
    """
    from app.core.reference_catalog import parse_index_level
    parsed = parse_index_level(row.get("parameter_key") or "")
    if not parsed:
        return                                   # not this family
    key, (code, year) = row["parameter_key"], parsed
    if not _cost_index_present(conn):
        return                                   # pre-136 database: nothing to check against
    freq = _index_frequency(conn, code)
    if freq is None:
        raise RegistryError(
            f"{key}: no cost index {code!r} is registered. Register it in cost_index "
            "(migration 136) before accepting a level for it.")
    if freq != "ANNUAL":
        raise RegistryError(
            f"{key}: {code} is {freq}. This key names a YEAR, so it fits an annual index only.")
    rows = conn.execute(
        "SELECT value, kind FROM cost_index_observation o WHERE index_code = ? AND period = ? "
        "AND NOT EXISTS (SELECT 1 FROM cost_index_observation r WHERE r.revision_of = o.obs_id) "
        "AND kind IN ('PUBLISHED', 'DERIVED')", (code, year)).fetchall()
    if not rows:
        raise RegistryError(
            f"{key}: the record holds no level for {code} {year}, so there is nothing to accept. "
            "Record the observation first.")
    recorded, kind = float(rows[0]["value"]), rows[0]["kind"]
    if kind != "DERIVED":
        raise RegistryError(
            f"{key}: {code} {year} is {kind} in the record. A published level needs no "
            "acceptance -- it already prices runs.")
    for field in ("value_low", "value_base", "value_high"):
        v = row.get(field)
        if v is not None and float(v) != recorded:
            raise RegistryError(
                f"{key}: {field} is {float(v)!r} but the record holds {recorded!r} for "
                f"{code} {year}. This row accepts the recorded level; it cannot restate it. "
                "A restatement is a new observation with revision_of.")


# Which endpoints a parameter's own mathematics admits, whatever anybody approves. Not a
# judgement: a mean-reversion speed of zero means the model has no second factor, a zero
# volatility means the shock does not exist, and |rho| = 1 cannot be transformed (atanh).
_POSITIVE = ("KAPPA", "SIGMA_S", "SIGMA_L", "ALPHA", "H1")
_CORRELATION = ("RHO",)


def _check_index_bound(conn, row: dict) -> None:
    """An `index_bound_<MODEL>_<PARAM>_<side>` row is one endpoint of an admissible interval.

    Two kinds of refusal:

      * the endpoint is outside what the parameter's own mathematics admits -- a non-positive
        speed or volatility, or a correlation at or past +-1. Approving that would not loosen the
        model, it would break the filter, and the engine would refuse the fit anyway.
      * the endpoint crosses the opposite one already in force, so the admissible interval would
        be empty or inverted. The pair is one decision taken in two clicks; the second click is
        checked against the first.

    Deliberately NOT refused: an endpoint that excludes a value a RECORDED calibration already
    returned. Tightening a bound after seeing what the loose one does to the band is exactly the
    decision this family exists to let somebody take, and the consequence -- those calibrations
    are no longer reproducible under the bounds in force -- is a fact to report on the console,
    not a reason to stop the person taking it.
    """
    from app.core.reference_catalog import index_bound_key, parse_index_bound
    parsed = parse_index_bound(row.get("parameter_key") or "")
    if not parsed:
        return                                   # not this family
    key, (model, param, side) = row["parameter_key"], parsed
    for field in ("value_low", "value_base", "value_high"):
        v = row.get(field)
        if v is None:
            continue
        v = float(v)
        if param in _POSITIVE and v <= 0:
            raise RegistryError(
                f"{key}: {field} is {v!r}. {param} is a speed or a volatility and must be "
                "strictly positive -- at zero the factor it governs stops existing and the "
                "likelihood has no interior.")
        if param in _CORRELATION and not -1.0 < v < 1.0:
            raise RegistryError(
                f"{key}: {field} is {v!r}. A correlation must lie strictly inside -1..1; the "
                "optimiser works in atanh(rho), which is undefined at either end.")
    base = row.get("value_base")
    if base is None:
        return
    other = index_bound_key(model, param, "max" if side == "min" else "min")
    held = conn.execute(
        "SELECT value_base FROM reference_parameter WHERE parameter_key = ? AND state = 'approved'",
        (other,)).fetchall()
    if not held:
        return                                   # the other side is not in force yet
    opp = float(dict(held[0])["value_base"])
    base = float(base)
    if (side == "min" and base >= opp) or (side == "max" and base <= opp):
        raise RegistryError(
            f"{key}: {base!r} crosses {other}, which is in force at {opp!r}. An admissible "
            f"interval cannot be empty. Withdraw the endpoint in force and propose the pair "
            f"the other way round if the whole interval is moving.")


def propose(conn, proposal: dict, actor: str) -> dict:
    """Insert a `proposed` row. Nothing reads it until it is approved."""
    row = validate_proposal(proposal)
    _check_index_forward(conn, row.get("parameter_key"))
    _check_index_window(conn, row)
    _check_index_level(conn, row)
    _check_index_bound(conn, row)
    row.update(ref_id=str(uuid.uuid4()), state="proposed", proposed_by=actor,
               proposed_at=_now())
    cols = list(row)
    conn.execute(
        f"INSERT INTO reference_parameter ({', '.join(cols)}) "
        f"VALUES ({', '.join('?' for _ in cols)})", tuple(row[c] for c in cols))
    return get_row(conn, row["ref_id"])


def _pending(conn, ref_id: str) -> dict:
    row = get_row(conn, ref_id)
    if row is None:
        raise RegistryError(f"no reference row {ref_id}", 404)
    if row["state"] != "proposed":
        raise RegistryError(f"{ref_id} is {row['state']}, not proposed", 409)
    return row


def _refuse_a_second_window(conn, row: dict) -> None:
    """One index is fitted ONE way, so the second approval is refused, not reported (JML, 4 Dec).

    `index_window_*` rows are mutually exclusive by construction: approving one chooses both the
    terms and the window. Until today that was enforced only after the fact — `window_policy`
    answered CONFLICT and `require_window` refused — which is fail-closed but leaves the person
    who clicked twice with no way back. Mutual exclusivity belongs where the decision is made.

    The comparison is by PARSE, never by prefix: a sibling index whose code begins with this
    one's (`CEPCI_EU` beside `CEPCI`) must not look like a competing window for it.

    NOTE (8 Dec 2026): this guard can no longer fire on the ordinary path, and it is kept
    anyway. Two DIFFERENT window keys for one index requires one of them to be REAL -- a second
    proposal of the same key is a legitimate supersession, not a conflict -- and
    `_refuse_approving_a_window_that_cannot_price` now refuses a REAL window first, deliberately:
    "this can never price anything, reject it" is the useful message, where "you already have
    one, withdraw it first" would send a person to withdraw the window that works. Widen
    PRICING_TERMS, or add a third shape to this family, and this guard matters again.
    """
    from app.core.reference_catalog import parse_index_window
    parsed = parse_index_window(row.get("parameter_key") or "")
    if not parsed:
        return                                   # not this family
    code = parsed[0]
    rows = conn.execute(
        "SELECT parameter_key, approved_by FROM reference_parameter "
        "WHERE state = 'approved' AND parameter_key LIKE ?", (f"index_window_{code}%",)).fetchall()
    clash = [dict(r) for r in rows
             if (p := parse_index_window(dict(r)["parameter_key"])) and p[0] == code]
    if clash:
        held = ", ".join(sorted(c["parameter_key"] for c in clash))
        raise RegistryError(
            f"{code} already has an approved estimation window ({held}). One index is fitted one "
            f"way: withdraw the one in force before approving another. Two approved at once is a "
            f"conflict and nothing chooses between them.", 409)


def _refuse_approving_a_window_that_cannot_price(row: dict) -> None:
    """A window whose forward can never price a run is not approvable (8 Dec 2026).

    `_check_index_window` stops a new one being proposed, which does nothing about the ones
    already in the table: `index_window_CEPCI_real_US_PIDEF_EQUIP` was proposed on 4 Dec and is
    still pending. Without this, withdrawing the three approved studies would clear
    `_refuse_a_second_window` and let that fourth one be approved -- putting a REAL window in
    force, which `propose_cepci_forward_20261203.py` refuses, so nothing could be priced at all.
    Fail-closed in the wrong direction: the gate would be satisfied and the pipeline still dead.

    Reads the key only, so it cannot be skipped where a connection is unavailable.
    """
    from app.core.reference_catalog import (terms_can_price, why_terms_cannot_price,
                                            window_terms, parse_index_window)
    key = row.get("parameter_key") or ""
    terms = window_terms(key)
    if terms is None or terms_can_price(terms):
        return                                   # not this family, or a window that can price
    deflator = (parse_index_window(key) or (None, None))[1]
    raise RegistryError(
        f"{key} cannot be the window in force: {why_terms_cannot_price(terms, deflator)} "
        f"Reject this proposal instead.", 409)


def approve(conn, ref_id: str, actor: str, reason: Optional[str] = None) -> dict:
    """Approve a proposal: supersede the current row, publish a new version.

    The approver may not be the proposer — the same separation of duties as
    account activation. Returns `{"parameter": row, "version": version}`.
    """
    row = _pending(conn, ref_id)
    if row["proposed_by"] == actor:
        raise RegistryError("the approver must not be the proposer", 403)
    _refuse_approving_a_window_that_cannot_price(row)
    _refuse_a_second_window(conn, row)

    # One approved row per (key, pathway, region, policy party): approving EIB's
    # hurdle must never supersede KfW's (migration 121's index).
    current = conn.execute(
        "SELECT * FROM reference_parameter WHERE parameter_key = ? AND pathway = ? "
        "AND region = ? AND COALESCE(policy_party, '') = ? AND state = 'approved'",
        (row["parameter_key"], row["pathway"], row["region"], row.get("policy_party") or "")).fetchone()
    current = dict(current) if current else None
    if current and row["valid_from"] <= current["valid_from"]:
        raise RegistryError(
            f"valid_from {row['valid_from']} must be after the current value's "
            f"{current['valid_from']}, or as_of could not tell them apart", 409)

    now = _now()
    if current:
        conn.execute("UPDATE reference_parameter SET state = 'superseded' WHERE ref_id = ?",
                     (current["ref_id"],))
    done = conn.execute(
        "UPDATE reference_parameter SET state = 'approved', approved_by = ?, "
        "approved_at = ?, supersedes_ref_id = ? WHERE ref_id = ? AND state = 'proposed'",
        (actor, now, current["ref_id"] if current else None, ref_id))
    _changed_one(done, ref_id, "approve")

    previous = latest_version(conn)
    ids = set(previous["ref_ids"]) if previous else set()
    if current:
        ids.discard(current["ref_id"])
    ids.add(ref_id)
    version_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO reference_version "
        "(version_id, version_number, created_at, created_by, reason, ref_ids_json) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (version_id, (previous["version_number"] if previous else 0) + 1, now, actor,
         reason or f"approved {row['parameter_key']} {row['pathway']}/{row['region']}",
         json.dumps(sorted(ids))))
    return {"parameter": get_row(conn, ref_id), "version": get_version(conn, version_id)}


def withdraw(conn, ref_id: str, actor: str, reason: str) -> dict:
    """Take back an approval (migration 139; JML, 4 Dec 2026).

    NOT a rejection and not a supersession. A rejected row was never in force; a superseded one
    was replaced by a successor. A withdrawn row stood, between two stated times, and the person
    who put it there took it back for a stated reason — and a run priced while it stood is not
    invalidated by that. Keeping the three apart is the whole point of a new state.

    **The withdrawer must be the approver** (JML's decision). Approval refuses the proposer as
    approver, so the opposite rule might be expected; but a withdrawal removes a value from force
    rather than putting one into force, and requiring a second administrator would mean nobody
    could undo their own mis-click without finding a colleague. The database enforces it too
    (139's trigger), so this check is the message, not the control.

    A new version is published: what is in force has changed, and `latest_version` is how a
    reader learns that without diffing the table.
    """
    row = get_row(conn, ref_id)
    if row is None:
        raise RegistryError(f"no reference row {ref_id}", 404)
    if row["state"] != "approved":
        raise RegistryError(
            f"{ref_id} is {row['state']}, not approved — only a value in force can be withdrawn "
            f"(reject a proposal; a superseded row is already history)", 409)
    if not (reason or "").strip():
        raise RegistryError("a withdrawal must say why", 422)
    if row["approved_by"] != actor:
        # Name BOTH sides. Naming only the approver made this refusal unfalsifiable: on
        # 4-5 Dec 2026 it was hit repeatedly by the approver's own account and there was no way
        # to see which identity the request actually carried, which cost several rounds.
        raise RegistryError(
            f"only the approver may withdraw this row: it was approved by "
            f"{row['approved_by']!r} and this request is acting as {actor!r}", 403)

    now = _now()
    done = conn.execute(
        "UPDATE reference_parameter SET state = 'withdrawn', withdrawn_by = ?, withdrawn_at = ?, "
        "withdrawal_reason = ? WHERE ref_id = ? AND state = 'approved'",
        (actor, now, reason.strip(), ref_id))
    _changed_one(done, ref_id, "withdraw")

    previous = latest_version(conn)
    ids = set(previous["ref_ids"]) if previous else set()
    ids.discard(ref_id)
    version_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO reference_version "
        "(version_id, version_number, created_at, created_by, reason, ref_ids_json) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (version_id, (previous["version_number"] if previous else 0) + 1, now, actor,
         f"withdrew {row['parameter_key']} {row['pathway']}/{row['region']}: {reason.strip()}",
         json.dumps(sorted(ids))))
    return {"parameter": get_row(conn, ref_id), "version": get_version(conn, version_id)}


def reject(conn, ref_id: str, actor: str) -> dict:
    _pending(conn, ref_id)
    done = conn.execute(
        "UPDATE reference_parameter SET state = 'rejected', rejected_by = ?, "
        "rejected_at = ? WHERE ref_id = ? AND state = 'proposed'", (actor, _now(), ref_id))
    _changed_one(done, ref_id, "reject")
    return get_row(conn, ref_id)


def _changed_one(cur, ref_id: str, verb: str) -> None:
    """A decision that changed no row is refused, never reported as done (20 Nov 2026: under
    the wrong tenant an UPDATE matched 0 rows silently)."""
    n = getattr(cur, "rowcount", None)
    if n is not None and n != 1:
        raise RegistryError(f"could not {verb} {ref_id}: {n} rows changed (not writable on this "
                            "connection, or no longer proposed)", 409)
