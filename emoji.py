"""The Cyrox emoji pack: black & grey glossy icons uploaded as the bot's own *application emoji*.

How it works
  * Every file in cyrox/assets/emojis/{png,gif} is one emoji. The file name is the key (e.g. "tick", "tick_pulse").
  * On first start the bot uploads any missing ones as application emoji named "cx_<key>" (they work in every server,
    no server slots are used) and remembers their <:name:id> strings in REGISTRY.
  * Until that finishes, or if the upload is not possible, everything falls back to the standard unicode emoji.
  * `sub()` swaps common unicode emoji in embed text for the pack icons, so replies use the pack automatically.
"""
from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from typing import Dict, Optional

log = logging.getLogger("cyrox.emoji")

ASSETS = Path(__file__).resolve().parent / "assets" / "emojis"
PREFIX = "cx_"
MAX_UPLOAD_BYTES = 256 * 1024

REGISTRY: Dict[str, str] = {}   # key -> "<:cx_key:id>" or "<a:cx_key:id>" once uploaded

# category key -> (static icon key, animated icon key or None)
CATEGORY_ICON = {
    "security": ("security", "shield_pulse"), "moderation": ("moderation", None), "logging": ("logging", None), "automod": ("automod", None),
    "greet": ("greet", None), "leveling": ("leveling", "leveling_bounce"), "music": ("music", "music_bounce"), "lastfm": ("lastfm", None),
    "giveaways": ("giveaways", "giveaways_wiggle"), "voicemaster": ("voicemaster", "voicemaster_pulse"),
    "suggestions": ("suggestions", "suggestions_blink"), "feedback": ("feedback", None), "staff": ("staff", None),
    "tickets": ("tickets", "tickets_float"), "automation": ("automation", "automation_spin"), "utility": ("utility", None),
    "autopost": ("autopost", None), "selfrole": ("selfrole", None), "tracking": ("tracking", None), "roleplay": ("roleplay", "roleplay_blink"),
    "liveleaderboard": ("liveleaderboard", None), "misc": ("misc", None), "imagetools": ("imagememe", None),
    "fun": ("fun", "fun_bounce"), "games": ("games", "games_wiggle"), "economy": ("economy", "economy_flip"), "tools": ("tools", "tools_wiggle"),
    "productivity": ("productivity", "productivity_pulse"), "management": ("management", "management_float"),
    "community": ("community", "community_bounce"),
}

# animated key -> the static key it falls back to
ANIMATED_FALLBACK = {
    "tick_pulse": "tick", "warning_blink": "warning", "loading_spin": "loading", "online_blink": "online", "bell_ring": "bell",
    "star_bounce": "star", "heart_pulse": "heart", "crown_float": "crown", "gear_spin": "gear",
    **{anim: CATEGORY_ICON[cat][0] for cat, (_, anim) in CATEGORY_ICON.items() if anim},
}

# key -> standard emoji used when the custom one is not available
FALLBACK = {
    "tick": "✅", "cross": "❌", "warning": "⚠️", "info": "ℹ️", "loading": "⏳", "online": "🟢", "idle": "🌙", "dnd": "⛔", "offline": "⚫",
    "lock": "🔒", "unlock": "🔓", "ban": "🚫", "mute": "🔇", "volume": "🔊", "play": "▶️", "pause": "⏸️", "skip": "⏭️",
    "arrow_left": "◀️", "arrow_right": "▶️", "plus": "➕", "minus": "➖", "search": "🔍", "link": "🔗", "pin": "📌", "trash": "🗑️",
    "bell": "🔔", "star": "⭐", "heart": "❤️", "crown": "👑", "gear": "⚙️", "stop": "⏹️", "shuffle": "🔀", "loop": "🔁", "queue": "📜",
    "coin": "🪙", "dice": "🎲", "clock": "🕒", "calendar": "📅", "note": "📝", "tag": "🏷️", "user": "👤", "cake": "🎂",
    "security": "🛡️", "moderation": "🔨", "logging": "📜", "automod": "🤖", "greet": "👋", "leveling": "⭐", "music": "🎵", "lastfm": "🎧",
    "giveaways": "🎁", "voicemaster": "🎙️", "suggestions": "💡", "feedback": "💬", "staff": "📝", "tickets": "🎫", "automation": "⚙️",
    "utility": "🛠️", "autopost": "🖼️", "selfrole": "🏷️", "tracking": "📈", "roleplay": "🎭", "liveleaderboard": "🏆", "misc": "❓",
    "imagememe": "🤣", "fun": "😄", "games": "🎮", "economy": "💰", "tools": "🧰", "productivity": "⏰", "management": "🏗️", "community": "🌟",
}

# standard emoji -> pack key, applied to embed text by sub()
UNICODE_MAP = {
    "✅": "tick", "❌": "cross", "⚠️": "warning", "ℹ️": "info", "🔒": "lock", "🔓": "unlock", "🚫": "ban", "🔇": "mute", "🔊": "volume",
    "⏸️": "pause", "⏭️": "skip", "▶️": "play", "◀️": "arrow_left", "➕": "plus", "➖": "minus", "🔍": "search", "🔗": "link",
    "📌": "pin", "🗑️": "trash", "🔔": "bell_ring", "⭐": "star", "💖": "heart_pulse", "💞": "heart_pulse", "❤️": "heart", "👑": "crown_float",
    "⚙️": "gear_spin", "⏳": "loading_spin", "💤": "idle", "⛔": "dnd", "⏹️": "stop", "🔀": "shuffle", "🔁": "loop", "🪙": "coin",
    "💵": "coin", "🎲": "dice", "🕒": "clock", "⏰": "clock", "⏲️": "clock", "📅": "calendar", "📝": "note", "🏷️": "tag", "👤": "user",
    "🎂": "cake", "🏆": "liveleaderboard", "💰": "economy", "🎁": "giveaways", "🎫": "tickets", "🛠️": "utility", "🧰": "tools",
    "🎮": "games", "😄": "fun", "🌟": "community", "🏗️": "management", "🎵": "music", "🤣": "imagememe",
}
# on buttons "▶️" means "next", not "play"
BUTTON_MAP = {**UNICODE_MAP, "▶️": "arrow_right", "🎉": "giveaways", "✖️": "cross"}

_STATUS_ON = re.compile(r"🟢(?= (?:On|Open|`))")
_STATUS_OFF = re.compile(r"🔴(?= (?:Off|Closed|`))")
_UNICODE_RE = re.compile("|".join(re.escape(k) for k in sorted(UNICODE_MAP, key=len, reverse=True)))


def pack_files() -> Dict[str, Path]:
    """key -> file path for every emoji in the pack (png and gif)."""
    files: Dict[str, Path] = {}
    for sub_dir in ("png", "gif"):
        for path in sorted((ASSETS / sub_dir).glob("*")):
            if path.suffix.lower() in (".png", ".gif"):
                files[path.stem] = path
    return files


def e(key: str) -> str:
    """The emoji text for a pack key: the custom emoji when uploaded, else a standard fallback."""
    if key in REGISTRY:
        return REGISTRY[key]
    base = ANIMATED_FALLBACK.get(key, key)
    return FALLBACK.get(base, "")


def category_icon(category: str, animated: bool = False) -> str:
    static, anim = CATEGORY_ICON[category]
    return e(anim) if animated and anim else e(static)


def sub(text: Optional[str], limit: Optional[int] = None) -> Optional[str]:
    """Replace standard emoji in text with their pack icons (only for icons that are uploaded)."""
    if not text or not REGISTRY:
        return text
    out = _STATUS_ON.sub(REGISTRY.get("online", "🟢"), text)
    out = _STATUS_OFF.sub(REGISTRY.get("offline", "🔴"), out)
    out = _UNICODE_RE.sub(lambda m: REGISTRY.get(UNICODE_MAP[m.group(0)], m.group(0)), out)
    return text if limit is not None and len(out) > limit else out


def partial(key: str):
    """discord.PartialEmoji for a pack key (custom if uploaded, otherwise the standard emoji)."""
    import discord
    return discord.PartialEmoji.from_str(e(key))


def upgrade_button_emoji(emoji):
    """Swap a standard emoji given to a Button for the matching pack emoji, when available."""
    if emoji is None or not REGISTRY:
        return emoji
    name = emoji if isinstance(emoji, str) else (getattr(emoji, "name", None) if not getattr(emoji, "id", None) else None)
    key = BUTTON_MAP.get(name or "")
    if key and key in REGISTRY:
        import discord
        return discord.PartialEmoji.from_str(REGISTRY[key])
    return emoji


_hooks_installed = False


def install_ui_hooks() -> None:
    """Make every discord.ui.Button use pack emoji automatically (decorator buttons included)."""
    global _hooks_installed
    if _hooks_installed:
        return
    import discord

    original = discord.ui.Button.__init__

    def patched(self, *args, emoji=None, **kwargs):
        original(self, *args, emoji=upgrade_button_emoji(emoji), **kwargs)

    discord.ui.Button.__init__ = patched  # type: ignore[assignment]
    _hooks_installed = True


async def sync(bot, force: bool = False, delay: float = 0.6) -> Dict[str, str]:
    """Upload missing pack emojis as application emoji and fill REGISTRY. Safe to call repeatedly.

    `bot` needs fetch_application_emojis() and create_application_emoji(name=, image=) (discord.py 2.5+).
    With force=True the existing cx_* emojis are deleted and uploaded again (use after changing the images).
    """
    files = pack_files()
    try:
        existing = {em.name: em for em in await bot.fetch_application_emojis()}
    except Exception:
        log.warning("Could not read the application emoji list; using standard emoji instead", exc_info=True)
        return REGISTRY
    uploaded = reused = failed = 0
    for key, path in files.items():
        name = PREFIX + key
        current = existing.get(name)
        if current is not None and force:
            try:
                await current.delete()
                current = None
            except Exception:
                log.warning("Could not delete %s", name, exc_info=True)
        if current is not None:
            REGISTRY[key] = str(current)
            reused += 1
            continue
        data = path.read_bytes()
        if len(data) > MAX_UPLOAD_BYTES:
            log.warning("%s is larger than 256 KB, skipped", path.name)
            failed += 1
            continue
        try:
            created = await bot.create_application_emoji(name=name, image=data)
        except Exception:
            log.warning("Could not upload %s", name, exc_info=True)
            failed += 1
            continue
        REGISTRY[key] = str(created)
        uploaded += 1
        await asyncio.sleep(delay)
    log.info("Emoji pack ready: %d reused, %d uploaded, %d failed (%d total)", reused, uploaded, failed, len(files))
    return REGISTRY
