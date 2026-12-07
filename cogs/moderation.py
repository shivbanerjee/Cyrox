from __future__ import annotations

import time
from datetime import timedelta
from typing import Optional

import discord
from discord.ext import commands

from .. import embeds, config
from ..checks import hierarchy_problem, role_assignable
from ..utils import clamp, discord_ts, fmt_duration, parse_duration, truncate

NO_REASON = "No reason provided"
MAX_TIMEOUT = 28 * 86400


class Moderation(commands.Cog):
    category = "moderation"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ---- helpers
    @staticmethod
    def _audit_reason(ctx: commands.Context, reason: str) -> str:
        return truncate(f"{ctx.author} ({ctx.author.id}): {reason}", 500)

    async def _dm(self, user: discord.abc.User, guild: discord.Guild, action: str, reason: str) -> None:
        try:
            await user.send(embed=embeds.make(f"You were {action} in {guild.name}", f"Reason: {truncate(reason, 900)}", color=config.COLOR_WARN))
        except (discord.Forbidden, discord.HTTPException):
            pass

    def _modlog(self, ctx: commands.Context, action: str, target, reason: str) -> None:
        self.bot.dispatch("cyrox_modlog", ctx.guild, action, target, ctx.author, reason)

    async def _blocked(self, ctx: commands.Context, member: discord.Member, verb: str) -> bool:
        problem = hierarchy_problem(ctx, member, verb)
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return True
        return False

    # ---- kick / ban / unban
    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(kick_members=True)
    @commands.bot_has_permissions(kick_members=True)
    async def kick(self, ctx: commands.Context, member: discord.Member, *, reason: str = NO_REASON) -> None:
        """Kick a member from the server."""
        if await self._blocked(ctx, member, "kick"):
            return
        await self._dm(member, ctx.guild, "kicked", reason)
        await member.kick(reason=self._audit_reason(ctx, reason))
        self._modlog(ctx, "Kick", member, reason)
        await ctx.send(embed=embeds.notice(f"Kicked **{member}**.\nReason: {truncate(reason, 300)}", "moderation"))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def ban(self, ctx: commands.Context, user: discord.User, *, reason: str = NO_REASON) -> None:
        """Ban a member (or any user ID) from the server."""
        member = ctx.guild.get_member(user.id)
        if member is not None:
            if await self._blocked(ctx, member, "ban"):
                return
            await self._dm(user, ctx.guild, "banned", reason)
        await ctx.guild.ban(user, reason=self._audit_reason(ctx, reason))
        self._modlog(ctx, "Ban", user, reason)
        await ctx.send(embed=embeds.notice(f"Banned **{user}**.\nReason: {truncate(reason, 300)}", "ban"))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def unban(self, ctx: commands.Context, user: discord.User, *, reason: str = NO_REASON) -> None:
        """Unban a user by ID or name#tag."""
        try:
            await ctx.guild.unban(user, reason=self._audit_reason(ctx, reason))
        except discord.NotFound:
            await ctx.send(embed=embeds.error(f"**{user}** is not banned."))
            return
        self._modlog(ctx, "Unban", user, reason)
        await ctx.send(embed=embeds.notice(f"Unbanned **{user}**.", "unlock"))

    # ---- timeout
    @commands.command(name="timeout", aliases=["mute"])
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def timeout_cmd(self, ctx: commands.Context, member: discord.Member, duration: str, *, reason: str = NO_REASON) -> None:
        """Timeout a member. Duration like 10m, 2h, 1d (max 28d)."""
        seconds = parse_duration(duration)
        if seconds is None or seconds > MAX_TIMEOUT:
            await ctx.send(embed=embeds.error("Give a duration like `10m`, `2h` or `1d` (max 28 days)."))
            return
        if await self._blocked(ctx, member, "timeout"):
            return
        await member.timeout(timedelta(seconds=seconds), reason=self._audit_reason(ctx, reason))
        await self._dm(member, ctx.guild, f"timed out for {fmt_duration(seconds)}", reason)
        self._modlog(ctx, f"Timeout ({fmt_duration(seconds)})", member, reason)
        await ctx.send(embed=embeds.notice(f"Timed out **{member}** for **{fmt_duration(seconds)}**.", "mute"))

    @commands.command(name="untimeout", aliases=["unmute"])
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def untimeout(self, ctx: commands.Context, member: discord.Member, *, reason: str = NO_REASON) -> None:
        """Remove a member's timeout."""
        if await self._blocked(ctx, member, "untimeout"):
            return
        await member.timeout(None, reason=self._audit_reason(ctx, reason))
        self._modlog(ctx, "Untimeout", member, reason)
        await ctx.send(embed=embeds.notice(f"Removed the timeout from **{member}**.", "volume"))

    # ---- warns
    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def warn(self, ctx: commands.Context, member: discord.Member, *, reason: str = NO_REASON) -> None:
        """Warn a member."""
        if await self._blocked(ctx, member, "warn"):
            return
        await self.bot.db.insert(
            "INSERT INTO warns (guild_id, user_id, moderator_id, reason, created_at) VALUES (?, ?, ?, ?, ?)",
            (ctx.guild.id, member.id, ctx.author.id, reason[:500], time.time()),
        )
        row = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM warns WHERE guild_id=? AND user_id=?", (ctx.guild.id, member.id))
        await self._dm(member, ctx.guild, "warned", reason)
        self._modlog(ctx, "Warn", member, reason)
        self.bot.dispatch("cyrox_warn", ctx.guild, member, row["n"], ctx.author)
        await ctx.send(embed=embeds.success(f"Warned **{member}** (now {row['n']} warning(s)).\nReason: {truncate(reason, 300)}"))

    @commands.command(aliases=["warns"])
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def warnings(self, ctx: commands.Context, member: discord.Member) -> None:
        """List a member's latest warnings."""
        rows = await self.bot.db.fetchall(
            "SELECT id, moderator_id, reason, created_at FROM warns WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 10",
            (ctx.guild.id, member.id),
        )
        if not rows:
            await ctx.send(embed=embeds.make(f"Warnings: {member}", "No warnings."))
            return
        lines = [f"`#{r['id']}` {truncate(r['reason'], 120)}\n by <@{r['moderator_id']}> {discord_ts(r['created_at'])}" for r in rows]
        await ctx.send(embed=embeds.make(f"Warnings: {member}", "\n\n".join(lines)))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def delwarn(self, ctx: commands.Context, warn_id: int) -> None:
        """Delete one warning by its ID."""
        n = await self.bot.db.execute("DELETE FROM warns WHERE id=? AND guild_id=?", (warn_id, ctx.guild.id))
        await ctx.send(embed=embeds.success(f"Deleted warning `#{warn_id}`.") if n else embeds.error("No such warning in this server."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def clearwarns(self, ctx: commands.Context, member: discord.Member) -> None:
        """Delete all of a member's warnings."""
        n = await self.bot.db.execute("DELETE FROM warns WHERE guild_id=? AND user_id=?", (ctx.guild.id, member.id))
        await ctx.send(embed=embeds.notice(f"Cleared {n} warning(s) for **{member}**.", "trash"))

    # ---- channel tools
    @commands.command(aliases=["clear"])
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def purge(self, ctx: commands.Context, amount: int, member: Optional[discord.Member] = None) -> None:
        """Delete 1-500 recent messages, optionally only from one member."""
        amount = clamp(amount, 1, 500)
        check = (lambda m: m.author.id == member.id) if member else None
        deleted = await ctx.channel.purge(limit=amount + 1, check=check)
        count = max(0, len(deleted) - (0 if member else 1))
        await ctx.send(embed=embeds.notice(f"Deleted {count} message(s).", "trash"), delete_after=5)

    @commands.command(aliases=["sm"])
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def slowmode(self, ctx: commands.Context, duration: str = "0") -> None:
        """Set slowmode for this channel (e.g. 5s, 2m; 0 turns it off; max 6h)."""
        seconds = 0 if duration == "0" else parse_duration(duration)
        if seconds is None or seconds > 21600:
            await ctx.send(embed=embeds.error("Use `0` or a duration like `5s`, `2m` (max `6h`)."))
            return
        await ctx.channel.edit(slowmode_delay=seconds, reason=f"Slowmode by {ctx.author}")
        await ctx.send(embed=embeds.success(f"Slowmode is now {fmt_duration(seconds) if seconds else 'off'}."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_roles=True, manage_channels=True)
    async def lock(self, ctx: commands.Context) -> None:
        """Stop @everyone from sending messages in this channel."""
        role = ctx.guild.default_role
        ow = ctx.channel.overwrites_for(role)
        ow.send_messages = False
        await ctx.channel.set_permissions(role, overwrite=ow, reason=f"Lock by {ctx.author}")
        await ctx.send(embed=embeds.notice("Channel locked.", "lock"))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_roles=True, manage_channels=True)
    async def unlock(self, ctx: commands.Context) -> None:
        """Let @everyone send messages in this channel again."""
        role = ctx.guild.default_role
        ow = ctx.channel.overwrites_for(role)
        ow.send_messages = None
        await ctx.channel.set_permissions(role, overwrite=ow, reason=f"Unlock by {ctx.author}")
        await ctx.send(embed=embeds.notice("Channel unlocked.", "unlock"))

    @commands.command(aliases=["nickname"])
    @commands.guild_only()
    @commands.has_permissions(manage_nicknames=True)
    @commands.bot_has_permissions(manage_nicknames=True)
    async def nick(self, ctx: commands.Context, member: discord.Member, *, nickname: Optional[str] = None) -> None:
        """Change a member's nickname (leave empty to reset)."""
        if member.id != ctx.author.id and await self._blocked(ctx, member, "rename"):
            return
        await member.edit(nick=nickname[:32] if nickname else None, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Nickname updated for **{member.name}**."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def addrole(self, ctx: commands.Context, member: discord.Member, *, role: discord.Role) -> None:
        """Give a role to a member."""
        problem = role_assignable(ctx.guild, role)
        if problem is None and ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role:
            problem = "That role is higher than or equal to your top role."
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        await member.add_roles(role, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Gave {role.mention} to **{member.name}**."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def removerole(self, ctx: commands.Context, member: discord.Member, *, role: discord.Role) -> None:
        """Take a role from a member."""
        problem = role_assignable(ctx.guild, role)
        if problem is None and ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role:
            problem = "That role is higher than or equal to your top role."
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        await member.remove_roles(role, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Removed {role.mention} from **{member.name}**."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Moderation(bot))
