"""D1 guardrails (JML, 29 Nov 2026): an amount never travels without its currency, and no new `_eur` name appears.

Not a test module: the helpers the guardrail tests and the route tests share.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

# A key that names money. Ratios, years, ids, hashes and bases are not amounts.
_AMOUNT = re.compile(r"(^|_)(eur|usd|price|amount|capex|opex|npv|fci|revenue|cost|cfads|idc|devex|debt|grant)(_|$)")
_NOT_AMOUNT = re.compile(r"(_year|_years|_id|_ids|_hash|_sha256|_basis|_pct|_rate|_ratio|_source|_unit|_ref|_label|"
                         r"_note|_status|_state|_kind|_class|_date|_at|_by|_count|_share|_factor|_band)$")


def is_amount_key(key: str) -> bool:
    k = key.lower()
    return bool(_AMOUNT.search(k)) and not _NOT_AMOUNT.search(k)


def amounts_without_currency(obj, path: str = "$", covered: bool = False) -> list[str]:
    """Every numeric amount in a JSON-like object with no `currency` on its own dict or an enclosing one."""
    out: list[str] = []
    if isinstance(obj, dict):
        here = covered or ("currency" in obj and bool(obj["currency"]))
        for k, v in obj.items():
            p = f"{path}.{k}"
            if isinstance(v, (int, float)) and not isinstance(v, bool) and is_amount_key(str(k)) and not here:
                out.append(p)
            elif isinstance(v, (dict, list)):
                out += amounts_without_currency(v, p, here)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += amounts_without_currency(v, f"{path}[{i}]", covered)
    return out


_EUR_WORD = re.compile(r"\b[a-z0-9_]*(?:_eur|eur_)[a-z0-9_]*\b")
BACKEND = Path(__file__).resolve().parents[1]
SCANNED = (BACKEND / "app", BACKEND / "alembic" / "versions")


def eur_names() -> set[str]:
    """Every `*_eur*` identifier and every such word inside a string (SQL columns, JSON keys) in the backend."""
    found: set[str] = set()
    for root in SCANNED:
        for f in sorted(root.rglob("*.py")):
            tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Name):
                    names = [node.id]
                elif isinstance(node, ast.Attribute):
                    names = [node.attr]
                elif isinstance(node, ast.arg):
                    names = [node.arg]
                elif isinstance(node, ast.keyword) and node.arg:
                    names = [node.arg]
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names = [node.name]
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    names = _EUR_WORD.findall(node.value.lower())
                found.update(n.lower() for n in names if _EUR_WORD.fullmatch(n.lower()))
    return found
