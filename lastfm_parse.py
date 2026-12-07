"""Parsing of Last.fm API 2.0 JSON responses (no network, no Discord)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

API_URL = "https://ws.audioscrobbler.com/2.0/"
USERNAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{1,14}")
PERIODS = {"7d": "7day", "1m": "1month", "3m": "3month", "6m": "6month", "12m": "12month", "all": "overall"}
TOP_METHODS = {"artists": ("user.gettopartists", "topartists", "artist"),
               "tracks": ("user.gettoptracks", "toptracks", "track"),
               "albums": ("user.gettopalbums", "topalbums", "album")}


class LastFmError(Exception):
    """Message is safe to show to the user."""


@dataclass
class Scrobble:
    artist: str
    title: str
    album: str
    url: str
    now_playing: bool
    cover: Optional[str]


def as_list(value: Any) -> List[Any]:
    """The API returns a bare object instead of a one-item list in some cases."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def check_error(data: dict) -> None:
    if isinstance(data, dict) and "error" in data:
        code = data.get("error")
        if code == 6:
            raise LastFmError("Last.fm user not found.")
        if code == 17:
            raise LastFmError("That profile's recent listening is private.")
        if code in (10, 26):
            raise LastFmError("The Last.fm API key is invalid or suspended.")
        raise LastFmError(f"Last.fm error {code}: {str(data.get('message', ''))[:100]}")


def valid_username(name: str) -> bool:
    return bool(USERNAME_RE.fullmatch(name))


def parse_recent(data: dict) -> List[Scrobble]:
    check_error(data)
    out = []
    for t in as_list(data.get("recenttracks", {}).get("track")):
        images = as_list(t.get("image"))
        cover = next((i.get("#text") for i in reversed(images) if i.get("#text")), None)
        out.append(Scrobble(
            artist=(t.get("artist") or {}).get("#text") or "Unknown artist",
            title=t.get("name") or "Unknown track",
            album=(t.get("album") or {}).get("#text") or "",
            url=t.get("url") or "",
            now_playing=(t.get("@attr") or {}).get("nowplaying") == "true",
            cover=cover,
        ))
    return out


def parse_top(data: dict, kind: str) -> List[Tuple[str, int, str]]:
    """Returns (name, playcount, artist-or-empty)."""
    check_error(data)
    _, outer, inner = TOP_METHODS[kind]
    rows = []
    for item in as_list(data.get(outer, {}).get(inner)):
        artist = item.get("artist")
        artist_name = artist.get("name", "") if isinstance(artist, dict) else (artist or "")
        try:
            plays = int(item.get("playcount", 0))
        except (TypeError, ValueError):
            plays = 0
        rows.append((item.get("name") or "?", plays, artist_name))
    return rows
