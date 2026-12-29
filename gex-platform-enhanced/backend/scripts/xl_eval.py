"""A small spreadsheet engine for checking GEX workbooks that were built without cached values.

There is no Excel or LibreOffice on this machine, so a workbook written by openpyxl has formulas
and no results. This evaluates the subset the master workbook uses, with a real parser (not a
regex rewrite), so precedence, ranges across sheets and defined names behave as Excel's do.

Supported: + - * / ^ & comparison, unary minus, strings, numbers, sheet-qualified refs and ranges,
defined names, and SUM IF AND OR MIN MAX ABS INT MOD ROUND SUMIF SUMIFS COUNTIF COUNTIFS SUMPRODUCT
PMT IRR NPV INDEX MATCH IFERROR COUNTA. Anything else raises: a formula this engine cannot read is
reported, never guessed.
"""
from __future__ import annotations

import math
import re
from typing import Any

from openpyxl.utils import column_index_from_string, get_column_letter

_TOKEN = re.compile(r"""
    \s*(?:
      (?P<num>\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+)
     |(?P<str>"(?:[^"]|"")*")
     |(?P<ref>(?:(?:'[^']+'|[A-Za-z_][A-Za-z0-9_\.]*)!)?\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?)(?![A-Za-z0-9_\(])
     |(?P<func>[A-Za-z_][A-Za-z0-9_\.]*)\(
     |(?P<name>[A-Za-z_][A-Za-z0-9_\.]*)
     |(?P<op><>|<=|>=|[-+*/^&=<>(),:])
    )""", re.X)


class XlError(Exception):
    pass


def _tokens(s: str):
    pos, out = 0, []
    while pos < len(s):
        if s[pos:].strip() == "":
            break
        m = _TOKEN.match(s, pos)
        if not m:
            raise XlError(f"cannot read {s[pos:pos + 20]!r}")
        pos = m.end()
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
    return out


class Book:
    def __init__(self, wb):
        self.wb = wb
        self.cache: dict[tuple[str, str], Any] = {}
        self.names: dict[str, str] = {}
        for n, d in wb.defined_names.items():
            self.names[n] = d.attr_text

    # ── cells ──
    def cell(self, sheet: str, ref: str):
        ref = ref.replace("$", "")
        key = (sheet, ref)
        if key in self.cache:
            v = self.cache[key]
            if v is _PENDING:
                raise XlError(f"circular reference at {sheet}!{ref}")
            return v
        self.cache[key] = _PENDING
        raw = self.wb[sheet][ref].value
        v = self._value(sheet, raw)
        self.cache[key] = v
        return v

    def _value(self, sheet, raw):
        if isinstance(raw, str) and raw.startswith("="):
            return _Parser(self, sheet, _tokens(raw[1:])).parse()
        return raw

    def rng(self, sheet: str, a: str, b: str):
        a, b = a.replace("$", ""), b.replace("$", "")
        (c1, r1), (c2, r2) = (re.match(r"([A-Z]+)(\d+)", x).groups() for x in (a, b))
        rows = []
        for r in range(int(r1), int(r2) + 1):
            rows.append([self.cell(sheet, f"{get_column_letter(c)}{r}")
                         for c in range(column_index_from_string(c1), column_index_from_string(c2) + 1)])
        return rows


_PENDING = object()


class _Parser:
    PREC = {"=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1, "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5}

    def __init__(self, book, sheet, toks):
        self.b, self.sheet, self.t, self.i = book, sheet, toks, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def parse(self):
        v = self.expr(0)
        if self.i != len(self.t):
            raise XlError(f"trailing tokens {self.t[self.i:]}")
        return v

    def expr(self, minp):
        left = self.unary()
        while True:
            k, v = self.peek()
            if k != "op" or v not in self.PREC or self.PREC[v] < minp:
                return left
            self.take()
            right = self.expr(self.PREC[v] + (0 if v == "^" else 1))
            left = _binop(v, left, right)

    def unary(self):
        k, v = self.peek()
        if k == "op" and v == "-":
            self.take()
            return -_num(self.unary())
        if k == "op" and v == "+":
            self.take()
            return self.unary()
        return self.atom()

    def atom(self):
        k, v = self.take()
        if k == "num":
            return float(v)
        if k == "str":
            return v[1:-1].replace('""', '"')
        if k == "op" and v == "(":
            e = self.expr(0)
            self.take()
            return e
        if k == "ref":
            return self._ref(v)
        if k == "name":
            if v.upper() in ("TRUE", "FALSE"):
                return v.upper() == "TRUE"
            if v not in self.b.names:
                raise XlError(f"unknown name {v}")
            return self._ref(self.b.names[v])
        if k == "func":
            return self._call(v.upper())
        raise XlError(f"unexpected {k} {v}")

    def _ref(self, text: str):
        sheet = self.sheet
        if "!" in text:
            s, text = text.rsplit("!", 1)
            sheet = s.strip("'")
        if ":" in text:
            a, b = text.split(":")
            return _Range(self.b.rng(sheet, a, b))
        return self.b.cell(sheet, text)

    def _call(self, fn):
        # IF / IFERROR / AND / OR are lazy so an unused branch is never evaluated
        raw_args = []
        if self.peek() == ("op", ")"):
            self.take()
        else:
            while True:
                start = self.i
                depth = 0
                while True:
                    k, v = self.peek()
                    if k is None:
                        raise XlError("unterminated call")
                    if k == "func" or (k == "op" and v == "("):
                        depth += 1
                    elif k == "op" and v == ")":
                        if depth == 0:
                            break
                        depth -= 1
                    elif k == "op" and v == "," and depth == 0:
                        break
                    self.i += 1
                raw_args.append(self.t[start:self.i])
                k, v = self.take()
                if v == ")":
                    break

        def ev(i):
            return _Parser(self.b, self.sheet, raw_args[i]).parse()

        n = len(raw_args)
        if fn == "IF":
            return ev(1) if _truthy(ev(0)) else (ev(2) if n > 2 else False)
        if fn == "IFERROR":
            try:
                v = ev(0)
                if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                    raise XlError("nan")
                return v
            except (XlError, ZeroDivisionError, ValueError, OverflowError):
                return ev(1)
        if fn == "AND":
            return all(_truthy(ev(i)) for i in range(n))
        if fn == "OR":
            return any(_truthy(ev(i)) for i in range(n))
        a = [ev(i) for i in range(n)]
        return _FN[fn](*a) if fn in _FN else _unknown(fn)


def _unknown(fn):
    raise XlError(f"unsupported function {fn}")


class _Range:
    def __init__(self, rows):
        self.rows = rows

    def flat(self):
        return [c for r in self.rows for c in r]


def _truthy(v):
    return bool(v) if not isinstance(v, str) else v != ""


def _num(v):
    if isinstance(v, bool):
        return float(v)
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    raise XlError(f"not a number: {v!r}")


def _binop(op, a, b):
    if op == "&":
        return _text(a) + _text(b)
    if op in ("=", "<>", "<", ">", "<=", ">="):
        if isinstance(a, str) or isinstance(b, str):
            a, b = _text(a).lower(), _text(b).lower()
        else:
            a, b = _num(a), _num(b)
        return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
    a, b = _num(a), _num(b)
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/":
        if b == 0:
            raise XlError("#DIV/0!")
        return a / b
    return a ** b


def _text(v):
    if v is None:
        return ""
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return str(v)


def _nums(args):
    out = []
    for a in args:
        if isinstance(a, _Range):
            out += [x for x in a.flat() if isinstance(x, (int, float)) and not isinstance(x, bool)]
        elif isinstance(a, (int, float)):
            out.append(float(a))
    return out


def _crit(c):
    if isinstance(c, str):
        m = re.match(r"^(<>|<=|>=|=|<|>)?(.*)$", c)
        op, val = m.group(1) or "=", m.group(2)
        try:
            val = float(val)
        except ValueError:
            pass
        return op, val
    return "=", c


def _match(cell, crit):
    op, val = _crit(crit)
    if isinstance(val, float):
        if not isinstance(cell, (int, float)) or isinstance(cell, bool):
            return op == "<>"
        c = float(cell)
    else:
        c, val = _text(cell).lower(), str(val).lower()
    return {"=": c == val, "<>": c != val, "<": c < val, ">": c > val, "<=": c <= val, ">=": c >= val}[op]


def _sumifs(sumr, *pairs):
    s = sumr.flat()
    ok = [True] * len(s)
    for r, c in zip(pairs[0::2], pairs[1::2]):
        ok = [o and _match(x, c) for o, x in zip(ok, r.flat())]
    return sum(x for o, x in zip(ok, s) if o and isinstance(x, (int, float)))


def _countifs(*pairs):
    ok = None
    for r, c in zip(pairs[0::2], pairs[1::2]):
        m = [_match(x, c) for x in r.flat()]
        ok = m if ok is None else [a and b for a, b in zip(ok, m)]
    return float(sum(ok or []))


def _sumproduct(*rs):
    cols = [[x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0.0 for x in r.flat()]
            for r in rs]
    return sum(math.prod(t) for t in zip(*cols))


def _irr(r):
    flows = _nums([r])
    if not (any(f > 0 for f in flows) and any(f < 0 for f in flows)):
        raise XlError("#NUM!")

    def npv(x):
        return sum(f / (1 + x) ** i for i, f in enumerate(flows))
    lo, hi = -0.99, 10.0
    if npv(lo) * npv(hi) > 0:
        raise XlError("#NUM!")
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def _pmt(rate, nper, pv, fv=0.0, typ=0.0):
    rate, nper, pv = _num(rate), _num(nper), _num(pv)
    if rate == 0:
        return -pv / nper
    return -(pv * (1 + rate) ** nper) * rate / ((1 + rate) ** nper - 1)


def _index(r, i, j=None):
    rows = r.rows
    i = int(_num(i))
    if j is None:
        flat = r.flat() if (len(rows) > 1 and len(rows[0]) > 1) is False else None
        if flat is None:
            raise XlError("INDEX needs a column index for a 2-D range")
        return flat[i - 1]
    return rows[i - 1][int(_num(j)) - 1]


def _matchfn(v, r, typ=1.0):
    flat = r.flat()
    for i, x in enumerate(flat):
        if _text(x).lower() == _text(v).lower() and (isinstance(v, str) == isinstance(x, str)):
            return float(i + 1)
        if isinstance(v, (int, float)) and isinstance(x, (int, float)) and float(x) == float(v):
            return float(i + 1)
    raise XlError("#N/A")


_FN = {
    "SUM": lambda *a: sum(_nums(a)),
    "MIN": lambda *a: min(_nums(a)) if _nums(a) else 0.0,
    "MAX": lambda *a: max(_nums(a)) if _nums(a) else 0.0,
    "ABS": lambda x: abs(_num(x)),
    "INT": lambda x: float(math.floor(_num(x))),
    "MOD": lambda a, b: _num(a) % _num(b),
    "ROUND": lambda x, n: round(_num(x), int(_num(n))),
    "SUMIF": lambda r, c, s=None: _sumifs(s or r, r, c),
    "SUMIFS": _sumifs,
    "COUNTIF": lambda r, c: _countifs(r, c),
    "COUNTIFS": _countifs,
    "COUNTA": lambda r: float(sum(1 for x in r.flat() if x not in (None, ""))),
    "SUMPRODUCT": _sumproduct,
    "PMT": _pmt,
    "IRR": _irr,
    "NPV": lambda rate, r: sum(f / (1 + _num(rate)) ** (i + 1) for i, f in enumerate(_nums([r]))),
    "INDEX": _index,
    "MATCH": _matchfn,
}


def evaluate_all(wb) -> Book:
    """Evaluate every formula once; raises on the first one the engine cannot read."""
    book = Book(wb)
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    try:
                        book.cell(ws.title, c.coordinate)
                    except XlError:
                        raise
                    except (IndexError, ValueError, KeyError, TypeError) as exc:
                        raise XlError(f"{ws.title}!{c.coordinate} {c.value[:80]!r}: {exc!r}") from exc
    return book
