from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Deque, Dict, Optional, Tuple, Union

import discord
from discord.ext import commands

from ..emoji import e
from .. import embeds
from ..utils import clamp

DEFAULTS = {
    "antilink": False, "antiinvite": False, "antispam": False, "antimention": False, "anticaps": False,
    "badwords": [], "action": "delete", "spam_count": 5, "spam_seconds": 6, "mention_limit": 5,
    "ignored_channels": [], "ignored_roles": [],
}
RULES = ("antilink", "antiinvite", "antispam", "antimention", "anticaps")
ACTIONS = ("delete", "warn", "timeout")
INVITE_RE = re.compile(r"(?:discord\.gg|discord(?:app)?\.com/invite)/[\w-]+", re.I)
LINK_RE = re.compile(r"https?://\S+", re.I)
manage_guild = commands.has_permissions(manage_guild=True)


def caps_ratio(text: str) -> Tuple[int, float]:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0, 0.0
    return len(letters), sum(c.isupper() for c in letters) / len(letters)


class Automod(commands.Cog):
    category = "automod"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._msgs: Dict[Tuple[int, int], Deque[float]] = defaultdict(deque)

    def _violation(self, message: discord.Message, cfg: dict) -> Optional[str]:
        text = message.content or ""
        if cfg["antiinvite"] and INVITE_RE.search(text):
            return "Invite links are not allowed"
        if cfg["antilink"] and LINK_RE.search(text):
            return "Links are not allowed"
        for word in cfg["badwords"]:
            if re.search(r"\b" + re.escape(word) + r"\b", text, re.I):
                return "Blocked word"
        if cfg["antimention"] and len(message.mentions) + len(message.role_mentions) > cfg["mention_limit"]:
            return "Too many mentions"
        if cfg["anticaps"]:
            letters, ratio = caps_ratio(text)
            if letters >= 10 and ratio > 0.7:
                return "Too many capital letters"
        if cfg["antispam"]:
            now = time.monotonic()
            dq = self._msgs[(message.guild.id, message.author.id)]
            dq.append(now)
            while dq and now - dq[0] > cfg["spam_seconds"]:
                dq.popleft()
            if len(dq) >= cfg["spam_count"]:
                dq.clear()
                return "Spam"
        return None

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or not isinstance(message.author, discord.Member):
            return
        cfg = await self.bot.db.get_config(message.guild.id, "automod", DEFAULTS)
        if not (any(cfg[r] for r in RULES) or cfg["badwords"]):
            return
        perms = message.author.guild_permissions
        if perms.administrator or perms.manage_messages:
            return
        if message.channel.id in cfg["ignored_channels"] or any(r.id in cfg["ignored_roles"] for r in message.author.roles):
            return
        reason = self._violation(message, cfg)
        if reason is None:
            return
        try:
            await message.delete()
        except (discord.NotFound, discord.Forbidden):
            pass
        notice = reason
        if cfg["action"] == "warn":
            await self.bot.db.insert(
                "INSERT INTO warns (guild_id, user_id, moderator_id, reason, created_at) VALUES (?, ?, ?, ?, ?)",
                (message.guild.id, message.author.id, self.bot.user.id, f"Automod: {reason}", time.time()),
            )
            notice += " (warning added)"
            count = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM warns WHERE guild_id=? AND user_id=?", (message.guild.id, message.author.id))
            self.bot.dispatch("cyrox_warn", message.guild, message.author, count["n"], message.guild.me)
        elif cfg["action"] == "timeout":
            try:
                await message.author.timeout(timedelta(minutes=5), reason=f"Automod: {reason}")
                notice += " (timed out for 5m)"
            except discord.HTTPException:
                pass
        self.bot.dispatch("cyrox_modlog", message.guild, f"Automod ({cfg['action']})", message.author, message.guild.me, reason)
        try:
            await message.channel.send(embed=embeds.notice(f"{message.author.mention}: {notice}", "warning_blink", color=0xFEE75C), delete_after=6)
        except discord.HTTPException:
            pass

    # ---- commands
    @commands.group(name="automod", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def automod(self, ctx: commands.Context) -> None:
        """Show the automod settings."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "automod", DEFAULTS)
        lines = [f"{'🟢' if cfg[r] else '🔴'} `{r}`" for r in RULES]
        lines.append(f"🔤 `badwords`: {len(cfg['badwords'])} word(s)")
        await ctx.send(embed=embeds.make(f"{e('gear_spin')} Automod", "\n".join(lines), fields=[
            ("Action", cfg["action"], True), ("Ignored", f"{len(cfg['ignored_channels'])} channel(s), {len(cfg['ignored_roles'])} role(s)", True)]))

    @automod.command(name="enable")
    @commands.guild_only()
    @manage_guild
    async def am_enable(self, ctx: commands.Context, rule: str) -> None:
        """Enable a rule: antilink, antiinvite, antispam, antimention, anticaps."""
        await self._toggle(ctx, rule, True)

    @automod.command(name="disable")
    @commands.guild_only()
    @manage_guild
    async def am_disable(self, ctx: commands.Context, rule: str) -> None:
        """Disable a rule."""
        await self._toggle(ctx, rule, False)

    async def _toggle(self, ctx: commands.Context, rule: str, value: bool) -> None:
        rule = rule.lower()
        if rule not in RULES:
            await ctx.send(embed=embeds.error("Rule must be one of: " + ", ".join(f"`{r}`" for r in RULES)))
            return
        await self.bot.db.update_config(ctx.guild.id, "automod", DEFAULTS, **{rule: value})
        await ctx.send(embed=embeds.success(f"`{rule}` is now {'on' if value else 'off'}."))

    @automod.command(name="action")
    @commands.guild_only()
    @manage_guild
    async def am_action(self, ctx: commands.Context, action: str) -> None:
        """What to do on top of deleting: delete, warn or timeout (5 minutes)."""
        action = action.lower()
        if action not in ACTIONS:
            await ctx.send(embed=embeds.error("Action must be one of: " + ", ".join(f"`{a}`" for a in ACTIONS)))
            return
        await self.bot.db.update_config(ctx.guild.id, "automod", DEFAULTS, action=action)
        await ctx.send(embed=embeds.success(f"Action set to `{action}`."))

    @automod.command(name="mentions")
    @commands.guild_only()
    @manage_guild
    async def am_mentions(self, ctx: commands.Context, limit: int) -> None:
        """Max mentions per message before antimention triggers (2-30)."""
        limit = clamp(limit, 2, 30)
        await self.bot.db.update_config(ctx.guild.id, "automod", DEFAULTS, mention_limit=limit)
        await ctx.send(embed=embeds.success(f"Mention limit set to {limit}."))

    @automod.command(name="ignore")
    @commands.guild_only()
    @manage_guild
    async def am_ignore(self, ctx: commands.Context, target: Union[discord.TextChannel, discord.Role]) -> None:
        """Toggle a channel or role that automod ignores."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "automod", DEFAULTS)
        key = "ignored_channels" if isinstance(target, discord.TextChannel) else "ignored_roles"
        ids = set(cfg[key])
        added = target.id not in ids
        ids.symmetric_difference_update({target.id})
        await self.bot.db.update_config(ctx.guild.id, "automod", DEFAULTS, **{key: sorted(ids)})
        await ctx.send(embed=embeds.success(f"{target.mention} is {'now ignored' if added else 'no longer ignored'}."))

    @automod.group(name="badword", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def am_badword(self, ctx: commands.Context) -> None:
        """List blocked words."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "automod", DEFAULTS)
        await ctx.send(embed=embeds.make("Blocked words", ", ".join(f"||{w}||" for w in cfg["badwords"]) or "None."), delete_after=30)

    @am_badword.command(name="add")
    @commands.guild_only()
    @manage_guild
    async def am_bw_add(self, ctx: commands.Context, *, word: str) -> None:
        """Block a word."""
        word = word.strip().lower()[:40]
        cfg = await self.bot.db.get_config(ctx.guild.id, "automod", DEFAULTS)
        if len(cfg["badwords"]) >= 100:
            await ctx.send(embed=embeds.error("The list is full (100 words)."))
            return
        words = sorted(set(cfg["badwords"]) | {word})
        await self.bot.db.update_config(ctx.guild.id, "automod", DEFAULTS, badwords=words)
        await ctx.send(embed=embeds.success("Word added."), delete_after=5)
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass

    @am_badword.command(name="remove")
    @commands.guild_only()
    @manage_guild
    async def am_bw_remove(self, ctx: commands.Context, *, word: str) -> None:
        """Unblock a word."""
        word = word.strip().lower()
        cfg = await self.bot.db.get_config(ctx.guild.id, "automod", DEFAULTS)
        await self.bot.db.update_config(ctx.guild.id, "automod", DEFAULTS, badwords=[w for w in cfg["badwords"] if w != word])
        await ctx.send(embed=embeds.success("Word removed."), delete_after=5)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Automod(bot))
