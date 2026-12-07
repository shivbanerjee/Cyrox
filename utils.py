"""Pure helpers with no Discord dependency (unit-tested in tests/)."""
from __future__ import annotations

import re
from typing import Iterable, List, Mapping, Optional, Sequence, TypeVar

T = TypeVar("T")

_DURATION_FULL = re.compile(r"(?:\d+[smhdw])+")
_DURATION_PART = re.compile(r"(\d+)([smhdw])")
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def parse_duration(text: str) -> Optional[int]:
    """'1h30m' -> 5400. Returns None for anything that is not a positive duration."""
    text = text.strip().lower().replace(" ", "")
    if not _DURATION_FULL.fullmatch(text):
        return None
    total = sum(int(n) * _UNITS[u] for n, u in _DURATION_PART.findall(text))
    return total if total > 0 else None


def fmt_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    parts = []
    for label, size in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        value, seconds = divmod(seconds, size)
        if value:
            parts.append(f"{value}{label}")
    return " ".join(parts) or "0s"


def render_template(template: str, values: Mapping[str, str]) -> str:
    """Replace {name} placeholders. Unknown placeholders are left untouched (no str.format)."""
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1).lower(), m.group(0))), template)


def xp_for_next(level: int) -> int:
    """XP needed to go from `level` to `level + 1`."""
    return 5 * level * level + 50 * level + 100


def level_from_xp(total_xp: int):
    """Returns (level, progress_into_level, needed_for_next_level)."""
    level = 0
    remaining = max(0, int(total_xp))
    while remaining >= xp_for_next(level):
        remaining -= xp_for_next(level)
        level += 1
    return level, remaining, xp_for_next(level)


def progress_bar(fraction: float, width: int = 10) -> str:
    fraction = min(1.0, max(0.0, fraction))
    filled = int(round(fraction * width))
    return "▰" * filled + "▱" * (width - filled)


def clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - len(suffix))] + suffix


def chunk(items: Sequence[T], size: int) -> List[Sequence[T]]:
    return [items[i : i + size] for i in range(0, len(items), size)] or [items[0:0]]


def channel_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:60]
    return slug or "user"


def discord_ts(value, style: str = "R") -> str:
    epoch = value.timestamp() if hasattr(value, "timestamp") else float(value)
    return f"<t:{int(epoch)}:{style}>"


def pick_winners(candidates: Iterable[int], count: int, rng) -> List[int]:
    pool = list(dict.fromkeys(candidates))
    return rng.sample(pool, min(len(pool), max(0, count)))
