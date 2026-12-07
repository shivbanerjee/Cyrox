from __future__ import annotations

import logging
from typing import Optional

import aiohttp
import discord
from discord.ext import commands

from .. import embeds
from ..lastfm_parse import API_URL, PERIODS, TOP_METHODS, LastFmError, check_error, parse_recent, parse_top, valid_username

log = logging.getLogger("cyrox.lastfm")


class LastFm(commands.Cog):
    category = "lastfm"

    def __init__(self, bot: commands.Bot, api_key: str) -> None:
        self.bot = bot
        self.api_key = api_key
        self.session: Optional[aiohttp.ClientSession] = None

    async def cog_load(self) -> None:
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))

    async def cog_unload(self) -> None:
        if self.session is not None:
            await self.session.close()

    async def _call(self, method: str, **params) -> dict:
        query = {"method": method, "api_key": self.api_key, "format": "json", **params}
        try:
            async with self.session.get(API_URL, params=query) as resp:
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError):
            log.warning("Last.fm call failed", exc_info=True)
            raise LastFmError("Last.fm didn't answer. Try again in a moment.")
        return data

    async def _username(self, ctx: commands.Context, member: discord.abc.User) -> Optional[str]:
        row = await self.bot.db.fetchone("SELECT username FROM lastfm_users WHERE user_id=?", (member.id,))
        if row is None:
            who = "You haven't" if member.id == ctx.author.id else f"{member} hasn't"
            await ctx.send(embed=embeds.error(f"{who} linked a Last.fm account. Use `{ctx.clean_prefix}fm set <username>`."))
            return None
        return row["username"]

    @commands.group(name="fm", aliases=["lastfm", "np"], invoke_without_command=True)
    @commands.guild_only()
    async def fm(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show what you (or a member) are listening to on Last.fm."""
        member = member or ctx.author
        user = await self._username(ctx, member)
        if user is None:
            return
        try:
            tracks = parse_recent(await self._call("user.getrecenttracks", user=user, limit=1))
        except LastFmError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        if not tracks:
            await ctx.send(embed=embeds.make("Last.fm", f"**{user}** hasn't scrobbled anything yet."))
            return
        t = tracks[0]
        state = "Now playing" if t.now_playing else "Last played"
        await ctx.send(embed=embeds.make(f"{state}: {t.title}", f"**{t.artist}**" + (f"\n{t.album}" if t.album else ""),
                                         thumbnail=t.cover, fields=[("Last.fm", f"[{user}](https://www.last.fm/user/{user})", True)]))

    @fm.command(name="set")
    @commands.guild_only()
    async def fm_set(self, ctx: commands.Context, username: str) -> None:
        """Link your Last.fm username."""
        if not valid_username(username):
            await ctx.send(embed=embeds.error("That doesn't look like a Last.fm username (2-15 letters, digits, `_` or `-`)."))
            return
        try:
            check_error(await self._call("user.getinfo", user=username))
        except LastFmError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        await self.bot.db.execute("INSERT INTO lastfm_users (user_id, username) VALUES (?, ?) "
                                  "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username", (ctx.author.id, username))
        await ctx.send(embed=embeds.success(f"Linked to Last.fm user **{username}**."))

    @fm.command(name="unset")
    @commands.guild_only()
    async def fm_unset(self, ctx: commands.Context) -> None:
        """Unlink your Last.fm username."""
        await self.bot.db.execute("DELETE FROM lastfm_users WHERE user_id=?", (ctx.author.id,))
        await ctx.send(embed=embeds.success("Unlinked."))

    @fm.command(name="recent")
    @commands.guild_only()
    async def fm_recent(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show the last 10 scrobbles."""
        member = member or ctx.author
        user = await self._username(ctx, member)
        if user is None:
            return
        try:
            tracks = parse_recent(await self._call("user.getrecenttracks", user=user, limit=10))
        except LastFmError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        lines = [f"{'▶️' if t.now_playing else '•'} **{t.title}**: {t.artist}" for t in tracks]
        await ctx.send(embed=embeds.make(f"Recent: {user}", "\n".join(lines) or "Nothing yet."))

    @fm.command(name="top")
    @commands.guild_only()
    async def fm_top(self, ctx: commands.Context, kind: str = "artists", period: str = "7d") -> None:
        """Show your top artists, tracks or albums. Period: 7d, 1m, 3m, 6m, 12m, all."""
        kind, period = kind.lower(), period.lower()
        if kind not in TOP_METHODS or period not in PERIODS:
            await ctx.send(embed=embeds.error("Use `fm top <artists|tracks|albums> <7d|1m|3m|6m|12m|all>`."))
            return
        user = await self._username(ctx, ctx.author)
        if user is None:
            return
        method = TOP_METHODS[kind][0]
        try:
            rows = parse_top(await self._call(method, user=user, period=PERIODS[period], limit=10), kind)
        except LastFmError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        lines = [f"**{i}.** {name}" + (f" — {artist}" if artist else "") + f" ({plays} plays)" for i, (name, plays, artist) in enumerate(rows, 1)]
        await ctx.send(embed=embeds.make(f"Top {kind} ({period}): {user}", "\n".join(lines) or "No data for that period."))


async def setup(bot: commands.Bot) -> None:
    key = bot.settings.lastfm_api_key
    if not key:
        log.info("LASTFM_API_KEY is not set: the LastFm module is not loaded")
        return
    await bot.add_cog(LastFm(bot, key))
