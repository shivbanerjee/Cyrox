from __future__ import annotations

from typing import Dict, Optional

import discord
from discord.ext import commands

from .. import embeds, config
from ..utils import truncate

LOG_TYPES = ("message", "member", "mod", "voice", "server")
manage_guild = commands.has_permissions(manage_guild=True)


class Logs(commands.Cog):
    category = "logging"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def send_log(self, guild: discord.Guild, log_type: str, embed: discord.Embed) -> None:
        row = await self.bot.db.fetchone(
            "SELECT channel_id FROM log_channels WHERE guild_id=? AND type=?", (guild.id, log_type)
        )
        if row is None:
            return
        channel = guild.get_channel(row["channel_id"])
        if not isinstance(channel, discord.TextChannel) or not channel.permissions_for(guild.me).send_messages:
            return
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            pass

    # ---- commands
    @commands.group(name="logs", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def logs_group(self, ctx: commands.Context) -> None:
        """Show the logging setup. Types: message, member, mod, voice, server."""
        rows = await self.bot.db.fetchall("SELECT type, channel_id FROM log_channels WHERE guild_id=?", (ctx.guild.id,))
        mapping = {r["type"]: r["channel_id"] for r in rows}
        lines = [f"`{t}` → " + (f"<#{mapping[t]}>" if t in mapping else "off") for t in LOG_TYPES]
        await ctx.send(embed=embeds.make("Logging", "\n".join(lines)))

    @logs_group.command(name="setup")
    @commands.guild_only()
    @manage_guild
    @commands.bot_has_permissions(manage_channels=True)
    async def logs_setup(self, ctx: commands.Context) -> None:
        """Create a private #cyrox-logs channel and send every log type there."""
        overwrites = {
            ctx.guild.default_role: discord.PermissionOverwrite(view_channel=False),
            ctx.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, embed_links=True),
        }
        channel = await ctx.guild.create_text_channel("cyrox-logs", overwrites=overwrites, reason="Cyrox log setup")
        for t in LOG_TYPES:
            await self.bot.db.execute(
                "INSERT INTO log_channels (guild_id, type, channel_id) VALUES (?, ?, ?) "
                "ON CONFLICT(guild_id, type) DO UPDATE SET channel_id=excluded.channel_id",
                (ctx.guild.id, t, channel.id),
            )
        await ctx.send(embed=embeds.success(f"Logging is on in {channel.mention}. Only admins can see it; adjust its permissions as you like."))

    @logs_group.command(name="set")
    @commands.guild_only()
    @manage_guild
    async def logs_set(self, ctx: commands.Context, log_type: str, channel: discord.TextChannel) -> None:
        """Send one log type to a channel."""
        log_type = log_type.lower()
        if log_type not in LOG_TYPES:
            await ctx.send(embed=embeds.error("Type must be one of: " + ", ".join(f"`{t}`" for t in LOG_TYPES)))
            return
        await self.bot.db.execute(
            "INSERT INTO log_channels (guild_id, type, channel_id) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, type) DO UPDATE SET channel_id=excluded.channel_id",
            (ctx.guild.id, log_type, channel.id),
        )
        await ctx.send(embed=embeds.success(f"`{log_type}` logs go to {channel.mention}."))

    @logs_group.command(name="off")
    @commands.guild_only()
    @manage_guild
    async def logs_off(self, ctx: commands.Context, log_type: str) -> None:
        """Turn one log type off."""
        await self.bot.db.execute("DELETE FROM log_channels WHERE guild_id=? AND type=?", (ctx.guild.id, log_type.lower()))
        await ctx.send(embed=embeds.success(f"`{log_type.lower()}` logs are off."))

    # ---- listeners
    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        e = embeds.make("Message deleted", truncate(message.content or "*no text*", 1000), color=config.COLOR_ERR, timestamp=True,
                        fields=[("Author", f"{message.author.mention} (`{message.author.id}`)", True),
                                ("Channel", message.channel.mention, True)])
        await self.send_log(message.guild, "message", e)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.guild is None or after.author.bot or before.content == after.content:
            return
        e = embeds.make("Message edited", color=config.COLOR_WARN, timestamp=True, fields=[
            ("Before", truncate(before.content or "*empty*", 1000), False),
            ("After", truncate(after.content or "*empty*", 1000), False),
            ("Author", after.author.mention, True),
            ("Jump", f"[Open message]({after.jump_url})", True)])
        await self.send_log(after.guild, "message", e)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        e = embeds.make("Member joined", f"{member.mention} (`{member.id}`)", color=config.COLOR_OK, timestamp=True,
                        thumbnail=member.display_avatar.url,
                        fields=[("Account created", discord.utils.format_dt(member.created_at, "R"), True)])
        await self.send_log(member.guild, "member", e)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        e = embeds.make("Member left", f"{member} (`{member.id}`)", color=config.COLOR_ERR, timestamp=True,
                        thumbnail=member.display_avatar.url)
        await self.send_log(member.guild, "member", e)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState) -> None:
        if before.channel == after.channel:
            return
        if before.channel is None:
            text = f"{member.mention} joined **{after.channel.name}**"
        elif after.channel is None:
            text = f"{member.mention} left **{before.channel.name}**"
        else:
            text = f"{member.mention} moved **{before.channel.name}** → **{after.channel.name}**"
        await self.send_log(member.guild, "voice", embeds.make("Voice", text, timestamp=True))

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel) -> None:
        await self.send_log(channel.guild, "server", embeds.make("Channel created", f"{channel.mention} (`{channel.name}`)", color=config.COLOR_OK, timestamp=True))

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        await self.send_log(channel.guild, "server", embeds.make("Channel deleted", f"`{channel.name}`", color=config.COLOR_ERR, timestamp=True))

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role) -> None:
        await self.send_log(role.guild, "server", embeds.make("Role created", f"{role.mention} (`{role.name}`)", color=config.COLOR_OK, timestamp=True))

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        await self.send_log(role.guild, "server", embeds.make("Role deleted", f"`{role.name}`", color=config.COLOR_ERR, timestamp=True))

    @commands.Cog.listener()
    async def on_cyrox_modlog(self, guild: discord.Guild, action: str, target, moderator, reason: Optional[str]) -> None:
        mention = getattr(target, "mention", f"<@{getattr(target, 'id', 0)}>")
        mod = getattr(moderator, "mention", "Unknown")
        e = embeds.make(f"Moderation: {action}", color=config.COLOR_WARN, timestamp=True, fields=[
            ("Target", f"{mention} (`{getattr(target, 'id', '?')}`)", True),
            ("Moderator", mod, True),
            ("Reason", truncate(reason or "No reason provided", 900), False)])
        await self.send_log(guild, "mod", e)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Logs(bot))
