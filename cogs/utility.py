from __future__ import annotations

import platform
from typing import Optional

import discord
from discord.ext import commands

from ..emoji import e
from .. import embeds
from ..utils import discord_ts, fmt_duration


class Utility(commands.Cog):
    category = "utility"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.command(aliases=["latency"])
    async def ping(self, ctx: commands.Context) -> None:
        """Show the bot's websocket latency."""
        await ctx.send(embed=embeds.make(f"{e('online_blink')} Pong!", f"Websocket latency: **{round(self.bot.latency * 1000)} ms**"))

    @commands.command()
    async def uptime(self, ctx: commands.Context) -> None:
        """Show how long the bot has been online."""
        seconds = int((discord.utils.utcnow() - self.bot.start_time).total_seconds())
        await ctx.send(embed=embeds.make(f"{e('online')} Uptime", f"Online for **{fmt_duration(seconds)}**"))

    @commands.command(aliases=["av"])
    @commands.guild_only()
    async def avatar(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show a member's avatar."""
        member = member or ctx.author
        await ctx.send(embed=embeds.make(f"{member.display_name}'s avatar", image=member.display_avatar.url))

    @commands.command(aliases=["ui", "whois"])
    @commands.guild_only()
    async def userinfo(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show information about a member."""
        member = member or ctx.author
        roles = [r.mention for r in reversed(member.roles) if not r.is_default()]
        fields = [
            ("ID", f"`{member.id}`", True),
            ("Created", discord_ts(member.created_at), True),
            ("Joined", discord_ts(member.joined_at) if member.joined_at else "Unknown", True),
            ("Top role", member.top_role.mention if not member.top_role.is_default() else "None", True),
            ("Bot", "Yes" if member.bot else "No", True),
            (f"Roles ({len(roles)})", " ".join(roles[:15]) + (" …" if len(roles) > 15 else "") if roles else "None", False),
        ]
        await ctx.send(embed=embeds.make(str(member), thumbnail=member.display_avatar.url, fields=fields))

    @commands.command(aliases=["si", "guildinfo"])
    @commands.guild_only()
    async def serverinfo(self, ctx: commands.Context) -> None:
        """Show information about this server."""
        g = ctx.guild
        fields = [
            ("Owner", f"<@{g.owner_id}>", True),
            ("Members", str(g.member_count), True),
            ("Created", discord_ts(g.created_at), True),
            ("Channels", f"{len(g.text_channels)} text • {len(g.voice_channels)} voice • {len(g.categories)} categories", False),
            ("Roles", str(len(g.roles)), True),
            ("Boosts", f"{g.premium_subscription_count} (tier {g.premium_tier})", True),
            ("ID", f"`{g.id}`", True),
        ]
        await ctx.send(embed=embeds.make(g.name, thumbnail=g.icon.url if g.icon else None, fields=fields))

    @commands.command(aliases=["mc"])
    @commands.guild_only()
    async def membercount(self, ctx: commands.Context) -> None:
        """Show the member count."""
        await ctx.send(embed=embeds.make("Members", f"**{ctx.guild.member_count}** members"))

    @commands.command(aliases=["stats", "about"])
    async def botinfo(self, ctx: commands.Context) -> None:
        """Show information about the bot."""
        uptime = int((discord.utils.utcnow() - self.bot.start_time).total_seconds())
        fields = [
            ("Servers", str(len(self.bot.guilds)), True),
            ("Users", str(sum(g.member_count or 0 for g in self.bot.guilds)), True),
            ("Uptime", fmt_duration(uptime), True),
            ("Python", platform.python_version(), True),
            ("discord.py", discord.__version__, True),
            ("Prefix", f"`{ctx.clean_prefix}`", True),
        ]
        await ctx.send(embed=embeds.make(self.bot.user.name, thumbnail=self.bot.user.display_avatar.url, fields=fields))

    @commands.command()
    async def invite(self, ctx: commands.Context) -> None:
        """Get the invite link for the bot."""
        text = f"[Invite me]({self.bot.invite_url})"
        if self.bot.settings.support_url:
            text += f" • [Support server]({self.bot.settings.support_url})"
        await ctx.send(embed=embeds.notice(text, "link", title="Invite", color=0x2B2D31))

    @commands.command()
    @commands.guild_only()
    async def prefix(self, ctx: commands.Context, new_prefix: Optional[str] = None) -> None:
        """Show the server prefix, or change it (needs Manage Server)."""
        if new_prefix is None:
            await ctx.send(embed=embeds.make("Prefix", f"The prefix here is `{ctx.clean_prefix}`"))
            return
        if not ctx.author.guild_permissions.manage_guild:
            raise commands.MissingPermissions(["manage_guild"])
        if len(new_prefix) > 5:
            await ctx.send(embed=embeds.error("The prefix can be at most 5 characters."))
            return
        await self.bot.db.set_json(ctx.guild.id, "prefix", new_prefix)
        self.bot.prefix_cache[ctx.guild.id] = new_prefix
        await ctx.send(embed=embeds.success(f"Prefix changed to `{new_prefix}`"))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Utility(bot))
