from __future__ import annotations

import logging
from typing import Optional

import discord
from discord.ext import commands, tasks

from .. import embeds
from ..boards import KINDS, render, top_rows

log = logging.getLogger("cyrox.liveboard")
MAX_BOARDS = 5
manage_guild = commands.has_permissions(manage_guild=True)
TITLES = {"xp": "XP leaderboard", "messages": "Most messages", "voice": "Most voice time", "invites": "Top inviters"}


class Liveboard(commands.Cog):
    """A message that keeps itself updated with the current top 10 (every 5 minutes)."""

    category = "liveleaderboard"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.refresher.start()

    async def cog_unload(self) -> None:
        self.refresher.cancel()

    async def _embed(self, guild_id: int, kind: str) -> discord.Embed:
        return embeds.make(f"🏆 {TITLES[kind]}", render(kind, await top_rows(self.bot.db, guild_id, kind)), page="updates every 5 min", timestamp=True)

    @tasks.loop(minutes=5)
    async def refresher(self) -> None:
        for row in await self.bot.db.fetchall("SELECT * FROM liveboards WHERE message_id IS NOT NULL"):
            try:
                channel = self.bot.get_channel(row["channel_id"])
                if channel is None:
                    continue
                msg = await channel.fetch_message(row["message_id"])
                await msg.edit(embed=await self._embed(row["guild_id"], row["kind"]))
            except discord.NotFound:
                await self.bot.db.execute("DELETE FROM liveboards WHERE id=?", (row["id"],))
            except Exception:
                log.exception("liveboard %s failed", row["id"])

    @refresher.before_loop
    async def _wait(self) -> None:
        await self.bot.wait_until_ready()

    @commands.group(name="liveboard", aliases=["llb"], invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def liveboard(self, ctx: commands.Context) -> None:
        """List live leaderboards."""
        rows = await self.bot.db.fetchall("SELECT id, channel_id, kind FROM liveboards WHERE guild_id=?", (ctx.guild.id,))
        text = "\n".join(f"`#{r['id']}` {r['kind']} in <#{r['channel_id']}>" for r in rows) or f"None. Create one: `{ctx.clean_prefix}liveboard create xp`"
        await ctx.send(embed=embeds.make("Live leaderboards", text))

    @liveboard.command(name="create")
    @commands.guild_only()
    @manage_guild
    async def lb_create(self, ctx: commands.Context, kind: str, channel: Optional[discord.TextChannel] = None) -> None:
        """Create one: liveboard create <xp|messages|voice|invites> [#channel]"""
        kind = kind.lower()
        if kind not in KINDS:
            await ctx.send(embed=embeds.error("Kind must be one of: " + ", ".join(f"`{k}`" for k in KINDS)))
            return
        count = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM liveboards WHERE guild_id=?", (ctx.guild.id,))
        if count["n"] >= MAX_BOARDS:
            await ctx.send(embed=embeds.error(f"Limit reached ({MAX_BOARDS} boards)."))
            return
        channel = channel or ctx.channel
        bid = await self.bot.db.insert("INSERT INTO liveboards (guild_id, channel_id, kind) VALUES (?, ?, ?)", (ctx.guild.id, channel.id, kind))
        msg = await channel.send(embed=await self._embed(ctx.guild.id, kind))
        await self.bot.db.execute("UPDATE liveboards SET message_id=? WHERE id=?", (msg.id, bid))
        if channel.id != ctx.channel.id:
            await ctx.send(embed=embeds.success(f"Board `#{bid}` created in {channel.mention}."))

    @liveboard.command(name="remove")
    @commands.guild_only()
    @manage_guild
    async def lb_remove(self, ctx: commands.Context, board_id: int) -> None:
        """Stop updating a board (the message stays)."""
        n = await self.bot.db.execute("DELETE FROM liveboards WHERE id=? AND guild_id=?", (board_id, ctx.guild.id))
        await ctx.send(embed=embeds.success("Board removed.") if n else embeds.error("No such board."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Liveboard(bot))
