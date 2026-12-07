from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta
from typing import Callable, Optional

import discord
from discord.ext import commands, tasks

from .. import embeds
from ..checks import hierarchy_problem
from ..ui import confirm
from ..utils import clamp, discord_ts, fmt_duration, parse_duration, truncate

log = logging.getLogger("cyrox.modplus")
NO_REASON = "No reason provided"
NO_MENTIONS = discord.AllowedMentions.none()


def _audit(ctx: commands.Context, reason: str) -> str:
    return truncate(f"{ctx.author} ({ctx.author.id}): {reason}", 500)


class ModerationPlus(commands.Cog):
    category = "moderation"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.unban_loop.start()

    async def cog_unload(self) -> None:
        self.unban_loop.cancel()

    # ---- case history (every moderation event from every module is recorded)
    @commands.Cog.listener()
    async def on_cyrox_modlog(self, guild: discord.Guild, action: str, target, moderator, reason: Optional[str]) -> None:
        uid = getattr(target, "id", None)
        if uid:
            await self.bot.db.insert("INSERT INTO mod_cases (guild_id, user_id, moderator_id, action, reason, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                                     (guild.id, uid, getattr(moderator, "id", 0), action[:60], (reason or NO_REASON)[:500], time.time()))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def case(self, ctx: commands.Context, case_id: int) -> None:
        """Show one moderation case."""
        row = await self.bot.db.fetchone("SELECT * FROM mod_cases WHERE id=? AND guild_id=?", (case_id, ctx.guild.id))
        if row is None:
            await ctx.send(embed=embeds.error("No such case in this server."))
            return
        await ctx.send(embed=embeds.make(f"Case #{row['id']}: {row['action']}", fields=[
            ("Member", f"<@{row['user_id']}> (`{row['user_id']}`)", True), ("Moderator", f"<@{row['moderator_id']}>", True),
            ("When", discord_ts(row["created_at"]), True), ("Reason", truncate(row["reason"], 900), False)]))

    @commands.command(aliases=["history", "cases"])
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def modlogs(self, ctx: commands.Context, user: discord.User) -> None:
        """Show the latest 15 moderation cases for a user."""
        rows = await self.bot.db.fetchall("SELECT id, action, reason, created_at FROM mod_cases WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 15", (ctx.guild.id, user.id))
        text = "\n".join(f"`#{r['id']}` **{r['action']}** {discord_ts(r['created_at'], 'R')}\n{truncate(r['reason'], 100)}" for r in rows)
        await ctx.send(embed=embeds.make(f"Moderation history: {user}", text or "No cases on record."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def reason(self, ctx: commands.Context, case_id: int, *, text: str) -> None:
        """Change the reason of a case."""
        n = await self.bot.db.execute("UPDATE mod_cases SET reason=? WHERE id=? AND guild_id=?", (text[:500], case_id, ctx.guild.id))
        await ctx.send(embed=embeds.success(f"Updated the reason of case `#{case_id}`.") if n else embeds.error("No such case in this server."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def delcase(self, ctx: commands.Context, case_id: int) -> None:
        """Delete a case from the history."""
        n = await self.bot.db.execute("DELETE FROM mod_cases WHERE id=? AND guild_id=?", (case_id, ctx.guild.id))
        await ctx.send(embed=embeds.success(f"Deleted case `#{case_id}`.") if n else embeds.error("No such case in this server."))

    # ---- staff notes
    @commands.group(name="modnote", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def modnote(self, ctx: commands.Context) -> None:
        """Private staff notes about members. Subcommands: add, list, delete."""
        await ctx.send(embed=embeds.make("Staff notes", f"`{ctx.clean_prefix}modnote add @member <note>`\n`list @member`, `delete <id>`"))

    @modnote.command(name="add")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def modnote_add(self, ctx: commands.Context, user: discord.User, *, note: str) -> None:
        """Add a staff note about a member."""
        nid = await self.bot.db.insert("INSERT INTO mod_notes (guild_id, user_id, moderator_id, note, created_at) VALUES (?, ?, ?, ?, ?)",
                                       (ctx.guild.id, user.id, ctx.author.id, note[:500], time.time()))
        await ctx.send(embed=embeds.success(f"Saved staff note `#{nid}` for **{user}**."))

    @modnote.command(name="list")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def modnote_list(self, ctx: commands.Context, user: discord.User) -> None:
        """List the staff notes about a member."""
        rows = await self.bot.db.fetchall("SELECT id, moderator_id, note, created_at FROM mod_notes WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 15", (ctx.guild.id, user.id))
        text = "\n".join(f"`#{r['id']}` {truncate(r['note'], 150)}\n by <@{r['moderator_id']}> {discord_ts(r['created_at'], 'R')}" for r in rows)
        await ctx.send(embed=embeds.make(f"Staff notes: {user}", text or "No notes."))

    @modnote.command(name="delete")
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def modnote_delete(self, ctx: commands.Context, note_id: int) -> None:
        """Delete a staff note by its number."""
        n = await self.bot.db.execute("DELETE FROM mod_notes WHERE id=? AND guild_id=?", (note_id, ctx.guild.id))
        await ctx.send(embed=embeds.success("Note deleted.") if n else embeds.error("No such note."))

    # ---- bans
    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def softban(self, ctx: commands.Context, member: discord.Member, *, reason: str = NO_REASON) -> None:
        """Ban and instantly unban a member to delete their last 7 days of messages."""
        problem = hierarchy_problem(ctx, member, "softban")
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        await ctx.guild.ban(member, reason=_audit(ctx, "Softban: " + reason), delete_message_seconds=604800)
        await ctx.guild.unban(member, reason="Softban: unbanning")
        self.bot.dispatch("cyrox_modlog", ctx.guild, "Softban", member, ctx.author, reason)
        await ctx.send(embed=embeds.notice(f"Softbanned **{member}**. Their recent messages were deleted and they can rejoin.", "ban"))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def tempban(self, ctx: commands.Context, member: discord.Member, duration: str, *, reason: str = NO_REASON) -> None:
        """Ban a member for a while: tempban @member 3d spamming"""
        seconds = parse_duration(duration)
        if seconds is None or seconds > 365 * 86400:
            await ctx.send(embed=embeds.error("Use a duration from `1m` to `365d`, like `3d` or `12h`."))
            return
        problem = hierarchy_problem(ctx, member, "ban")
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        await ctx.guild.ban(member, reason=_audit(ctx, f"Tempban {fmt_duration(seconds)}: {reason}"))
        await self.bot.db.execute("INSERT INTO temp_bans (guild_id, user_id, unban_at) VALUES (?, ?, ?) ON CONFLICT(guild_id, user_id) DO UPDATE SET unban_at=excluded.unban_at",
                                  (ctx.guild.id, member.id, time.time() + seconds))
        self.bot.dispatch("cyrox_modlog", ctx.guild, f"Tempban ({fmt_duration(seconds)})", member, ctx.author, reason)
        await ctx.send(embed=embeds.notice(f"Banned **{member}** for **{fmt_duration(seconds)}**.", "ban"))

    @tasks.loop(seconds=60)
    async def unban_loop(self) -> None:
        for row in await self.bot.db.fetchall("SELECT guild_id, user_id FROM temp_bans WHERE unban_at<=?", (time.time(),)):
            guild = self.bot.get_guild(row["guild_id"])
            if guild is not None:
                try:
                    await guild.unban(discord.Object(id=row["user_id"]), reason="Temporary ban expired")
                    self.bot.dispatch("cyrox_modlog", guild, "Unban (temp ban expired)", discord.Object(id=row["user_id"]), guild.me, "Temporary ban expired")
                except discord.NotFound:
                    pass
                except discord.HTTPException:
                    log.warning("Could not unban %s in %s", row["user_id"], row["guild_id"])
                    continue
            await self.bot.db.execute("DELETE FROM temp_bans WHERE guild_id=? AND user_id=?", (row["guild_id"], row["user_id"]))

    @unban_loop.before_loop
    async def _wait(self) -> None:
        await self.bot.wait_until_ready()

    @commands.command(aliases=["banlist"])
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def bans(self, ctx: commands.Context) -> None:
        """Show the 20 most recent bans."""
        lines = [f"**{e.user}** (`{e.user.id}`): {truncate(e.reason or NO_REASON, 80)}" async for e in ctx.guild.bans(limit=20)]
        await ctx.send(embed=embeds.make("Recent bans", "\n".join(lines) or "Nobody is banned."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def baninfo(self, ctx: commands.Context, user: discord.User) -> None:
        """Show why a user was banned."""
        try:
            entry = await ctx.guild.fetch_ban(user)
        except discord.NotFound:
            await ctx.send(embed=embeds.error(f"**{user}** is not banned."))
            return
        await ctx.send(embed=embeds.make(f"Ban: {user}", truncate(entry.reason or NO_REASON, 1000), thumbnail=user.display_avatar.url))

    # ---- voice moderation
    async def _vc_action(self, ctx: commands.Context, member: discord.Member, **kwargs) -> bool:
        if member.voice is None:
            await ctx.send(embed=embeds.error(f"{member.display_name} isn't in a voice channel."))
            return False
        await member.edit(reason=f"By {ctx.author}", **kwargs)
        return True

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(move_members=True)
    @commands.bot_has_permissions(move_members=True)
    async def vckick(self, ctx: commands.Context, member: discord.Member) -> None:
        """Disconnect a member from their voice channel."""
        if await self._vc_action(ctx, member, voice_channel=None):
            await ctx.send(embed=embeds.success(f"Disconnected **{member.display_name}** from voice."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(mute_members=True)
    @commands.bot_has_permissions(mute_members=True)
    async def vcmute(self, ctx: commands.Context, member: discord.Member) -> None:
        """Server-mute a member in voice."""
        if await self._vc_action(ctx, member, mute=True):
            await ctx.send(embed=embeds.notice(f"Muted **{member.display_name}** in voice.", "mute"))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(mute_members=True)
    @commands.bot_has_permissions(mute_members=True)
    async def vcunmute(self, ctx: commands.Context, member: discord.Member) -> None:
        """Remove a member's server mute in voice."""
        if await self._vc_action(ctx, member, mute=False):
            await ctx.send(embed=embeds.notice(f"Unmuted **{member.display_name}** in voice.", "volume"))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(deafen_members=True)
    @commands.bot_has_permissions(deafen_members=True)
    async def vcdeafen(self, ctx: commands.Context, member: discord.Member) -> None:
        """Server-deafen a member in voice."""
        if await self._vc_action(ctx, member, deafen=True):
            await ctx.send(embed=embeds.success(f"Deafened **{member.display_name}** in voice."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(deafen_members=True)
    @commands.bot_has_permissions(deafen_members=True)
    async def vcundeafen(self, ctx: commands.Context, member: discord.Member) -> None:
        """Remove a member's server deafen in voice."""
        if await self._vc_action(ctx, member, deafen=False):
            await ctx.send(embed=embeds.success(f"Undeafened **{member.display_name}** in voice."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(move_members=True)
    @commands.bot_has_permissions(move_members=True)
    async def vcmove(self, ctx: commands.Context, member: discord.Member, channel: discord.VoiceChannel) -> None:
        """Move a member to another voice channel."""
        if await self._vc_action(ctx, member, voice_channel=channel):
            await ctx.send(embed=embeds.success(f"Moved **{member.display_name}** to {channel.mention}."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(move_members=True)
    @commands.bot_has_permissions(move_members=True)
    async def vcmoveall(self, ctx: commands.Context, source: discord.VoiceChannel, destination: discord.VoiceChannel) -> None:
        """Move everyone from one voice channel to another."""
        moved = 0
        for m in list(source.members):
            try:
                await m.move_to(destination, reason=f"Moveall by {ctx.author}")
                moved += 1
            except discord.HTTPException:
                pass
        await ctx.send(embed=embeds.success(f"Moved {moved} member(s) to {destination.mention}."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(move_members=True)
    @commands.bot_has_permissions(move_members=True)
    async def vcdisconnectall(self, ctx: commands.Context, channel: Optional[discord.VoiceChannel] = None) -> None:
        """Disconnect everyone from a voice channel (yours by default)."""
        channel = channel or (ctx.author.voice.channel if ctx.author.voice else None)
        if channel is None:
            await ctx.send(embed=embeds.error("Name a voice channel or join one first."))
            return
        if not await confirm(ctx, f"Disconnect all {len(channel.members)} member(s) from {channel.mention}?"):
            return
        count = 0
        for m in list(channel.members):
            try:
                await m.move_to(None, reason=f"Disconnect-all by {ctx.author}")
                count += 1
            except discord.HTTPException:
                pass
        await ctx.send(embed=embeds.success(f"Disconnected {count} member(s)."))

    # ---- channel safety
    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_roles=True, manage_channels=True)
    async def hide(self, ctx: commands.Context, channel: Optional[discord.abc.GuildChannel] = None) -> None:
        """Hide a channel from @everyone."""
        channel = channel or ctx.channel
        ow = channel.overwrites_for(ctx.guild.default_role)
        ow.view_channel = False
        await channel.set_permissions(ctx.guild.default_role, overwrite=ow, reason=f"Hide by {ctx.author}")
        await ctx.send(embed=embeds.notice(f"Hid **{channel.name}** from @everyone.", "lock"))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_roles=True, manage_channels=True)
    async def unhide(self, ctx: commands.Context, channel: Optional[discord.abc.GuildChannel] = None) -> None:
        """Make a hidden channel visible to @everyone again."""
        channel = channel or ctx.channel
        ow = channel.overwrites_for(ctx.guild.default_role)
        ow.view_channel = None
        await channel.set_permissions(ctx.guild.default_role, overwrite=ow, reason=f"Unhide by {ctx.author}")
        await ctx.send(embed=embeds.notice(f"**{channel.name}** is visible again.", "unlock"))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def nuke(self, ctx: commands.Context) -> None:
        """Delete every message in this channel by cloning it (asks for confirmation)."""
        if not await confirm(ctx, f"Clone and delete {ctx.channel.mention}? All its messages will be gone for good."):
            return
        position = ctx.channel.position
        new = await ctx.channel.clone(reason=f"Nuke by {ctx.author}")
        await ctx.channel.delete(reason=f"Nuke by {ctx.author}")
        await new.edit(position=position)
        await new.send(embed=embeds.make("💥 Channel nuked", f"Cleaned by {ctx.author.mention}."))

    async def _set_all_text(self, ctx: commands.Context, value: Optional[bool]) -> int:
        done = 0
        for ch in ctx.guild.text_channels:
            ow = ch.overwrites_for(ctx.guild.default_role)
            if ow.send_messages is value:
                continue
            ow.send_messages = value
            try:
                await ch.set_permissions(ctx.guild.default_role, overwrite=ow, reason=f"{'Lockall' if value is False else 'Unlockall'} by {ctx.author}")
                done += 1
            except discord.HTTPException:
                pass
            await asyncio.sleep(0.3)
        return done

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @commands.bot_has_permissions(manage_roles=True, manage_channels=True)
    async def lockall(self, ctx: commands.Context) -> None:
        """Lock every text channel for @everyone (raid response, asks for confirmation)."""
        if await confirm(ctx, "Lock **every** text channel for @everyone?"):
            await ctx.send(embed=embeds.success(f"Locked {await self._set_all_text(ctx, False)} channel(s). Undo with `unlockall`."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    @commands.bot_has_permissions(manage_roles=True, manage_channels=True)
    async def unlockall(self, ctx: commands.Context) -> None:
        """Unlock every text channel for @everyone (asks for confirmation)."""
        if await confirm(ctx, "Unlock **every** text channel for @everyone?"):
            await ctx.send(embed=embeds.success(f"Unlocked {await self._set_all_text(ctx, None)} channel(s)."))

    # ---- purge variants
    async def _purge(self, ctx: commands.Context, amount: int, check: Optional[Callable], what: str, **kwargs) -> None:
        amount = clamp(amount, 1, 500)
        deleted = await ctx.channel.purge(limit=amount, check=check, **kwargs)
        await ctx.send(embed=embeds.success(f"Deleted {len(deleted)} {what}."), delete_after=5)

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def purgebots(self, ctx: commands.Context, amount: int = 100) -> None:
        """Delete recent messages sent by bots (scans up to 500)."""
        await self._purge(ctx, amount, lambda m: m.author.bot, "bot message(s)")

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def purgelinks(self, ctx: commands.Context, amount: int = 100) -> None:
        """Delete recent messages that contain links."""
        await self._purge(ctx, amount, lambda m: "http://" in m.content or "https://" in m.content, "message(s) with links")

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def purgeimages(self, ctx: commands.Context, amount: int = 100) -> None:
        """Delete recent messages that contain attachments or images."""
        await self._purge(ctx, amount, lambda m: bool(m.attachments) or any(e.type == "image" for e in m.embeds), "message(s) with images")

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def purgeembeds(self, ctx: commands.Context, amount: int = 100) -> None:
        """Delete recent messages that contain embeds."""
        await self._purge(ctx, amount, lambda m: bool(m.embeds), "message(s) with embeds")

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def purgecontains(self, ctx: commands.Context, text: str, amount: int = 100) -> None:
        """Delete recent messages containing text: purgecontains "bad word" 200"""
        needle = text.lower()
        await self._purge(ctx, amount, lambda m: needle in m.content.lower(), f"message(s) containing `{truncate(text, 30)}`")

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def purgeafter(self, ctx: commands.Context, message: discord.Message) -> None:
        """Delete every message after the given message (ID or link, up to 500)."""
        if message.channel.id != ctx.channel.id:
            await ctx.send(embed=embeds.error("That message is in a different channel."))
            return
        await self._purge(ctx, 500, None, "message(s)", after=message)

    # ---- messages
    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    async def pin(self, ctx: commands.Context, message: Optional[discord.Message] = None) -> None:
        """Pin a message: reply to it with `pin`, or give its ID or link."""
        message = message or (ctx.message.reference.resolved if ctx.message.reference and isinstance(ctx.message.reference.resolved, discord.Message) else None)
        if message is None:
            await ctx.send(embed=embeds.error("Reply to a message or give its ID."))
            return
        await message.pin(reason=f"Pinned by {ctx.author}")
        await ctx.send(embed=embeds.notice("Message pinned.", "pin"))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    async def unpin(self, ctx: commands.Context, message: Optional[discord.Message] = None) -> None:
        """Unpin a message: reply to it with `unpin`, or give its ID or link."""
        message = message or (ctx.message.reference.resolved if ctx.message.reference and isinstance(ctx.message.reference.resolved, discord.Message) else None)
        if message is None:
            await ctx.send(embed=embeds.error("Reply to a message or give its ID."))
            return
        await message.unpin(reason=f"Unpinned by {ctx.author}")
        await ctx.send(embed=embeds.notice("Message unpinned.", "pin"))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def say(self, ctx: commands.Context, channel: Optional[discord.TextChannel], *, text: str) -> None:
        """Make me say something: say [#channel] <text> (no pings)."""
        target = channel or ctx.channel
        if not target.permissions_for(ctx.author).send_messages:
            await ctx.send(embed=embeds.error("You can't send messages in that channel."))
            return
        await target.send(text[:1900], allowed_mentions=NO_MENTIONS)
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def announce(self, ctx: commands.Context, channel: discord.TextChannel, *, content: str) -> None:
        """Post an announcement embed: announce #news Title | Message text"""
        title, _, body = content.partition("|")
        if not body.strip():
            title, body = "Announcement", title
        if not channel.permissions_for(ctx.author).send_messages:
            await ctx.send(embed=embeds.error("You can't send messages in that channel."))
            return
        await channel.send(embed=embeds.make(truncate(title.strip(), 250), truncate(body.strip(), 3900)), allowed_mentions=NO_MENTIONS)
        await ctx.send(embed=embeds.success(f"Announcement posted in {channel.mention}."))

    @commands.command(name="embed")
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def embed_cmd(self, ctx: commands.Context, *, content: str) -> None:
        """Send an embed here: embed Title | Description"""
        title, _, body = content.partition("|")
        if not body.strip():
            title, body = "", title
        await ctx.send(embed=embeds.make(truncate(title.strip(), 250) or None, truncate(body.strip(), 3900)), allowed_mentions=NO_MENTIONS)
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass

    # ---- member maintenance
    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_nicknames=True)
    @commands.bot_has_permissions(manage_nicknames=True)
    async def dehoist(self, ctx: commands.Context) -> None:
        """Rename up to 50 members whose names start with a symbol to hoist above others."""
        changed = 0
        for m in ctx.guild.members:
            name = m.display_name
            if changed >= 50:
                break
            if name and not name[0].isalnum() and m.id != ctx.guild.owner_id and m.top_role < ctx.guild.me.top_role:
                new = name.lstrip("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~ \u200b") or "Dehoisted"
                try:
                    await m.edit(nick=new[:32], reason=f"Dehoist by {ctx.author}")
                    changed += 1
                    await asyncio.sleep(0.3)
                except discord.HTTPException:
                    pass
        await ctx.send(embed=embeds.success(f"Dehoisted {changed} member(s)."))

    @commands.command(aliases=["resetnick"])
    @commands.guild_only()
    @commands.has_permissions(manage_nicknames=True)
    @commands.bot_has_permissions(manage_nicknames=True)
    async def nickreset(self, ctx: commands.Context, member: discord.Member) -> None:
        """Remove a member's nickname."""
        problem = hierarchy_problem(ctx, member, "rename") if member.id != ctx.author.id else None
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        await member.edit(nick=None, reason=f"Nickname reset by {ctx.author}")
        await ctx.send(embed=embeds.success(f"Reset the nickname of **{member.name}**."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(kick_members=True)
    @commands.bot_has_permissions(kick_members=True)
    async def prune(self, ctx: commands.Context, days: int = 30) -> None:
        """Kick members inactive for N days who have no roles (7-30). Shows a count first."""
        days = clamp(days, 7, 30)
        count = await ctx.guild.estimate_pruned_members(days=days)
        if count == 0:
            await ctx.send(embed=embeds.make("Prune", f"Nobody would be pruned at {days} days."))
            return
        if not await confirm(ctx, f"Kick **{count}** member(s) who have been inactive for {days}+ days and have no roles?"):
            return
        pruned = await ctx.guild.prune_members(days=days, compute_prune_count=True, reason=f"Prune by {ctx.author}")
        await ctx.send(embed=embeds.success(f"Pruned {pruned} member(s)."))

    @commands.command(aliases=["timedout"])
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def timeouts(self, ctx: commands.Context) -> None:
        """List members who are currently timed out."""
        now = discord.utils.utcnow()
        lines = [f"{m.mention}: ends {discord_ts(m.timed_out_until, 'R')}" for m in ctx.guild.members if m.timed_out_until and m.timed_out_until > now]
        await ctx.send(embed=embeds.make("Timed-out members", "\n".join(lines[:40]) or "Nobody is timed out."))

    # ---- automatic punishment for repeated warnings
    @commands.Cog.listener()
    async def on_cyrox_warn(self, guild: discord.Guild, member: discord.Member, count: int, moderator) -> None:
        row = await self.bot.db.fetchone("SELECT action, duration FROM warn_actions WHERE guild_id=? AND count=?", (guild.id, count))
        if row is None or member.id == guild.owner_id or member.top_role >= guild.me.top_role:
            return
        reason = f"Reached {count} warnings"
        try:
            if row["action"] == "timeout":
                await member.timeout(timedelta(seconds=row["duration"] or 3600), reason=reason)
            elif row["action"] == "kick":
                await member.kick(reason=reason)
            elif row["action"] == "ban":
                await guild.ban(member, reason=reason)
        except discord.HTTPException:
            return
        self.bot.dispatch("cyrox_modlog", guild, f"Auto {row['action']}", member, guild.me, reason)

    @commands.group(name="warnaction", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def warnaction(self, ctx: commands.Context) -> None:
        """Show automatic punishments for warning counts."""
        rows = await self.bot.db.fetchall("SELECT count, action, duration FROM warn_actions WHERE guild_id=? ORDER BY count", (ctx.guild.id,))
        text = "\n".join(f"**{r['count']}** warning(s) → {r['action']}" + (f" for {fmt_duration(r['duration'])}" if r["action"] == "timeout" else "") for r in rows)
        await ctx.send(embed=embeds.make("Warning actions", text or f"None set. Example: `{ctx.clean_prefix}warnaction set 3 timeout 1h`"))

    @warnaction.command(name="set")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def warnaction_set(self, ctx: commands.Context, count: int, action: str, duration: str = "1h") -> None:
        """Punish automatically at a warning count: warnaction set 3 timeout 1h (timeout, kick or ban)."""
        action = action.lower()
        seconds = parse_duration(duration) or 3600
        if action not in ("timeout", "kick", "ban") or not 1 <= count <= 50 or seconds > 28 * 86400:
            await ctx.send(embed=embeds.error("Use a count of 1-50, an action of `timeout`, `kick` or `ban`, and a timeout of up to 28 days."))
            return
        await self.bot.db.execute("INSERT INTO warn_actions (guild_id, count, action, duration) VALUES (?, ?, ?, ?) "
                                  "ON CONFLICT(guild_id, count) DO UPDATE SET action=excluded.action, duration=excluded.duration", (ctx.guild.id, count, action, seconds))
        await ctx.send(embed=embeds.success(f"At **{count}** warning(s) I will {action} the member."))

    @warnaction.command(name="remove")
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def warnaction_remove(self, ctx: commands.Context, count: int) -> None:
        """Remove the automatic punishment at a warning count."""
        n = await self.bot.db.execute("DELETE FROM warn_actions WHERE guild_id=? AND count=?", (ctx.guild.id, count))
        await ctx.send(embed=embeds.success("Removed.") if n else embeds.error("Nothing is set at that count."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ModerationPlus(bot))
