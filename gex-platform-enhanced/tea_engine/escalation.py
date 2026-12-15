"""escalation — which index escalates an equipment cost to the target year.

OpenPyTEA escalates every purchased cost by ``CEPCI[target_year] / CEPCI[cost_year]``
(``equipment.inflation_adjustment``), and raises if either year is missing from
``CEPCI_DF``. The shipped series covers 1990-2024 while the correlations carry cost
years 1987-2016, which is why ``cepci_extension`` injects 1987.

Two problems this module exists to solve:

1. **The target year was decorative.** ``integrity.OPENPYTEA_TARGET_CEPCI_YEAR`` labelled
   the cost basis but was never passed to ``Equipment``, which quietly used OpenPyTEA's
   own default of 2024. The two agreed by coincidence, so changing the GEX constant
   would have made the LABEL move while the arithmetic stood still. ``target_year()``
   is now the single answer and the runner passes it explicitly.

2. **Escalation stops at 2024.** The free CEPCI series ends there and is now behind a
   subscription, so a 2025+ cost base is impossible today — ``inflation_adjustment``
   raises. A provider may supply the missing years.

The seam, deliberately narrow: a provider supplies ``{year: index_value}`` on the SAME
scale as CEPCI, and those years are written into the in-memory series OpenPyTEA reads —
the mechanism ``cepci_extension`` already uses for 1987. That makes a new index a swap,
not surgery, and it means a provider EXTENDS the series rather than replacing it. It has
to: the GreenEarthX index is defined from 2001 (its factor series start there) while the
correlations reach back to 1987, so no index on offer can price the whole table alone.

The pin from migration 074 covers this for free: ``correlation_set.fingerprint()`` hashes
the EFFECTIVE series, so any provider-supplied year changes ``cost_basis_hash``. A
different escalation basis therefore cannot price a basis silently.

THE RECORD IS THE AUTHORITY (R2, 3 Dec 2026)
--------------------------------------------
The series that ships inside openpytea is a third party's table. GEX's own history is
``cost_index_observation`` (migration 136), loaded from
``backend/data/reference/cepci_annual.csv``. This engine is stateless, so the record
arrives in the request as ``cost_index_history`` -- the same seam the forwards use -- and
is in force for that one run only.

Two things follow, both deliberate:

* **The record may RESTATE a year**, which a provider may not. Three years differ from
  openpytea's rounding of the same publication (1987, 2003, 2024; all <= 0.3, about
  0.04%). Restating them moves ``cost_basis_hash``, so a re-run visibly differs from a
  run priced on the shipped table. Stored runs are untouched.
* **``kind`` travels with the value.** A level the publisher stated is PUBLISHED; one GEX
  derived from a published change is DERIVED. Before this, every year of the series was
  labelled PUBLISHED by position, which is why a derived level could not be served at all
  (see the warning in ``cepci_extension``). Now it can be, labelled for what it is.

  The bridge nonetheless sends PUBLISHED levels only, and should: a derived level is neither
  published nor approved, so the rule for its year is the one below -- refuse and name the row
  to approve. This module accepts and labels a DERIVED observation so that confirming a level
  is a change to the record alone.

A run that carries no record prices exactly as it did before, and says so
(``history.basis: "ENGINE_SERIES"``).
"""
from __future__ import annotations

import logging
import os
from typing import Optional, Protocol

logger = logging.getLogger("gex.tea.escalation")

#: The cost base GEX escalates to. Matches OpenPyTEA's own default today; the runner
#: now passes it explicitly so the label and the arithmetic cannot drift apart.
DEFAULT_TARGET_YEAR = 2024


class EscalationProvider(Protocol):
    name: str

    def series(self) -> dict[int, float]:
        """Years this provider supplies, on the CEPCI scale (1957-59 = 100)."""

    def describe(self) -> dict:
        """Provenance for the cost basis artefact."""


class CepciProvider:
    """The default: OpenPyTEA's own CEPCI series, plus the years GEX already supplies.

    Supplies no extra years itself — `cepci_extension` has already injected what the
    correlations need. Named explicitly so the artefact says which index priced it
    rather than leaving it implied.
    """

    name = "cepci"

    def series(self) -> dict[int, float]:
        return {}

    def describe(self) -> dict:
        from tea_engine import cepci_extension as ce
        return {
            "provider": self.name,
            "index": "Chemical Engineering Plant Cost Index (CEPCI)",
            "source": "openpytea data/cepci_values.csv (1990-2024) + GEX-supplied years",
            "gex_supplied_years": list(ce.GEX_SUPPLIED_CEPCI_YEARS),
            "covers_beyond_2024": False,
            "note": ("The free CEPCI series ends at 2024 and is now behind a "
                     "subscription, so no cost base after 2024 is available on this "
                     "provider."),
        }


class GexIndexProvider:
    """The GreenEarthX escalation index (paper 2026-10-07), once its inputs exist.

    G(t) = InputCost(t) * CycleFactor(t); F(a->b) = G(b)/G(a), baseline-neutral.
    Needs annual factor series (engineering PCU541330541330, buildings WPUSI012011,
    steel, construction materials) and Brent DCOILBRENTEU for the cycle term.

    DELIBERATELY INERT until a governed snapshot of those series exists. It reports
    unavailable rather than guessing: an escalation index that silently invents a year
    would move every capex with nothing to audit. A spot feed is also refused by
    design — `cost_basis_hash` must stay deterministic, so the snapshot has to be an
    annual average governed like any other reference row.
    """

    name = "gex_index"

    def __init__(self, snapshot: Optional[dict[int, float]] = None,
                 provenance: Optional[dict] = None) -> None:
        self._snapshot = dict(snapshot or {})
        self._provenance = provenance or {}

    @property
    def available(self) -> bool:
        return bool(self._snapshot)

    def series(self) -> dict[int, float]:
        return dict(self._snapshot)

    def describe(self) -> dict:
        return {
            "provider": self.name,
            "index": "GreenEarthX plant-cost escalation index",
            "available": self.available,
            "years": sorted(self._snapshot) if self._snapshot else [],
            "covers_beyond_2024": any(y > 2024 for y in self._snapshot),
            **self._provenance,
            "note": ("Inert until a governed annual-average snapshot of the factor "
                     "series is loaded. Not fed from spot data: cost_basis_hash must "
                     "stay deterministic."),
        }


_PROVIDERS: dict[str, EscalationProvider] = {
    CepciProvider.name: CepciProvider(),
    GexIndexProvider.name: GexIndexProvider(),
}


def register(provider: EscalationProvider) -> None:
    """Install a provider — how a populated GEX index arrives without touching callers."""
    _PROVIDERS[provider.name] = provider


def active_provider() -> EscalationProvider:
    """The provider in force. CEPCI unless GEX_ESCALATION_PROVIDER names another.

    Falls back to CEPCI, loudly, if the named provider is unknown or has nothing to
    offer — an unusable provider must not take TEA offline, and must not silently
    look like it worked.
    """
    want = (os.getenv("GEX_ESCALATION_PROVIDER") or CepciProvider.name).strip()
    p = _PROVIDERS.get(want)
    if p is None:
        logger.warning("unknown escalation provider %r; using cepci", want)
        return _PROVIDERS[CepciProvider.name]
    if want != CepciProvider.name and not p.series():
        logger.warning("escalation provider %r supplies no years; using cepci", want)
        return _PROVIDERS[CepciProvider.name]
    return p


def apply(provider: Optional[EscalationProvider] = None) -> list[int]:
    """Write the provider's years into the series OpenPyTEA reads. Returns years added.

    Extends, never overwrites: a year already present keeps its published value, so a
    provider cannot quietly restate history.
    """
    p = provider or active_provider()
    extra = p.series()
    if not extra:
        return []
    try:
        from openpytea.equipment import CEPCI_DF
    except Exception as exc:                            # pragma: no cover
        logger.warning("cannot reach CEPCI_DF (%s); escalation unchanged", exc)
        return []
    added: list[int] = []
    for year, value in sorted(extra.items()):
        if year in CEPCI_DF.index:
            continue
        CEPCI_DF.loc[year, "cepci"] = float(value)
        added.append(int(year))
    if added:
        logger.info("escalation provider %s supplied years %s", p.name, added)
    return added


def available_years() -> list[int]:
    """Every year a cost base could use: already loaded, PLUS what the active provider
    can supply.

    Deliberately order-independent. `cost_basis_hash` runs before `_build_plant` calls
    `apply()`, so a check against only the loaded series refused a year the provider was
    about to inject — the validation would have depended on which line ran first.
    """
    loaded: set[int] = set()
    try:
        from tea_engine import cepci_extension  # noqa: F401  (applies at import)
        from openpytea.equipment import CEPCI_DF
        loaded = {int(y) for y in CEPCI_DF.index}
    except Exception:                                   # pragma: no cover
        pass
    try:
        loaded |= {int(y) for y in active_provider().series()}
    except Exception:                                   # pragma: no cover
        pass
    return sorted(loaded)


def target_year() -> int:
    """The cost base to escalate to — the single answer, label and arithmetic alike.

    GEX_TEA_TARGET_YEAR may move it, but only to a year the series actually covers:
    OpenPyTEA raises deep inside `inflation_adjustment` otherwise, and the resulting
    error names neither the year nor the reason.
    """
    raw = os.getenv("GEX_TEA_TARGET_YEAR")
    if not raw:
        return DEFAULT_TARGET_YEAR
    try:
        want = int(raw)
    except ValueError:
        logger.warning("GEX_TEA_TARGET_YEAR=%r is not a year; using %s",
                       raw, DEFAULT_TARGET_YEAR)
        return DEFAULT_TARGET_YEAR
    years = available_years()
    if years and want not in years:
        raise ValueError(
            f"cost base {want} is not available: the escalation series covers "
            f"{years[0]}-{years[-1]}. The free CEPCI series ends at 2024; a later cost "
            f"base needs an escalation provider that supplies that year "
            f"(GEX_ESCALATION_PROVIDER).")
    return want


def describe() -> dict:
    """The escalation basis, for the cost-basis artefact."""
    p = active_provider()
    years = available_years()
    return {
        **p.describe(),
        "target_year": target_year(),
        "series_covers": ([years[0], years[-1]] if years else None),
    }


# ── Forward years, per request (JML, 20 Nov 2026) ──────────────────────────────
# The cost base moves past the last published CEPCI (2024) with the Gabillon P-forward,
# one APPROVED reference row per year, sent by the backend bridge in the request (this
# engine is stateless). The rows enter OpenPyTEA's in-memory series only for the duration
# of the one run that carries them, under a lock, and are removed after: a forward must
# never price another request that did not send it, and the fingerprint inside
# cost_basis_hash must read the series THIS request priced with.

import threading
from contextlib import contextmanager

_SCOPE_LOCK = threading.RLock()
_SCOPED: set[int] = set()          # forward years the current scope injected
#: Years the RECORD supplied to the current scope (R2, 3 Dec 2026): year -> provenance.
#: Separate from _SCOPED because a record year IS published history, so a forward is not
#: wanted for it, while a forward year is not history at all.
_RECORDED: dict[int, dict] = {}


def published_series() -> dict[int, float]:
    """The index years held outside any FORWARD scope: published history, including the years
    the current run's record supplied (a record year is history, not a forecast)."""
    from tea_engine import cepci_extension  # noqa: F401  (applies at import)
    from openpytea.equipment import CEPCI_DF
    return {int(y): float(v) for y, v in CEPCI_DF["cepci"].items() if int(y) not in _SCOPED}


def request_target_year(req) -> int:
    """The cost base of THIS run: the request's cost_base_year, else the engine default."""
    return int(req.cost_base_year) if getattr(req, "cost_base_year", None) else target_year()


def needed_years(req) -> list[int]:
    """Every year this run escalates from or to."""
    years = {request_target_year(req)}
    q = getattr(req, "quote_plant", None)
    if q is not None:
        years |= {e.cost_year for e in q.equipment if e.cost_year}
    return sorted(years)


def forwards_used(req, published: dict[int, float] | None = None) -> dict[int, object]:
    """The forward rows this run relies on: a needed year with no published value. A forward
    for a published year is ignored (a published value always wins). Refuses a needed year
    with neither, naming the row to approve."""
    published = published if published is not None else published_series()
    sent = dict(getattr(req, "cepci_forward", None) or {})
    used, missing = {}, []
    for y in needed_years(req):
        if y in published:
            continue
        if y in sent:
            used[y] = sent[y]
        else:
            missing.append(y)
    if missing:
        last = max(published)
        raise ValueError(
            "No index observation for " + ", ".join(map(str, missing)) + f" (history to {last}) and no approved "
            "forward: approve the Gabillon CEPCI forward on the GEX staff console (reference key "
            + ", ".join(f"cepci_forward_{y}" for y in missing) + "), then run the TEA again.")
    return used


def history_sent(req) -> dict[int, object]:
    """The record observations this run carries, by year. Empty -> the engine prices with the
    series it ships, exactly as before R2."""
    return {int(y): o for y, o in (getattr(req, "cost_index_history", None) or {}).items()}


def _apply_history(req, CEPCI_DF) -> tuple[dict[int, dict], list[int]]:
    """Put this run's record years into the series. Returns (what THIS scope recorded, added).

    Unlike a provider (`apply()`, which extends and never overwrites), the record may RESTATE a
    year: it is the governed series, and openpytea's shipped table is a third party's rounding of
    the same publication. A restatement is recorded, reported on the run, and undone when the
    scope closes -- and because `correlation_set.fingerprint()` hashes the effective series, it
    moves `cost_basis_hash`, so it can never price a basis silently.

    EVERY sent year is recorded, including one the shipped series already agrees with, so that
    `index()` labels it from the record rather than by position: a year's `kind` must come from
    the observation, never from where it was found.

    Re-entrant: a nested scope finds the years already in force, records nothing, and so removes
    nothing on the way out. Self-unwinding: a failure part-way leaves the series as it found it.
    """
    mine: dict[int, dict] = {}
    added: list[int] = []
    try:
        for y, o in sorted(history_sent(req).items()):
            if y in _RECORDED:
                continue                   # an enclosing scope already put it there
            value = float(o.value)
            prior = float(CEPCI_DF.loc[y, "cepci"]) if y in CEPCI_DF.index else None
            if prior != value:
                CEPCI_DF.loc[y, "cepci"] = value
                if prior is None:
                    added.append(y)
            mine[y] = {"kind": o.kind, "source": o.source, "obs_id": getattr(o, "obs_id", None),
                       "note": getattr(o, "note", None),
                       "accepted_ref": getattr(o, "accepted_ref", None),
                       "restated_from": (prior if prior is not None and prior != value else None)}
    except Exception:
        _undo_history(CEPCI_DF, mine, added)
        raise
    _RECORDED.update(mine)
    return mine, added


def _undo_history(CEPCI_DF, recorded: dict[int, dict], added: list[int]) -> None:
    """Take the record back out: drop what it added, restore what it restated, forget it."""
    if added:
        CEPCI_DF.drop(index=added, inplace=True)
    for y, r in recorded.items():
        if r.get("restated_from") is not None:
            CEPCI_DF.loc[y, "cepci"] = r["restated_from"]
    for y in recorded:
        _RECORDED.pop(y, None)


def history_record(req) -> dict:
    """What the record supplied to this run, for the cost-basis artefact. Call inside the scope."""
    sent = history_sent(req)
    if not sent:
        return {"basis": "ENGINE_SERIES",
                "note": ("No index record was sent: priced with the series that ships inside "
                         "openpytea, which is a SECOND CEPCI dataset (35 points, cited to a "
                         "training page). cepci_extension supplies nothing: GEX keeps ONE "
                         "CEPCI history and it is cost_index_observation. A governed chain "
                         "run is refused on this basis (COST_INDEX_RECORD_REQUIRED).")}
    restated = [{"year": y, "from": r["restated_from"], "to": float(sent[y].value),
                 "kind": r["kind"], "obs_id": r.get("obs_id")}
                for y, r in sorted(_RECORDED.items())
                if y in sent and r.get("restated_from") is not None]
    derived = sorted(y for y, o in sent.items() if o.kind == "DERIVED")
    accepted = [{"year": y, "accepted_ref": getattr(sent[y], "accepted_ref", None)}
                for y in derived if getattr(sent[y], "accepted_ref", None)]
    return {
        "basis": "RECORD",
        "index_code": getattr(req, "cost_index_code", None) or "CEPCI",
        "years": [min(sent), max(sent)],
        "observations": len(sent),
        "derived_years": derived,
        "accepted_derived": accepted,
        "restated": restated,
        "note": ("Priced with the platform's governed index record (cost_index_observation). A "
                 "DERIVED year is a level GEX derived from a published change, not a published "
                 "level, and is labelled DERIVED wherever it appears -- a year sent at all "
                 "carries the approved index_level_<CODE>_<YEAR> row that accepted it, and is "
                 "listed under accepted_derived. A restatement moves cost_basis_hash by design."),
    }


@contextmanager
def request_scope(req):
    """Hold the series for one run: inject this request's forward years, yield the target year,
    remove them. Re-entrant (Monte Carlo runs the point estimate inside its own scope)."""
    from openpytea.equipment import CEPCI_DF
    with _SCOPE_LOCK:
        apply()
        # The record goes in FIRST: its years are history, so `forwards_used` must see them as
        # published and not demand a forward for a year the record already states.
        recorded, added_history, added = {}, [], []
        # Everything that touches the series is inside the try: `forwards_used` REFUSES a year
        # with neither an observation nor an approved row, and a refusal must leave the series
        # exactly as it found it.
        try:
            recorded, added_history = _apply_history(req, CEPCI_DF)
            used = forwards_used(req)
            for y, f in sorted(used.items()):
                if y not in CEPCI_DF.index:
                    CEPCI_DF.loc[y, "cepci"] = float(f.value)
                    added.append(y)
            _SCOPED.update(added)
            yield request_target_year(req)
        finally:
            if added:
                CEPCI_DF.drop(index=added, inplace=True)
                _SCOPED.difference_update(added)
            _undo_history(CEPCI_DF, recorded, added_history)


def line_record(req, plant) -> dict:
    """How each capital line of THIS run was escalated, read from the plant OpenPyTEA priced
    and the series in force for the run (26 Nov 2026, TEA results brief B1).

    Call inside request_scope: the series then holds the run's approved forward years. Nothing
    is recomputed into the run: `amount` is OpenPyTEA's purchased cost, and the index values,
    factor and FX are the ones it applied. A quote with no stated price year says so
    (`price_year_stated: false`): it was taken at the cost base year, unescalated.
    """
    from openpytea.equipment import CEPCI_DF
    series_now = {int(y): float(v) for y, v in CEPCI_DF["cepci"].items()}
    forwards = {int(y): f for y, f in (getattr(req, "cepci_forward", None) or {}).items()}
    target = request_target_year(req)

    def index(year):
        if year is None or int(year) not in series_now:
            return None
        y = int(year)
        if y in forwards and y in _SCOPED:
            f = forwards[y]
            return {"year": y, "value": float(f.value), "kind": "FORWARD", "ref_id": f.ref_id,
                    "low": f.low, "high": f.high}
        rec = _RECORDED.get(y)
        if rec:
            return {"year": y, "value": series_now[y], "kind": rec["kind"], "basis": "RECORD",
                    "source": rec["source"],
                    **({"obs_id": rec["obs_id"]} if rec.get("obs_id") else {}),
                    **({"restated_from": rec["restated_from"]} if rec.get("restated_from") is not None else {})}
        from tea_engine import cepci_extension as ce
        return {"year": y, "value": series_now[y], "kind": "PUBLISHED",
                **({"gex_supplied": True} if y in ce.GEX_SUPPLIED_CEPCI_YEARS else {})}

    q = getattr(req, "quote_plant", None)
    stated = list(q.equipment) if q is not None else []
    fx = float(getattr(plant, "exchange_rate", 1.0) or 1.0)
    lines = []
    for i, e in enumerate(plant.equipment_list):
        s = stated[i] if i < len(stated) and stated[i].name == e.name else None
        cost_year = int(e.cost_year) if e.cost_year is not None else None
        lo, hi = index(cost_year), index(getattr(e, "target_year", target))
        factor = (hi["value"] / lo["value"]) if lo and hi and lo["value"] else None
        lines.append({
            "name": e.name,
            "basis": "QUOTE" if q is not None else "CORRELATION",
            "source": s.source if s is not None else (getattr(e, "category", None) or None),
            "stated_amount": float(s.installed_cost) if s is not None else None,
            "currency": (getattr(req, "base_currency", None) or "EUR").upper(),
            "price_year": cost_year,
            "price_year_stated": (s.cost_year is not None) if s is not None else (cost_year is not None),
            "index_price_year": lo, "index_cost_base": hi, "factor": factor,
            "fx": None if q is not None else {"rate": fx, "pair": f"USD->{(getattr(req, 'base_currency', None) or 'EUR').upper()}"},
            "amount": float(e.purchased_cost),
        })
    years = [l["price_year"] for l in lines if l["price_year"]]
    first = min(years + [target - 10])
    series = [index(y) for y in sorted(series_now) if first <= y <= target]
    return {"cost_base_year": target, "lines": lines, "series": series,
            "history": history_record(req),
            "source": CepciProvider().describe().get("source")}
