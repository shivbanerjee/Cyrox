from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

import discord
from discord.ext import commands

from ..emoji import e
from .. import embeds
from ..checks import guild_owner_only, is_dangerous_role
from ..utils import clamp

DEFAULTS = {"enabled": False, "limit": 3, "window": 60, "punishment": "strip"}
PUNISHMENTS = ("strip", "kick", "ban")

ACTIONS = {
    discord.AuditLogAction.channel_delete: "channel_delete",
    discord.AuditLogAction.role_delete: "role_delete",
    discord.AuditLogAction.ban: "member_ban",
    discord.AuditLogAction.kick: "member_kick",
    discord.AuditLogAction.bot_add: "bot_add",
}


class Security(commands.Cog):
    """Anti-nuke: punishes accounts that mass-delete channels/roles or mass ban/kick, and rogue bot adds."""

    category = "security"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._hits: Dict[Tuple[int, int], Deque[float]] = defaultdict(deque)

    async def _cfg(self, guild_id: int) -> dict:
        return await self.bot.db.get_config(guild_id, "antinuke", DEFAULTS)

    async def _immune(self, guild: discord.Guild, user_id: int) -> bool:
        if user_id in (guild.owner_id, self.bot.user.id) or user_id in (self.bot.owner_ids or ()):
            return True
        row = await self.bot.db.fetchone("SELECT 1 FROM antinuke_whitelist WHERE guild_id=? AND user_id=?", (guild.id, user_id))
        return row is not None

    async def _punish(self, guild: discord.Guild, user_id: int, mode: str, reason: str) -> None:
        member = guild.get_member(user_id)
        try:
            if mode == "ban":
                await guild.ban(discord.Object(id=user_id), reason=reason)
            elif mode == "kick" and member is not None:
                await member.kick(reason=reason)
            elif member is not None:  # strip: remove every role that carries dangerous permissions
                roles = [r for r in member.roles if not r.is_default() and not r.managed
                         and r < guild.me.top_role and is_dangerous_role(r)]
                if roles:
                    await member.remove_roles(*roles, reason=reason)
        except discord.HTTPException:
            reason += " (punishment failed: check my role position and permissions)"
        self.bot.dispatch("cyrox_modlog", guild, f"Anti-nuke ({mode})", member or discord.Object(id=user_id), guild.me, reason)

    @commands.Cog.listener()
    async def on_audit_log_entry_create(self, entry: discord.AuditLogEntry) -> None:
        action = ACTIONS.get(entry.action)
        if action is None or entry.guild is None:
            return
        guild = entry.guild
        cfg = await self._cfg(guild.id)
        if not cfg["enabled"]:
            return
        executor = getattr(entry, "user_id", None) or (entry.user.id if entry.user else None)
        if executor is None or await self._immune(guild, executor):
            return

        if action == "bot_add":
            target_id = getattr(entry.target, "id", None)
            if target_id:
                try:
                    await guild.kick(discord.Object(id=target_id), reason="Anti-nuke: bot added by a non-whitelisted user")
                except discord.HTTPException:
                    pass
            await self._punish(guild, executor, cfg["punishment"], "Anti-nuke: added a bot without being whitelisted")
            return

        now = time.monotonic()
        hits = self._hits[(guild.id, executor)]
        hits.append(now)
        while hits and now - hits[0] > cfg["window"]:
            hits.popleft()
        if len(hits) >= cfg["limit"]:
            hits.clear()
            await self._punish(guild, executor, cfg["punishment"],
                               f"Anti-nuke: {cfg['limit']}+ {action} actions within {cfg['window']}s")

    # ---- commands (server owner only)
    @commands.group(name="antinuke", aliases=["an"], invoke_without_command=True)
    @commands.guild_only()
    @guild_owner_only()
    async def antinuke(self, ctx: commands.Context) -> None:
        """Show the anti-nuke settings."""
        cfg = await self._cfg(ctx.guild.id)
        rows = await self.bot.db.fetchall("SELECT user_id FROM antinuke_whitelist WHERE guild_id=?", (ctx.guild.id,))
        await ctx.send(embed=embeds.make(f"{e('gear_spin')} Anti-nuke", fields=[
            ("Status", "🟢 On" if cfg["enabled"] else "🔴 Off", True),
            ("Trigger", f"{cfg['limit']} actions / {cfg['window']}s", True),
            ("Punishment", cfg["punishment"], True),
            ("Whitelisted", str(len(rows)), True),
        ]))

    @antinuke.command(name="enable")
    @commands.guild_only()
    @guild_owner_only()
    @commands.bot_has_permissions(view_audit_log=True)
    async def an_enable(self, ctx: commands.Context) -> None:
        """Turn anti-nuke on (needs my View Audit Log permission)."""
        await self.bot.db.update_config(ctx.guild.id, "antinuke", DEFAULTS, enabled=True)
        await ctx.send(embed=embeds.success("Anti-nuke is on. Keep my role above the roles I should be able to strip."))

    @antinuke.command(name="disable")
    @commands.guild_only()
    @guild_owner_only()
    async def an_disable(self, ctx: commands.Context) -> None:
        """Turn anti-nuke off."""
        await self.bot.db.update_config(ctx.guild.id, "antinuke", DEFAULTS, enabled=False)
        await ctx.send(embed=embeds.success("Anti-nuke is off."))

    @antinuke.command(name="limit")
    @commands.guild_only()
    @guild_owner_only()
    async def an_limit(self, ctx: commands.Context, count: int) -> None:
        """Actions allowed inside the window before punishing (1-20)."""
        count = clamp(count, 1, 20)
        await self.bot.db.update_config(ctx.guild.id, "antinuke", DEFAULTS, limit=count)
        await ctx.send(embed=embeds.success(f"Limit set to {count}."))

    @antinuke.command(name="window")
    @commands.guild_only()
    @guild_owner_only()
    async def an_window(self, ctx: commands.Context, seconds: int) -> None:
        """Length of the counting window in seconds (10-600)."""
        seconds = clamp(seconds, 10, 600)
        await self.bot.db.update_config(ctx.guild.id, "antinuke", DEFAULTS, window=seconds)
        await ctx.send(embed=embeds.success(f"Window set to {seconds}s."))

    @antinuke.command(name="punishment")
    @commands.guild_only()
    @guild_owner_only()
    async def an_punishment(self, ctx: commands.Context, mode: str) -> None:
        """strip (remove dangerous roles), kick or ban."""
        mode = mode.lower()
        if mode not in PUNISHMENTS:
            await ctx.send(embed=embeds.error("Choose one of: " + ", ".join(f"`{m}`" for m in PUNISHMENTS)))
            return
        await self.bot.db.update_config(ctx.guild.id, "antinuke", DEFAULTS, punishment=mode)
        await ctx.send(embed=embeds.success(f"Punishment set to `{mode}`."))

    @antinuke.group(name="whitelist", aliases=["wl"], invoke_without_command=True)
    @commands.guild_only()
    @guild_owner_only()
    async def an_whitelist(self, ctx: commands.Context) -> None:
        """List whitelisted users (they are never punished)."""
        rows = await self.bot.db.fetchall("SELECT user_id FROM antinuke_whitelist WHERE guild_id=?", (ctx.guild.id,))
        text = "\n".join(f"<@{r['user_id']}> (`{r['user_id']}`)" for r in rows) or "Nobody."
        await ctx.send(embed=embeds.make("Anti-nuke whitelist", text))

    @an_whitelist.command(name="add")
    @commands.guild_only()
    @guild_owner_only()
    async def an_wl_add(self, ctx: commands.Context, user: discord.User) -> None:
        """Whitelist a user."""
        await self.bot.db.execute("INSERT OR IGNORE INTO antinuke_whitelist (guild_id, user_id) VALUES (?, ?)", (ctx.guild.id, user.id))
        await ctx.send(embed=embeds.notice(f"Whitelisted **{user}**.", "plus"))

    @an_whitelist.command(name="remove")
    @commands.guild_only()
    @guild_owner_only()
    async def an_wl_remove(self, ctx: commands.Context, user: discord.User) -> None:
        """Remove a user from the whitelist."""
        await self.bot.db.execute("DELETE FROM antinuke_whitelist WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await ctx.send(embed=embeds.notice(f"Removed **{user}** from the whitelist.", "minus"))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Security(bot))
