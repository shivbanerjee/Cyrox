from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from typing import Dict, Optional

import discord
from discord.ext import commands, tasks

from .. import embeds
from ..birthdays import BirthdayError, days_until, format_birthday, is_birthday_today, parse_birthday
from ..checks import is_dangerous_role, role_assignable
from ..utils import truncate

log = logging.getLogger("cyrox.community")
manage_guild = commands.has_permissions(manage_guild=True)
NO_MENTIONS = discord.AllowedMentions.none()
STAR = "⭐"
STAR_DEFAULTS = {"channel": None, "threshold": 3}
COUNT_DEFAULTS = {"channel": None, "last": 0, "last_user": None, "record": 0}
BDAY_DEFAULTS = {"channel": None, "last_announced": ""}


class CommunityPlus(commands.Cog):
    category = "community"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._sticky_locks: Dict[int, asyncio.Lock] = {}

    async def cog_load(self) -> None:
        self.birthday_loop.start()

    async def cog_unload(self) -> None:
        self.birthday_loop.cancel()

    # =========================================================== starboard
    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent) -> None:
        if payload.guild_id is None or str(payload.emoji) != STAR or payload.member is None or payload.member.bot:
            return
        cfg = await self.bot.db.get_config(payload.guild_id, "starboard", STAR_DEFAULTS)
        guild = self.bot.get_guild(payload.guild_id)
        board = guild.get_channel(cfg["channel"] or 0) if guild else None
        if not isinstance(board, discord.TextChannel) or payload.channel_id == board.id:
            return
        channel = guild.get_channel(payload.channel_id)
        if channel is None:
            return
        try:
            message = await channel.fetch_message(payload.message_id)
        except discord.HTTPException:
            return
        reaction = discord.utils.get(message.reactions, emoji=STAR)
        stars = 0
        if reaction is not None:
            stars = reaction.count
            async for user in reaction.users(limit=50):
                if user.id == message.author.id:
                    stars -= 1
                    break
        if stars < cfg["threshold"]:
            return
        existing = await self.bot.db.fetchone("SELECT star_message_id FROM starboard_posts WHERE guild_id=? AND message_id=?", (guild.id, message.id))
        text = f"{STAR} **{stars}** • {channel.mention}"
        if existing:
            try:
                post = await board.fetch_message(existing["star_message_id"])
                await post.edit(content=text)
            except discord.HTTPException:
                pass
            return
        embed = embeds.make(None, truncate(message.content or "*attachment only*", 3500), thumbnail=message.author.display_avatar.url,
                            fields=[("Author", message.author.mention, True), ("Source", f"[Jump to message]({message.jump_url})", True)], timestamp=True)
        if message.attachments and message.attachments[0].content_type and message.attachments[0].content_type.startswith("image/"):
            embed.set_image(url=message.attachments[0].url)
        post = await board.send(text, embed=embed, allowed_mentions=NO_MENTIONS)
        await self.bot.db.execute("INSERT OR REPLACE INTO starboard_posts (guild_id, message_id, star_message_id) VALUES (?, ?, ?)", (guild.id, message.id, post.id))

    @commands.group(name="starboard", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def starboard(self, ctx: commands.Context) -> None:
        """Show the starboard settings. React with ⭐ to good messages to feature them."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "starboard", STAR_DEFAULTS)
        await ctx.send(embed=embeds.make("⭐ Starboard", fields=[("Channel", f"<#{cfg['channel']}>" if cfg["channel"] else "off", True), ("Stars needed", str(cfg["threshold"]), True)]))

    @starboard.command(name="channel")
    @commands.guild_only()
    @manage_guild
    async def starboard_channel(self, ctx: commands.Context, channel: discord.TextChannel) -> None:
        """Set the starboard channel."""
        await self.bot.db.update_config(ctx.guild.id, "starboard", STAR_DEFAULTS, channel=channel.id)
        await ctx.send(embed=embeds.notice(f"Starred messages will be posted in {channel.mention}.", "star"))

    @starboard.command(name="threshold")
    @commands.guild_only()
    @manage_guild
    async def starboard_threshold(self, ctx: commands.Context, stars: int) -> None:
        """Set how many ⭐ a message needs (1-25, the author's own star doesn't count)."""
        stars = max(1, min(25, stars))
        await self.bot.db.update_config(ctx.guild.id, "starboard", STAR_DEFAULTS, threshold=stars)
        await ctx.send(embed=embeds.success(f"Messages now need **{stars}** ⭐."))

    @starboard.command(name="off")
    @commands.guild_only()
    @manage_guild
    async def starboard_off(self, ctx: commands.Context) -> None:
        """Turn the starboard off."""
        await self.bot.db.update_config(ctx.guild.id, "starboard", STAR_DEFAULTS, channel=None)
        await ctx.send(embed=embeds.success("Starboard is off."))

    # =========================================================== counting game
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        await self._counting(message)
        await self._autoreact(message)
        await self._sticky(message)

    async def _counting(self, message: discord.Message) -> None:
        cfg = await self.bot.db.get_config(message.guild.id, "counting", COUNT_DEFAULTS)
        if cfg["channel"] != message.channel.id:
            return
        text = message.content.strip()
        if not text.isdigit():
            return
        number = int(text)
        if number == cfg["last"] + 1 and message.author.id != cfg["last_user"]:
            await self.bot.db.update_config(message.guild.id, "counting", COUNT_DEFAULTS, last=number, last_user=message.author.id, record=max(cfg["record"], number))
            try:
                await message.add_reaction("✅")
            except discord.HTTPException:
                pass
            return
        await self.bot.db.update_config(message.guild.id, "counting", COUNT_DEFAULTS, last=0, last_user=None)
        why = "You can't count twice in a row." if message.author.id == cfg["last_user"] and number == cfg["last"] + 1 else f"The next number was **{cfg['last'] + 1}**."
        try:
            await message.add_reaction("❌")
            await message.channel.send(embed=embeds.error(f"{message.author.mention} ruined it at **{cfg['last']}**! {why}\nStart again from **1**. Record: **{cfg['record']}**."))
        except discord.HTTPException:
            pass

    @commands.group(name="counting", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def counting(self, ctx: commands.Context) -> None:
        """Show the counting game status. Members count up one by one, no one twice in a row."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "counting", COUNT_DEFAULTS)
        await ctx.send(embed=embeds.make("🔢 Counting", fields=[("Channel", f"<#{cfg['channel']}>" if cfg["channel"] else "off", True), ("Current", str(cfg["last"]), True), ("Record", str(cfg["record"]), True)]))

    @counting.command(name="channel")
    @commands.guild_only()
    @manage_guild
    async def counting_channel(self, ctx: commands.Context, channel: discord.TextChannel) -> None:
        """Set the counting channel (the count restarts at 1)."""
        await self.bot.db.update_config(ctx.guild.id, "counting", COUNT_DEFAULTS, channel=channel.id, last=0, last_user=None)
        await ctx.send(embed=embeds.success(f"Counting starts in {channel.mention}. The first number is **1**."))

    @counting.command(name="off")
    @commands.guild_only()
    @manage_guild
    async def counting_off(self, ctx: commands.Context) -> None:
        """Turn the counting game off."""
        await self.bot.db.update_config(ctx.guild.id, "counting", COUNT_DEFAULTS, channel=None)
        await ctx.send(embed=embeds.success("Counting is off."))

    @counting.command(name="reset")
    @commands.guild_only()
    @manage_guild
    async def counting_reset(self, ctx: commands.Context) -> None:
        """Restart the count at 1 (keeps the record)."""
        await self.bot.db.update_config(ctx.guild.id, "counting", COUNT_DEFAULTS, last=0, last_user=None)
        await ctx.send(embed=embeds.success("The count restarts at **1**."))

    # =========================================================== birthdays
    @tasks.loop(minutes=30)
    async def birthday_loop(self) -> None:
        today = datetime.now(timezone.utc).date()
        for guild in self.bot.guilds:
            cfg = await self.bot.db.get_config(guild.id, "birthdays", BDAY_DEFAULTS)
            channel = guild.get_channel(cfg["channel"] or 0)
            if not isinstance(channel, discord.TextChannel) or cfg["last_announced"] == today.isoformat():
                continue
            rows = await self.bot.db.fetchall("SELECT user_id, day, month FROM birthdays WHERE guild_id=?", (guild.id,))
            people = [r["user_id"] for r in rows if is_birthday_today(r["day"], r["month"], today) and guild.get_member(r["user_id"])]
            await self.bot.db.update_config(guild.id, "birthdays", BDAY_DEFAULTS, last_announced=today.isoformat())
            if people and channel.permissions_for(guild.me).send_messages:
                try:
                    await channel.send(embed=embeds.make("🎂 Happy birthday!", "Today we celebrate " + ", ".join(f"<@{u}>" for u in people) + "! 🎉"), allowed_mentions=discord.AllowedMentions(users=True))
                except discord.HTTPException:
                    pass

    @birthday_loop.before_loop
    async def _wait(self) -> None:
        await self.bot.wait_until_ready()

    @commands.group(name="birthday", aliases=["bday"], invoke_without_command=True)
    @commands.guild_only()
    async def birthday(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show a member's birthday. Subcommands: set, remove, list, channel."""
        member = member or ctx.author
        row = await self.bot.db.fetchone("SELECT day, month FROM birthdays WHERE guild_id=? AND user_id=?", (ctx.guild.id, member.id))
        if row is None:
            await ctx.send(embed=embeds.make("🎂 Birthday", f"{member.display_name} hasn't set a birthday. Use `{ctx.clean_prefix}birthday set 25/12`."))
            return
        left = days_until(row["day"], row["month"], datetime.now(timezone.utc).date())
        await ctx.send(embed=embeds.make("🎂 Birthday", f"{member.mention}: **{format_birthday(row['day'], row['month'])}**\n" + ("🎉 **Today!**" if left == 0 else f"In **{left}** day(s).")))

    @birthday.command(name="set")
    @commands.guild_only()
    async def birthday_set(self, ctx: commands.Context, *, date: str) -> None:
        """Set your birthday (no year needed): birthday set 25/12 or birthday set 25 Dec"""
        try:
            day, month = parse_birthday(date)
        except BirthdayError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        await self.bot.db.execute("INSERT INTO birthdays (guild_id, user_id, day, month) VALUES (?, ?, ?, ?) ON CONFLICT(guild_id, user_id) DO UPDATE SET day=excluded.day, month=excluded.month",
                                  (ctx.guild.id, ctx.author.id, day, month))
        await ctx.send(embed=embeds.notice(f"Your birthday is saved as **{format_birthday(day, month)}**.", "cake"))

    @birthday.command(name="remove")
    @commands.guild_only()
    async def birthday_remove(self, ctx: commands.Context) -> None:
        """Remove your saved birthday."""
        await self.bot.db.execute("DELETE FROM birthdays WHERE guild_id=? AND user_id=?", (ctx.guild.id, ctx.author.id))
        await ctx.send(embed=embeds.success("Your birthday was removed."))

    @birthday.command(name="list", aliases=["upcoming"])
    @commands.guild_only()
    async def birthday_list(self, ctx: commands.Context) -> None:
        """Show the next 10 birthdays in this server."""
        today = datetime.now(timezone.utc).date()
        rows = await self.bot.db.fetchall("SELECT user_id, day, month FROM birthdays WHERE guild_id=?", (ctx.guild.id,))
        upcoming = sorted(((days_until(r["day"], r["month"], today), r) for r in rows if ctx.guild.get_member(r["user_id"])), key=lambda x: x[0])[:10]
        text = "\n".join(f"<@{r['user_id']}> • **{format_birthday(r['day'], r['month'])}** ({'today! 🎉' if d == 0 else f'in {d} day(s)'})" for d, r in upcoming)
        await ctx.send(embed=embeds.make("🎂 Upcoming birthdays", text or "Nobody has set a birthday yet."))

    @birthday.command(name="channel")
    @commands.guild_only()
    @manage_guild
    async def birthday_channel(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        """Choose where birthdays are announced (leave empty to turn announcements off)."""
        await self.bot.db.update_config(ctx.guild.id, "birthdays", BDAY_DEFAULTS, channel=channel.id if channel else None)
        await ctx.send(embed=embeds.success(f"Birthdays will be announced in {channel.mention}." if channel else "Birthday announcements are off."))

    # =========================================================== sticky messages
    async def _sticky(self, message: discord.Message) -> None:
        row = await self.bot.db.fetchone("SELECT content, last_message_id FROM sticky WHERE guild_id=? AND channel_id=?", (message.guild.id, message.channel.id))
        if row is None:
            return
        lock = self._sticky_locks.setdefault(message.channel.id, asyncio.Lock())
        if lock.locked():
            return
        async with lock:
            await asyncio.sleep(2)
            row = await self.bot.db.fetchone("SELECT content, last_message_id FROM sticky WHERE guild_id=? AND channel_id=?", (message.guild.id, message.channel.id))
            if row is None:
                return
            if row["last_message_id"]:
                try:
                    old = await message.channel.fetch_message(row["last_message_id"])
                    await old.delete()
                except discord.HTTPException:
                    pass
            try:
                new = await message.channel.send(embed=embeds.make("📌 Sticky message", row["content"]), allowed_mentions=NO_MENTIONS)
            except discord.HTTPException:
                return
            await self.bot.db.execute("UPDATE sticky SET last_message_id=? WHERE guild_id=? AND channel_id=?", (new.id, message.guild.id, message.channel.id))

    @commands.group(name="sticky", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def sticky(self, ctx: commands.Context) -> None:
        """Keep a message at the bottom of a channel. Subcommands: set, remove, list."""
        await ctx.send(embed=embeds.make("📌 Sticky messages", f"`{ctx.clean_prefix}sticky set <text>` in the channel you want\n`remove`, `list`"))

    @sticky.command(name="set")
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    async def sticky_set(self, ctx: commands.Context, *, text: str) -> None:
        """Make this channel's sticky message."""
        await self.bot.db.execute("INSERT INTO sticky (guild_id, channel_id, content) VALUES (?, ?, ?) ON CONFLICT(guild_id, channel_id) DO UPDATE SET content=excluded.content, last_message_id=NULL",
                                  (ctx.guild.id, ctx.channel.id, text[:1800]))
        msg = await ctx.send(embed=embeds.make("📌 Sticky message", text[:1800]), allowed_mentions=NO_MENTIONS)
        await self.bot.db.execute("UPDATE sticky SET last_message_id=? WHERE guild_id=? AND channel_id=?", (msg.id, ctx.guild.id, ctx.channel.id))

    @sticky.command(name="remove")
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def sticky_remove(self, ctx: commands.Context) -> None:
        """Remove this channel's sticky message."""
        n = await self.bot.db.execute("DELETE FROM sticky WHERE guild_id=? AND channel_id=?", (ctx.guild.id, ctx.channel.id))
        await ctx.send(embed=embeds.success("Sticky message removed.") if n else embeds.error("This channel has no sticky message."))

    @sticky.command(name="list")
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def sticky_list(self, ctx: commands.Context) -> None:
        """List channels that have a sticky message."""
        rows = await self.bot.db.fetchall("SELECT channel_id, content FROM sticky WHERE guild_id=?", (ctx.guild.id,))
        await ctx.send(embed=embeds.make("📌 Sticky messages", "\n".join(f"<#{r['channel_id']}>: {truncate(r['content'], 80)}" for r in rows) or "None."))

    # =========================================================== auto reactions
    async def _autoreact(self, message: discord.Message) -> None:
        if not message.content:
            return
        rows = await self.bot.db.fetchall("SELECT trigger, emoji FROM autoreacts WHERE guild_id=?", (message.guild.id,))
        done = 0
        for r in rows:
            if done >= 3:
                break
            if re.search(r"(?<!\w)" + re.escape(r["trigger"]) + r"(?!\w)", message.content, re.I):
                try:
                    await message.add_reaction(r["emoji"])
                    done += 1
                except discord.HTTPException:
                    pass

    @commands.group(name="autoreact", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def autoreact(self, ctx: commands.Context) -> None:
        """List auto-reactions (a word in a message makes me react with an emoji)."""
        rows = await self.bot.db.fetchall("SELECT trigger, emoji FROM autoreacts WHERE guild_id=? ORDER BY trigger", (ctx.guild.id,))
        await ctx.send(embed=embeds.make("Auto-reactions", "\n".join(f"`{r['trigger']}` → {r['emoji']}" for r in rows) or f"None yet. Try `{ctx.clean_prefix}autoreact add gm ☀️`."))

    @autoreact.command(name="add")
    @commands.guild_only()
    @manage_guild
    async def autoreact_add(self, ctx: commands.Context, trigger: str, emoji: str) -> None:
        """React to a word: autoreact add gm ☀️"""
        count = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM autoreacts WHERE guild_id=?", (ctx.guild.id,))
        if count["n"] >= 30:
            await ctx.send(embed=embeds.error("The limit is 30 auto-reactions."))
            return
        try:
            await ctx.message.add_reaction(emoji)
        except discord.HTTPException:
            await ctx.send(embed=embeds.error("I can't use that emoji. Use a standard emoji or one from a server I'm in."))
            return
        await self.bot.db.execute("INSERT OR IGNORE INTO autoreacts (guild_id, trigger, emoji) VALUES (?, ?, ?)", (ctx.guild.id, trigger.lower()[:50], emoji))
        await ctx.send(embed=embeds.success(f"I'll react with {emoji} to `{trigger.lower()[:50]}`."))

    @autoreact.command(name="remove")
    @commands.guild_only()
    @manage_guild
    async def autoreact_remove(self, ctx: commands.Context, trigger: str) -> None:
        """Remove every auto-reaction for a word."""
        n = await self.bot.db.execute("DELETE FROM autoreacts WHERE guild_id=? AND trigger=?", (ctx.guild.id, trigger.lower()))
        await ctx.send(embed=embeds.success("Removed.") if n else embeds.error("No auto-reaction for that word."))

    @autoreact.command(name="list")
    @commands.guild_only()
    @manage_guild
    async def autoreact_list(self, ctx: commands.Context) -> None:
        """List auto-reactions."""
        await self.autoreact(ctx)

    # =========================================================== reaction roles
    async def _rr_apply(self, payload: discord.RawReactionActionEvent, add: bool) -> None:
        if payload.guild_id is None:
            return
        row = await self.bot.db.fetchone("SELECT role_id FROM reaction_roles WHERE guild_id=? AND message_id=? AND emoji=?", (payload.guild_id, payload.message_id, str(payload.emoji)))
        if row is None:
            return
        guild = self.bot.get_guild(payload.guild_id)
        member = payload.member if add else (guild.get_member(payload.user_id) if guild else None)
        role = guild.get_role(row["role_id"]) if guild else None
        if guild is None or member is None or member.bot or role is None or role_assignable(guild, role) is not None or is_dangerous_role(role):
            return
        try:
            await (member.add_roles(role, reason="Reaction role") if add else member.remove_roles(role, reason="Reaction role"))
        except discord.HTTPException:
            pass

    @commands.Cog.listener("on_raw_reaction_add")
    async def rr_add(self, payload: discord.RawReactionActionEvent) -> None:
        await self._rr_apply(payload, True)

    @commands.Cog.listener("on_raw_reaction_remove")
    async def rr_remove(self, payload: discord.RawReactionActionEvent) -> None:
        await self._rr_apply(payload, False)

    @commands.group(name="reactionrole", aliases=["rr"], invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_roles=True)
    async def reactionrole(self, ctx: commands.Context) -> None:
        """List reaction roles. React to a message to get a role."""
        rows = await self.bot.db.fetchall("SELECT message_id, emoji, role_id FROM reaction_roles WHERE guild_id=?", (ctx.guild.id,))
        await ctx.send(embed=embeds.make("Reaction roles", "\n".join(f"`{r['message_id']}` {r['emoji']} → <@&{r['role_id']}>" for r in rows) or f"None yet. `{ctx.clean_prefix}reactionrole add <message id/link> <emoji> <role>`"))

    @reactionrole.command(name="add")
    @commands.guild_only()
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True, add_reactions=True)
    async def reactionrole_add(self, ctx: commands.Context, message: discord.Message, emoji: str, *, role: discord.Role) -> None:
        """Link an emoji on a message to a role."""
        problem = role_assignable(ctx.guild, role)
        if problem is None and is_dangerous_role(role):
            problem = "That role has dangerous permissions. Pick a safer role."
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        try:
            await message.add_reaction(emoji)
        except discord.HTTPException:
            await ctx.send(embed=embeds.error("I can't use that emoji or react to that message."))
            return
        await self.bot.db.execute("INSERT OR REPLACE INTO reaction_roles (guild_id, message_id, emoji, role_id) VALUES (?, ?, ?, ?)", (ctx.guild.id, message.id, emoji, role.id))
        await ctx.send(embed=embeds.notice(f"Reacting with {emoji} on that message now gives {role.mention}.", "plus"))

    @reactionrole.command(name="remove")
    @commands.guild_only()
    @commands.has_permissions(manage_roles=True)
    async def reactionrole_remove(self, ctx: commands.Context, message: discord.Message, emoji: str) -> None:
        """Remove a reaction role from a message."""
        n = await self.bot.db.execute("DELETE FROM reaction_roles WHERE guild_id=? AND message_id=? AND emoji=?", (ctx.guild.id, message.id, emoji))
        await ctx.send(embed=embeds.success("Removed.") if n else embeds.error("That emoji isn't linked on that message."))

    @reactionrole.command(name="list")
    @commands.guild_only()
    @commands.has_permissions(manage_roles=True)
    async def reactionrole_list(self, ctx: commands.Context) -> None:
        """List reaction roles."""
        await self.reactionrole(ctx)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CommunityPlus(bot))
