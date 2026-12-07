from __future__ import annotations

import logging
import re
import time
from typing import Optional

import discord
from discord.ext import commands, tasks

from ..emoji import e
from .. import embeds
from ..utils import discord_ts, fmt_duration, parse_duration, truncate

log = logging.getLogger("cyrox.productivity")
MIN_REMINDER, MAX_REMINDER, MAX_REMINDERS = 10, 365 * 86400, 25
MAX_TODOS, MAX_NOTES, MAX_TAGS = 50, 30, 200
TAG_NAME = re.compile(r"[a-z0-9_\-]{1,32}")
manage_messages = commands.has_permissions(manage_messages=True)
NO_MENTIONS = discord.AllowedMentions.none()


class Productivity(commands.Cog):
    category = "productivity"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.reminder_loop.start()

    async def cog_unload(self) -> None:
        self.reminder_loop.cancel()

    # ---- AFK
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        db = self.bot.db
        row = await db.fetchone("SELECT reason, since FROM afk WHERE guild_id=? AND user_id=?", (message.guild.id, message.author.id))
        if row is not None and time.time() - row["since"] > 3:
            await db.execute("DELETE FROM afk WHERE guild_id=? AND user_id=?", (message.guild.id, message.author.id))
            try:
                await message.channel.send(embed=embeds.make("Welcome back!", f"{message.author.mention}, I removed your AFK status. You were away for **{fmt_duration(int(time.time() - row['since']))}**."), delete_after=10)
            except discord.HTTPException:
                pass
        notes = []
        for user in message.mentions[:5]:
            if user.id == message.author.id or user.bot:
                continue
            other = await db.fetchone("SELECT reason, since FROM afk WHERE guild_id=? AND user_id=?", (message.guild.id, user.id))
            if other:
                notes.append(f"**{user.display_name}** is AFK: {truncate(other['reason'], 150)} ({discord_ts(other['since'])})")
        if notes:
            try:
                await message.reply(embed=embeds.make("💤 AFK", "\n".join(notes)), mention_author=False, allowed_mentions=NO_MENTIONS)
            except discord.HTTPException:
                pass

    @commands.command()
    @commands.guild_only()
    async def afk(self, ctx: commands.Context, *, reason: str = "AFK") -> None:
        """Set an AFK status. I tell people who mention you, and clear it when you talk again."""
        await self.bot.db.execute("INSERT INTO afk (guild_id, user_id, reason, since) VALUES (?, ?, ?, ?) "
                                  "ON CONFLICT(guild_id, user_id) DO UPDATE SET reason=excluded.reason, since=excluded.since",
                                  (ctx.guild.id, ctx.author.id, reason[:200], time.time()))
        await ctx.send(embed=embeds.notice(f"You're now AFK: {truncate(reason, 150)}", "idle"))

    # ---- reminders
    @tasks.loop(seconds=10)
    async def reminder_loop(self) -> None:
        rows = await self.bot.db.fetchall("SELECT * FROM reminders WHERE remind_at<=? ORDER BY remind_at LIMIT 50", (time.time(),))
        for row in rows:
            await self.bot.db.execute("DELETE FROM reminders WHERE id=?", (row["id"],))
            embed = embeds.make("⏰ Reminder", f"{row['text']}\n\nSet {discord_ts(row['created_at'], 'R')}")
            channel = self.bot.get_channel(row["channel_id"])
            try:
                if channel is not None and channel.permissions_for(channel.guild.me).send_messages:
                    await channel.send(f"<@{row['user_id']}>", embed=embed, allowed_mentions=discord.AllowedMentions(users=True))
                else:
                    user = await self.bot.fetch_user(row["user_id"])
                    await user.send(embed=embed)
            except discord.HTTPException:
                log.info("Could not deliver reminder %s", row["id"])

    @reminder_loop.before_loop
    async def _wait(self) -> None:
        await self.bot.wait_until_ready()

    async def _add_reminder(self, ctx: commands.Context, seconds: int, text: str) -> None:
        count = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM reminders WHERE user_id=?", (ctx.author.id,))
        if count["n"] >= MAX_REMINDERS:
            await ctx.send(embed=embeds.error(f"You can have at most {MAX_REMINDERS} reminders."))
            return
        at = time.time() + seconds
        rid = await self.bot.db.insert("INSERT INTO reminders (guild_id, channel_id, user_id, remind_at, text, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                                       (ctx.guild.id if ctx.guild else None, ctx.channel.id, ctx.author.id, at, text[:500], time.time()))
        await ctx.send(embed=embeds.notice(f"Reminder `#{rid}` set for {discord_ts(at, 'R')} ({discord_ts(at, 'f')}):\n{truncate(text, 200)}", "bell_ring"))

    @commands.command(aliases=["remindme", "reminder"])
    async def remind(self, ctx: commands.Context, duration: str, *, text: str) -> None:
        """Set a reminder: remind 2h30m take out the trash"""
        seconds = parse_duration(duration)
        if seconds is None or not MIN_REMINDER <= seconds <= MAX_REMINDER:
            await ctx.send(embed=embeds.error("Use a duration from `10s` to `365d`, like `45m` or `1d12h`."))
            return
        await self._add_reminder(ctx, seconds, text)

    @commands.command()
    async def timer(self, ctx: commands.Context, duration: str) -> None:
        """Start a countdown timer that pings you when it ends: timer 10m"""
        seconds = parse_duration(duration)
        if seconds is None or not MIN_REMINDER <= seconds <= 7 * 86400:
            await ctx.send(embed=embeds.error("Use a duration from `10s` to `7d`."))
            return
        await self._add_reminder(ctx, seconds, "⏲️ Your timer is up!")

    @commands.command(aliases=["reminders"])
    async def myreminders(self, ctx: commands.Context) -> None:
        """List your active reminders."""
        rows = await self.bot.db.fetchall("SELECT id, remind_at, text FROM reminders WHERE user_id=? ORDER BY remind_at", (ctx.author.id,))
        text = "\n".join(f"`#{r['id']}` {discord_ts(r['remind_at'], 'R')}: {truncate(r['text'], 80)}" for r in rows)
        await ctx.send(embed=embeds.make(f"{e('bell')} Your reminders", text or "You have no reminders."))

    @commands.command(aliases=["rmdel"])
    async def reminddelete(self, ctx: commands.Context, reminder_id: int) -> None:
        """Delete one of your reminders by its number."""
        n = await self.bot.db.execute("DELETE FROM reminders WHERE id=? AND user_id=?", (reminder_id, ctx.author.id))
        await ctx.send(embed=embeds.success("Reminder deleted.") if n else embeds.error("You have no reminder with that number."))

    @commands.command()
    async def remindclear(self, ctx: commands.Context) -> None:
        """Delete all of your reminders."""
        n = await self.bot.db.execute("DELETE FROM reminders WHERE user_id=?", (ctx.author.id,))
        await ctx.send(embed=embeds.success(f"Deleted {n} reminder(s)."))

    # ---- to-do list
    @commands.group(name="todo", invoke_without_command=True)
    async def todo(self, ctx: commands.Context) -> None:
        """Show your to-do list. Subcommands: add, done, remove, clear."""
        rows = await self.bot.db.fetchall("SELECT id, text, done FROM todos WHERE user_id=? ORDER BY done, id", (ctx.author.id,))
        text = "\n".join(f"{'✅' if r['done'] else '⬜'} `#{r['id']}` {'~~' + truncate(r['text'], 100) + '~~' if r['done'] else truncate(r['text'], 100)}" for r in rows)
        await ctx.send(embed=embeds.make(f"{ctx.author.display_name}'s to-do list", text or f"Empty. Add something with `{ctx.clean_prefix}todo add <task>`."))

    @todo.command(name="add")
    async def todo_add(self, ctx: commands.Context, *, task: str) -> None:
        """Add a task."""
        n = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM todos WHERE user_id=?", (ctx.author.id,))
        if n["n"] >= MAX_TODOS:
            await ctx.send(embed=embeds.error(f"Your list is full ({MAX_TODOS} tasks). Clear some first."))
            return
        tid = await self.bot.db.insert("INSERT INTO todos (user_id, text, created_at) VALUES (?, ?, ?)", (ctx.author.id, task[:300], time.time()))
        await ctx.send(embed=embeds.notice(f"Added task `#{tid}`.", "plus"))

    @todo.command(name="done")
    async def todo_done(self, ctx: commands.Context, task_id: int) -> None:
        """Mark a task as done."""
        n = await self.bot.db.execute("UPDATE todos SET done=1 WHERE id=? AND user_id=?", (task_id, ctx.author.id))
        await ctx.send(embed=embeds.success("Nice work! Task completed. 🎉") if n else embeds.error("You have no task with that number."))

    @todo.command(name="remove")
    async def todo_remove(self, ctx: commands.Context, task_id: int) -> None:
        """Delete a task."""
        n = await self.bot.db.execute("DELETE FROM todos WHERE id=? AND user_id=?", (task_id, ctx.author.id))
        await ctx.send(embed=embeds.notice("Task removed.", "minus") if n else embeds.error("You have no task with that number."))

    @todo.command(name="clear")
    async def todo_clear(self, ctx: commands.Context) -> None:
        """Delete all completed tasks."""
        n = await self.bot.db.execute("DELETE FROM todos WHERE user_id=? AND done=1", (ctx.author.id,))
        await ctx.send(embed=embeds.success(f"Removed {n} completed task(s)."))

    # ---- private notes (shown by DM)
    async def _dm(self, ctx: commands.Context, embed: discord.Embed) -> None:
        try:
            await ctx.author.send(embed=embed)
            if ctx.guild is not None:
                await ctx.send(embed=embeds.success("I sent that to your DMs."))
        except discord.Forbidden:
            await ctx.send(embed=embeds.error("I can't DM you. Notes are private, so I won't show them in a channel. Enable DMs and try again."))

    @commands.group(name="note", invoke_without_command=True)
    async def note(self, ctx: commands.Context) -> None:
        """Private notes (shown by DM). Subcommands: add, list, view, delete."""
        await ctx.send(embed=embeds.make("Notes", f"`{ctx.clean_prefix}note add <title> | <text>`\n`list`, `view <id>`, `delete <id>`\nYour notes are only ever sent to your DMs."))

    @note.command(name="add")
    async def note_add(self, ctx: commands.Context, *, content: str) -> None:
        """Save a note: note add Shopping | milk, eggs, bread"""
        title, _, body = content.partition("|")
        title, body = title.strip(), body.strip()
        if not body:
            title, body = "Untitled", title
        n = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM notes WHERE user_id=?", (ctx.author.id,))
        if n["n"] >= MAX_NOTES:
            await ctx.send(embed=embeds.error(f"You can keep {MAX_NOTES} notes. Delete one first."))
            return
        nid = await self.bot.db.insert("INSERT INTO notes (user_id, title, body, created_at) VALUES (?, ?, ?, ?)", (ctx.author.id, title[:80], body[:1500], time.time()))
        await ctx.send(embed=embeds.success(f"Saved note `#{nid}`."))
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass

    @note.command(name="list")
    async def note_list(self, ctx: commands.Context) -> None:
        """DM you the titles of your notes."""
        rows = await self.bot.db.fetchall("SELECT id, title FROM notes WHERE user_id=? ORDER BY id", (ctx.author.id,))
        await self._dm(ctx, embeds.make("Your notes", "\n".join(f"`#{r['id']}` {r['title']}" for r in rows) or "You have no notes."))

    @note.command(name="view")
    async def note_view(self, ctx: commands.Context, note_id: int) -> None:
        """DM you one note."""
        row = await self.bot.db.fetchone("SELECT title, body, created_at FROM notes WHERE id=? AND user_id=?", (note_id, ctx.author.id))
        if row is None:
            await ctx.send(embed=embeds.error("You have no note with that number."))
            return
        await self._dm(ctx, embeds.make(row["title"], row["body"], page=f"saved {discord_ts(row['created_at'], 'R')}"))

    @note.command(name="delete")
    async def note_delete(self, ctx: commands.Context, note_id: int) -> None:
        """Delete a note."""
        n = await self.bot.db.execute("DELETE FROM notes WHERE id=? AND user_id=?", (note_id, ctx.author.id))
        await ctx.send(embed=embeds.success("Note deleted.") if n else embeds.error("You have no note with that number."))

    # ---- tags (server-wide saved snippets)
    async def _get_tag(self, ctx: commands.Context, name: str):
        row = await self.bot.db.fetchone("SELECT * FROM tags WHERE guild_id=? AND name=?", (ctx.guild.id, name.lower()))
        if row is None:
            await ctx.send(embed=embeds.error(f"There's no tag called `{name[:32]}`. Try `{ctx.clean_prefix}tag search {name[:20]}`."))
        return row

    @commands.group(name="tag", aliases=["t"], invoke_without_command=True)
    @commands.guild_only()
    async def tag(self, ctx: commands.Context, *, name: str) -> None:
        """Show a saved tag: tag <name>. Subcommands: create, edit, delete, list, info, raw, search, random."""
        row = await self._get_tag(ctx, name)
        if row is None:
            return
        await self.bot.db.execute("UPDATE tags SET uses=uses+1 WHERE guild_id=? AND name=?", (ctx.guild.id, row["name"]))
        await ctx.send(row["content"], allowed_mentions=NO_MENTIONS)

    @tag.command(name="create", aliases=["add"])
    @commands.guild_only()
    async def tag_create(self, ctx: commands.Context, name: str, *, content: str) -> None:
        """Create a tag: tag create rules Be kind to each other."""
        name = name.lower()
        if not TAG_NAME.fullmatch(name) or name in ("create", "add", "edit", "delete", "list", "info", "raw", "search", "random"):
            await ctx.send(embed=embeds.error("Tag names are 1-32 characters of letters, digits, `-` or `_` and can't be a subcommand name."))
            return
        count = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM tags WHERE guild_id=?", (ctx.guild.id,))
        if count["n"] >= MAX_TAGS:
            await ctx.send(embed=embeds.error("This server reached its tag limit."))
            return
        exists = await self.bot.db.fetchone("SELECT 1 FROM tags WHERE guild_id=? AND name=?", (ctx.guild.id, name))
        if exists:
            await ctx.send(embed=embeds.error("That tag already exists."))
            return
        await self.bot.db.execute("INSERT INTO tags (guild_id, name, content, owner_id, created_at) VALUES (?, ?, ?, ?, ?)",
                                  (ctx.guild.id, name, content[:1800], ctx.author.id, time.time()))
        await ctx.send(embed=embeds.notice(f"Tag `{name}` created. Show it with `{ctx.clean_prefix}tag {name}`.", "plus"))

    async def _can_manage(self, ctx: commands.Context, row) -> bool:
        if row["owner_id"] == ctx.author.id or ctx.author.guild_permissions.manage_messages:
            return True
        await ctx.send(embed=embeds.error("Only the tag owner or a moderator can do that."))
        return False

    @tag.command(name="edit")
    @commands.guild_only()
    async def tag_edit(self, ctx: commands.Context, name: str, *, content: str) -> None:
        """Change a tag's text (owner or moderators)."""
        row = await self._get_tag(ctx, name)
        if row and await self._can_manage(ctx, row):
            await self.bot.db.execute("UPDATE tags SET content=? WHERE guild_id=? AND name=?", (content[:1800], ctx.guild.id, row["name"]))
            await ctx.send(embed=embeds.success(f"Tag `{row['name']}` updated."))

    @tag.command(name="delete", aliases=["remove"])
    @commands.guild_only()
    async def tag_delete(self, ctx: commands.Context, name: str) -> None:
        """Delete a tag (owner or moderators)."""
        row = await self._get_tag(ctx, name)
        if row and await self._can_manage(ctx, row):
            await self.bot.db.execute("DELETE FROM tags WHERE guild_id=? AND name=?", (ctx.guild.id, row["name"]))
            await ctx.send(embed=embeds.notice(f"Tag `{row['name']}` deleted.", "trash"))

    @tag.command(name="list", aliases=["all"])
    @commands.guild_only()
    async def tag_list(self, ctx: commands.Context) -> None:
        """List this server's tags."""
        rows = await self.bot.db.fetchall("SELECT name FROM tags WHERE guild_id=? ORDER BY name", (ctx.guild.id,))
        await ctx.send(embed=embeds.make(f"Tags ({len(rows)})", truncate(", ".join(f"`{r['name']}`" for r in rows) or "No tags yet.", 3900)))

    @tag.command(name="info")
    @commands.guild_only()
    async def tag_info(self, ctx: commands.Context, name: str) -> None:
        """Show who made a tag and how often it was used."""
        row = await self._get_tag(ctx, name)
        if row:
            await ctx.send(embed=embeds.make(f"Tag: {row['name']}", fields=[("Owner", f"<@{row['owner_id']}>", True), ("Uses", str(row["uses"]), True), ("Created", discord_ts(row["created_at"]), True)]))

    @tag.command(name="raw")
    @commands.guild_only()
    async def tag_raw(self, ctx: commands.Context, name: str) -> None:
        """Show a tag's raw text in a code block."""
        row = await self._get_tag(ctx, name)
        if row:
            await ctx.send(embed=embeds.make(f"Raw: {row['name']}", f"```\n{row['content'].replace('```', chr(96) * 2 + chr(8203) + chr(96))}\n```"))

    @tag.command(name="search")
    @commands.guild_only()
    async def tag_search(self, ctx: commands.Context, *, word: str) -> None:
        """Search tags by name."""
        like = "%" + word.lower().replace("%", "").replace("_", "") + "%"
        rows = await self.bot.db.fetchall("SELECT name FROM tags WHERE guild_id=? AND name LIKE ? ORDER BY name LIMIT 30", (ctx.guild.id, like))
        await ctx.send(embed=embeds.make("Tag search", ", ".join(f"`{r['name']}`" for r in rows) or "No matches."))

    @tag.command(name="random")
    @commands.guild_only()
    async def tag_random(self, ctx: commands.Context) -> None:
        """Show a random tag."""
        row = await self.bot.db.fetchone("SELECT * FROM tags WHERE guild_id=? ORDER BY RANDOM() LIMIT 1", (ctx.guild.id,))
        if row is None:
            await ctx.send(embed=embeds.error("This server has no tags yet."))
            return
        await ctx.send(f"**{row['name']}**\n{row['content']}", allowed_mentions=NO_MENTIONS)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Productivity(bot))
