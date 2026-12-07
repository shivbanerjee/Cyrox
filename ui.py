"""Small reusable Discord UI helpers."""
from __future__ import annotations

from typing import Optional

import discord
from discord.ext import commands

from . import embeds
from .emoji import e


class ConfirmView(discord.ui.View):
    def __init__(self, author_id: int, timeout: float = 30) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.value: Optional[bool] = None
        self.message: Optional[discord.Message] = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(embed=embeds.error("Only the person who ran the command can answer."), ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger, emoji="✅")
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.value = True
        await interaction.response.defer()
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, emoji="✖️")
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.value = False
        await interaction.response.defer()
        self.stop()

    async def on_timeout(self) -> None:
        self.value = None


async def confirm(ctx: commands.Context, text: str, timeout: float = 30) -> bool:
    """Ask the author to confirm with buttons. Returns True only on an explicit Confirm."""
    view = ConfirmView(ctx.author.id, timeout)
    view.message = await ctx.send(embed=embeds.warning(text), view=view)
    await view.wait()
    for item in view.children:
        item.disabled = True  # type: ignore[attr-defined]
    try:
        label = "Confirmed." if view.value else ("Cancelled." if view.value is False else "Timed out.")
        await view.message.edit(embed=embeds.make(None, (e("tick_pulse") + " " if view.value else "") + label), view=view)
    except discord.HTTPException:
        pass
    return bool(view.value)
