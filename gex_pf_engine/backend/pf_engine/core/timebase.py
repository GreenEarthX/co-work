"""Quarterly timebase for construction and development (GEX, 21 Dec 2026).

Until now this file was empty and every engine period was a year, so interest during construction,
commitment fees and a reserve funded the quarter before COD could not be stated at all. A quarter is
an index starting at 1; quarter 1 is the first quarter of `start_year`. Nothing here knows about money.
"""
from __future__ import annotations

from typing import Iterable, Mapping


def calendar_year(start_year: int, quarter: int) -> int:
    if quarter < 1:
        raise ValueError("quarters start at 1")
    return start_year + (quarter - 1) // 4


def quarter_in_year(quarter: int) -> int:
    if quarter < 1:
        raise ValueError("quarters start at 1")
    return (quarter - 1) % 4 + 1


def annualise(rows: Iterable[Mapping], key: str, start_year: int) -> dict[int, float]:
    """Sum `key` of per-quarter rows (each with a 'quarter') into calendar years."""
    out: dict[int, float] = {}
    for r in rows:
        y = calendar_year(start_year, int(r["quarter"]))
        out[y] = out.get(y, 0.0) + float(r[key])
    return out
