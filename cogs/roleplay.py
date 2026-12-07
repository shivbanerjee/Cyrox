from __future__ import annotations

import logging
from typing import Optional

import aiohttp
import discord
from discord.ext import commands

from .. import embeds
from ..roleplay_data import ACTIONS, API_BASE, first_result

log = logging.getLogger("cyrox.roleplay")
HEADERS = {"User-Agent": "Cyrox Discord bot (Shiv / Zector)"}


def _action_command(name: str):
    target_text, solo_text = ACTIONS[name]
    needs = "[member]" if solo_text else "<member>"

    @commands.command(name=name, help=f"{name.capitalize()} someone with an anime GIF.\n\nUsage: {name} {needs}")
    @commands.guild_only()
    @commands.cooldown(1, 4, commands.BucketType.user)
    async def command(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        await self._act(ctx, name, member)

    return command


class Roleplay(commands.Cog):
    category = "roleplay"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.session: Optional[aiohttp.ClientSession] = None

    async def cog_load(self) -> None:
        self.session = aiohttp.ClientSession(headers=HEADERS, timeout=aiohttp.ClientTimeout(total=8))

    async def cog_unload(self) -> None:
        if self.session is not None:
            await self.session.close()

    async def _fetch(self, action: str):
        async with self.session.get(f"{API_BASE}/{action}") as resp:
            if resp.status == 404:
                return None
            resp.raise_for_status()
            return first_result(await resp.json())

    async def _act(self, ctx: commands.Context, action: str, member: Optional[discord.Member]) -> None:
        target_text, solo_text = ACTIONS[action]
        if member is None or member.id == ctx.author.id:
            if solo_text is None:
                await ctx.send(embed=embeds.error(f"Who do you want to {action}? Mention someone: `{ctx.clean_prefix}{action} @member`"))
                return
            text = solo_text.format(a=ctx.author.display_name)
        else:
            text = target_text.format(a=ctx.author.display_name, b=member.display_name)
        try:
            result = await self._fetch(action)
        except (aiohttp.ClientError, TimeoutError, ValueError):
            log.warning("roleplay fetch failed for %s", action, exc_info=True)
            await ctx.send(embed=embeds.error("The GIF service didn't answer. Try again in a moment."))
            return
        if result is None:
            await ctx.send(embed=embeds.error(f"The GIF service has no `{action}` GIFs right now."))
            return
        url, anime = result
        await ctx.send(embed=embeds.make(None, f"**{text}**" + (f"\n*from {anime}*" if anime else ""), image=url))

    hug = _action_command("hug")
    pat = _action_command("pat")
    kiss = _action_command("kiss")
    cuddle = _action_command("cuddle")
    slap = _action_command("slap")
    poke = _action_command("poke")
    bite = _action_command("bite")
    bonk = _action_command("bonk")
    tickle = _action_command("tickle")
    highfive = _action_command("highfive")
    yeet = _action_command("yeet")
    wave = _action_command("wave")
    wink = _action_command("wink")
    blush = _action_command("blush")
    cry = _action_command("cry")
    dance = _action_command("dance")
    angry = _action_command("angry")
    baka = _action_command("baka")
    bleh = _action_command("bleh")
    blowkiss = _action_command("blowkiss")
    bored = _action_command("bored")
    carry = _action_command("carry")
    confused = _action_command("confused")
    facepalm = _action_command("facepalm")
    feed = _action_command("feed")
    handhold = _action_command("handhold")
    handshake = _action_command("handshake")
    happy = _action_command("happy")
    laugh = _action_command("laugh")
    lurk = _action_command("lurk")
    nod = _action_command("nod")
    nom = _action_command("nom")
    nope = _action_command("nope")
    peck = _action_command("peck")
    pout = _action_command("pout")
    punch = _action_command("punch")
    run = _action_command("run")
    salute = _action_command("salute")
    shocked = _action_command("shocked")
    shrug = _action_command("shrug")
    sleep = _action_command("sleep")
    smile = _action_command("smile")
    smug = _action_command("smug")
    spin = _action_command("spin")
    stare = _action_command("stare")
    tableflip = _action_command("tableflip")
    teehee = _action_command("teehee")
    think = _action_command("think")
    thumbsup = _action_command("thumbsup")
    wag = _action_command("wag")
    yawn = _action_command("yawn")

    @commands.command(name="rpactions", aliases=["actions"])
    async def rpactions(self, ctx: commands.Context) -> None:
        """List every roleplay action (each one is a command)."""
        needs_target = [n for n, (_, solo) in ACTIONS.items() if solo is None]
        solo_ok = [n for n, (_, solo) in ACTIONS.items() if solo is not None]
        await ctx.send(embed=embeds.make("🎭 Roleplay actions", fields=[
            ("Need someone to mention", ", ".join(f"`{n}`" for n in needs_target), False),
            ("Work alone or with someone", ", ".join(f"`{n}`" for n in solo_ok), False)]))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Roleplay(bot))
