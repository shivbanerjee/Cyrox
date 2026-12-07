from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional; real environment variables still work
    pass

BOT_NAME = "Cyrox"
# Shown in the footer of every embed (see embeds.py). Change it here and nowhere else.
BRAND = "Shiv / Zector"

COLOR_MAIN = 0x2B2D31
COLOR_OK = 0x57F287
COLOR_ERR = 0xED4245
COLOR_WARN = 0xFEE75C


@dataclass(frozen=True)
class Settings:
    token: str
    default_prefix: str
    owner_ids: frozenset
    db_path: Path
    support_url: Optional[str]
    lastfm_api_key: Optional[str] = None


def _parse_ids(raw: str) -> frozenset:
    ids = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            raise SystemExit(f"OWNER_IDS contains a non-numeric value: {part!r}")
        ids.add(int(part))
    return frozenset(ids)


def load_settings() -> Settings:
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("DISCORD_TOKEN is missing. Copy .env.example to .env and fill it in.")
    prefix = os.getenv("DEFAULT_PREFIX", "!").strip() or "!"
    return Settings(
        token=token,
        default_prefix=prefix,
        owner_ids=_parse_ids(os.getenv("OWNER_IDS", "")),
        db_path=Path(os.getenv("DB_PATH", "data/cyrox.db")),
        support_url=os.getenv("SUPPORT_URL", "").strip() or None,
        lastfm_api_key=os.getenv("LASTFM_API_KEY", "").strip() or None,
    )
