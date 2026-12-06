"""Number formatting: fixed decimals, never a negative zero, and minutes as hours and minutes."""

from __future__ import annotations

import math


def num(x: float, digits: int = 1) -> str:
    """Fixed decimals with thousands commas; -0.0 prints as 0.0."""
    s = f"{x:,.{digits}f}"
    if s.startswith("-") and not any(ch in "123456789" for ch in s):
        s = s[1:]
    return s


def temp(x: float | None, digits: int = 1) -> str:
    """A temperature in deg C as text, or a dash when there is none."""
    return "-" if x is None else f"{num(x, digits)} C"


def fixed(x: float, digits: int = 2) -> float:
    """A float rounded for JSON, with -0.0 turned into 0.0."""
    v = round(x, digits)
    return 0.0 if v == 0 else v


def plain(x: float, digits: int = 1) -> str:
    """A number for CSV: no thousands commas, never a negative zero."""
    return num(x, digits).replace(",", "")


def pct(part: float, whole: float) -> float:
    return 0.0 if not whole else 100 * part / whole


def duration(minutes: float) -> str:
    """95 -> '1 h 35 min'; 40 -> '40 min'; whole minutes, rounded half up."""
    m = int(math.floor(max(minutes, 0) + 0.5))
    h, r = divmod(m, 60)
    if not h:
        return f"{r} min"
    return f"{h:,} h" if not r else f"{h:,} h {r} min"


def plural(n: int, word: str, many: str = "") -> str:
    return f"{n:,} {word if n == 1 else (many or word + 's')}"


WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def spell(n: int) -> str:
    """Small counts as words for prose (zero to ten), larger ones as digits."""
    return WORDS[n] if 0 <= n < len(WORDS) else f"{n:,}"
