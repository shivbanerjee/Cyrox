from __future__ import annotations

import random
import time
from typing import Optional

import discord
from discord.ext import commands

from ..emoji import e
from .. import embeds
from ..checks import is_dangerous_role, role_assignable
from ..utils import level_from_xp, progress_bar

DEFAULTS = {"enabled": True, "channel": None}
COOLDOWN_SECONDS = 60
manage_guild = commands.has_permissions(manage_guild=True)


class Leveling(commands.Cog):
    category = "leveling"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _give_rewards(self, member: discord.Member, level: int) -> None:
        rows = await self.bot.db.fetchall("SELECT role_id FROM level_roles WHERE guild_id=? AND level<=?", (member.guild.id, level))
        roles = []
        for r in rows:
            role = member.guild.get_role(r["role_id"])
            if role is not None and role not in member.roles and role_assignable(member.guild, role) is None:
                roles.append(role)
        if roles:
            try:
                await member.add_roles(*roles, reason=f"Cyrox level {level} reward")
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or not isinstance(message.author, discord.Member):
            return
        cfg = await self.bot.db.get_config(message.guild.id, "leveling", DEFAULTS)
        if not cfg["enabled"]:
            return
        now = time.time()
        row = await self.bot.db.fetchone("SELECT xp, last_msg FROM xp WHERE guild_id=? AND user_id=?", (message.guild.id, message.author.id))
        if row is not None and now - row["last_msg"] < COOLDOWN_SECONDS:
            return
        old_xp = row["xp"] if row else 0
        new_xp = old_xp + random.randint(15, 25)
        old_level, new_level = level_from_xp(old_xp)[0], level_from_xp(new_xp)[0]
        await self.bot.db.execute(
            "INSERT INTO xp (guild_id, user_id, xp, level, last_msg) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET xp=excluded.xp, level=excluded.level, last_msg=excluded.last_msg",
            (message.guild.id, message.author.id, new_xp, new_level, now),
        )
        if new_level > old_level:
            await self._give_rewards(message.author, new_level)
            channel = message.guild.get_channel(cfg["channel"] or 0) or message.channel
            if channel.permissions_for(message.guild.me).send_messages:
                try:
                    await channel.send(embed=embeds.make("Level up!", f"{message.author.mention} reached **level {new_level}** 🎉"))
                except discord.HTTPException:
                    pass

    @commands.command(aliases=["level", "xp"])
    @commands.guild_only()
    async def rank(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show a member's level and XP."""
        member = member or ctx.author
        row = await self.bot.db.fetchone("SELECT xp FROM xp WHERE guild_id=? AND user_id=?", (ctx.guild.id, member.id))
        total = row["xp"] if row else 0
        level, progress, needed = level_from_xp(total)
        pos = await self.bot.db.fetchone("SELECT COUNT(*) + 1 AS pos FROM xp WHERE guild_id=? AND xp>?", (ctx.guild.id, total))
        await ctx.send(embed=embeds.make(str(member), thumbnail=member.display_avatar.url, fields=[
            ("Level", str(level), True), ("Rank", f"#{pos['pos']}", True), ("Total XP", str(total), True),
            ("Progress", f"{progress}/{needed} XP\n{progress_bar(progress / needed)}", False)]))

    @commands.command(aliases=["lb", "top"])
    @commands.guild_only()
    async def leaderboard(self, ctx: commands.Context) -> None:
        """Show the top 10 members by XP."""
        rows = await self.bot.db.fetchall("SELECT user_id, xp FROM xp WHERE guild_id=? ORDER BY xp DESC LIMIT 10", (ctx.guild.id,))
        if not rows:
            await ctx.send(embed=embeds.make("Leaderboard", "Nobody has XP yet."))
            return
        lines = [f"**{i}.** <@{r['user_id']}> • level {level_from_xp(r['xp'])[0]} • {r['xp']} XP" for i, r in enumerate(rows, 1)]
        await ctx.send(embed=embeds.make("Leaderboard", "\n".join(lines)))

    @commands.group(name="levels", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def levels(self, ctx: commands.Context) -> None:
        """Show leveling settings."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "leveling", DEFAULTS)
        await ctx.send(embed=embeds.make(f"{e('gear_spin')} Leveling", fields=[
            ("Status", "🟢 On" if cfg["enabled"] else "🔴 Off", True),
            ("Announce in", f"<#{cfg['channel']}>" if cfg["channel"] else "the channel of the message", True)]))

    @levels.command(name="enable")
    @commands.guild_only()
    @manage_guild
    async def levels_enable(self, ctx: commands.Context) -> None:
        """Turn leveling on."""
        await self.bot.db.update_config(ctx.guild.id, "leveling", DEFAULTS, enabled=True)
        await ctx.send(embed=embeds.success("Leveling is on."))

    @levels.command(name="disable")
    @commands.guild_only()
    @manage_guild
    async def levels_disable(self, ctx: commands.Context) -> None:
        """Turn leveling off."""
        await self.bot.db.update_config(ctx.guild.id, "leveling", DEFAULTS, enabled=False)
        await ctx.send(embed=embeds.success("Leveling is off."))

    @levels.command(name="channel")
    @commands.guild_only()
    @manage_guild
    async def levels_channel(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        """Send level-up messages to a channel (leave empty to reset)."""
        await self.bot.db.update_config(ctx.guild.id, "leveling", DEFAULTS, channel=channel.id if channel else None)
        await ctx.send(embed=embeds.success(f"Level-up messages go to {channel.mention}." if channel else "Level-up messages go to the channel of the message."))

    @levels.command(name="reset")
    @commands.guild_only()
    @manage_guild
    async def levels_reset(self, ctx: commands.Context, member: discord.Member) -> None:
        """Reset one member's XP."""
        await self.bot.db.execute("DELETE FROM xp WHERE guild_id=? AND user_id=?", (ctx.guild.id, member.id))
        await ctx.send(embed=embeds.success(f"Reset XP for **{member}**."))

    @levels.group(name="reward", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def levels_reward(self, ctx: commands.Context) -> None:
        """List role rewards."""
        rows = await self.bot.db.fetchall("SELECT level, role_id FROM level_roles WHERE guild_id=? ORDER BY level", (ctx.guild.id,))
        await ctx.send(embed=embeds.make("Level rewards", "\n".join(f"Level **{r['level']}** → <@&{r['role_id']}>" for r in rows) or "None."))

    @levels_reward.command(name="add")
    @commands.guild_only()
    @manage_guild
    async def reward_add(self, ctx: commands.Context, level: int, role: discord.Role) -> None:
        """Give a role at a level."""
        problem = role_assignable(ctx.guild, role)
        if problem is None and is_dangerous_role(role):
            problem = "That role has dangerous permissions. Pick a safer role."
        if problem or not 1 <= level <= 500:
            await ctx.send(embed=embeds.error(problem or "Level must be between 1 and 500."))
            return
        await self.bot.db.execute(
            "INSERT INTO level_roles (guild_id, level, role_id) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, level) DO UPDATE SET role_id=excluded.role_id", (ctx.guild.id, level, role.id))
        await ctx.send(embed=embeds.success(f"Level **{level}** now gives {role.mention}."))

    @levels_reward.command(name="remove")
    @commands.guild_only()
    @manage_guild
    async def reward_remove(self, ctx: commands.Context, level: int) -> None:
        """Remove the reward at a level."""
        n = await self.bot.db.execute("DELETE FROM level_roles WHERE guild_id=? AND level=?", (ctx.guild.id, level))
        await ctx.send(embed=embeds.success("Reward removed.") if n else embeds.error("No reward at that level."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Leveling(bot))
