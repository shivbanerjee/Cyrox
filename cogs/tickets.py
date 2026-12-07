from __future__ import annotations

import asyncio
import time
from typing import Optional

import discord
from discord.ext import commands

from .. import embeds
from ..utils import channel_slug

DEFAULTS = {"category_id": None, "support_role_id": None}
manage_guild = commands.has_permissions(manage_guild=True)


def _is_staff(member: discord.Member, cfg: dict) -> bool:
    return member.guild_permissions.manage_channels or any(r.id == cfg.get("support_role_id") for r in member.roles)


class TicketPanelView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Create Ticket", emoji="🎫", style=discord.ButtonStyle.primary, custom_id="cyrox:ticket:create")
    async def create(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        bot, guild, user = interaction.client, interaction.guild, interaction.user
        if guild is None:
            return
        cfg = await bot.db.get_config(guild.id, "tickets", DEFAULTS)
        existing = await bot.db.fetchone("SELECT channel_id FROM tickets WHERE guild_id=? AND owner_id=?", (guild.id, user.id))
        if existing and guild.get_channel(existing["channel_id"]):
            await interaction.response.send_message(embed=embeds.error(f"You already have a ticket: <#{existing['channel_id']}>"), ephemeral=True)
            return
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True, embed_links=True),
        }
        role = guild.get_role(cfg["support_role_id"] or 0)
        if role is not None:
            overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        category = guild.get_channel(cfg["category_id"] or 0)
        try:
            channel = await guild.create_text_channel(
                f"ticket-{channel_slug(user.name)}", overwrites=overwrites,
                category=category if isinstance(category, discord.CategoryChannel) else None,
                reason=f"Ticket opened by {user}")
        except discord.HTTPException:
            await interaction.response.send_message(embed=embeds.error("I couldn't create the ticket channel. Check my permissions."), ephemeral=True)
            return
        await bot.db.execute("INSERT OR REPLACE INTO tickets (channel_id, guild_id, owner_id, created_at) VALUES (?, ?, ?, ?)",
                             (channel.id, guild.id, user.id, time.time()))
        ping = f"{user.mention}" + (f" {role.mention}" if role else "")
        await channel.send(ping, embed=embeds.make("Ticket opened", "Describe your problem and staff will be with you soon."),
                           view=TicketCloseView(), allowed_mentions=discord.AllowedMentions(users=True, roles=True))
        await interaction.response.send_message(embed=embeds.notice(f"Ticket created: {channel.mention}", "tickets"), ephemeral=True)


class TicketCloseView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Close", emoji="🔒", style=discord.ButtonStyle.danger, custom_id="cyrox:ticket:close")
    async def close(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        bot, guild = interaction.client, interaction.guild
        row = await bot.db.fetchone("SELECT owner_id FROM tickets WHERE channel_id=?", (interaction.channel_id,))
        if row is None or guild is None:
            await interaction.response.send_message(embed=embeds.error("This is not an open ticket."), ephemeral=True)
            return
        cfg = await bot.db.get_config(guild.id, "tickets", DEFAULTS)
        if interaction.user.id != row["owner_id"] and not _is_staff(interaction.user, cfg):
            await interaction.response.send_message(embed=embeds.error("Only the ticket owner or staff can close it."), ephemeral=True)
            return
        await interaction.response.send_message(embed=embeds.warning("Closing this ticket in 5 seconds..."))
        await asyncio.sleep(5)
        try:
            await interaction.channel.delete(reason=f"Ticket closed by {interaction.user}")
        except discord.HTTPException:
            pass
        await bot.db.execute("DELETE FROM tickets WHERE channel_id=?", (interaction.channel_id,))


class Tickets(commands.Cog):
    category = "tickets"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.bot.add_view(TicketPanelView())
        self.bot.add_view(TicketCloseView())

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        await self.bot.db.execute("DELETE FROM tickets WHERE channel_id=?", (channel.id,))

    @commands.group(name="ticket", invoke_without_command=True)
    @commands.guild_only()
    async def ticket(self, ctx: commands.Context) -> None:
        """Ticket commands: setup, close, add, remove."""
        await ctx.send(embed=embeds.make("Tickets", f"`{ctx.clean_prefix}ticket setup #channel [@support_role] [category]`\n`close`, `add @user`, `remove @user` inside a ticket."))

    @ticket.command(name="setup")
    @commands.guild_only()
    @manage_guild
    @commands.bot_has_permissions(manage_channels=True, send_messages=True, embed_links=True)
    async def ticket_setup(self, ctx: commands.Context, channel: discord.TextChannel,
                           support_role: Optional[discord.Role] = None, category: Optional[discord.CategoryChannel] = None) -> None:
        """Post the ticket panel in a channel."""
        await self.bot.db.update_config(ctx.guild.id, "tickets", DEFAULTS,
                                        support_role_id=support_role.id if support_role else None,
                                        category_id=category.id if category else None)
        await channel.send(embed=embeds.make("Support tickets", "Press the button below to open a private ticket."), view=TicketPanelView())
        await ctx.send(embed=embeds.success(f"Ticket panel posted in {channel.mention}."))

    async def _ticket_owner(self, ctx: commands.Context):
        return await self.bot.db.fetchone("SELECT owner_id FROM tickets WHERE channel_id=?", (ctx.channel.id,))

    async def _staff_in_ticket(self, ctx: commands.Context) -> bool:
        if await self._ticket_owner(ctx) is None:
            await ctx.send(embed=embeds.error("Use this inside a ticket channel."))
            return False
        cfg = await self.bot.db.get_config(ctx.guild.id, "tickets", DEFAULTS)
        if not _is_staff(ctx.author, cfg):
            await ctx.send(embed=embeds.error("Only staff can do that."))
            return False
        return True

    @ticket.command(name="close")
    @commands.guild_only()
    async def ticket_close(self, ctx: commands.Context) -> None:
        """Close the ticket you are in (owner or staff)."""
        row = await self._ticket_owner(ctx)
        cfg = await self.bot.db.get_config(ctx.guild.id, "tickets", DEFAULTS)
        if row is None or (ctx.author.id != row["owner_id"] and not _is_staff(ctx.author, cfg)):
            await ctx.send(embed=embeds.error("Use this inside your own ticket, or be staff."))
            return
        await ctx.send(embed=embeds.warning("Closing this ticket in 5 seconds..."))
        await asyncio.sleep(5)
        await ctx.channel.delete(reason=f"Ticket closed by {ctx.author}")

    @ticket.command(name="add")
    @commands.guild_only()
    async def ticket_add(self, ctx: commands.Context, member: discord.Member) -> None:
        """Add someone to this ticket (staff)."""
        if await self._staff_in_ticket(ctx):
            await ctx.channel.set_permissions(member, view_channel=True, send_messages=True, read_message_history=True)
            await ctx.send(embed=embeds.success(f"Added {member.mention}."))

    @ticket.command(name="remove")
    @commands.guild_only()
    async def ticket_remove(self, ctx: commands.Context, member: discord.Member) -> None:
        """Remove someone from this ticket (staff)."""
        if await self._staff_in_ticket(ctx):
            await ctx.channel.set_permissions(member, overwrite=None)
            await ctx.send(embed=embeds.success(f"Removed {member.mention}."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Tickets(bot))
