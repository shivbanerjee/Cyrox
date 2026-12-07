from __future__ import annotations

from typing import List

import discord
from discord.ext import commands

from .. import embeds, emoji
from ..emoji import e


def _chunks(items: List[str], limit: int = 950) -> List[str]:
    out, cur = [], ""
    for item in items:
        if len(cur) + len(item) + 1 > limit:
            out.append(cur)
            cur = ""
        cur += item + " "
    return out + ([cur] if cur else [])


class Emojis(commands.Cog):
    category = "utility"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.command(name="botemojis", aliases=["emojipack", "cxemojis"])
    async def botemojis(self, ctx: commands.Context) -> None:
        """Show every emoji of the Cyrox black & grey pack (and whether it's uploaded)."""
        files = emoji.pack_files()
        ready = sum(1 for k in files if k in emoji.REGISTRY)
        static = [e(k) for k, p in files.items() if p.suffix == ".png"]
        animated = [e(k) for k, p in files.items() if p.suffix == ".gif"]
        fields = [(f"Static ({len(static)})", chunk, False) for chunk in _chunks(static)]
        fields += [(f"Animated ({len(animated)})", chunk, False) for chunk in _chunks(animated)]
        status = (f"{e('online')} All **{ready}** emojis are uploaded and in use." if ready == len(files)
                  else f"{e('loading')} **{ready}/{len(files)}** uploaded. The rest use standard emoji until the upload finishes." if ready
                  else f"{e('idle')} Not uploaded yet, using standard emoji. The owner can run `{ctx.clean_prefix}syncemojis`.")
        await ctx.send(embed=embeds.make(f"{e('star_bounce')} Cyrox emoji pack", status, fields=fields[:25]))

    @commands.command(name="syncemojis", hidden=True)
    @commands.is_owner()
    async def syncemojis(self, ctx: commands.Context, force: bool = False) -> None:
        """Owner only: upload missing pack emojis (add `true` to delete and re-upload all of them)."""
        message = await ctx.send(embed=embeds.loading("Syncing the emoji pack. The first upload takes about a minute."))
        await emoji.sync(self.bot, force=force)
        ready = sum(1 for k in emoji.pack_files() if k in emoji.REGISTRY)
        await message.edit(embed=embeds.success(f"Emoji pack synced: **{ready}/{len(emoji.pack_files())}** available."))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Emojis(bot))
