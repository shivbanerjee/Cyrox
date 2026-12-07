from __future__ import annotations

from typing import Optional

import discord
from discord.ext import commands

from .. import embeds
from ..utils import clamp

DEFAULTS = {"hub_id": None}
manage_guild = commands.has_permissions(manage_guild=True)


class Voicemaster(commands.Cog):
    """Join-to-create voice channels. Members get their own channel and can manage it."""

    category = "voicemaster"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._cleaned = False

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self._cleaned:
            return
        self._cleaned = True
        for row in await self.bot.db.fetchall("SELECT channel_id FROM voice_temp"):
            channel = self.bot.get_channel(row["channel_id"])
            if channel is None:
                await self.bot.db.execute("DELETE FROM voice_temp WHERE channel_id=?", (row["channel_id"],))
            elif isinstance(channel, discord.VoiceChannel) and not channel.members:
                await self._remove(channel)

    async def _remove(self, channel: discord.VoiceChannel) -> None:
        await self.bot.db.execute("DELETE FROM voice_temp WHERE channel_id=?", (channel.id,))
        try:
            await channel.delete(reason="Cyrox voicemaster: channel empty")
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState) -> None:
        if before.channel == after.channel:
            return
        if after.channel is not None:
            cfg = await self.bot.db.get_config(member.guild.id, "voicemaster", DEFAULTS)
            if cfg["hub_id"] == after.channel.id:
                perms = after.channel.category.permissions_for(member.guild.me) if after.channel.category else member.guild.me.guild_permissions
                if perms.manage_channels and perms.move_members:
                    try:
                        new = await member.guild.create_voice_channel(
                            f"{member.display_name}'s room", category=after.channel.category,
                            overwrites={member: discord.PermissionOverwrite(connect=True, manage_channels=True, move_members=True)},
                            reason="Cyrox voicemaster")
                        await self.bot.db.execute("INSERT OR REPLACE INTO voice_temp (channel_id, guild_id, owner_id) VALUES (?, ?, ?)",
                                                  (new.id, member.guild.id, member.id))
                        await member.move_to(new)
                    except discord.HTTPException:
                        pass
        if before.channel is not None and not before.channel.members:
            row = await self.bot.db.fetchone("SELECT 1 FROM voice_temp WHERE channel_id=?", (before.channel.id,))
            if row and isinstance(before.channel, discord.VoiceChannel):
                await self._remove(before.channel)

    async def _owned(self, ctx: commands.Context) -> Optional[discord.VoiceChannel]:
        voice = getattr(ctx.author, "voice", None)
        if voice is None or voice.channel is None:
            await ctx.send(embed=embeds.error("Join your temporary voice channel first."))
            return None
        row = await self.bot.db.fetchone("SELECT owner_id FROM voice_temp WHERE channel_id=?", (voice.channel.id,))
        if row is None:
            await ctx.send(embed=embeds.error("This isn't a Voicemaster channel."))
            return None
        if row["owner_id"] != ctx.author.id:
            await ctx.send(embed=embeds.error(f"Only the owner (<@{row['owner_id']}>) can do that. Use `{ctx.clean_prefix}vc claim` if they left."))
            return None
        return voice.channel

    @commands.group(name="vc", aliases=["voice"], invoke_without_command=True)
    @commands.guild_only()
    async def vc(self, ctx: commands.Context) -> None:
        """Voicemaster commands: setup, lock, unlock, rename, limit, transfer, claim."""
        await ctx.send(embed=embeds.make("Voicemaster", "Join the hub channel to get your own room. In your room: `lock`, `unlock`, `rename`, `limit`, `transfer`, `claim`."))

    @vc.command(name="setup")
    @commands.guild_only()
    @manage_guild
    @commands.bot_has_permissions(manage_channels=True, move_members=True)
    async def vc_setup(self, ctx: commands.Context) -> None:
        """Create the 'Join to Create' hub channel."""
        category = await ctx.guild.create_category("Voice Master", reason="Cyrox voicemaster setup")
        hub = await ctx.guild.create_voice_channel("➕ Join to Create", category=category, reason="Cyrox voicemaster setup")
        await self.bot.db.update_config(ctx.guild.id, "voicemaster", DEFAULTS, hub_id=hub.id)
        await ctx.send(embed=embeds.success(f"Hub created: {hub.mention}"))

    @vc.command(name="lock")
    @commands.guild_only()
    async def vc_lock(self, ctx: commands.Context) -> None:
        """Stop others from joining your room."""
        ch = await self._owned(ctx)
        if ch:
            await ch.set_permissions(ctx.guild.default_role, connect=False)
            await ctx.send(embed=embeds.success("Room locked."))

    @vc.command(name="unlock")
    @commands.guild_only()
    async def vc_unlock(self, ctx: commands.Context) -> None:
        """Let others join your room."""
        ch = await self._owned(ctx)
        if ch:
            await ch.set_permissions(ctx.guild.default_role, connect=None)
            await ctx.send(embed=embeds.success("Room unlocked."))

    @vc.command(name="rename")
    @commands.guild_only()
    async def vc_rename(self, ctx: commands.Context, *, name: str) -> None:
        """Rename your room."""
        ch = await self._owned(ctx)
        if ch:
            await ch.edit(name=name[:100])
            await ctx.send(embed=embeds.success("Room renamed."))

    @vc.command(name="limit")
    @commands.guild_only()
    async def vc_limit(self, ctx: commands.Context, users: int) -> None:
        """Set the user limit of your room (0 = no limit, max 99)."""
        ch = await self._owned(ctx)
        if ch:
            await ch.edit(user_limit=clamp(users, 0, 99))
            await ctx.send(embed=embeds.success("Limit updated."))

    @vc.command(name="transfer")
    @commands.guild_only()
    async def vc_transfer(self, ctx: commands.Context, member: discord.Member) -> None:
        """Give your room to someone who is in it."""
        ch = await self._owned(ctx)
        if ch is None:
            return
        if member.bot or member not in ch.members:
            await ctx.send(embed=embeds.error("Pick a (non-bot) member who is in your room."))
            return
        await self.bot.db.execute("UPDATE voice_temp SET owner_id=? WHERE channel_id=?", (member.id, ch.id))
        await ch.set_permissions(member, connect=True, manage_channels=True, move_members=True)
        await ch.set_permissions(ctx.author, overwrite=None)
        await ctx.send(embed=embeds.success(f"{member.mention} now owns this room."))

    @vc.command(name="claim")
    @commands.guild_only()
    async def vc_claim(self, ctx: commands.Context) -> None:
        """Take over a room whose owner has left it."""
        voice = getattr(ctx.author, "voice", None)
        if voice is None or voice.channel is None:
            await ctx.send(embed=embeds.error("Join the room first."))
            return
        row = await self.bot.db.fetchone("SELECT owner_id FROM voice_temp WHERE channel_id=?", (voice.channel.id,))
        if row is None:
            await ctx.send(embed=embeds.error("This isn't a Voicemaster channel."))
            return
        if any(m.id == row["owner_id"] for m in voice.channel.members):
            await ctx.send(embed=embeds.error("The owner is still in the room."))
            return
        await self.bot.db.execute("UPDATE voice_temp SET owner_id=? WHERE channel_id=?", (ctx.author.id, voice.channel.id))
        await voice.channel.set_permissions(ctx.author, connect=True, manage_channels=True, move_members=True)
        await ctx.send(embed=embeds.success("You now own this room."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Voicemaster(bot))
