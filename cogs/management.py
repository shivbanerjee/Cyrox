from __future__ import annotations

from typing import Optional

import discord
from discord.ext import commands

from ..emoji import e
from .. import colorfx, embeds
from ..catalog import CATEGORY_BY_KEY
from ..checks import CyroxCheckFailure, SilentCheckFailure
from ..ui import confirm
from ..utils import clamp, truncate

RESTRICTIONS = {"disabled_commands": [], "disabled_modules": [], "disabled_channels": []}
ALWAYS_ON = {"help", "search"}
manage_roles = commands.has_permissions(manage_roles=True)
manage_channels = commands.has_permissions(manage_channels=True)
manage_guild = commands.has_permissions(manage_guild=True)
bot_roles = commands.bot_has_permissions(manage_roles=True)
bot_channels = commands.bot_has_permissions(manage_channels=True)


class Management(commands.Cog):
    category = "management"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ---- per-server restrictions (a global check applied to every command)
    async def cog_load(self) -> None:
        self.bot.add_check(self._global_check)

    async def cog_unload(self) -> None:
        self.bot.remove_check(self._global_check)

    async def _global_check(self, ctx: commands.Context) -> bool:
        if ctx.guild is None or ctx.command is None:
            return True
        root = ctx.command.root_parent or ctx.command
        if root.name in ALWAYS_ON or getattr(root.cog, "category", None) == "management":
            return True
        cfg = await self.bot.db.get_config(ctx.guild.id, "restrictions", RESTRICTIONS)
        if ctx.channel.id in cfg["disabled_channels"] and not ctx.author.guild_permissions.manage_messages:
            raise SilentCheckFailure()
        if root.name in cfg["disabled_commands"]:
            raise CyroxCheckFailure(f"`{root.name}` is disabled on this server.")
        if getattr(root.cog, "category", None) in cfg["disabled_modules"]:
            raise CyroxCheckFailure(f"The **{CATEGORY_BY_KEY[root.cog.category].label}** module is disabled on this server.")
        return True

    async def _toggle(self, ctx: commands.Context, key: str, value: str, add: bool) -> None:
        cfg = await self.bot.db.get_config(ctx.guild.id, "restrictions", RESTRICTIONS)
        items = set(cfg[key])
        items.add(value) if add else items.discard(value)
        await self.bot.db.update_config(ctx.guild.id, "restrictions", RESTRICTIONS, **{key: sorted(items, key=str)})

    @commands.group(name="command", aliases=["cmd"], invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def command_group(self, ctx: commands.Context) -> None:
        """Turn individual commands on or off: command disable <name>, command enable <name>."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "restrictions", RESTRICTIONS)
        await ctx.send(embed=embeds.make(f"{e('dnd')} Disabled commands", ", ".join(f"`{c}`" for c in cfg["disabled_commands"]) or "None. Every command is enabled."))

    @command_group.command(name="disable")
    @commands.guild_only()
    @manage_guild
    async def command_disable(self, ctx: commands.Context, *, name: str) -> None:
        """Disable a command on this server."""
        cmd = self.bot.get_command(name.lower())
        if cmd is None:
            await ctx.send(embed=embeds.error(f"I don't have a command called `{name[:30]}`."))
            return
        root = cmd.root_parent or cmd
        if root.name in ALWAYS_ON or getattr(root.cog, "category", None) == "management":
            await ctx.send(embed=embeds.error("That command can't be disabled, so nobody gets locked out."))
            return
        await self._toggle(ctx, "disabled_commands", root.name, True)
        await ctx.send(embed=embeds.success(f"`{root.name}` is now disabled here."))

    @command_group.command(name="enable")
    @commands.guild_only()
    @manage_guild
    async def command_enable(self, ctx: commands.Context, *, name: str) -> None:
        """Enable a command again."""
        cmd = self.bot.get_command(name.lower())
        root = (cmd.root_parent or cmd) if cmd else None
        await self._toggle(ctx, "disabled_commands", root.name if root else name.lower(), False)
        await ctx.send(embed=embeds.success(f"`{root.name if root else name[:30]}` is enabled."))

    @commands.group(name="module", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def module_group(self, ctx: commands.Context) -> None:
        """Turn whole categories on or off: module disable <category>."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "restrictions", RESTRICTIONS)
        await ctx.send(embed=embeds.make(f"{e('dnd')} Disabled modules", ", ".join(f"`{m}`" for m in cfg["disabled_modules"]) or "None. Every module is enabled."))

    @module_group.command(name="disable")
    @commands.guild_only()
    @manage_guild
    async def module_disable(self, ctx: commands.Context, category: str) -> None:
        """Disable a whole category of commands (see help for the names, e.g. economy)."""
        key = category.lower().replace(" ", "")
        if key not in CATEGORY_BY_KEY or key == "management":
            await ctx.send(embed=embeds.error("Unknown module. Use a category name from the help panel, e.g. `economy` or `games`. Management can't be disabled."))
            return
        await self._toggle(ctx, "disabled_modules", key, True)
        await ctx.send(embed=embeds.success(f"The **{CATEGORY_BY_KEY[key].label}** module is now disabled here. (`help` and `search` keep working.)"))

    @module_group.command(name="enable")
    @commands.guild_only()
    @manage_guild
    async def module_enable(self, ctx: commands.Context, category: str) -> None:
        """Enable a category again."""
        await self._toggle(ctx, "disabled_modules", category.lower().replace(" ", ""), False)
        await ctx.send(embed=embeds.success(f"Module `{category.lower()[:30]}` is enabled."))

    @commands.group(name="botchannel", invoke_without_command=True)
    @commands.guild_only()
    @manage_guild
    async def botchannel(self, ctx: commands.Context) -> None:
        """Stop me from responding in some channels: botchannel disable #channel."""
        cfg = await self.bot.db.get_config(ctx.guild.id, "restrictions", RESTRICTIONS)
        await ctx.send(embed=embeds.make("Channels where commands are off", ", ".join(f"<#{c}>" for c in cfg["disabled_channels"]) or "None. I respond everywhere. (Members with Manage Messages always can use me.)"))

    @botchannel.command(name="disable")
    @commands.guild_only()
    @manage_guild
    async def botchannel_disable(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        """Ignore commands from regular members in a channel."""
        channel = channel or ctx.channel
        await self._toggle(ctx, "disabled_channels", channel.id, True)
        await ctx.send(embed=embeds.success(f"I'll ignore regular members' commands in {channel.mention}."))

    @botchannel.command(name="enable")
    @commands.guild_only()
    @manage_guild
    async def botchannel_enable(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        """Respond to commands in a channel again."""
        channel = channel or ctx.channel
        await self._toggle(ctx, "disabled_channels", channel.id, False)
        await ctx.send(embed=embeds.success(f"I respond in {channel.mention} again."))

    # ---- roles
    async def _role_problem(self, ctx: commands.Context, role: discord.Role) -> Optional[str]:
        if role.is_default() or role.managed:
            return "That role can't be changed (default or integration role)."
        if role >= ctx.guild.me.top_role:
            return "That role is higher than or equal to my top role."
        if ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role:
            return "That role is higher than or equal to your top role."
        return None

    @commands.command()
    @commands.guild_only()
    @manage_roles
    @bot_roles
    async def rolecreate(self, ctx: commands.Context, name: str, color: str = "#99aab5") -> None:
        """Create a role with no permissions: rolecreate "Event Team" #ff8800"""
        try:
            r, g, b = colorfx.parse_color(color)
        except colorfx.ColorError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        role = await ctx.guild.create_role(name=name[:100], colour=discord.Colour.from_rgb(r, g, b), reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Created {role.mention}."))

    @commands.command()
    @commands.guild_only()
    @manage_roles
    @bot_roles
    async def roledelete(self, ctx: commands.Context, *, role: discord.Role) -> None:
        """Delete a role (asks for confirmation)."""
        problem = await self._role_problem(ctx, role)
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        if await confirm(ctx, f"Delete the role **{role.name}** ({len(role.members)} members)?"):
            await role.delete(reason=f"By {ctx.author}")
            await ctx.send(embed=embeds.success(f"Deleted the role **{role.name}**."))

    @commands.command()
    @commands.guild_only()
    @manage_roles
    @bot_roles
    async def rolecolor(self, ctx: commands.Context, role: discord.Role, color: str) -> None:
        """Change a role's colour: rolecolor @Role #ff8800"""
        problem = await self._role_problem(ctx, role)
        try:
            r, g, b = colorfx.parse_color(color)
        except colorfx.ColorError as exc:
            problem = str(exc)
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        await role.edit(colour=discord.Colour.from_rgb(r, g, b), reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Changed the colour of {role.mention}."))

    @commands.command()
    @commands.guild_only()
    @manage_roles
    @bot_roles
    async def rolerename(self, ctx: commands.Context, role: discord.Role, *, name: str) -> None:
        """Rename a role: rolerename "Old Name" New Name"""
        problem = await self._role_problem(ctx, role)
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        await role.edit(name=name[:100], reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Renamed the role to **{name[:100]}**."))

    @commands.command()
    @commands.guild_only()
    @manage_roles
    @bot_roles
    async def rolehoist(self, ctx: commands.Context, *, role: discord.Role) -> None:
        """Toggle showing a role separately in the member list."""
        problem = await self._role_problem(ctx, role)
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        await role.edit(hoist=not role.hoist, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"{role.mention} is {'now' if not role.hoist else 'no longer'} displayed separately."))

    @commands.command()
    @commands.guild_only()
    @manage_roles
    @bot_roles
    async def rolementionable(self, ctx: commands.Context, *, role: discord.Role) -> None:
        """Toggle whether everyone can mention a role."""
        problem = await self._role_problem(ctx, role)
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        await role.edit(mentionable=not role.mentionable, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"{role.mention} is {'now' if not role.mentionable else 'no longer'} mentionable."))

    @commands.command()
    @commands.guild_only()
    @manage_roles
    @bot_roles
    async def roleposition(self, ctx: commands.Context, role: discord.Role, position: int) -> None:
        """Move a role in the hierarchy: roleposition @Role 5 (1 is the lowest)."""
        problem = await self._role_problem(ctx, role)
        if problem:
            await ctx.send(embed=embeds.error(problem))
            return
        position = clamp(position, 1, ctx.guild.me.top_role.position - 1)
        await role.edit(position=position, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Moved {role.mention} to position {position}."))

    # ---- channels
    @commands.command(aliases=["textcreate"])
    @commands.guild_only()
    @manage_channels
    @bot_channels
    async def chcreate(self, ctx: commands.Context, name: str, category: Optional[discord.CategoryChannel] = None) -> None:
        """Create a text channel: chcreate general-2 [category]"""
        ch = await ctx.guild.create_text_channel(name[:100], category=category, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Created {ch.mention}."))

    @commands.command()
    @commands.guild_only()
    @manage_channels
    @bot_channels
    async def vccreate(self, ctx: commands.Context, name: str, category: Optional[discord.CategoryChannel] = None) -> None:
        """Create a voice channel: vccreate "Chill Room" [category]"""
        ch = await ctx.guild.create_voice_channel(name[:100], category=category, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Created {ch.mention}."))

    @commands.command()
    @commands.guild_only()
    @manage_channels
    @bot_channels
    async def categorycreate(self, ctx: commands.Context, *, name: str) -> None:
        """Create a channel category."""
        cat = await ctx.guild.create_category(name[:100], reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Created the category **{cat.name}**."))

    @commands.command()
    @commands.guild_only()
    @manage_channels
    @bot_channels
    async def chdelete(self, ctx: commands.Context, channel: discord.abc.GuildChannel) -> None:
        """Delete a channel (asks for confirmation)."""
        if await confirm(ctx, f"Delete **{channel.name}** permanently?"):
            await channel.delete(reason=f"By {ctx.author}")
            if channel.id != ctx.channel.id:
                await ctx.send(embed=embeds.success(f"Deleted **{channel.name}**."))

    @commands.command()
    @commands.guild_only()
    @manage_channels
    @bot_channels
    async def chrename(self, ctx: commands.Context, channel: discord.abc.GuildChannel, *, name: str) -> None:
        """Rename a channel: chrename #old new-name"""
        await channel.edit(name=name[:100], reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Renamed the channel to **{name[:100]}**."))

    @commands.command()
    @commands.guild_only()
    @manage_channels
    @bot_channels
    async def chtopic(self, ctx: commands.Context, channel: Optional[discord.TextChannel], *, topic: str) -> None:
        """Set a channel topic: chtopic [#channel] <topic>"""
        channel = channel or ctx.channel
        await channel.edit(topic=topic[:1024], reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Updated the topic of {channel.mention}."))

    @commands.command()
    @commands.guild_only()
    @manage_channels
    @bot_channels
    async def chnsfw(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
        """Toggle the age-restricted flag of a text channel."""
        channel = channel or ctx.channel
        await channel.edit(nsfw=not channel.nsfw, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"{channel.mention} is {'now' if not channel.nsfw else 'no longer'} age-restricted."))

    @commands.command()
    @commands.guild_only()
    @manage_channels
    @bot_channels
    async def chclone(self, ctx: commands.Context, channel: Optional[discord.abc.GuildChannel] = None, *, name: Optional[str] = None) -> None:
        """Clone a channel with its permissions: chclone [#channel] [new name]"""
        channel = channel or ctx.channel
        new = await channel.clone(name=name[:100] if name else None, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Cloned into {new.mention}."))

    @commands.command()
    @commands.guild_only()
    @manage_channels
    @bot_channels
    async def chmove(self, ctx: commands.Context, channel: discord.abc.GuildChannel, category: discord.CategoryChannel) -> None:
        """Move a channel into a category."""
        await channel.edit(category=category, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Moved **{channel.name}** into **{category.name}**."))

    @commands.command()
    @commands.guild_only()
    @manage_channels
    @bot_channels
    async def chlimit(self, ctx: commands.Context, channel: discord.VoiceChannel, limit: int) -> None:
        """Set a voice channel's user limit (0 removes it)."""
        await channel.edit(user_limit=clamp(limit, 0, 99), reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Set the limit of {channel.mention} to {clamp(limit, 0, 99) or 'unlimited'}."))

    # ---- emoji and server
    @commands.command(aliases=["addemoji", "steal"])
    @commands.guild_only()
    @commands.has_permissions(manage_expressions=True)
    @commands.bot_has_permissions(manage_expressions=True)
    async def emojiadd(self, ctx: commands.Context, name: str, emoji: Optional[discord.PartialEmoji] = None) -> None:
        """Add an emoji from another emoji or an attached image: emojiadd party :otheremoji:"""
        if not (2 <= len(name) <= 32 and name.replace("_", "").isalnum()):
            await ctx.send(embed=embeds.error("The name must be 2-32 letters, digits or underscores."))
            return
        data = None
        if emoji is not None and emoji.is_custom_emoji():
            data = await emoji.read()
        elif ctx.message.attachments and ctx.message.attachments[0].size <= 256 * 1024:
            data = await ctx.message.attachments[0].read()
        if data is None:
            await ctx.send(embed=embeds.error("Give me a custom emoji, or attach an image under 256 KB."))
            return
        try:
            new = await ctx.guild.create_custom_emoji(name=name, image=data, reason=f"By {ctx.author}")
        except discord.HTTPException as exc:
            await ctx.send(embed=embeds.error(f"Discord refused to add it: {truncate(str(exc), 150)}"))
            return
        await ctx.send(embed=embeds.success(f"Added {new} as `:{new.name}:`."))

    @commands.command(aliases=["removeemoji"])
    @commands.guild_only()
    @commands.has_permissions(manage_expressions=True)
    @commands.bot_has_permissions(manage_expressions=True)
    async def emojiremove(self, ctx: commands.Context, emoji: discord.PartialEmoji) -> None:
        """Delete a custom emoji from this server."""
        target = discord.utils.get(ctx.guild.emojis, id=emoji.id) if emoji.id else None
        if target is None:
            await ctx.send(embed=embeds.error("That emoji doesn't belong to this server."))
            return
        await target.delete(reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Deleted `:{target.name}:`."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_expressions=True)
    @commands.bot_has_permissions(manage_expressions=True)
    async def emojirename(self, ctx: commands.Context, emoji: discord.PartialEmoji, name: str) -> None:
        """Rename a custom emoji of this server."""
        target = discord.utils.get(ctx.guild.emojis, id=emoji.id) if emoji.id else None
        if target is None or not (2 <= len(name) <= 32 and name.replace("_", "").isalnum()):
            await ctx.send(embed=embeds.error("Use an emoji from this server and a name of 2-32 letters, digits or underscores."))
            return
        await target.edit(name=name, reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"Renamed it to `:{name}:`."))

    @commands.command()
    @commands.guild_only()
    @manage_guild
    @commands.bot_has_permissions(manage_guild=True)
    async def servername(self, ctx: commands.Context, *, name: str) -> None:
        """Rename the server."""
        await ctx.guild.edit(name=name[:100], reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success(f"The server is now called **{name[:100]}**."))

    @commands.command()
    @commands.guild_only()
    @manage_guild
    @commands.bot_has_permissions(manage_guild=True)
    async def servericonset(self, ctx: commands.Context) -> None:
        """Set the server icon from an attached image (under 8 MB)."""
        if not ctx.message.attachments or ctx.message.attachments[0].size > 8 * 1024 * 1024:
            await ctx.send(embed=embeds.error("Attach an image under 8 MB to the message."))
            return
        await ctx.guild.edit(icon=await ctx.message.attachments[0].read(), reason=f"By {ctx.author}")
        await ctx.send(embed=embeds.success("Server icon updated."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Management(bot))
