from __future__ import annotations

import logging
import random
import time
from typing import List, Optional

import discord
from discord.ext import commands, tasks

from .. import embeds, config
from ..utils import discord_ts, parse_duration, pick_winners

log = logging.getLogger("cyrox.giveaways")
MAX_SECONDS = 30 * 86400
manage_guild = commands.has_permissions(manage_guild=True)


def giveaway_embed(prize: str, host_id: int, winners: int, end_at: float, ended: bool = False,
                   winner_ids: Optional[List[int]] = None) -> discord.Embed:
    if ended:
        won = ", ".join(f"<@{w}>" for w in winner_ids or []) or "No valid entries"
        return embeds.make(f"🎉 {prize}", f"**Ended** {discord_ts(end_at)}\nWinner(s): {won}\nHosted by: <@{host_id}>", color=config.COLOR_WARN)
    return embeds.make(f"🎉 {prize}", f"Press the button to enter (press again to leave).\n"
                       f"Ends: {discord_ts(end_at)}\nWinners: **{winners}**\nHosted by: <@{host_id}>")


class GiveawayView(discord.ui.View):
    def __init__(self, disabled: bool = False) -> None:
        super().__init__(timeout=None)
        self.enter.disabled = disabled

    @discord.ui.button(label="Enter", emoji="🎉", style=discord.ButtonStyle.secondary, custom_id="cyrox:gw:enter")
    async def enter(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        db = interaction.client.db
        gw = await db.fetchone("SELECT id, ended FROM giveaways WHERE message_id=?", (interaction.message.id,))
        if gw is None or gw["ended"]:
            await interaction.response.send_message(embed=embeds.error("This giveaway has ended."), ephemeral=True)
            return
        had = await db.fetchone("SELECT 1 FROM giveaway_entries WHERE giveaway_id=? AND user_id=?", (gw["id"], interaction.user.id))
        if had:
            await db.execute("DELETE FROM giveaway_entries WHERE giveaway_id=? AND user_id=?", (gw["id"], interaction.user.id))
            text = "You left the giveaway."
        else:
            await db.execute("INSERT OR IGNORE INTO giveaway_entries (giveaway_id, user_id) VALUES (?, ?)", (gw["id"], interaction.user.id))
            text = "You entered the giveaway. Good luck!"
        n = await db.fetchone("SELECT COUNT(*) AS n FROM giveaway_entries WHERE giveaway_id=?", (gw["id"],))
        await interaction.response.send_message(embed=embeds.success(f"{text} ({n['n']} entries)"), ephemeral=True)


class Giveaways(commands.Cog):
    category = "giveaways"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.bot.add_view(GiveawayView())
        self.watcher.start()

    async def cog_unload(self) -> None:
        self.watcher.cancel()

    @tasks.loop(seconds=15)
    async def watcher(self) -> None:
        rows = await self.bot.db.fetchall("SELECT * FROM giveaways WHERE ended=0 AND end_at<=? AND message_id IS NOT NULL", (time.time(),))
        for row in rows:
            try:
                await self._end(row)
            except Exception:
                log.exception("Failed to end giveaway %s", row["id"])

    @watcher.before_loop
    async def _wait(self) -> None:
        await self.bot.wait_until_ready()

    async def _entrants(self, row, guild: discord.Guild) -> List[int]:
        entries = await self.bot.db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (row["id"],))
        return [e["user_id"] for e in entries if guild.get_member(e["user_id"]) is not None]

    async def _end(self, row) -> None:
        claimed = await self.bot.db.execute("UPDATE giveaways SET ended=1 WHERE id=? AND ended=0", (row["id"],))
        if not claimed:
            return
        guild = self.bot.get_guild(row["guild_id"])
        channel = guild.get_channel(row["channel_id"]) if guild else None
        if guild is None or not isinstance(channel, discord.TextChannel):
            return
        winners = pick_winners(await self._entrants(row, guild), row["winners"], random)
        try:
            message = await channel.fetch_message(row["message_id"])
            await message.edit(embed=giveaway_embed(row["prize"], row["host_id"], row["winners"], row["end_at"], True, winners),
                               view=GiveawayView(disabled=True))
        except discord.HTTPException:
            pass
        text = (f"🎉 Congratulations {', '.join(f'<@{w}>' for w in winners)}! You won **{row['prize']}**."
                if winners else f"No valid entries for **{row['prize']}**.")
        await channel.send(text, allowed_mentions=discord.AllowedMentions(users=True))

    @commands.command(aliases=["gcreate"])
    @commands.guild_only()
    @manage_guild
    @commands.bot_has_permissions(send_messages=True, embed_links=True)
    async def gstart(self, ctx: commands.Context, duration: str, winners: int, *, prize: str) -> None:
        """Start a giveaway: gstart 1h 2 Nitro"""
        seconds = parse_duration(duration)
        if seconds is None or seconds > MAX_SECONDS or not 1 <= winners <= 20:
            await ctx.send(embed=embeds.error("Duration like `30m`/`2d` (max 30d) and 1-20 winners."))
            return
        end_at = time.time() + seconds
        prize = prize[:200]
        gid = await self.bot.db.insert(
            "INSERT INTO giveaways (guild_id, channel_id, prize, winners, end_at, host_id) VALUES (?, ?, ?, ?, ?, ?)",
            (ctx.guild.id, ctx.channel.id, prize, winners, end_at, ctx.author.id))
        message = await ctx.send(embed=giveaway_embed(prize, ctx.author.id, winners, end_at), view=GiveawayView())
        await self.bot.db.execute("UPDATE giveaways SET message_id=? WHERE id=?", (message.id, gid))
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass

    async def _get(self, ctx: commands.Context, giveaway_id: int):
        return await self.bot.db.fetchone("SELECT * FROM giveaways WHERE id=? AND guild_id=?", (giveaway_id, ctx.guild.id))

    @commands.command()
    @commands.guild_only()
    @manage_guild
    async def gend(self, ctx: commands.Context, giveaway_id: int) -> None:
        """End a running giveaway now (use the ID from glist)."""
        row = await self._get(ctx, giveaway_id)
        if row is None or row["ended"]:
            await ctx.send(embed=embeds.error("No running giveaway with that ID."))
            return
        await self._end(row)

    @commands.command()
    @commands.guild_only()
    @manage_guild
    async def greroll(self, ctx: commands.Context, giveaway_id: int) -> None:
        """Pick new winner(s) for an ended giveaway."""
        row = await self._get(ctx, giveaway_id)
        if row is None or not row["ended"]:
            await ctx.send(embed=embeds.error("No ended giveaway with that ID."))
            return
        winners = pick_winners(await self._entrants(row, ctx.guild), row["winners"], random)
        text = f"🎉 New winner(s): {', '.join(f'<@{w}>' for w in winners)} — **{row['prize']}**" if winners else "No valid entries."
        await ctx.send(text, allowed_mentions=discord.AllowedMentions(users=True))

    @commands.command(aliases=["giveaways"])
    @commands.guild_only()
    @manage_guild
    async def glist(self, ctx: commands.Context) -> None:
        """List running giveaways."""
        rows = await self.bot.db.fetchall("SELECT id, prize, end_at, channel_id FROM giveaways WHERE guild_id=? AND ended=0 ORDER BY end_at", (ctx.guild.id,))
        text = "\n".join(f"`#{r['id']}` **{r['prize']}** in <#{r['channel_id']}> • ends {discord_ts(r['end_at'])}" for r in rows) or "None running."
        await ctx.send(embed=embeds.make("Giveaways", text))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Giveaways(bot))
