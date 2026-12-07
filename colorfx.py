"""Colour parsing and conversion (pure)."""
from __future__ import annotations

import colorsys
import re
from typing import Tuple

NAMED = {"red": (255, 0, 0), "green": (0, 128, 0), "blue": (0, 0, 255), "yellow": (255, 255, 0), "orange": (255, 165, 0),
         "purple": (128, 0, 128), "pink": (255, 192, 203), "black": (0, 0, 0), "white": (255, 255, 255), "gray": (128, 128, 128),
         "grey": (128, 128, 128), "cyan": (0, 255, 255), "magenta": (255, 0, 255), "brown": (165, 42, 42), "teal": (0, 128, 128),
         "navy": (0, 0, 128), "gold": (255, 215, 0), "lime": (0, 255, 0), "maroon": (128, 0, 0), "silver": (192, 192, 192)}


class ColorError(ValueError):
    """Message is safe to show to users."""


def parse_color(text: str) -> Tuple[int, int, int]:
    t = text.strip().lower()
    if t in NAMED:
        return NAMED[t]
    m = re.fullmatch(r"#?([0-9a-f]{6})", t)
    if m:
        h = m.group(1)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    m = re.fullmatch(r"#?([0-9a-f]{3})", t)
    if m:
        return tuple(int(ch * 2, 16) for ch in m.group(1))  # type: ignore[return-value]
    m = re.fullmatch(r"\(?\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*\)?", t)
    if m:
        rgb = tuple(int(g) for g in m.groups())
        if all(0 <= v <= 255 for v in rgb):
            return rgb  # type: ignore[return-value]
    raise ColorError("Use a hex colour like `#ff8800`, an RGB triple like `255 136 0`, or a name like `teal`.")


def to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def to_hsl(rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
    h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in rgb))
    return round(h * 360), round(s * 100), round(l * 100)


def luminance(rgb: Tuple[int, int, int]) -> float:
    def channel(v: int) -> float:
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: Tuple[int, int, int], b: Tuple[int, int, int]) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)
