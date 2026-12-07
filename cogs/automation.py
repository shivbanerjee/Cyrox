from __future__ import annotations

import discord
from discord.ext import commands

from .. import embeds
from ..utils import truncate

MAX_RESPONDERS = 50
manage_guild = commands.has_permissions(manage_guild=True)


class Automation(commands.Cog):
    category = "automation"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or not message.content:
            return
        row = await self.bot.db.fetchone(
            "SELECT response FROM autoresponders WHERE guild_id=? AND trigger=?",
            (message.guild.id, message.content.strip().lower()))
        if row is None or not message.channel.permissions_for(message.guild.me).send_messages:
            return
        try:
            await message.channel.send(row["response"], allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass

    @commands.group(name="autoresponder", aliases=["ar"], invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def autoresponder(self, ctx: commands.Context) -> None:
        """List autoresponders (exact, case-insensitive message match)."""
        rows = await self.bot.db.fetchall("SELECT trigger, response FROM autoresponders WHERE guild_id=? ORDER BY trigger", (ctx.guild.id,))
        text = "\n".join(f"`{r['trigger']}` → {truncate(r['response'], 60)}" for r in rows) or "None yet."
        await ctx.send(embed=embeds.make("Autoresponders", truncate(text, 3500)))

    @autoresponder.command(name="add")
    @commands.guild_only()
    @manage_guild
    async def ar_add(self, ctx: commands.Context, trigger: str, *, response: str) -> None:
        """Add one: autoresponder add "hello there" Hi!  (quote triggers with spaces)"""
        trigger = trigger.strip().lower()[:100]
        count = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM autoresponders WHERE guild_id=?", (ctx.guild.id,))
        if count["n"] >= MAX_RESPONDERS:
            await ctx.send(embed=embeds.error(f"Limit reached ({MAX_RESPONDERS})."))
            return
        await self.bot.db.execute(
            "INSERT INTO autoresponders (guild_id, trigger, response) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, trigger) DO UPDATE SET response=excluded.response",
            (ctx.guild.id, trigger, response[:1500]))
        await ctx.send(embed=embeds.success(f"Added `{trigger}`."))

    @autoresponder.command(name="remove")
    @commands.guild_only()
    @manage_guild
    async def ar_remove(self, ctx: commands.Context, *, trigger: str) -> None:
        """Remove an autoresponder."""
        n = await self.bot.db.execute("DELETE FROM autoresponders WHERE guild_id=? AND trigger=?", (ctx.guild.id, trigger.strip().lower()))
        await ctx.send(embed=embeds.success("Removed.") if n else embeds.error("No such trigger."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Automation(bot))
