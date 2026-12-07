from __future__ import annotations

from typing import List, Optional

import discord
from discord.ext import commands

from .. import embeds
from ..checks import is_dangerous_role, role_assignable

manage_roles = commands.has_permissions(manage_roles=True)


class SelfroleSelect(discord.ui.Select):
    def __init__(self, options: Optional[List[discord.SelectOption]] = None) -> None:
        options = options or [discord.SelectOption(label="Roles", value="0")]  # placeholder for the persistent registration
        super().__init__(custom_id="cyrox:selfrole:menu", placeholder="Pick your roles...",
                         min_values=0, max_values=len(options), options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        guild, member = interaction.guild, interaction.user
        if guild is None or not isinstance(member, discord.Member):
            return
        panel_ids = set()
        try:
            for row in interaction.message.components:
                for child in row.children:
                    if getattr(child, "custom_id", None) == "cyrox:selfrole:menu":
                        panel_ids = {int(o.value) for o in child.options}
        except (AttributeError, ValueError):
            pass
        allowed = {r["role_id"] for r in await interaction.client.db.fetchall("SELECT role_id FROM selfroles WHERE guild_id=?", (guild.id,))}
        chosen = {int(v) for v in self.values} & allowed
        add, remove = [], []
        for rid in panel_ids & allowed:
            role = guild.get_role(rid)
            if role is None or role_assignable(guild, role) is not None or is_dangerous_role(role):
                continue
            if rid in chosen and role not in member.roles:
                add.append(role)
            elif rid not in chosen and role in member.roles:
                remove.append(role)
        try:
            if add:
                await member.add_roles(*add, reason="Cyrox selfrole")
            if remove:
                await member.remove_roles(*remove, reason="Cyrox selfrole")
        except discord.HTTPException:
            await interaction.response.send_message(embed=embeds.error("I couldn't update your roles. My role may be too low."), ephemeral=True)
            return
        parts = []
        if add:
            parts.append("Added: " + ", ".join(r.mention for r in add))
        if remove:
            parts.append("Removed: " + ", ".join(r.mention for r in remove))
        await interaction.response.send_message(embed=embeds.success("\n".join(parts) or "No changes."), ephemeral=True)


class SelfroleView(discord.ui.View):
    def __init__(self, options: Optional[List[discord.SelectOption]] = None) -> None:
        super().__init__(timeout=None)
        self.add_item(SelfroleSelect(options))


class Selfrole(commands.Cog):
    category = "selfrole"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.bot.add_view(SelfroleView())

    @commands.group(name="selfrole", invoke_without_command=True)
    @commands.guild_only()
    @manage_roles
    async def selfrole(self, ctx: commands.Context) -> None:
        """List self-assignable roles."""
        rows = await self.bot.db.fetchall("SELECT role_id FROM selfroles WHERE guild_id=?", (ctx.guild.id,))
        await ctx.send(embed=embeds.make("Selfroles", "\n".join(f"<@&{r['role_id']}>" for r in rows) or "None yet. Add with `selfrole add @role`."))

    @selfrole.command(name="add")
    @commands.guild_only()
    @manage_roles
    async def selfrole_add(self, ctx: commands.Context, *, role: discord.Role) -> None:
        """Make a role self-assignable (roles with dangerous permissions are refused)."""
        problem = role_assignable(ctx.guild, role)
        if problem is None and is_dangerous_role(role):
            problem = "That role has dangerous permissions (admin/manage/ban/kick). Pick a safer role."
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        count = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM selfroles WHERE guild_id=?", (ctx.guild.id,))
        if count["n"] >= 25:
            await ctx.send(embed=embeds.error("A panel holds at most 25 roles."))
            return
        await self.bot.db.execute("INSERT OR IGNORE INTO selfroles (guild_id, role_id) VALUES (?, ?)", (ctx.guild.id, role.id))
        await ctx.send(embed=embeds.notice(f"{role.mention} is now self-assignable. Post a new panel with `selfrole panel`.", "plus"))

    @selfrole.command(name="remove")
    @commands.guild_only()
    @manage_roles
    async def selfrole_remove(self, ctx: commands.Context, *, role: discord.Role) -> None:
        """Stop a role from being self-assignable."""
        await self.bot.db.execute("DELETE FROM selfroles WHERE guild_id=? AND role_id=?", (ctx.guild.id, role.id))
        await ctx.send(embed=embeds.notice(f"{role.mention} removed.", "minus"))

    @selfrole.command(name="panel")
    @commands.guild_only()
    @manage_roles
    async def selfrole_panel(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        """Post a dropdown panel with all self-assignable roles."""
        channel = channel or ctx.channel
        rows = await self.bot.db.fetchall("SELECT role_id FROM selfroles WHERE guild_id=?", (ctx.guild.id,))
        options = []
        for r in rows:
            role = ctx.guild.get_role(r["role_id"])
            if role is not None:
                options.append(discord.SelectOption(label=role.name[:100], value=str(role.id)))
        if not options:
            await ctx.send(embed=embeds.error("Add at least one role first with `selfrole add @role`."))
            return
        await channel.send(embed=embeds.make("Pick your roles", "Choose from the menu. Deselect a role to remove it."), view=SelfroleView(options))
        if channel.id != ctx.channel.id:
            await ctx.send(embed=embeds.success(f"Panel posted in {channel.mention}."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Selfrole(bot))
