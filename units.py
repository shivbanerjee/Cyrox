"""Unit conversion tables (pure)."""
from __future__ import annotations

from typing import Dict, Tuple

# Each category maps a unit alias to (canonical name, factor to the base unit).
LENGTH = {"m": 1.0, "km": 1000.0, "cm": 0.01, "mm": 0.001, "mi": 1609.344, "yd": 0.9144, "ft": 0.3048, "in": 0.0254, "nmi": 1852.0}
MASS = {"kg": 1.0, "g": 0.001, "mg": 1e-6, "t": 1000.0, "lb": 0.45359237, "oz": 0.028349523125, "st": 6.35029318}
VOLUME = {"l": 1.0, "ml": 0.001, "gal": 3.785411784, "qt": 0.946352946, "pt": 0.473176473, "cup": 0.2365882365,
          "floz": 0.0295735295625, "tbsp": 0.01478676478125, "tsp": 0.00492892159375, "m3": 1000.0}
SPEED = {"m/s": 1.0, "km/h": 1 / 3.6, "mph": 0.44704, "kn": 1852 / 3600, "ft/s": 0.3048}
AREA = {"m2": 1.0, "km2": 1e6, "cm2": 1e-4, "ha": 10000.0, "acre": 4046.8564224, "ft2": 0.09290304, "in2": 0.00064516, "mi2": 2589988.110336}
TIME = {"s": 1.0, "ms": 0.001, "min": 60.0, "h": 3600.0, "d": 86400.0, "wk": 604800.0, "yr": 31557600.0}
DATA = {"b": 1.0, "kb": 1000.0, "mb": 1e6, "gb": 1e9, "tb": 1e12, "pb": 1e15, "kib": 1024.0, "mib": 1024.0 ** 2, "gib": 1024.0 ** 3, "tib": 1024.0 ** 4}
TEMPERATURE = {"c", "f", "k"}

ALIASES = {
    "meter": "m", "meters": "m", "metre": "m", "metres": "m", "kilometer": "km", "kilometers": "km", "centimeter": "cm", "centimeters": "cm",
    "millimeter": "mm", "mile": "mi", "miles": "mi", "yard": "yd", "yards": "yd", "foot": "ft", "feet": "ft", "inch": "in", "inches": "in",
    "kilogram": "kg", "kilograms": "kg", "gram": "g", "grams": "g", "milligram": "mg", "tonne": "t", "ton": "t", "pound": "lb", "pounds": "lb", "lbs": "lb",
    "ounce": "oz", "ounces": "oz", "stone": "st", "liter": "l", "litre": "l", "liters": "l", "litres": "l", "milliliter": "ml", "gallon": "gal",
    "gallons": "gal", "quart": "qt", "pint": "pt", "cups": "cup", "tablespoon": "tbsp", "teaspoon": "tsp", "kph": "km/h", "kmh": "km/h", "kmph": "km/h",
    "knot": "kn", "knots": "kn", "fps": "ft/s", "hectare": "ha", "acres": "acre", "sec": "s", "second": "s", "seconds": "s", "minute": "min",
    "minutes": "min", "hour": "h", "hours": "h", "hr": "h", "day": "d", "days": "d", "week": "wk", "weeks": "wk", "year": "yr", "years": "yr",
    "bit": "b", "byte": "b", "bytes": "b", "kilobyte": "kb", "megabyte": "mb", "gigabyte": "gb", "terabyte": "tb",
    "celsius": "c", "fahrenheit": "f", "kelvin": "k", "°c": "c", "°f": "f", "ft²": "ft2", "m²": "m2", "km²": "km2",
}
CATEGORIES: Dict[str, Dict[str, float]] = {"length": LENGTH, "mass": MASS, "volume": VOLUME, "speed": SPEED, "area": AREA, "time": TIME, "data": DATA}


class UnitError(ValueError):
    """Message is safe to show to users."""


def norm(unit: str) -> str:
    u = unit.strip().lower()
    return ALIASES.get(u, u)


def convert_temperature(value: float, src: str, dst: str) -> float:
    src, dst = norm(src), norm(dst)
    if src not in TEMPERATURE or dst not in TEMPERATURE:
        raise UnitError("Temperature units are `c`, `f` and `k`.")
    kelvin = {"c": value + 273.15, "f": (value - 32) * 5 / 9 + 273.15, "k": value}[src]
    if kelvin < 0:
        raise UnitError("That is below absolute zero.")
    return {"c": kelvin - 273.15, "f": (kelvin - 273.15) * 9 / 5 + 32, "k": kelvin}[dst]


def convert(category: str, value: float, src: str, dst: str) -> float:
    if category == "temperature":
        return convert_temperature(value, src, dst)
    table = CATEGORIES[category]
    src, dst = norm(src), norm(dst)
    for unit in (src, dst):
        if unit not in table:
            raise UnitError(f"Unknown {category} unit `{unit}`. Known: " + ", ".join(f"`{u}`" for u in table))
    return value * table[src] / table[dst]


def find_category(src: str, dst: str) -> str:
    src, dst = norm(src), norm(dst)
    if src in TEMPERATURE and dst in TEMPERATURE:
        return "temperature"
    for name, table in CATEGORIES.items():
        if src in table and dst in table:
            return name
    raise UnitError("I couldn't match those two units to one category. Use `units` to see what I know.")


def fmt_number(x: float) -> str:
    if x == 0:
        return "0"
    if abs(x) >= 1e12 or abs(x) < 1e-4:
        return f"{x:.6g}"
    return f"{x:,.6f}".rstrip("0").rstrip(".")
