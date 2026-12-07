from __future__ import annotations

from typing import Optional

import discord
from discord.ext import commands


class CyroxCheckFailure(commands.CheckFailure):
    """A check failure with a message that is safe to show to the user."""


class SilentCheckFailure(commands.CheckFailure):
    """Blocks a command without sending any reply (used for disabled commands)."""


def guild_owner_only():
    async def predicate(ctx: commands.Context) -> bool:
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if ctx.author.id == ctx.guild.owner_id or await ctx.bot.is_owner(ctx.author):
            return True
        raise CyroxCheckFailure("Only the server owner can use this command.")

    return commands.check(predicate)


def hierarchy_problem(ctx: commands.Context, target: discord.Member, verb: str) -> Optional[str]:
    """Returns a user-facing reason if `verb`-ing `target` is not allowed, else None."""
    guild = ctx.guild
    if target.id == ctx.author.id:
        return f"You can't {verb} yourself."
    if target.id == guild.me.id:
        return f"I can't {verb} myself."
    if target.id == guild.owner_id:
        return f"I can't {verb} the server owner."
    if ctx.author.id != guild.owner_id and target.top_role >= ctx.author.top_role:
        return f"You can't {verb} someone whose top role is equal to or higher than yours."
    if target.top_role >= guild.me.top_role:
        return f"I can't {verb} someone whose top role is equal to or higher than mine."
    return None


def is_dangerous_role(role: discord.Role) -> bool:
    p = role.permissions
    return bool(
        p.administrator or p.manage_guild or p.manage_roles or p.manage_channels or p.ban_members
        or p.kick_members or p.manage_webhooks or p.moderate_members or p.mention_everyone
    )


def role_assignable(guild: discord.Guild, role: discord.Role) -> Optional[str]:
    """Reason a role can't be handed out by the bot, or None if it can."""
    if role.is_default() or role.managed:
        return "That role can't be assigned (default or integration role)."
    if role >= guild.me.top_role:
        return "That role is higher than or equal to my top role."
    return None
