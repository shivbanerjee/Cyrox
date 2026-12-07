"""The ONLY place that builds discord.Embed objects, so the credit footer is on every embed."""
from __future__ import annotations

from typing import Iterable, Optional, Tuple

import discord

from . import config
from .emoji import e, sub


def branded(embed: discord.Embed, page: Optional[str] = None) -> discord.Embed:
    text = config.BRAND if not page else f"{config.BRAND} • {page}"
    embed.set_footer(text=text)
    return embed


def make(
    title: Optional[str] = None,
    description: Optional[str] = None,
    *,
    color: int = config.COLOR_MAIN,
    page: Optional[str] = None,
    thumbnail: Optional[str] = None,
    image: Optional[str] = None,
    fields: Iterable[Tuple[str, str, bool]] = (),
    timestamp: bool = False,
    decorate: bool = True,
) -> discord.Embed:
    """Build an embed. With decorate=True standard emoji in the text are swapped for the Cyrox emoji pack icons."""
    if decorate:
        title, description = sub(title, 256), sub(description, 4096)
        fields = [(sub(n, 256), sub(v, 1024), inline) for n, v, inline in fields]
    embed = discord.Embed(title=title, description=description, color=color)
    for name, value, inline in fields:
        embed.add_field(name=name, value=value, inline=inline)
    if thumbnail:
        embed.set_thumbnail(url=thumbnail)
    if image:
        embed.set_image(url=image)
    if timestamp:
        embed.timestamp = discord.utils.utcnow()
    return branded(embed, page)


def success(description: str, title: Optional[str] = None) -> discord.Embed:
    return make(title, f"{e('tick')} {description}", color=config.COLOR_OK)


def error(description: str, title: Optional[str] = None) -> discord.Embed:
    return make(title, f"{e('cross')} {description}", color=config.COLOR_ERR)


def warning(description: str, title: Optional[str] = None) -> discord.Embed:
    return make(title, f"{e('warning')} {description}", color=config.COLOR_WARN)


def info(description: str, title: Optional[str] = None) -> discord.Embed:
    return make(title, f"{e('info')} {description}")


def loading(description: str, title: Optional[str] = None) -> discord.Embed:
    return make(title, f"{e('loading_spin')} {description}")


def notice(description: str, icon: str, title: Optional[str] = None, color: int = config.COLOR_OK) -> discord.Embed:
    """A confirmation that leads with a specific pack icon (e.g. 'pause', 'ban', 'bell_ring') instead of a tick."""
    return make(title, f"{e(icon)} {description}", color=color)
