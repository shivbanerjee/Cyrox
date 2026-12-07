"""Leaderboard queries shared by the tracking and liveboard cogs (no Discord dependency)."""
from __future__ import annotations

from typing import List, Tuple

from .utils import fmt_duration, level_from_xp

KINDS = ("xp", "messages", "voice", "invites")

_QUERIES = {
    "xp": "SELECT user_id, xp AS value FROM xp WHERE guild_id=? ORDER BY xp DESC LIMIT ?",
    "messages": "SELECT user_id, count AS value FROM msg_counts WHERE guild_id=? ORDER BY count DESC LIMIT ?",
    "voice": "SELECT user_id, seconds AS value FROM voice_time WHERE guild_id=? ORDER BY seconds DESC LIMIT ?",
    "invites": ("SELECT inviter_id AS user_id, COUNT(*) AS value FROM invite_joins "
                "WHERE guild_id=? AND inviter_id IS NOT NULL GROUP BY inviter_id ORDER BY value DESC LIMIT ?"),
}


async def top_rows(db, guild_id: int, kind: str, limit: int = 10) -> List[Tuple[int, int]]:
    if kind not in _QUERIES:
        raise ValueError(f"unknown leaderboard kind {kind!r}")
    rows = await db.fetchall(_QUERIES[kind], (guild_id, max(1, min(limit, 25))))
    return [(r["user_id"], r["value"]) for r in rows]


def format_value(kind: str, value: int) -> str:
    if kind == "xp":
        return f"level {level_from_xp(value)[0]} • {value} XP"
    if kind == "messages":
        return f"{value} messages"
    if kind == "voice":
        return fmt_duration(value)
    if kind == "invites":
        return f"{value} invited"
    raise ValueError(kind)


def render(kind: str, rows: List[Tuple[int, int]]) -> str:
    if not rows:
        return "Nothing recorded yet."
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    return "\n".join(f"{medals.get(i, f'**{i}.**')} <@{uid}> • {format_value(kind, value)}" for i, (uid, value) in enumerate(rows, 1))
