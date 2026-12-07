from __future__ import annotations

import logging
import time
from collections import Counter
from typing import Dict, Optional, Tuple

import discord
from discord.ext import commands, tasks

from .. import embeds
from ..boards import KINDS, render, top_rows
from ..utils import fmt_duration

log = logging.getLogger("cyrox.tracking")


class Tracking(commands.Cog):
    """Counts messages, voice time and which invite each member joined with."""

    category = "tracking"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._invites: Dict[int, Dict[str, int]] = {}
        self._pending: Counter = Counter()
        self._voice_since: Dict[Tuple[int, int], float] = {}

    async def cog_load(self) -> None:
        self.flusher.start()

    async def cog_unload(self) -> None:
        self.flusher.cancel()
        await self._flush_messages()

    # ---- message counting (batched)
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is not None and not message.author.bot:
            self._pending[(message.guild.id, message.author.id)] += 1

    async def _flush_messages(self) -> None:
        pending, self._pending = self._pending, Counter()
        for (guild_id, user_id), n in pending.items():
            await self.bot.db.execute(
                "INSERT INTO msg_counts (guild_id, user_id, count) VALUES (?, ?, ?) "
                "ON CONFLICT(guild_id, user_id) DO UPDATE SET count=count+excluded.count", (guild_id, user_id, n))

    @tasks.loop(seconds=30)
    async def flusher(self) -> None:
        await self._flush_messages()

    @flusher.before_loop
    async def _wait(self) -> None:
        await self.bot.wait_until_ready()

    # ---- voice time
    @commands.Cog.listener()
    async def on_ready(self) -> None:
        now = time.time()
        for guild in self.bot.guilds:
            for vc in guild.voice_channels:
                for m in vc.members:
                    if not m.bot:
                        self._voice_since.setdefault((guild.id, m.id), now)
            await self._cache_invites(guild)

    async def _add_voice(self, guild_id: int, user_id: int) -> None:
        start = self._voice_since.pop((guild_id, user_id), None)
        if start is None:
            return
        seconds = int(time.time() - start)
        if seconds > 0:
            await self.bot.db.execute(
                "INSERT INTO voice_time (guild_id, user_id, seconds) VALUES (?, ?, ?) "
                "ON CONFLICT(guild_id, user_id) DO UPDATE SET seconds=seconds+excluded.seconds", (guild_id, user_id, seconds))

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState) -> None:
        if member.bot or before.channel == after.channel:
            return
        key = (member.guild.id, member.id)
        if before.channel is not None:
            await self._add_voice(*key)
        if after.channel is not None:
            self._voice_since[key] = time.time()

    # ---- invite tracking
    async def _cache_invites(self, guild: discord.Guild) -> None:
        if not guild.me.guild_permissions.manage_guild:
            return
        try:
            self._invites[guild.id] = {i.code: i.uses or 0 for i in await guild.invites()}
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild) -> None:
        await self._cache_invites(guild)

    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite) -> None:
        if invite.guild is not None:
            self._invites.setdefault(invite.guild.id, {})[invite.code] = invite.uses or 0

    @commands.Cog.listener()
    async def on_invite_delete(self, invite: discord.Invite) -> None:
        if invite.guild is not None:
            self._invites.get(invite.guild.id, {}).pop(invite.code, None)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        guild = member.guild
        if member.bot or not guild.me.guild_permissions.manage_guild:
            return
        before = self._invites.get(guild.id, {})
        try:
            invites = await guild.invites()
        except discord.HTTPException:
            return
        used = None
        for inv in invites:
            if (inv.uses or 0) > before.get(inv.code, 0):
                used = inv
                break
        self._invites[guild.id] = {i.code: i.uses or 0 for i in invites}
        if used is not None:
            await self.bot.db.execute(
                "INSERT OR REPLACE INTO invite_joins (guild_id, user_id, inviter_id, code, joined_at) VALUES (?, ?, ?, ?, ?)",
                (guild.id, member.id, used.inviter.id if used.inviter else None, used.code, time.time()))

    # ---- commands
    @commands.command()
    @commands.guild_only()
    async def invites(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show how many members a person invited."""
        member = member or ctx.author
        rows = await self.bot.db.fetchall("SELECT user_id FROM invite_joins WHERE guild_id=? AND inviter_id=?", (ctx.guild.id, member.id))
        here = sum(1 for r in rows if ctx.guild.get_member(r["user_id"]) is not None)
        await ctx.send(embed=embeds.make(f"Invites: {member}", f"**{len(rows)}** joined with their invites • **{here}** still here",
                                         thumbnail=member.display_avatar.url))

    @commands.command()
    @commands.guild_only()
    async def whoinvited(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show who invited a member (only known for joins since Cyrox was added)."""
        member = member or ctx.author
        row = await self.bot.db.fetchone("SELECT inviter_id, code FROM invite_joins WHERE guild_id=? AND user_id=?", (ctx.guild.id, member.id))
        if row is None or row["inviter_id"] is None:
            await ctx.send(embed=embeds.make("Unknown", "I don't know how that member joined."))
            return
        await ctx.send(embed=embeds.make("Invited by", f"{member.mention} was invited by <@{row['inviter_id']}> (`{row['code']}`)"))

    @commands.command(aliases=["msgs"])
    @commands.guild_only()
    async def messages(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show how many messages a member sent since tracking started."""
        member = member or ctx.author
        await self._flush_messages()
        row = await self.bot.db.fetchone("SELECT count FROM msg_counts WHERE guild_id=? AND user_id=?", (ctx.guild.id, member.id))
        await ctx.send(embed=embeds.make(f"Messages: {member}", f"**{row['count'] if row else 0}** messages", thumbnail=member.display_avatar.url))

    @commands.command(aliases=["vt"])
    @commands.guild_only()
    async def voicetime(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show a member's total time in voice channels (finished sessions)."""
        member = member or ctx.author
        row = await self.bot.db.fetchone("SELECT seconds FROM voice_time WHERE guild_id=? AND user_id=?", (ctx.guild.id, member.id))
        await ctx.send(embed=embeds.make(f"Voice time: {member}", f"**{fmt_duration(row['seconds']) if row else '0s'}**", thumbnail=member.display_avatar.url))

    @commands.command(name="toptracking", aliases=["tt"])
    @commands.guild_only()
    async def toptracking(self, ctx: commands.Context, kind: str = "messages") -> None:
        """Top 10 by messages, voice or invites."""
        kind = kind.lower()
        if kind not in ("messages", "voice", "invites"):
            await ctx.send(embed=embeds.error("Pick `messages`, `voice` or `invites`."))
            return
        await self._flush_messages()
        await ctx.send(embed=embeds.make(f"Top {kind}", render(kind, await top_rows(self.bot.db, ctx.guild.id, kind))))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Tracking(bot))
