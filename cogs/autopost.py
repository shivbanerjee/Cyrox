from __future__ import annotations

import logging
import time
from typing import Optional

import discord
from discord.ext import commands, tasks

from .. import embeds
from ..utils import fmt_duration, parse_duration

log = logging.getLogger("cyrox.autopost")
MIN_INTERVAL = 300
MAX_INTERVAL = 7 * 86400
MAX_FEEDS = 20
MAX_IMAGES = 50
manage_guild = commands.has_permissions(manage_guild=True)


class Autopost(commands.Cog):
    """Posts images you supply (https links) to a channel on a fixed interval, in order."""

    category = "autopost"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.runner.start()

    async def cog_unload(self) -> None:
        self.runner.cancel()

    @tasks.loop(seconds=30)
    async def runner(self) -> None:
        now = time.time()
        feeds = await self.bot.db.fetchall("SELECT * FROM autopost_feeds WHERE enabled=1 AND next_at<=?", (now,))
        for feed in feeds:
            try:
                await self._post(feed, now)
            except Exception:
                log.exception("autopost feed %s failed", feed["id"])

    @runner.before_loop
    async def _wait(self) -> None:
        await self.bot.wait_until_ready()

    async def _post(self, feed, now: float) -> None:
        db = self.bot.db
        await db.execute("UPDATE autopost_feeds SET next_at=? WHERE id=?", (now + feed["interval"], feed["id"]))
        channel = self.bot.get_channel(feed["channel_id"])
        if channel is None:
            await db.execute("UPDATE autopost_feeds SET enabled=0 WHERE id=?", (feed["id"],))
            return
        images = await db.fetchall("SELECT url FROM autopost_images WHERE feed_id=? ORDER BY id", (feed["id"],))
        if not images or not channel.permissions_for(channel.guild.me).send_messages:
            return
        url = images[feed["idx"] % len(images)]["url"]
        await db.execute("UPDATE autopost_feeds SET idx=? WHERE id=?", ((feed["idx"] + 1) % len(images), feed["id"]))
        try:
            await channel.send(embed=embeds.make(image=url))
        except discord.HTTPException:
            pass

    async def _feed(self, ctx: commands.Context, feed_id: int):
        row = await self.bot.db.fetchone("SELECT * FROM autopost_feeds WHERE id=? AND guild_id=?", (feed_id, ctx.guild.id))
        if row is None:
            await ctx.send(embed=embeds.error("No feed with that ID in this server (see `autopost list`)."))
        return row

    @commands.group(name="autopost", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def autopost(self, ctx: commands.Context) -> None:
        """List autopost feeds."""
        rows = await self.bot.db.fetchall(
            "SELECT f.id, f.channel_id, f.interval, f.enabled, (SELECT COUNT(*) FROM autopost_images i WHERE i.feed_id=f.id) AS n "
            "FROM autopost_feeds f WHERE f.guild_id=?", (ctx.guild.id,))
        lines = [f"`#{r['id']}` <#{r['channel_id']}> every {fmt_duration(r['interval'])} • {r['n']} image(s) • {'on' if r['enabled'] else 'paused'}" for r in rows]
        await ctx.send(embed=embeds.make("Autopost", "\n".join(lines) or f"No feeds. Create one: `{ctx.clean_prefix}autopost create #channel 1h`"))

    @autopost.command(name="create")
    @commands.guild_only()
    @manage_guild
    async def ap_create(self, ctx: commands.Context, channel: discord.TextChannel, interval: str) -> None:
        """Create a feed: autopost create #channel 1h (min 5m, max 7d)."""
        seconds = parse_duration(interval)
        if seconds is None or not MIN_INTERVAL <= seconds <= MAX_INTERVAL:
            await ctx.send(embed=embeds.error("Interval must be between `5m` and `7d`."))
            return
        count = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM autopost_feeds WHERE guild_id=?", (ctx.guild.id,))
        if count["n"] >= MAX_FEEDS:
            await ctx.send(embed=embeds.error(f"Limit reached ({MAX_FEEDS} feeds)."))
            return
        fid = await self.bot.db.insert("INSERT INTO autopost_feeds (guild_id, channel_id, interval, next_at) VALUES (?, ?, ?, ?)",
                                       (ctx.guild.id, channel.id, seconds, time.time() + seconds))
        await ctx.send(embed=embeds.success(f"Feed `#{fid}` created. Add images with `{ctx.clean_prefix}autopost add {fid} <https image link>`."))

    @autopost.command(name="add")
    @commands.guild_only()
    @manage_guild
    async def ap_add(self, ctx: commands.Context, feed_id: int, url: str) -> None:
        """Add an image link (https only) to a feed."""
        url = url.strip("<>")
        if not url.startswith("https://") or len(url) > 500:
            await ctx.send(embed=embeds.error("Give a direct `https://` image link (max 500 characters)."))
            return
        if await self._feed(ctx, feed_id) is None:
            return
        n = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM autopost_images WHERE feed_id=?", (feed_id,))
        if n["n"] >= MAX_IMAGES:
            await ctx.send(embed=embeds.error(f"A feed holds at most {MAX_IMAGES} images."))
            return
        await self.bot.db.execute("INSERT OR IGNORE INTO autopost_images (feed_id, url) VALUES (?, ?)", (feed_id, url))
        await ctx.send(embed=embeds.success(f"Image added to feed `#{feed_id}`."))

    @autopost.command(name="remove")
    @commands.guild_only()
    @manage_guild
    async def ap_remove(self, ctx: commands.Context, feed_id: int) -> None:
        """Delete a feed and its images."""
        if await self._feed(ctx, feed_id) is None:
            return
        await self.bot.db.execute("DELETE FROM autopost_images WHERE feed_id=?", (feed_id,))
        await self.bot.db.execute("DELETE FROM autopost_feeds WHERE id=?", (feed_id,))
        await ctx.send(embed=embeds.success(f"Feed `#{feed_id}` deleted."))

    @autopost.command(name="pause")
    @commands.guild_only()
    @manage_guild
    async def ap_pause(self, ctx: commands.Context, feed_id: int) -> None:
        """Pause a feed."""
        if await self._feed(ctx, feed_id) is not None:
            await self.bot.db.execute("UPDATE autopost_feeds SET enabled=0 WHERE id=?", (feed_id,))
            await ctx.send(embed=embeds.success(f"Feed `#{feed_id}` paused."))

    @autopost.command(name="resume")
    @commands.guild_only()
    @manage_guild
    async def ap_resume(self, ctx: commands.Context, feed_id: int) -> None:
        """Resume a paused feed."""
        row = await self._feed(ctx, feed_id)
        if row is not None:
            await self.bot.db.execute("UPDATE autopost_feeds SET enabled=1, next_at=? WHERE id=?", (time.time() + row["interval"], feed_id))
            await ctx.send(embed=embeds.success(f"Feed `#{feed_id}` resumed."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Autopost(bot))
