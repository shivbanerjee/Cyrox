from __future__ import annotations

import random
import re
from typing import List

import discord
from discord.ext import commands

from .. import embeds

NUMBERS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
BALL = ["It is certain.", "Without a doubt.", "Yes.", "Most likely.", "Ask again later.", "Cannot predict now.",
        "Don't count on it.", "My sources say no.", "Very doubtful."]
DICE_RE = re.compile(r"(\d{1,2})d(\d{1,3})", re.I)


class Misc(commands.Cog):
    category = "misc"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.command()
    @commands.guild_only()
    async def poll(self, ctx: commands.Context, question: str, *options: str) -> None:
        """Make a poll: poll "Question" "Option 1" "Option 2" (2-10 options)."""
        if not 2 <= len(options) <= 10:
            await ctx.send(embed=embeds.error('Give 2-10 options, each in quotes: `poll "Pizza or pasta?" "Pizza" "Pasta"`'))
            return
        body = "\n".join(f"{NUMBERS[i]} {opt[:100]}" for i, opt in enumerate(options))
        msg = await ctx.send(embed=embeds.make(question[:250], body, fields=[("Started by", ctx.author.mention, False)]))
        for i in range(len(options)):
            await msg.add_reaction(NUMBERS[i])

    @commands.command(aliases=["cf"])
    async def coinflip(self, ctx: commands.Context) -> None:
        """Flip a coin."""
        await ctx.send(embed=embeds.make("Coin flip", f"**{random.choice(['Heads', 'Tails'])}**"))

    @commands.command(aliases=["dice"])
    async def roll(self, ctx: commands.Context, dice: str = "1d6") -> None:
        """Roll dice like 2d6 (up to 20 dice, 1000 sides)."""
        m = DICE_RE.fullmatch(dice)
        if not m or not (1 <= int(m.group(1)) <= 20 and 2 <= int(m.group(2)) <= 1000):
            await ctx.send(embed=embeds.error("Use the form `NdM`, e.g. `2d6`."))
            return
        rolls: List[int] = [random.randint(1, int(m.group(2))) for _ in range(int(m.group(1)))]
        await ctx.send(embed=embeds.make("Dice", f"{', '.join(map(str, rolls))}\nTotal: **{sum(rolls)}**"))

    @commands.command(name="8ball")
    async def eightball(self, ctx: commands.Context, *, question: str) -> None:
        """Ask the magic 8-ball."""
        await ctx.send(embed=embeds.make("🎱 8-ball", f"**Q:** {question[:300]}\n**A:** {random.choice(BALL)}"))

    @commands.command()
    async def choose(self, ctx: commands.Context, *, choices: str) -> None:
        """Pick one option: choose pizza | pasta | tacos"""
        options = [c.strip() for c in choices.split("|") if c.strip()]
        if len(options) < 2:
            await ctx.send(embed=embeds.error("Give at least two options separated by `|`."))
            return
        await ctx.send(embed=embeds.make("I choose...", f"**{random.choice(options)[:200]}**"))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Misc(bot))
