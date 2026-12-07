from __future__ import annotations

from typing import Optional

import discord
from discord.ext import commands

from .. import embeds, config
from ..utils import truncate

manage_guild = commands.has_permissions(manage_guild=True)
DEFAULTS = {"channel": None}


async def _channel(bot: commands.Bot, guild: discord.Guild, key: str) -> Optional[discord.TextChannel]:
    cfg = await bot.db.get_config(guild.id, key, DEFAULTS)
    ch = guild.get_channel(cfg["channel"] or 0)
    return ch if isinstance(ch, discord.TextChannel) and ch.permissions_for(guild.me).send_messages else None


class Suggestions(commands.Cog):
    category = "suggestions"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.command()
    @commands.guild_only()
    @commands.cooldown(1, 60, commands.BucketType.user)
    async def suggest(self, ctx: commands.Context, *, suggestion: str) -> None:
        """Submit a suggestion to the suggestions channel."""
        channel = await _channel(self.bot, ctx.guild, "suggestions")
        if channel is None:
            await ctx.send(embed=embeds.error("No suggestions channel is set up (or I can't post there)."))
            return
        text = truncate(suggestion, 1500)
        msg = await channel.send(embed=embeds.make("New suggestion", text, thumbnail=ctx.author.display_avatar.url,
                                                   fields=[("From", ctx.author.mention, True), ("Status", "⏳ Pending", True)]))
        sid = await self.bot.db.insert(
            "INSERT INTO suggestions (guild_id, channel_id, message_id, author_id, content) VALUES (?, ?, ?, ?, ?)",
            (ctx.guild.id, channel.id, msg.id, ctx.author.id, text))
        await msg.edit(embed=embeds.make(f"Suggestion #{sid}", text, thumbnail=ctx.author.display_avatar.url,
                                         fields=[("From", ctx.author.mention, True), ("Status", "⏳ Pending", True)]))
        for emoji in ("👍", "👎"):
            await msg.add_reaction(emoji)
        await ctx.send(embed=embeds.success(f"Suggestion #{sid} sent to {channel.mention}."))

    @commands.group(name="suggestions", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def suggestions(self, ctx: commands.Context) -> None:
        """Suggestion settings: channel, approve, deny."""
        ch = await _channel(self.bot, ctx.guild, "suggestions")
        await ctx.send(embed=embeds.make("Suggestions", f"Channel: {ch.mention if ch else 'not set'}\n`approve <id> [note]` • `deny <id> [note]`"))

    @suggestions.command(name="channel")
    @commands.guild_only()
    @manage_guild
    async def sug_channel(self, ctx: commands.Context, channel: discord.TextChannel) -> None:
        """Set the suggestions channel."""
        await self.bot.db.update_config(ctx.guild.id, "suggestions", DEFAULTS, channel=channel.id)
        await ctx.send(embed=embeds.success(f"Suggestions go to {channel.mention}."))

    async def _review(self, ctx: commands.Context, sid: int, status: str, color: int, note: str) -> None:
        row = await self.bot.db.fetchone("SELECT * FROM suggestions WHERE id=? AND guild_id=?", (sid, ctx.guild.id))
        if row is None:
            await ctx.send(embed=embeds.error("No such suggestion."))
            return
        await self.bot.db.execute("UPDATE suggestions SET status=? WHERE id=?", (status, sid))
        fields = [("From", f"<@{row['author_id']}>", True), ("Status", status.title(), True)]
        if note:
            fields.append((f"Note from {ctx.author.display_name}", truncate(note, 900), False))
        channel = ctx.guild.get_channel(row["channel_id"])
        try:
            msg = await channel.fetch_message(row["message_id"])
            await msg.edit(embed=embeds.make(f"Suggestion #{sid}", row["content"], color=color, fields=fields))
        except (discord.HTTPException, AttributeError):
            pass
        await ctx.send(embed=embeds.success(f"Suggestion #{sid} {status}."))

    @suggestions.command(name="approve")
    @commands.guild_only()
    @manage_guild
    async def sug_approve(self, ctx: commands.Context, suggestion_id: int, *, note: str = "") -> None:
        """Approve a suggestion."""
        await self._review(ctx, suggestion_id, "approved", config.COLOR_OK, note)

    @suggestions.command(name="deny")
    @commands.guild_only()
    @manage_guild
    async def sug_deny(self, ctx: commands.Context, suggestion_id: int, *, note: str = "") -> None:
        """Deny a suggestion."""
        await self._review(ctx, suggestion_id, "denied", config.COLOR_ERR, note)


class Feedback(commands.Cog):
    category = "feedback"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.command()
    @commands.guild_only()
    @commands.cooldown(1, 120, commands.BucketType.user)
    async def feedback(self, ctx: commands.Context, *, message: str) -> None:
        """Send feedback to the staff feedback channel."""
        channel = await _channel(self.bot, ctx.guild, "feedback")
        if channel is None:
            await ctx.send(embed=embeds.error("No feedback channel is set up (or I can't post there)."))
            return
        await channel.send(embed=embeds.make("New feedback", truncate(message, 1500), thumbnail=ctx.author.display_avatar.url,
                                             fields=[("From", ctx.author.mention, True)], timestamp=True))
        await ctx.send(embed=embeds.success("Thanks, your feedback was sent."))

    @commands.command(name="feedbackchannel")
    @commands.guild_only()
    @manage_guild
    async def feedback_channel(self, ctx: commands.Context, channel: discord.TextChannel) -> None:
        """Set the channel that receives feedback."""
        await self.bot.db.update_config(ctx.guild.id, "feedback", DEFAULTS, channel=channel.id)
        await ctx.send(embed=embeds.success(f"Feedback goes to {channel.mention}."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Suggestions(bot))
    await bot.add_cog(Feedback(bot))
