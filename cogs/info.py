from __future__ import annotations

import io
import random
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional, Tuple

import discord
from discord.ext import commands
from PIL import Image

from .. import colorfx, embeds
from ..datefx import snowflake_time
from ..utils import discord_ts, truncate

SNIPE_TTL = 600


def _list_embed(title: str, items, empty: str, limit: int = 3800) -> discord.Embed:
    text = truncate(", ".join(items), limit) if items else empty
    return embeds.make(f"{title} ({len(items)})", text)


class Info(commands.Cog):
    category = "utility"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._deleted: Dict[int, Deque[Tuple[int, str, float, int]]] = defaultdict(lambda: deque(maxlen=5))
        self._edited: Dict[int, Deque[Tuple[int, str, str, float]]] = defaultdict(lambda: deque(maxlen=5))

    # ---- snipe cache (kept in memory only, for 10 minutes)
    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.guild and not message.author.bot and (message.content or message.attachments):
            self._deleted[message.channel.id].append((message.author.id, message.content or "", time.time(), len(message.attachments)))

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.guild and not after.author.bot and before.content != after.content and before.content:
            self._edited[after.channel.id].append((after.author.id, before.content, after.content, time.time()))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def snipe(self, ctx: commands.Context) -> None:
        """Show the last deleted message in this channel (staff only, kept 10 minutes)."""
        rows = [r for r in self._deleted[ctx.channel.id] if time.time() - r[2] < SNIPE_TTL]
        if not rows:
            await ctx.send(embed=embeds.make("Snipe", "Nothing was deleted here recently."))
            return
        uid, content, at, files = rows[-1]
        await ctx.send(embed=embeds.make("🕵️ Deleted message", truncate(content or "*no text*", 3500), fields=[
            ("Author", f"<@{uid}>", True), ("Deleted", discord_ts(at), True), ("Attachments", str(files), True)]))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def editsnipe(self, ctx: commands.Context) -> None:
        """Show the last edited message in this channel (staff only, kept 10 minutes)."""
        rows = [r for r in self._edited[ctx.channel.id] if time.time() - r[3] < SNIPE_TTL]
        if not rows:
            await ctx.send(embed=embeds.make("Edit snipe", "Nothing was edited here recently."))
            return
        uid, before, after, at = rows[-1]
        await ctx.send(embed=embeds.make("✏️ Edited message", fields=[("Author", f"<@{uid}>", True), ("Edited", discord_ts(at), True),
                                                                      ("Before", truncate(before, 1000), False), ("After", truncate(after, 1000), False)]))

    # ---- lists
    @commands.command()
    @commands.guild_only()
    async def roles(self, ctx: commands.Context) -> None:
        """List every role in the server."""
        await ctx.send(embed=_list_embed("Roles", [r.mention for r in reversed(ctx.guild.roles) if not r.is_default()], "No roles."))

    @commands.command()
    @commands.guild_only()
    async def channels(self, ctx: commands.Context) -> None:
        """Show the channel layout of the server."""
        g = ctx.guild
        lines = []
        for cat in g.categories:
            lines.append(f"**{cat.name}**: " + (", ".join(c.mention for c in cat.channels) or "empty"))
        loose = [c.mention for c in g.channels if c.category is None and not isinstance(c, discord.CategoryChannel)]
        if loose:
            lines.insert(0, "**No category**: " + ", ".join(loose))
        await ctx.send(embed=embeds.make(f"Channels ({len(g.channels)})", truncate("\n".join(lines) or "No channels.", 3900)))

    @commands.command(aliases=["emotes"])
    @commands.guild_only()
    async def emojis(self, ctx: commands.Context) -> None:
        """List the custom emoji of this server."""
        await ctx.send(embed=_list_embed("Emoji", [str(e) for e in ctx.guild.emojis], "This server has no custom emoji."))

    @commands.command()
    @commands.guild_only()
    async def stickers(self, ctx: commands.Context) -> None:
        """List the stickers of this server."""
        await ctx.send(embed=_list_embed("Stickers", [f"`{s.name}`" for s in ctx.guild.stickers], "This server has no stickers."))

    @commands.command()
    @commands.guild_only()
    async def boosters(self, ctx: commands.Context) -> None:
        """List the members boosting this server."""
        await ctx.send(embed=_list_embed("Boosters", [m.mention for m in ctx.guild.premium_subscribers], "Nobody is boosting yet."))

    @commands.command()
    @commands.guild_only()
    async def bots(self, ctx: commands.Context) -> None:
        """List the bots in this server."""
        await ctx.send(embed=_list_embed("Bots", [m.mention for m in ctx.guild.members if m.bot], "No bots here."))

    @commands.command()
    @commands.guild_only()
    async def admins(self, ctx: commands.Context) -> None:
        """List members with the Administrator permission."""
        await ctx.send(embed=_list_embed("Administrators", [m.mention for m in ctx.guild.members if not m.bot and m.guild_permissions.administrator], "None."))

    @commands.command(name="modlist", aliases=["mods", "stafflist"])
    @commands.guild_only()
    async def staff(self, ctx: commands.Context) -> None:
        """List members who can moderate (kick, ban, manage messages or timeout)."""
        def is_mod(m: discord.Member) -> bool:
            p = m.guild_permissions
            return p.administrator or p.kick_members or p.ban_members or p.manage_messages or p.moderate_members
        await ctx.send(embed=_list_embed("Staff", [m.mention for m in ctx.guild.members if not m.bot and is_mod(m)], "None."))

    @commands.command()
    @commands.guild_only()
    async def inrole(self, ctx: commands.Context, *, role: discord.Role) -> None:
        """List the members who have a role."""
        await ctx.send(embed=_list_embed(f"Members with {role.name}", [m.mention for m in role.members], "Nobody has this role."))

    @commands.command(aliases=["vcusers"])
    @commands.guild_only()
    async def voiceusers(self, ctx: commands.Context) -> None:
        """Show who is in which voice channel right now."""
        lines = [f"🔊 **{vc.name}**: " + ", ".join(m.mention for m in vc.members) for vc in ctx.guild.voice_channels if vc.members]
        await ctx.send(embed=embeds.make("Voice channels", "\n".join(lines) or "Nobody is in voice right now."))

    @commands.command()
    @commands.guild_only()
    async def oldest(self, ctx: commands.Context) -> None:
        """Show the 10 members who joined first."""
        members = sorted((m for m in ctx.guild.members if m.joined_at), key=lambda m: m.joined_at)[:10]
        await ctx.send(embed=embeds.make("Oldest members", "\n".join(f"**{i}.** {m.mention} {discord_ts(m.joined_at, 'D')}" for i, m in enumerate(members, 1)) or "No data."))

    @commands.command()
    @commands.guild_only()
    async def newest(self, ctx: commands.Context) -> None:
        """Show the 10 members who joined last."""
        members = sorted((m for m in ctx.guild.members if m.joined_at), key=lambda m: m.joined_at, reverse=True)[:10]
        await ctx.send(embed=embeds.make("Newest members", "\n".join(f"**{i}.** {m.mention} {discord_ts(m.joined_at, 'R')}" for i, m in enumerate(members, 1)) or "No data."))

    @commands.command(aliases=["joinposition"])
    @commands.guild_only()
    async def joinpos(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show a member's join position in this server."""
        member = member or ctx.author
        ordered = sorted((m for m in ctx.guild.members if m.joined_at), key=lambda m: m.joined_at)
        pos = ordered.index(member) + 1 if member in ordered else None
        await ctx.send(embed=embeds.make("Join position", f"{member.mention} was member **#{pos}** of {len(ordered)}." if pos else "I don't know when they joined."))

    @commands.command(aliases=["randomuser"])
    @commands.guild_only()
    async def randommember(self, ctx: commands.Context) -> None:
        """Pick a random member (bots excluded)."""
        humans = [m for m in ctx.guild.members if not m.bot]
        await ctx.send(embed=embeds.make("🎲 Random member", random.choice(humans).mention if humans else "Nobody here."))

    # ---- detail views
    @commands.command()
    @commands.guild_only()
    async def permissions(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show a member's permissions in this channel."""
        member = member or ctx.author
        perms = ctx.channel.permissions_for(member)
        granted = [name.replace("_", " ").title() for name, value in perms if value]
        await ctx.send(embed=embeds.make(f"Permissions: {member.display_name}", truncate(", ".join(granted) or "None", 3900), page=f"in #{ctx.channel.name}"))

    @commands.command()
    @commands.guild_only()
    async def roleinfo(self, ctx: commands.Context, *, role: discord.Role) -> None:
        """Show details about a role."""
        await ctx.send(embed=embeds.make(role.name, color=role.color.value or 0x2B2D31, fields=[
            ("ID", f"`{role.id}`", True), ("Color", str(role.color), True), ("Members", str(len(role.members)), True),
            ("Position", str(role.position), True), ("Hoisted", "Yes" if role.hoist else "No", True), ("Mentionable", "Yes" if role.mentionable else "No", True),
            ("Created", discord_ts(role.created_at), True), ("Managed", "Yes" if role.managed else "No", True)]))

    @commands.command(aliases=["ci"])
    @commands.guild_only()
    async def channelinfo(self, ctx: commands.Context, channel: Optional[discord.abc.GuildChannel] = None) -> None:
        """Show details about a channel (this one by default)."""
        ch = channel or ctx.channel
        fields = [("ID", f"`{ch.id}`", True), ("Type", str(ch.type).title(), True), ("Created", discord_ts(ch.created_at), True),
                  ("Category", ch.category.name if ch.category else "None", True), ("Position", str(ch.position), True)]
        if isinstance(ch, discord.TextChannel):
            fields += [("Topic", truncate(ch.topic or "None", 200), False), ("Slowmode", f"{ch.slowmode_delay}s", True), ("NSFW", "Yes" if ch.is_nsfw() else "No", True)]
        await ctx.send(embed=embeds.make(f"#{ch.name}", fields=fields))

    @commands.command(aliases=["ei"])
    @commands.guild_only()
    async def emojiinfo(self, ctx: commands.Context, emoji: discord.PartialEmoji) -> None:
        """Show details about a custom emoji."""
        if not emoji.is_custom_emoji():
            await ctx.send(embed=embeds.error("That's a standard emoji. Give me a custom server emoji."))
            return
        await ctx.send(embed=embeds.make(f":{emoji.name}:", thumbnail=emoji.url, fields=[
            ("ID", f"`{emoji.id}`", True), ("Animated", "Yes" if emoji.animated else "No", True), ("Created", discord_ts(snowflake_time(emoji.id)), True),
            ("Link", f"[Open]({emoji.url})", True)]))

    @commands.command()
    @commands.guild_only()
    async def banner(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show a member's profile banner."""
        member = member or ctx.author
        user = await self.bot.fetch_user(member.id)
        if user.banner is None:
            await ctx.send(embed=embeds.error(f"{member.display_name} has no banner."))
            return
        await ctx.send(embed=embeds.make(f"{member.display_name}'s banner", image=user.banner.url))

    @commands.command(aliases=["guildicon"])
    @commands.guild_only()
    async def servericon(self, ctx: commands.Context) -> None:
        """Show the server icon."""
        if ctx.guild.icon is None:
            await ctx.send(embed=embeds.error("This server has no icon."))
            return
        await ctx.send(embed=embeds.make(ctx.guild.name, image=ctx.guild.icon.url))

    @commands.command(aliases=["guildbanner"])
    @commands.guild_only()
    async def serverbanner(self, ctx: commands.Context) -> None:
        """Show the server banner."""
        if ctx.guild.banner is None:
            await ctx.send(embed=embeds.error("This server has no banner."))
            return
        await ctx.send(embed=embeds.make(ctx.guild.name, image=ctx.guild.banner.url))

    @commands.command(aliases=["firstmsg"])
    @commands.guild_only()
    @commands.bot_has_permissions(read_message_history=True)
    async def firstmessage(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        """Link to the very first message of a channel."""
        channel = channel or ctx.channel
        async for message in channel.history(limit=1, oldest_first=True):
            await ctx.send(embed=embeds.make("First message", f"[Jump to the first message in {channel.mention}]({message.jump_url})\n"
                                                                f"Sent by {message.author.mention} {discord_ts(message.created_at, 'R')}"))
            return
        await ctx.send(embed=embeds.error("That channel has no messages."))

    @commands.command(aliases=["colour"])
    async def color(self, ctx: commands.Context, *, value: str) -> None:
        """Show a colour swatch and its codes: color #ff8800 / color 255 136 0 / color teal"""
        try:
            rgb = colorfx.parse_color(value)
        except colorfx.ColorError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        buf = io.BytesIO()
        Image.new("RGB", (240, 120), rgb).save(buf, format="PNG")
        buf.seek(0)
        h, s, l = colorfx.to_hsl(rgb)
        await ctx.send(embed=embeds.make(colorfx.to_hex(rgb), color=(rgb[0] << 16) | (rgb[1] << 8) | rgb[2], image="attachment://color.png", fields=[
            ("HEX", f"`{colorfx.to_hex(rgb)}`", True), ("RGB", f"`{rgb[0]}, {rgb[1]}, {rgb[2]}`", True), ("HSL", f"`{h}°, {s}%, {l}%`", True),
            ("Contrast with white", f"{colorfx.contrast_ratio(rgb, (255, 255, 255)):.1f}:1", True), ("Contrast with black", f"{colorfx.contrast_ratio(rgb, (0, 0, 0)):.1f}:1", True)]),
            file=discord.File(buf, filename="color.png"))

    @commands.command(aliases=["inv_info"])
    async def inviteinfo(self, ctx: commands.Context, invite: str) -> None:
        """Look up a Discord invite by link or code."""
        code = invite.strip().strip("<>").rstrip("/").split("/")[-1]
        try:
            inv = await self.bot.fetch_invite(code, with_counts=True)
        except discord.NotFound:
            await ctx.send(embed=embeds.error("That invite doesn't exist or has expired."))
            return
        guild = inv.guild
        await ctx.send(embed=embeds.make(getattr(guild, "name", "Unknown server"), thumbnail=guild.icon.url if getattr(guild, "icon", None) else None, fields=[
            ("Members", str(inv.approximate_member_count or "?"), True), ("Online", str(inv.approximate_presence_count or "?"), True),
            ("Channel", f"#{inv.channel.name}" if inv.channel else "?", True), ("Inviter", str(inv.inviter) if inv.inviter else "Unknown", True)]))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Info(bot))
