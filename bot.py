from __future__ import annotations

import asyncio
import logging
from typing import Dict

import discord
from discord.ext import commands

from . import config
from .config import Settings
from . import emoji
from .db import Database

log = logging.getLogger("cyrox")

EXTENSIONS = (
    "cyrox.cogs.errors",
    "cyrox.cogs.help",
    "cyrox.cogs.utility",
    "cyrox.cogs.moderation",
    "cyrox.cogs.logs",
    "cyrox.cogs.security",
    "cyrox.cogs.automod",
    "cyrox.cogs.greet",
    "cyrox.cogs.leveling",
    "cyrox.cogs.giveaways",
    "cyrox.cogs.tickets",
    "cyrox.cogs.voicemaster",
    "cyrox.cogs.selfrole",
    "cyrox.cogs.community",
    "cyrox.cogs.automation",
    "cyrox.cogs.misc",
    "cyrox.cogs.staff",
    "cyrox.cogs.autopost",
    "cyrox.cogs.tracking",
    "cyrox.cogs.liveboard",
    "cyrox.cogs.roleplay",
    "cyrox.cogs.imagetools",
    "cyrox.cogs.lastfm",
    "cyrox.cogs.music",
    "cyrox.cogs.fun",
    "cyrox.cogs.games",
    "cyrox.cogs.economy",
    "cyrox.cogs.info",
    "cyrox.cogs.tools",
    "cyrox.cogs.productivity",
    "cyrox.cogs.moderation_plus",
    "cyrox.cogs.management",
    "cyrox.cogs.community_plus",
    "cyrox.cogs.emojis",
)

INVITE_PERMISSIONS = discord.Permissions(
    view_channel=True, send_messages=True, embed_links=True, read_message_history=True,
    add_reactions=True, use_external_emojis=True, manage_messages=True, manage_channels=True,
    manage_roles=True, manage_nicknames=True, kick_members=True, ban_members=True,
    moderate_members=True, view_audit_log=True, connect=True, move_members=True,
)


class Cyrox(commands.Bot):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        intents.members = True          # privileged: enable in the Developer Portal
        intents.message_content = True  # privileged: enable in the Developer Portal
        kwargs = {}
        if settings.owner_ids:
            kwargs["owner_ids"] = set(settings.owner_ids)
        super().__init__(
            command_prefix=self._get_prefix,
            intents=intents,
            help_command=None,
            case_insensitive=True,
            strip_after_prefix=True,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False),
            **kwargs,
        )
        self.settings = settings
        self.db = Database(settings.db_path)
        self.prefix_cache: Dict[int, str] = {}
        self.start_time = discord.utils.utcnow()
        self._emoji_task = None

    @property
    def invite_url(self) -> str:
        return discord.utils.oauth_url(
            self.user.id, permissions=INVITE_PERMISSIONS, scopes=("bot", "applications.commands")
        )

    async def _get_prefix(self, bot, message: discord.Message):
        prefix = self.settings.default_prefix
        if message.guild is not None:
            cached = self.prefix_cache.get(message.guild.id)
            if cached is None:
                cached = await self.db.get_json(message.guild.id, "prefix", prefix)
                self.prefix_cache[message.guild.id] = cached
            prefix = cached
        return commands.when_mentioned_or(prefix)(bot, message)

    async def setup_hook(self) -> None:
        emoji.install_ui_hooks()
        await self.db.init()
        for ext in EXTENSIONS:
            await self.load_extension(ext)
            log.info("Loaded %s", ext)

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%s) in %d guilds", self.user, self.user.id, len(self.guilds))
        if self._emoji_task is None:  # upload / load the emoji pack in the background, once
            self._emoji_task = asyncio.create_task(emoji.sync(self))
        await self.change_presence(
            activity=discord.Activity(type=discord.ActivityType.listening, name=f"{self.settings.default_prefix}help")
        )

    async def close(self) -> None:
        if self._emoji_task is not None:
            self._emoji_task.cancel()
        await super().close()
        await self.db.close()
