"""Parsing and formatting helpers. Money is integer cents everywhere."""

from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

MONEY_RE = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)")
ISO_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
D8_RE = re.compile(r"(\d{4})(\d{2})(\d{2})")
US_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


def parse_money(text: str) -> int | None:
    """'1,234.50' -> 123450, '(12.00)' -> -1200, '' or junk -> None."""
    s = text.strip().replace("$", "").replace(",", "")
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1]
    if not MONEY_RE.fullmatch(s):
        return None
    cents = int((Decimal(s) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return -cents if neg else cents


def parse_date(text: str) -> date | None:
    """YYYY-MM-DD, YYYYMMDD (X12 D8) or M/D/YYYY; anything else is None."""
    s = text.strip()
    for rx, order in ((ISO_RE, (0, 1, 2)), (D8_RE, (0, 1, 2)), (US_RE, (2, 0, 1))):
        m = rx.fullmatch(s)
        if m:
            g = m.groups()
            try:
                return date(int(g[order[0]]), int(g[order[1]]), int(g[order[2]]))
            except ValueError:
                return None
    return None


def fmt_money(cents: int | None) -> str:
    """12345 -> '123.45', with thousands separators; None -> '-'."""
    if cents is None:
        return "-"
    whole, frac = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{whole:,}.{frac:02d}"


def plain_money(cents: int | None) -> str:
    """CSV form without separators: 123450 -> '1234.50'; None -> ''."""
    if cents is None:
        return ""
    whole, frac = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{whole}.{frac:02d}"


def num(x: float | None, nd: int = 1) -> str:
    return "-" if x is None else f"{x:.{nd}f}"


def pct(x: float | None, nd: int = 1) -> str:
    return "-" if x is None else f"{100 * x:.{nd}f}%"


def iso(d: date | None) -> str:
    return "" if d is None else d.isoformat()
