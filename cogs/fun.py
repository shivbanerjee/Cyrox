from __future__ import annotations

import random
import unicodedata
from datetime import datetime, timezone
from typing import Optional

import discord
from discord.ext import commands

from .. import embeds, fun_data, textfx
from ..games_logic import seeded_percent, ship_name
from ..utils import progress_bar, truncate

ENCODERS = {"morse", "unmorse", "binary", "unbinary", "hex", "unhex", "base64", "unbase64"}


def _text_command(name: str, fn, desc: str):
    @commands.command(name=name, help=f"{desc}\n\nExample: {name} Hello world")
    @commands.cooldown(3, 6, commands.BucketType.user)
    async def command(self, ctx: commands.Context, *, text: str) -> None:
        if len(text) > 1000:
            await ctx.send(embed=embeds.error("Please keep the text under 1000 characters."))
            return
        try:
            out = fn(text)
        except ValueError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        out = truncate(out, 3900)
        body = f"```\n{out}\n```" if name in ENCODERS else out
        await ctx.send(embed=embeds.make(name.title(), body))

    return command


def _bank_command(name: str, bank, title: str, desc: str, aliases=()):
    @commands.command(name=name, aliases=list(aliases), help=desc)
    @commands.cooldown(2, 5, commands.BucketType.user)
    async def command(self, ctx: commands.Context) -> None:
        await ctx.send(embed=embeds.make(title, random.choice(bank)))

    return command


class Fun(commands.Cog):
    category = "fun"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ---- text effects (generated from textfx.TRANSFORMS)
    reverse = _text_command("reverse", *textfx.TRANSFORMS["reverse"])
    reversewords = _text_command("reversewords", *textfx.TRANSFORMS["reversewords"])
    mock = _text_command("mock", *textfx.TRANSFORMS["mock"])
    clap = _text_command("clap", *textfx.TRANSFORMS["clap"])
    owo = _text_command("owo", *textfx.TRANSFORMS["owo"])
    uwu = _text_command("uwu", *textfx.TRANSFORMS["uwu"])
    vaporwave = _text_command("vaporwave", *textfx.TRANSFORMS["vaporwave"])
    leet = _text_command("leet", *textfx.TRANSFORMS["leet"])
    upper = _text_command("upper", *textfx.TRANSFORMS["upper"])
    lower = _text_command("lower", *textfx.TRANSFORMS["lower"])
    titlecase = _text_command("titlecase", *textfx.TRANSFORMS["titlecase"])
    swapcase = _text_command("swapcase", *textfx.TRANSFORMS["swapcase"])
    sentencecase = _text_command("sentencecase", *textfx.TRANSFORMS["sentencecase"])
    fliptext = _text_command("fliptext", *textfx.TRANSFORMS["fliptext"])
    smallcaps = _text_command("smallcaps", *textfx.TRANSFORMS["smallcaps"])
    bold = _text_command("bold", *textfx.TRANSFORMS["bold"])
    italic = _text_command("italic", *textfx.TRANSFORMS["italic"])
    bolditalic = _text_command("bolditalic", *textfx.TRANSFORMS["bolditalic"])
    script = _text_command("script", *textfx.TRANSFORMS["script"])
    mono = _text_command("mono", *textfx.TRANSFORMS["mono"])
    bubble = _text_command("bubble", *textfx.TRANSFORMS["bubble"])
    strike = _text_command("strike", *textfx.TRANSFORMS["strike"])
    underline = _text_command("underline", *textfx.TRANSFORMS["underline"])
    spaced = _text_command("spaced", *textfx.TRANSFORMS["spaced"])
    shout = _text_command("shout", *textfx.TRANSFORMS["shout"])
    whisper = _text_command("whisper", *textfx.TRANSFORMS["whisper"])
    spoiler = _text_command("spoiler", *textfx.TRANSFORMS["spoiler"])
    snakecase = _text_command("snakecase", *textfx.TRANSFORMS["snakecase"])
    kebabcase = _text_command("kebabcase", *textfx.TRANSFORMS["kebabcase"])
    camelcase = _text_command("camelcase", *textfx.TRANSFORMS["camelcase"])
    pascalcase = _text_command("pascalcase", *textfx.TRANSFORMS["pascalcase"])
    slugify = _text_command("slugify", *textfx.TRANSFORMS["slugify"])
    squash = _text_command("squash", *textfx.TRANSFORMS["squash"])
    nospaces = _text_command("nospaces", *textfx.TRANSFORMS["nospaces"])
    sortwords = _text_command("sortwords", *textfx.TRANSFORMS["sortwords"])
    uniquewords = _text_command("uniquewords", *textfx.TRANSFORMS["uniquewords"])
    stutter = _text_command("stutter", *textfx.TRANSFORMS["stutter"])
    zalgo = _text_command("zalgo", *textfx.TRANSFORMS["zalgo"])
    emojify = _text_command("emojify", *textfx.TRANSFORMS["emojify"])
    piglatin = _text_command("piglatin", *textfx.TRANSFORMS["piglatin"])
    morse = _text_command("morse", *textfx.TRANSFORMS["morse"])
    unmorse = _text_command("unmorse", *textfx.TRANSFORMS["unmorse"])
    binary = _text_command("binary", *textfx.TRANSFORMS["binary"])
    unbinary = _text_command("unbinary", *textfx.TRANSFORMS["unbinary"])
    hexcode = _text_command("hex", *textfx.TRANSFORMS["hex"])
    unhex = _text_command("unhex", *textfx.TRANSFORMS["unhex"])
    base64 = _text_command("base64", *textfx.TRANSFORMS["base64"])
    unbase64 = _text_command("unbase64", *textfx.TRANSFORMS["unbase64"])
    rot13 = _text_command("rot13", *textfx.TRANSFORMS["rot13"])
    atbash = _text_command("atbash", *textfx.TRANSFORMS["atbash"])

    @commands.command()
    @commands.cooldown(3, 6, commands.BucketType.user)
    async def caesar(self, ctx: commands.Context, shift: int, *, text: str) -> None:
        """Caesar cipher: caesar <shift> <text> (negative shifts decode)."""
        await ctx.send(embed=embeds.make("Caesar cipher", f"Shift **{shift % 26}**\n```\n{truncate(textfx.caesar(text[:1000], shift), 1900)}\n```"))

    @commands.command()
    async def palindrome(self, ctx: commands.Context, *, text: str) -> None:
        """Check whether text reads the same backwards (ignores spaces and punctuation)."""
        ok = textfx.is_palindrome(text)
        await ctx.send(embed=embeds.make("Palindrome check", f"{'✅ Yes' if ok else '❌ No'}, that {'is' if ok else 'is not'} a palindrome."))

    @commands.command()
    async def anagram(self, ctx: commands.Context, first: str, *, second: str) -> None:
        """Check whether two texts are anagrams: anagram listen silent"""
        ok = textfx.is_anagram(first, second)
        await ctx.send(embed=embeds.make("Anagram check", f"{'✅ Yes' if ok else '❌ No'}, `{first[:40]}` and `{second[:40]}` {'are' if ok else 'are not'} anagrams."))

    @commands.command(aliases=["textstats", "count"])
    async def wordcount(self, ctx: commands.Context, *, text: str) -> None:
        """Count characters, words, lines and more in your text."""
        stats = textfx.text_stats(text)
        await ctx.send(embed=embeds.make("Text statistics", fields=[(k.title(), f"{v:,}", True) for k, v in stats.items()]))

    @commands.command()
    async def charinfo(self, ctx: commands.Context, *, characters: str) -> None:
        """Show the Unicode name and code point of up to 15 characters."""
        lines = [f"`{ord(c):#06x}` {c}  {unicodedata.name(c, 'unnamed character')}" for c in characters[:15] if not c.isspace()]
        await ctx.send(embed=embeds.make("Character info", "\n".join(lines) or "Nothing to show."))

    # ---- content banks
    joke = _bank_command("joke", fun_data.JOKES, "😂 Joke", "Tell a random joke.")
    dadjoke = _bank_command("dadjoke", fun_data.DAD_JOKES, "👨 Dad joke", "Tell a random dad joke.", ["dad"])
    pun = _bank_command("pun", fun_data.PUNS, "🥁 Pun", "Tell a random pun.")
    fact = _bank_command("fact", fun_data.FACTS, "🧠 Did you know?", "Share a random fact.", ["funfact"])
    quote = _bank_command("quote", fun_data.QUOTES, "💬 Quote", "Share a motivational line.", ["motivate"])
    advice = _bank_command("advice", fun_data.ADVICE, "💡 Advice", "Get a piece of friendly advice.")
    fortune = _bank_command("fortune", fun_data.FORTUNES, "🥠 Fortune", "Open a fortune cookie.", ["cookie"])
    wouldyourrather = _bank_command("wouldyourrather", fun_data.WOULD_YOU_RATHER, "🤔 Would you rather", "Get a would-you-rather question.", ["wyr"])
    truth = _bank_command("truth", fun_data.TRUTHS, "🙊 Truth", "Get a truth question.")
    dare = _bank_command("dare", fun_data.DARES, "😈 Dare", "Get a dare.")
    topic = _bank_command("topic", fun_data.TOPICS, "🗣️ Conversation starter", "Get a conversation starter.", ["icebreaker"])
    shower = _bank_command("shower", fun_data.SHOWER_THOUGHTS, "🚿 Shower thought", "Get a shower thought.", ["showerthought"])
    pickup = _bank_command("pickup", fun_data.PICKUP_LINES, "💘 Pickup line", "Get a cheesy pickup line.", ["pickupline"])
    nhie = _bank_command("nhie", fun_data.NEVER_HAVE_I_EVER, "🙋 Never have I ever", "Get a never-have-I-ever prompt.", ["neverhaveiever"])

    @commands.command()
    @commands.guild_only()
    async def compliment(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Compliment someone (or yourself)."""
        member = member or ctx.author
        await ctx.send(embed=embeds.make("💖 Compliment", f"{member.mention}, {random.choice(fun_data.COMPLIMENTS)}"))

    @commands.command()
    @commands.guild_only()
    async def roast(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """A light-hearted roast (all in good fun)."""
        member = member or ctx.author
        await ctx.send(embed=embeds.make("🔥 Roast", f"{member.mention}, {random.choice(fun_data.ROASTS)}"))

    @commands.command()
    async def riddle(self, ctx: commands.Context) -> None:
        """Get a riddle. The answer is hidden under a spoiler."""
        question, answer = random.choice(fun_data.RIDDLES)
        await ctx.send(embed=embeds.make("🧩 Riddle", f"{question}\n\nAnswer: ||{answer}||"))

    @commands.command(name="randomname", aliases=["namegen"])
    async def randomname(self, ctx: commands.Context) -> None:
        """Generate five fun random names."""
        names = [f"{random.choice(fun_data.ADJECTIVES)}{random.choice(fun_data.NOUNS)}{random.randint(1, 99)}" for _ in range(5)]
        await ctx.send(embed=embeds.make("🎲 Random names", "\n".join(f"• {n}" for n in names)))

    # ---- meters (stable per input, so the same question always gets the same answer)
    @commands.command()
    @commands.guild_only()
    async def ship(self, ctx: commands.Context, first: discord.Member, second: Optional[discord.Member] = None) -> None:
        """See how compatible two members are."""
        second = second or ctx.author
        a, b = sorted((first.id, second.id))
        pct = seeded_percent("ship", a, b)
        verdict = "A perfect match!" if pct >= 90 else "Great chemistry." if pct >= 70 else "Could work." if pct >= 45 else "Just friends." if pct >= 20 else "Not meant to be."
        await ctx.send(embed=embeds.make("💞 Ship", f"{first.mention} + {second.mention}\n**{ship_name(first.display_name, second.display_name)}**\n\n"
                                         f"{progress_bar(pct / 100)} **{pct}%**\n{verdict}"))

    @commands.command()
    async def rate(self, ctx: commands.Context, *, thing: str) -> None:
        """Rate anything from 0 to 10."""
        score = seeded_percent("rate", thing.lower().strip()) // 10
        await ctx.send(embed=embeds.make("⭐ Rating", f"I rate **{truncate(thing, 100)}** a **{score}/10**.\n{progress_bar(score / 10)}"))

    @commands.command()
    @commands.guild_only()
    async def iq(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """A completely scientific IQ reading."""
        member = member or ctx.author
        score = 80 + seeded_percent("iq", member.id) * 80 // 100
        await ctx.send(embed=embeds.make("🧠 IQ test", f"{member.mention}'s IQ is **{score}**."))

    @commands.command()
    @commands.guild_only()
    async def luck(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Check today's luck (it changes every day)."""
        member = member or ctx.author
        pct = seeded_percent("luck", member.id, datetime.now(timezone.utc).date().isoformat())
        await ctx.send(embed=embeds.make("🍀 Luck today", f"{member.mention}: {progress_bar(pct / 100)} **{pct}%**"))

    @commands.command()
    @commands.guild_only()
    async def vibecheck(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Run a vibe check."""
        member = member or ctx.author
        passed = random.random() < 0.7
        await ctx.send(embed=embeds.make("✨ Vibe check", f"{member.mention} {'passed' if passed else 'failed'} the vibe check.", color=0x57F287 if passed else 0xED4245))

    @commands.command()
    @commands.guild_only()
    async def aura(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Read someone's aura (stable for the day)."""
        member = member or ctx.author
        score = seeded_percent("aura", member.id, datetime.now(timezone.utc).date().isoformat()) * 100 - 5000
        await ctx.send(embed=embeds.make("🌌 Aura reading", f"{member.mention}'s aura today: **{score:+,}**"))

    @commands.command()
    @commands.guild_only()
    async def charisma(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Measure someone's charisma."""
        member = member or ctx.author
        pct = seeded_percent("charisma", member.id)
        await ctx.send(embed=embeds.make("😎 Charisma", f"{member.mention}: {progress_bar(pct / 100)} **{pct}%**"))

    @commands.command()
    @commands.guild_only()
    async def coolness(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Measure how cool someone is."""
        member = member or ctx.author
        pct = seeded_percent("cool", member.id)
        await ctx.send(embed=embeds.make("🕶️ Coolness", f"{member.mention}: {progress_bar(pct / 100)} **{pct}%**"))

    @commands.command()
    @commands.guild_only()
    async def mood(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Guess someone's mood today."""
        member = member or ctx.author
        moods = ["energetic ⚡", "relaxed 😌", "curious 🧐", "sleepy 😴", "cheerful 😄", "focused 🎯", "adventurous 🧭", "creative 🎨", "chill 🧊", "hungry 🍕"]
        pick = moods[seeded_percent("mood", member.id, datetime.now(timezone.utc).date().isoformat()) % len(moods)]
        await ctx.send(embed=embeds.make("🔮 Mood", f"{member.mention} is feeling **{pick}** today."))

    @commands.command(aliases=["lucky"])
    @commands.guild_only()
    async def luckynumber(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Get today's lucky number (1-99)."""
        member = member or ctx.author
        n = seeded_percent("lucky", member.id, datetime.now(timezone.utc).date().isoformat()) % 99 + 1
        await ctx.send(embed=embeds.make("🍀 Lucky number", f"{member.mention}'s lucky number today is **{n}**."))

    @commands.command()
    async def dailyfact(self, ctx: commands.Context) -> None:
        """The fact of the day (the same for everyone until midnight UTC)."""
        i = datetime.now(timezone.utc).date().toordinal() % len(fun_data.FACTS)
        await ctx.send(embed=embeds.make("📆 Fact of the day", fun_data.FACTS[i]))

    @commands.command()
    async def dailyquote(self, ctx: commands.Context) -> None:
        """The motivational line of the day (the same for everyone until midnight UTC)."""
        i = datetime.now(timezone.utc).date().toordinal() % len(fun_data.QUOTES)
        await ctx.send(embed=embeds.make("📆 Quote of the day", fun_data.QUOTES[i]))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Fun(bot))
