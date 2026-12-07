"""Extra calculators (pure)."""
from __future__ import annotations

import cmath
import json
import math
import re
from collections import Counter
from fractions import Fraction
from typing import Dict, List, Tuple


class CalcError(ValueError):
    """Message is safe to show to users."""


def quadratic(a: float, b: float, c: float) -> Tuple[str, List[complex]]:
    if a == 0:
        raise CalcError("`a` can't be zero. That would be a straight line, not a quadratic.")
    disc = b * b - 4 * a * c
    r1 = (-b + cmath.sqrt(disc)) / (2 * a)
    r2 = (-b - cmath.sqrt(disc)) / (2 * a)
    kind = "two real roots" if disc > 0 else "one repeated real root" if disc == 0 else "two complex roots"
    return kind, ([r1] if disc == 0 else [r1, r2])


def fmt_root(z: complex) -> str:
    if abs(z.imag) < 1e-12:
        return f"{z.real:.6g}"
    return f"{z.real:.6g} {'+' if z.imag >= 0 else '-'} {abs(z.imag):.6g}i"


def heron(a: float, b: float, c: float) -> Dict[str, object]:
    sides = sorted((a, b, c))
    if sides[0] <= 0:
        raise CalcError("Sides must be positive.")
    if sides[0] + sides[1] <= sides[2]:
        raise CalcError("Those sides can't form a triangle (the two shorter must add up to more than the longest).")
    s = (a + b + c) / 2
    area = math.sqrt(s * (s - a) * (s - b) * (s - c))
    if a == b == c:
        kind = "equilateral"
    elif sides[0] == sides[1] or sides[1] == sides[2]:
        kind = "isosceles"
    else:
        kind = "scalene"
    if math.isclose(sides[0] ** 2 + sides[1] ** 2, sides[2] ** 2, rel_tol=1e-9):
        kind += " (right-angled)"
    return {"area": area, "perimeter": a + b + c, "type": kind}


def circle(radius: float) -> Dict[str, float]:
    if radius <= 0:
        raise CalcError("The radius must be positive.")
    return {"diameter": 2 * radius, "circumference": 2 * math.pi * radius, "area": math.pi * radius ** 2}


def simplify_ratio(a: int, b: int) -> Tuple[int, int]:
    if a <= 0 or b <= 0:
        raise CalcError("Use positive whole numbers.")
    g = math.gcd(a, b)
    return a // g, b // g


def to_fraction(text: str, max_denominator: int = 10000) -> Fraction:
    try:
        return Fraction(text.strip()).limit_denominator(max_denominator)
    except (ValueError, ZeroDivisionError) as exc:
        raise CalcError("Give a decimal number like `0.375`.") from exc


def sci_notation(x: float) -> str:
    if x == 0:
        return "0e+00"
    return f"{x:.6e}"


def pretty_json(text: str, limit: int = 3000) -> str:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CalcError(f"That isn't valid JSON ({exc.msg} at position {exc.pos}).") from exc
    out = json.dumps(data, indent=2, ensure_ascii=False)
    return out if len(out) <= limit else out[: limit - 1] + "…"


def word_frequency(text: str, top: int = 10) -> List[Tuple[str, int]]:
    words = re.findall(r"[a-zA-Z']{2,}", text.lower())
    return Counter(words).most_common(top)


def reading_minutes(text: str, wpm: int = 200) -> float:
    return len(text.split()) / wpm
