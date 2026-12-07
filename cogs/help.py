from __future__ import annotations

from typing import Dict, List, Optional

import discord
from discord.ext import commands

from .. import config, embeds
from ..catalog import CATEGORIES, CATEGORY_BY_KEY
from ..emoji import category_icon, e, partial, sub
from ..utils import truncate


def _leaf_commands(cmds) -> List[commands.Command]:
    out: List[commands.Command] = []
    for cmd in cmds:
        if cmd.hidden or not cmd.enabled:
            continue
        if isinstance(cmd, commands.Group) and cmd.commands:
            out.extend(_leaf_commands(cmd.commands))
        else:
            out.append(cmd)
    return out


def category_commands(bot: commands.Bot) -> Dict[str, List[commands.Command]]:
    """Commands per category, built from the cogs that are actually loaded."""
    found: Dict[str, List[commands.Command]] = {}
    for cog in bot.cogs.values():
        key = getattr(cog, "category", None)
        if not key:
            continue
        cmds = _leaf_commands(cog.get_commands())
        if cmds:
            found.setdefault(key, []).extend(cmds)
    for lst in found.values():
        lst.sort(key=lambda c: c.qualified_name)
    return found


def _category_partial(key: str) -> discord.PartialEmoji:
    return discord.PartialEmoji.from_str(category_icon(key))


# Discord allows at most 25 options in one dropdown. With more categories than that, the single dropdown ends with a
# "More categories" option that swaps in the rest (and a "Back" option that swaps the first ones back).
SELECT_MAX = 25
MORE_VALUE = "__more__"
BACK_VALUE = "__back__"

PANEL_TEXT = "-# > Select a category from the dropdown menu below to explore my commands."
HELP_HINT = 'Use "help (command)" for details about a specific command.'
TEXT_BUDGET = 3300  # Components V2 allows 4000 characters of text per message; the rest is header, hint and credit


def _select_pages(keys: List[str]) -> List[List[str]]:
    """Split category keys into dropdown pages of at most 25 options (navigation options included)."""
    if len(keys) <= SELECT_MAX:
        return [keys]
    first = SELECT_MAX - 1                      # room for the "More categories" option
    rest = keys[first:]
    if len(rest) > SELECT_MAX - 1:              # more than two pages is not expected; keep the extra pages reachable
        rest = rest[:SELECT_MAX - 1]
    return [keys[:first], rest]


class CategorySelect(discord.ui.Select):
    def __init__(self, help_view: "HelpView", keys: List[str], page_index: int, pages: int) -> None:
        options = [
            discord.SelectOption(
                label=CATEGORY_BY_KEY[k].label, value=k,
                description=truncate(CATEGORY_BY_KEY[k].description, 100), emoji=_category_partial(k),
                default=(k == help_view.current),
            )
            for k in keys
        ]
        if pages > 1:
            if page_index == 0:
                options.append(discord.SelectOption(label="More categories", value=MORE_VALUE, emoji=partial("arrow_right"),
                                                    description="Show the remaining categories"))
            else:
                options.append(discord.SelectOption(label="Back", value=BACK_VALUE, emoji=partial("arrow_left"),
                                                    description="Show the first categories again"))
        super().__init__(placeholder="Select a Category", options=options, min_values=1, max_values=1)
        self.help_view = help_view

    async def callback(self, interaction: discord.Interaction) -> None:
        hv = self.help_view
        value = self.values[0]
        select_page, current = hv.select_page, hv.current
        if value == MORE_VALUE:
            select_page = 1
        elif value == BACK_VALUE:
            select_page = 0
        else:
            current = value
        if hv.public:
            # The public panel is shared, so it is never edited: each pick opens a private, independent copy that only
            # this member can see (interaction.response must be answered once, within 3 seconds).
            private = HelpView(hv.bot, interaction.user.id, hv.prefix, current=current, select_page=select_page, public=False)
            private.interaction = interaction
            await interaction.response.send_message(view=private, ephemeral=True)
        else:
            # Already inside this member's own ephemeral message, so editing it in place stays private.
            hv.select_page, hv.current = select_page, current
            hv.build()
            await interaction.response.edit_message(view=hv)


class HelpView(discord.ui.LayoutView):
    def __init__(self, bot: commands.Bot, author_id: int, prefix: str, *,
                 current: Optional[str] = None, select_page: int = 0, public: bool = True) -> None:
        super().__init__(timeout=900 if public else 180)
        self.public = public
        self.interaction: Optional[discord.Interaction] = None  # set on private views, used to disable them on timeout
        self.bot = bot
        self.author_id = author_id
        self.prefix = prefix
        self.data = category_commands(bot)
        self.keys = [c.key for c in CATEGORIES if c.key in self.data]
        self.pages = _select_pages(self.keys)
        self.current: Optional[str] = current if current in self.data else None
        self.select_page = select_page if select_page < len(self.pages) else 0
        self.message: Optional[discord.Message] = None
        self.build()

    # ---- text
    def _command_text(self, key: str, budget: int) -> str:
        """Every command of a category, in the richest format that still fits the message's text limit."""
        cmds = self.data[key]
        formats = (
            lambda c: f"`{(self.prefix + c.qualified_name + ' ' + c.signature).strip()}`\n{c.short_doc or 'No description.'}",
            lambda c: f"`{self.prefix}{c.qualified_name}` {c.short_doc or ''}".strip(),
            lambda c: f"`{c.qualified_name}`",
        )
        joiners = ("\n\n", "\n", " ")
        for fmt, joiner in zip(formats, joiners):
            text = joiner.join(fmt(c) for c in cmds)
            if len(sub(text) or text) <= budget:
                return text
        names = [f"`{c.qualified_name}`" for c in cmds]
        shown: List[str] = []
        used = 0
        for n in names:
            if used + len(n) + 1 > budget - 80:
                break
            shown.append(n)
            used += len(n) + 1
        return " ".join(shown) + f"\n…and {len(names) - len(shown)} more. Use `{self.prefix}search (word)` to find them."

    def build(self) -> None:
        """(Re)build the panel: title + text, the category dropdown, the help hint, then the Invite button."""
        self.clear_items()
        items: List[discord.ui.Item] = []
        if self.current is None:
            items.append(discord.ui.TextDisplay(sub("## Help Panel\n" + PANEL_TEXT)))
        else:
            cat = CATEGORY_BY_KEY[self.current]
            head = f"## {category_icon(self.current, animated=True)} {cat.label}\n-# {cat.description} • {e('gear')} {len(self.data[self.current])} commands"
            items.append(discord.ui.TextDisplay(sub(head)))
            items.append(discord.ui.TextDisplay(sub(self._command_text(self.current, TEXT_BUDGET))))
        items.append(discord.ui.ActionRow(CategorySelect(self, self.pages[self.select_page], self.select_page, len(self.pages))))
        items.append(discord.ui.TextDisplay(HELP_HINT))
        items.append(discord.ui.ActionRow(
            discord.ui.Button(label="Invite", style=discord.ButtonStyle.link, url=self.bot.invite_url)
        ))
        items.append(discord.ui.TextDisplay(f"-# {config.BRAND}"))
        self.add_item(discord.ui.Container(*items, accent_colour=config.COLOR_MAIN))

    async def on_timeout(self) -> None:
        for item in self.walk_children():
            if hasattr(item, "disabled") and not (isinstance(item, discord.ui.Button) and item.url):
                item.disabled = True  # type: ignore[attr-defined]
        try:
            if self.message is not None:
                await self.message.edit(view=self)
            elif self.interaction is not None:
                await self.interaction.edit_original_response(view=self)  # ephemeral messages are edited via their interaction
        except discord.HTTPException:
            pass


class HelpCog(commands.Cog):
    category = "utility"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.command(name="help", aliases=["h", "commands"])
    async def help_cmd(self, ctx: commands.Context, *, command: Optional[str] = None) -> None:
        """Open the help panel, or show details for one command."""
        if command:
            cmd = self.bot.get_command(command.strip().lower())
            if cmd is None or cmd.hidden:
                await ctx.send(embed=embeds.error(f"No command named `{command[:50]}`."))
                return
            usage = f"{ctx.clean_prefix}{cmd.qualified_name} {cmd.signature}".strip()
            fields = [("Usage", f"`{usage}`", False)]
            if cmd.aliases:
                fields.append(("Aliases", ", ".join(f"`{a}`" for a in cmd.aliases), False))
            if isinstance(cmd, commands.Group) and cmd.commands:
                subs = ", ".join(f"`{c.name}`" for c in sorted(cmd.commands, key=lambda c: c.name) if not c.hidden)
                fields.append(("Subcommands", subs or "None", False))
            await ctx.send(embed=embeds.make(cmd.qualified_name, cmd.help or "No description.", fields=fields))
            return
        view = HelpView(self.bot, ctx.author.id, ctx.clean_prefix)
        view.message = await ctx.send(view=view)


    @commands.command(name="search", aliases=["findcommand"])
    async def search_cmd(self, ctx: commands.Context, *, word: str) -> None:
        """Search every command by name or description."""
        word = word.strip().lower()
        if len(word) < 2:
            await ctx.send(embed=embeds.error("Type at least two characters to search for."))
            return
        found = []
        for key, cmds in category_commands(self.bot).items():
            for cmd in cmds:
                if word in cmd.qualified_name.lower() or word in (cmd.short_doc or "").lower() or any(word in a for a in cmd.aliases):
                    found.append(f"{category_icon(key)} `{ctx.clean_prefix}{cmd.qualified_name}` ({CATEGORY_BY_KEY[key].label}): {cmd.short_doc or ''}")
        if not found:
            await ctx.send(embed=embeds.make("No matches", f"Nothing matched `{word[:40]}`. Try a shorter word."))
            return
        shown = found[:15]
        more = f"\n…and {len(found) - 15} more. Be more specific to narrow it down." if len(found) > 15 else ""
        await ctx.send(embed=embeds.make(f"{e('search')} Search: {word[:40]}", "\n".join(shown) + more))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(HelpCog(bot))
