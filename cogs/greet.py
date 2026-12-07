from __future__ import annotations

from typing import Optional

import discord
from discord.ext import commands

from .. import embeds, config
from ..checks import role_assignable, is_dangerous_role
from ..utils import render_template, truncate

DEFAULTS = {
    "welcome_channel": None, "welcome_message": "Welcome {user} to **{server}**! You are member #{count}.",
    "farewell_channel": None, "farewell_message": "**{username}** has left **{server}**.",
    "autorole": None,
}
PLACEHOLDERS = "{user} {username} {server} {count}"
manage_guild = commands.has_permissions(manage_guild=True)


def values_for(member: discord.Member) -> dict:
    return {"user": member.mention, "username": member.name, "server": member.guild.name, "count": str(member.guild.member_count)}


class Greet(commands.Cog):
    category = "greet"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _post(self, member: discord.Member, kind: str) -> None:
        cfg = await self.bot.db.get_config(member.guild.id, "greet", DEFAULTS)
        channel = member.guild.get_channel(cfg[f"{kind}_channel"] or 0)
        if not isinstance(channel, discord.TextChannel) or not channel.permissions_for(member.guild.me).send_messages:
            return
        text = render_template(cfg[f"{kind}_message"], values_for(member))
        title = "Welcome!" if kind == "welcome" else "Goodbye"
        try:
            await channel.send(embed=embeds.make(title, text, thumbnail=member.display_avatar.url))
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        await self._post(member, "welcome")
        cfg = await self.bot.db.get_config(member.guild.id, "greet", DEFAULTS)
        role = member.guild.get_role(cfg["autorole"] or 0)
        if role is not None and role_assignable(member.guild, role) is None and not is_dangerous_role(role):
            try:
                await member.add_roles(role, reason="Cyrox autorole")
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        await self._post(member, "farewell")

    # ---- shared command bodies
    async def _set_channel(self, ctx: commands.Context, kind: str, channel: discord.TextChannel) -> None:
        await self.bot.db.update_config(ctx.guild.id, "greet", DEFAULTS, **{f"{kind}_channel": channel.id})
        await ctx.send(embed=embeds.success(f"{kind.title()} messages go to {channel.mention}."))

    async def _set_message(self, ctx: commands.Context, kind: str, text: str) -> None:
        await self.bot.db.update_config(ctx.guild.id, "greet", DEFAULTS, **{f"{kind}_message": truncate(text, 1500)})
        await ctx.send(embed=embeds.success(f"{kind.title()} message saved. Placeholders: `{PLACEHOLDERS}`"))

    async def _off(self, ctx: commands.Context, kind: str) -> None:
        await self.bot.db.update_config(ctx.guild.id, "greet", DEFAULTS, **{f"{kind}_channel": None})
        await ctx.send(embed=embeds.success(f"{kind.title()} messages are off."))

    async def _test(self, ctx: commands.Context, kind: str) -> None:
        cfg = await self.bot.db.get_config(ctx.guild.id, "greet", DEFAULTS)
        text = render_template(cfg[f"{kind}_message"], values_for(ctx.author))
        await ctx.send(embed=embeds.make(f"{kind.title()} preview", text, thumbnail=ctx.author.display_avatar.url))

    # ---- welcome
    @commands.group(name="welcome", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def welcome(self, ctx: commands.Context) -> None:
        """Show welcome settings. Subcommands: channel, message, test, off."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "greet", DEFAULTS)
        ch = f"<#{cfg['welcome_channel']}>" if cfg["welcome_channel"] else "off"
        await ctx.send(embed=embeds.make("Welcome", fields=[("Channel", ch, True), ("Message", cfg["welcome_message"], False), ("Placeholders", f"`{PLACEHOLDERS}`", False)]))

    @welcome.command(name="channel")
    @commands.guild_only()
    @manage_guild
    async def welcome_channel(self, ctx: commands.Context, channel: discord.TextChannel) -> None:
        """Set the welcome channel."""
        await self._set_channel(ctx, "welcome", channel)

    @welcome.command(name="message")
    @commands.guild_only()
    @manage_guild
    async def welcome_message(self, ctx: commands.Context, *, text: str) -> None:
        """Set the welcome message."""
        await self._set_message(ctx, "welcome", text)

    @welcome.command(name="test")
    @commands.guild_only()
    @manage_guild
    async def welcome_test(self, ctx: commands.Context) -> None:
        """Preview the welcome message."""
        await self._test(ctx, "welcome")

    @welcome.command(name="off")
    @commands.guild_only()
    @manage_guild
    async def welcome_off(self, ctx: commands.Context) -> None:
        """Turn welcome messages off."""
        await self._off(ctx, "welcome")

    # ---- farewell
    @commands.group(name="farewell", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def farewell(self, ctx: commands.Context) -> None:
        """Show farewell settings. Subcommands: channel, message, test, off."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "greet", DEFAULTS)
        ch = f"<#{cfg['farewell_channel']}>" if cfg["farewell_channel"] else "off"
        await ctx.send(embed=embeds.make("Farewell", fields=[("Channel", ch, True), ("Message", cfg["farewell_message"], False), ("Placeholders", f"`{PLACEHOLDERS}`", False)]))

    @farewell.command(name="channel")
    @commands.guild_only()
    @manage_guild
    async def farewell_channel(self, ctx: commands.Context, channel: discord.TextChannel) -> None:
        """Set the farewell channel."""
        await self._set_channel(ctx, "farewell", channel)

    @farewell.command(name="message")
    @commands.guild_only()
    @manage_guild
    async def farewell_message(self, ctx: commands.Context, *, text: str) -> None:
        """Set the farewell message."""
        await self._set_message(ctx, "farewell", text)

    @farewell.command(name="test")
    @commands.guild_only()
    @manage_guild
    async def farewell_test(self, ctx: commands.Context) -> None:
        """Preview the farewell message."""
        await self._test(ctx, "farewell")

    @farewell.command(name="off")
    @commands.guild_only()
    @manage_guild
    async def farewell_off(self, ctx: commands.Context) -> None:
        """Turn farewell messages off."""
        await self._off(ctx, "farewell")

    # ---- autorole
    @commands.group(name="autorole", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def autorole(self, ctx: commands.Context) -> None:
        """Show the role given to new members."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "greet", DEFAULTS)
        await ctx.send(embed=embeds.make("Autorole", f"<@&{cfg['autorole']}>" if cfg["autorole"] else "Off."))

    @autorole.command(name="set")
    @commands.guild_only()
    @manage_guild
    @commands.bot_has_permissions(manage_roles=True)
    async def autorole_set(self, ctx: commands.Context, role: discord.Role) -> None:
        """Give this role to every new member (roles with dangerous permissions are refused)."""
        problem = role_assignable(ctx.guild, role)
        if problem is None and is_dangerous_role(role):
            problem = "That role has dangerous permissions (admin/manage/ban/kick). Pick a safer role."
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        await self.bot.db.update_config(ctx.guild.id, "greet", DEFAULTS, autorole=role.id)
        await ctx.send(embed=embeds.success(f"New members will get {role.mention}."))

    @autorole.command(name="off")
    @commands.guild_only()
    @manage_guild
    async def autorole_off(self, ctx: commands.Context) -> None:
        """Stop giving a role to new members."""
        await self.bot.db.update_config(ctx.guild.id, "greet", DEFAULTS, autorole=None)
        await ctx.send(embed=embeds.success("Autorole is off."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Greet(bot))
