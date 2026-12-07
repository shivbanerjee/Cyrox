from __future__ import annotations

import hashlib
import math
import random
import secrets
import string
import uuid
from datetime import date, datetime, timezone
from typing import Optional
from urllib.parse import quote, unquote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

import discord
from discord.ext import commands

from .. import calcx, colorfx, embeds, mathx, units
from ..datefx import (DISCORD_STYLES, DateError, age_on, chinese_zodiac, discord_stamps, is_leap, moon_phase, parse_date, parse_datetime,
                      snowflake_time, zodiac_sign)
from ..utils import clamp, truncate

LOREM = ("lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore et dolore magna aliqua ut enim "
         "ad minim veniam quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat duis aute irure dolor in "
         "reprehenderit in voluptate velit esse cillum dolore eu fugiat nulla pariatur excepteur sint occaecat cupidatat non proident "
         "sunt in culpa qui officia deserunt mollit anim id est laborum").split()


def _unit_command(name: str, category: str, example: str):
    @commands.command(name=name, help=f"Convert {category} units: {name} <value> <from> <to>\n\nExample: {name} {example}")
    async def command(self, ctx: commands.Context, value: float, source: str, destination: str) -> None:
        result = units.convert(category, value, source, destination)
        await ctx.send(embed=embeds.make(category.title() + " conversion", f"**{units.fmt_number(value)} {units.norm(source)}** = **{units.fmt_number(result)} {units.norm(destination)}**"))

    return command


class Tools(commands.Cog):
    category = "tools"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ---- maths
    @commands.command(aliases=["calculate", "math"])
    async def calc(self, ctx: commands.Context, *, expression: str) -> None:
        """Calculate an expression: calc (2 + 3) * 4 / sqrt(16)"""
        result = mathx.calculate(expression)
        await ctx.send(embed=embeds.make("🧮 Calculator", f"`{truncate(expression, 150)}`\n= **{mathx.format_result(result)}**"))

    @commands.command()
    async def percent(self, ctx: commands.Context, percentage: float, of: float) -> None:
        """Find a percentage of a number: percent 15 200"""
        await ctx.send(embed=embeds.make("Percentage", f"**{units.fmt_number(percentage)}%** of **{units.fmt_number(of)}** = **{units.fmt_number(of * percentage / 100)}**"))

    @commands.command(aliases=["pchange"])
    async def percentchange(self, ctx: commands.Context, old: float, new: float) -> None:
        """Percentage change between two numbers: percentchange 80 100"""
        if old == 0:
            await ctx.send(embed=embeds.error("The starting value can't be zero."))
            return
        change = (new - old) / abs(old) * 100
        await ctx.send(embed=embeds.make("Percentage change", f"From **{units.fmt_number(old)}** to **{units.fmt_number(new)}**: **{change:+.2f}%**"))

    @commands.command(name="numstats", aliases=["average", "mean"])
    async def stats(self, ctx: commands.Context, *, numbers: str) -> None:
        """Statistics for a list of numbers: stats 4 8 15 16 23 42"""
        data = mathx.describe(mathx.parse_numbers(numbers))
        await ctx.send(embed=embeds.make("📊 Statistics", fields=[(k.title(), mathx.format_result(v), True) for k, v in data.items()]))

    @commands.command(aliases=["fact_n"])
    async def factorial(self, ctx: commands.Context, n: int) -> None:
        """Compute n! (n up to 170)."""
        await ctx.send(embed=embeds.make("Factorial", f"**{n}!** = **{mathx.format_result(mathx.calculate(f'factorial({n})'))}**"))

    @commands.command()
    async def prime(self, ctx: commands.Context, number: int) -> None:
        """Check whether a number is prime."""
        if not 0 <= number <= 10 ** 12:
            await ctx.send(embed=embeds.error("Use a number from 0 to 1,000,000,000,000."))
            return
        ok = mathx.is_prime(number)
        await ctx.send(embed=embeds.make("Prime check", f"**{number:,}** is {'✅ prime' if ok else '❌ not prime'}."))

    @commands.command()
    async def primes(self, ctx: commands.Context, up_to: int) -> None:
        """List the primes up to a number (max 2000)."""
        up_to = clamp(up_to, 2, 2000)
        found = mathx.primes_up_to(up_to)
        await ctx.send(embed=embeds.make(f"Primes up to {up_to}", truncate(", ".join(map(str, found)), 3900), page=f"{len(found)} primes"))

    @commands.command(aliases=["factorize"])
    async def primefactors(self, ctx: commands.Context, number: int) -> None:
        """Break a number into prime factors."""
        if not 2 <= number <= 10 ** 12:
            await ctx.send(embed=embeds.error("Use a number from 2 to 1,000,000,000,000."))
            return
        await ctx.send(embed=embeds.make("Prime factors", f"**{number:,}** = " + " × ".join(map(str, mathx.prime_factors(number)))))

    @commands.command()
    async def gcd(self, ctx: commands.Context, a: int, b: int) -> None:
        """Greatest common divisor of two whole numbers."""
        await ctx.send(embed=embeds.make("GCD", f"gcd({a}, {b}) = **{math.gcd(a, b)}**"))

    @commands.command()
    async def lcm(self, ctx: commands.Context, a: int, b: int) -> None:
        """Least common multiple of two whole numbers."""
        await ctx.send(embed=embeds.make("LCM", f"lcm({a}, {b}) = **{math.lcm(a, b):,}**"))

    @commands.command(aliases=["fib"])
    async def fibonacci(self, ctx: commands.Context, n: int) -> None:
        """The n-th Fibonacci number (n up to 5000)."""
        if not 0 <= n <= 5000:
            await ctx.send(embed=embeds.error("Use n from 0 to 5000."))
            return
        await ctx.send(embed=embeds.make("Fibonacci", f"F({n}) = **{truncate(str(mathx.fibonacci(n)), 1800)}**"))

    @commands.command()
    async def roman(self, ctx: commands.Context, value: str) -> None:
        """Convert between numbers and Roman numerals: roman 2024 / roman MMXXIV"""
        if value.isdigit():
            await ctx.send(embed=embeds.make("Roman numerals", f"**{value}** = **{mathx.to_roman(int(value))}**"))
        else:
            await ctx.send(embed=embeds.make("Roman numerals", f"**{value.upper()}** = **{mathx.from_roman(value)}**"))

    @commands.command(aliases=["numberwords", "spell"])
    async def numwords(self, ctx: commands.Context, number: int) -> None:
        """Write a number out in English words."""
        await ctx.send(embed=embeds.make("Number in words", f"**{number:,}**\n{mathx.number_to_words(number)}"))

    @commands.command(name="base", aliases=["baseconvert"])
    async def base(self, ctx: commands.Context, number: str, from_base: int, to_base: int) -> None:
        """Convert a number between bases 2-36: base ff 16 2"""
        await ctx.send(embed=embeds.make("Base conversion", f"`{number}` (base {from_base}) = `{mathx.convert_base(number, from_base, to_base)}` (base {to_base})"))

    # ---- unit conversion
    @commands.command(aliases=["conv"])
    async def convert(self, ctx: commands.Context, value: float, source: str, destination: str) -> None:
        """Convert between any two known units: convert 10 km mi"""
        category = units.find_category(source, destination)
        result = units.convert(category, value, source, destination)
        await ctx.send(embed=embeds.make(category.title() + " conversion", f"**{units.fmt_number(value)} {units.norm(source)}** = **{units.fmt_number(result)} {units.norm(destination)}**"))

    temp = _unit_command("temp", "temperature", "100 c f")
    length = _unit_command("length", "length", "5 km mi")
    weight = _unit_command("weight", "mass", "70 kg lb")
    volume_cmd = _unit_command("liquid", "volume", "2 l gal")
    speed = _unit_command("speedconv", "speed", "100 km/h mph")
    area = _unit_command("area", "area", "1 acre m2")
    datasize = _unit_command("datasize", "data", "1 gib mb")
    timeconv = _unit_command("timeconv", "time", "3 d h")

    @commands.command(name="units")
    async def units_cmd(self, ctx: commands.Context) -> None:
        """List every unit the converters understand."""
        fields = [(name.title(), ", ".join(f"`{u}`" for u in table), False) for name, table in units.CATEGORIES.items()]
        fields.append(("Temperature", "`c`, `f`, `k`", False))
        await ctx.send(embed=embeds.make("Supported units", "Use names or symbols, e.g. `convert 5 mile km`.", fields=fields))

    # ---- everyday calculators
    @commands.command()
    async def tip(self, ctx: commands.Context, bill: float, percent: float = 15, people: int = 1) -> None:
        """Work out a tip and split the bill: tip <bill> [percent=15] [people=1]"""
        if bill <= 0 or not 0 <= percent <= 100 or not 1 <= people <= 100:
            await ctx.send(embed=embeds.error("Use a positive bill, a tip of 0-100% and 1-100 people."))
            return
        tip = bill * percent / 100
        total = bill + tip
        await ctx.send(embed=embeds.make("💵 Tip calculator", fields=[("Tip", f"{tip:,.2f}", True), ("Total", f"{total:,.2f}", True), ("Per person", f"{total / people:,.2f}", True)]))

    @commands.command()
    async def bmi(self, ctx: commands.Context, weight_kg: float, height_cm: float) -> None:
        """Body mass index: bmi <kg> <cm>"""
        if not (10 <= weight_kg <= 500 and 50 <= height_cm <= 260):
            await ctx.send(embed=embeds.error("Use a weight of 10-500 kg and a height of 50-260 cm."))
            return
        value = weight_kg / (height_cm / 100) ** 2
        band = "Underweight" if value < 18.5 else "Normal range" if value < 25 else "Overweight" if value < 30 else "Obese range"
        await ctx.send(embed=embeds.make("BMI", f"Your BMI is **{value:.1f}** ({band}).\nBMI is only a rough screening number and is not medical advice."))

    @commands.command()
    async def discount(self, ctx: commands.Context, price: float, percent: float) -> None:
        """Price after a discount: discount 80 25"""
        if price < 0 or not 0 <= percent <= 100:
            await ctx.send(embed=embeds.error("Use a non-negative price and a discount of 0-100%."))
            return
        await ctx.send(embed=embeds.make("🏷️ Discount", fields=[("Final price", f"{price * (1 - percent / 100):,.2f}", True), ("You save", f"{price * percent / 100:,.2f}", True)]))

    @commands.command(aliases=["compound"])
    async def interest(self, ctx: commands.Context, principal: float, annual_rate: float, years: float) -> None:
        """Compound interest (yearly): interest <principal> <rate %> <years>"""
        if principal <= 0 or not 0 <= annual_rate <= 100 or not 0 < years <= 100:
            await ctx.send(embed=embeds.error("Use a positive principal, a rate of 0-100% and 0-100 years."))
            return
        total = principal * (1 + annual_rate / 100) ** years
        await ctx.send(embed=embeds.make("📈 Compound interest", fields=[("Final amount", f"{total:,.2f}", True), ("Interest earned", f"{total - principal:,.2f}", True)]))

    # ---- generators
    @commands.command(aliases=["pass", "genpass"])
    async def password(self, ctx: commands.Context, length: int = 16, symbols: bool = True) -> None:
        """Generate a secure random password and DM it to you: password [length 8-64] [symbols yes/no]"""
        length = clamp(length, 8, 64)
        alphabet = string.ascii_letters + string.digits + ("!@#$%^&*()-_=+" if symbols else "")
        while True:
            pw = "".join(secrets.choice(alphabet) for _ in range(length))
            if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
                break
        try:
            await ctx.author.send(embed=embeds.make("🔐 Your password", f"```\n{pw}\n```\nGenerated locally by the bot; it is not stored."))
            await ctx.send(embed=embeds.success("I sent your password in a DM."))
        except discord.Forbidden:
            await ctx.send(embed=embeds.error("I can't DM you. Enable direct messages from server members and try again. I won't post passwords in a public channel."))

    @commands.command(aliases=["guid"])
    async def uuid(self, ctx: commands.Context) -> None:
        """Generate a random UUID (version 4)."""
        await ctx.send(embed=embeds.make("UUID", f"`{uuid.uuid4()}`"))

    @commands.command(name="hash")
    async def hash_cmd(self, ctx: commands.Context, algorithm: str, *, text: str) -> None:
        """Hash text with md5, sha1, sha256 or sha512: hash sha256 hello"""
        algorithm = algorithm.lower()
        if algorithm not in ("md5", "sha1", "sha256", "sha512"):
            await ctx.send(embed=embeds.error("Choose `md5`, `sha1`, `sha256` or `sha512`."))
            return
        digest = hashlib.new(algorithm, text.encode("utf-8")).hexdigest()
        await ctx.send(embed=embeds.make(algorithm.upper(), f"```\n{digest}\n```"))

    @commands.command()
    async def urlencode(self, ctx: commands.Context, *, text: str) -> None:
        """Percent-encode text for use in a URL."""
        await ctx.send(embed=embeds.make("URL encode", f"```\n{truncate(quote(text, safe=''), 1900)}\n```"))

    @commands.command()
    async def urldecode(self, ctx: commands.Context, *, text: str) -> None:
        """Decode percent-encoded text."""
        await ctx.send(embed=embeds.make("URL decode", f"```\n{truncate(unquote(text), 1900)}\n```"))

    @commands.command(aliases=["ipsum"])
    async def lorem(self, ctx: commands.Context, words: int = 40) -> None:
        """Generate placeholder text (up to 200 words)."""
        words = clamp(words, 5, 200)
        text = " ".join(random.choice(LOREM) for _ in range(words)).capitalize() + "."
        await ctx.send(embed=embeds.make("Lorem ipsum", text))

    @commands.command(aliases=["rand", "rng"])
    async def randint(self, ctx: commands.Context, low: int = 1, high: int = 100) -> None:
        """Pick a random whole number: randint [low] [high]"""
        if low > high:
            low, high = high, low
        await ctx.send(embed=embeds.make("🎲 Random number", f"Between {low:,} and {high:,}: **{random.randint(low, high):,}**"))

    # ---- time and Discord data
    @commands.command(aliases=["ts"])
    async def timestamp(self, ctx: commands.Context, *, when: str) -> None:
        """Make Discord timestamps (UTC): timestamp 2025-12-31 18:30"""
        stamps = discord_stamps(parse_datetime(when))
        lines = [f"{stamps[s]} ({label})\n`{stamps[s]}`" for s, label in DISCORD_STYLES.items()]
        await ctx.send(embed=embeds.make("Discord timestamps", "\n\n".join(lines)))

    @commands.command(aliases=["tz"])
    async def timezone(self, ctx: commands.Context, name: str) -> None:
        """Show the current time in a time zone: timezone Europe/London"""
        try:
            zone = ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            await ctx.send(embed=embeds.error(f"I don't know the zone `{name[:40]}`. Search with `{ctx.clean_prefix}timezones <word>`."))
            return
        now = datetime.now(zone)
        await ctx.send(embed=embeds.make(f"🕒 {name}", f"**{now:%A, %d %B %Y}**\n**{now:%H:%M:%S}** (UTC{now:%z})"))

    @commands.command()
    async def timezones(self, ctx: commands.Context, *, search: str) -> None:
        """Search time zone names: timezones paris"""
        word = search.lower().replace(" ", "_")
        found = sorted(z for z in available_timezones() if word in z.lower())[:30]
        await ctx.send(embed=embeds.make("Time zones", ", ".join(f"`{z}`" for z in found) if found else "No match."))

    @commands.command(aliases=["utc"])
    async def now(self, ctx: commands.Context) -> None:
        """Show the current UTC date and time."""
        now = datetime.now(timezone.utc)
        await ctx.send(embed=embeds.make("🕒 UTC now", f"**{now:%A, %d %B %Y}**\n**{now:%H:%M:%S}** UTC\nUnix: `{int(now.timestamp())}`"))

    @commands.command()
    async def age(self, ctx: commands.Context, birthdate: str) -> None:
        """Work out an exact age from a birth date: age 2001-04-23"""
        result = age_on(parse_date(birthdate), datetime.now(timezone.utc).date())
        await ctx.send(embed=embeds.make("🎂 Age", f"**{result.years}** years, **{result.months}** months, **{result.days}** days\n"
                                                    f"({result.total_days:,} days old, next birthday in {result.next_birthday_in} days)"))

    @commands.command(aliases=["daysuntil"])
    async def countdown(self, ctx: commands.Context, target: str) -> None:
        """Days until a date: countdown 2026-01-01"""
        today = datetime.now(timezone.utc).date()
        days = (parse_date(target) - today).days
        text = f"**{days}** day(s) to go." if days > 0 else "That's **today**!" if days == 0 else f"That was **{-days}** day(s) ago."
        await ctx.send(embed=embeds.make("⏳ Countdown", text))

    @commands.command(aliases=["sf"])
    async def snowflake(self, ctx: commands.Context, snowflake: int) -> None:
        """Find out when a Discord ID (user, message, channel...) was created."""
        created = snowflake_time(snowflake)
        await ctx.send(embed=embeds.make("❄️ Snowflake", f"`{snowflake}` was created {discord.utils.format_dt(created, 'F')} ({discord.utils.format_dt(created, 'R')})"))

    @commands.command(name="permvalue", aliases=["permcalc"])
    async def permissions_value(self, ctx: commands.Context, value: int) -> None:
        """Decode a Discord permission number into permission names."""
        if not 0 <= value < 2 ** 53:
            await ctx.send(embed=embeds.error("That number is out of range."))
            return
        names = [n.replace("_", " ").title() for n, v in discord.Permissions(value) if v]
        await ctx.send(embed=embeds.make(f"Permissions `{value}`", truncate(", ".join(names) or "None", 3900)))

    # ---- calendar and astronomy
    @commands.command(aliases=["sunsign", "starsign"])
    async def zodiac(self, ctx: commands.Context, *, birthday: str) -> None:
        """Find a Western zodiac sign (for fun): zodiac 25/12 or zodiac 25 Dec"""
        from ..birthdays import parse_birthday
        day, month = parse_birthday(birthday)
        await ctx.send(embed=embeds.make("🔮 Zodiac sign", f"Born on {day}/{month}: **{zodiac_sign(day, month)}**\nFor entertainment only."))

    @commands.command(aliases=["cz"])
    async def chinesezodiac(self, ctx: commands.Context, year: int) -> None:
        """Find the Chinese zodiac animal of a year (the animal really changes at Lunar New Year)."""
        await ctx.send(embed=embeds.make("🐉 Chinese zodiac", f"**{year}** is the year of the **{chinese_zodiac(year)}**.\nThe real year starts at Lunar New Year (January or February)."))

    @commands.command(aliases=["moon"])
    async def moonphase(self, ctx: commands.Context, date_text: Optional[str] = None) -> None:
        """Show the moon phase for today or a date: moonphase 2025-12-31"""
        day = parse_date(date_text) if date_text else datetime.now(timezone.utc).date()
        name, illum, age = moon_phase(day)
        await ctx.send(embed=embeds.make("🌙 Moon phase", f"**{day:%d %B %Y}**\n{name}\nIlluminated: **{illum * 100:.0f}%** • Age: **{age:.1f}** days\nApproximate (mean lunar cycle)."))

    @commands.command(aliases=["weekday"])
    async def dayofweek(self, ctx: commands.Context, date_text: str) -> None:
        """Find the weekday of a date: dayofweek 2030-01-01"""
        d = parse_date(date_text)
        await ctx.send(embed=embeds.make("📅 Day of the week", f"**{d:%d %B %Y}** is a **{d:%A}** (day {d.timetuple().tm_yday} of the year, ISO week {d.isocalendar()[1]})."))

    @commands.command(aliases=["isleap"])
    async def leapyear(self, ctx: commands.Context, year: int) -> None:
        """Check whether a year is a leap year."""
        if not 1 <= year <= 9999:
            await ctx.send(embed=embeds.error("Use a year from 1 to 9999."))
            return
        await ctx.send(embed=embeds.make("Leap year", f"**{year}** {'**is**' if is_leap(year) else 'is **not**'} a leap year."))

    @commands.command(aliases=["datediff"])
    async def daysbetween(self, ctx: commands.Context, first: str, second: str) -> None:
        """Days between two dates: daysbetween 2025-01-01 2025-12-31"""
        a, b = parse_date(first), parse_date(second)
        days = abs((b - a).days)
        await ctx.send(embed=embeds.make("Date difference", f"**{days:,}** day(s) (about {days / 7:.1f} weeks or {days / 365.25:.2f} years)."))

    @commands.command(aliases=["week"])
    async def weeknumber(self, ctx: commands.Context, date_text: Optional[str] = None) -> None:
        """ISO week number of today or a date."""
        d = parse_date(date_text) if date_text else datetime.now(timezone.utc).date()
        year, week, _ = d.isocalendar()
        await ctx.send(embed=embeds.make("Week number", f"{d:%d %B %Y} is in ISO week **{week}** of **{year}**."))

    # ---- developer helpers
    @commands.command(aliases=["json", "prettyjson"])
    async def jsonformat(self, ctx: commands.Context, *, text: str) -> None:
        """Pretty-print JSON."""
        await ctx.send(embed=embeds.make("JSON", f"```json\n{calcx.pretty_json(text)}\n```"))

    @commands.command(aliases=["topwords"])
    async def wordfreq(self, ctx: commands.Context, *, text: str) -> None:
        """Show the most frequent words in a text."""
        rows = calcx.word_frequency(text)
        await ctx.send(embed=embeds.make("Word frequency", "\n".join(f"**{w}**: {n}" for w, n in rows) or "No words found."))

    @commands.command()
    async def readingtime(self, ctx: commands.Context, *, text: str) -> None:
        """Estimate how long a text takes to read (200 words per minute)."""
        minutes = calcx.reading_minutes(text)
        await ctx.send(embed=embeds.make("📖 Reading time", f"{len(text.split())} words ≈ **{minutes:.1f} minute(s)**" if minutes >= 0.1 else "Under 10 seconds."))

    # ---- colours
    @commands.command(aliases=["rcolor"])
    async def randomcolor(self, ctx: commands.Context) -> None:
        """Get a random colour."""
        rgb = tuple(random.randint(0, 255) for _ in range(3))
        await ctx.send(embed=embeds.make(colorfx.to_hex(rgb), color=(rgb[0] << 16) | (rgb[1] << 8) | rgb[2], fields=[
            ("HEX", f"`{colorfx.to_hex(rgb)}`", True), ("RGB", f"`{rgb[0]}, {rgb[1]}, {rgb[2]}`", True), ("HSL", "`{}°, {}%, {}%`".format(*colorfx.to_hsl(rgb)), True)]))

    @commands.command()
    async def hex2rgb(self, ctx: commands.Context, value: str) -> None:
        """Convert a hex colour to RGB: hex2rgb #ff8800"""
        r, g, b = colorfx.parse_color(value)
        await ctx.send(embed=embeds.make("HEX → RGB", f"`{colorfx.to_hex((r, g, b))}` = `rgb({r}, {g}, {b})`"))

    @commands.command()
    async def rgb2hex(self, ctx: commands.Context, red: int, green: int, blue: int) -> None:
        """Convert RGB values to hex: rgb2hex 255 136 0"""
        if not all(0 <= v <= 255 for v in (red, green, blue)):
            await ctx.send(embed=embeds.error("Each value must be between 0 and 255."))
            return
        await ctx.send(embed=embeds.make("RGB → HEX", f"`rgb({red}, {green}, {blue})` = `{colorfx.to_hex((red, green, blue))}`"))

    @commands.command()
    async def colorcontrast(self, ctx: commands.Context, first: str, second: str = "#ffffff") -> None:
        """WCAG contrast ratio of two colours: colorcontrast #333 #fff"""
        a, b = colorfx.parse_color(first), colorfx.parse_color(second)
        ratio = colorfx.contrast_ratio(a, b)
        verdict = "AAA (excellent)" if ratio >= 7 else "AA (good for normal text)" if ratio >= 4.5 else "AA for large text only" if ratio >= 3 else "Poor contrast"
        await ctx.send(embed=embeds.make("Colour contrast", f"`{colorfx.to_hex(a)}` vs `{colorfx.to_hex(b)}`: **{ratio:.2f}:1**\n{verdict}"))

    # ---- geometry and algebra
    @commands.command(aliases=["solvequadratic"])
    async def quadratic(self, ctx: commands.Context, a: float, b: float, c: float) -> None:
        """Solve ax² + bx + c = 0: quadratic 1 -3 2"""
        kind, roots = calcx.quadratic(a, b, c)
        await ctx.send(embed=embeds.make("Quadratic equation", f"{a:g}x² + {b:g}x + {c:g} = 0\nSolutions ({kind}):\n" + "\n".join(f"• x = **{calcx.fmt_root(r)}**" for r in roots)))

    @commands.command(aliases=["triangle"])
    async def triarea(self, ctx: commands.Context, a: float, b: float, c: float) -> None:
        """Area, perimeter and type of a triangle from its three sides."""
        r = calcx.heron(a, b, c)
        await ctx.send(embed=embeds.make("📐 Triangle", fields=[("Area", f"{r['area']:.4f}", True), ("Perimeter", f"{r['perimeter']:g}", True), ("Type", str(r["type"]), True)]))

    @commands.command(name="circlecalc", aliases=["circlearea"])
    async def circlecalc(self, ctx: commands.Context, radius: float) -> None:
        """Diameter, circumference and area of a circle from its radius."""
        r = calcx.circle(radius)
        await ctx.send(embed=embeds.make("⭕ Circle", fields=[(k.title(), f"{v:,.4f}", True) for k, v in r.items()]))

    @commands.command()
    async def distance(self, ctx: commands.Context, x1: float, y1: float, x2: float, y2: float) -> None:
        """Distance between two points: distance 0 0 3 4"""
        await ctx.send(embed=embeds.make("Distance", f"({x1:g}, {y1:g}) → ({x2:g}, {y2:g}) = **{math.hypot(x2 - x1, y2 - y1):.6g}**"))

    @commands.command()
    async def midpoint(self, ctx: commands.Context, x1: float, y1: float, x2: float, y2: float) -> None:
        """Midpoint of two points: midpoint 0 0 4 6"""
        await ctx.send(embed=embeds.make("Midpoint", f"The midpoint is **({(x1 + x2) / 2:g}, {(y1 + y2) / 2:g})**."))

    @commands.command()
    async def slope(self, ctx: commands.Context, x1: float, y1: float, x2: float, y2: float) -> None:
        """Slope and line equation through two points: slope 0 1 2 5"""
        if x1 == x2:
            await ctx.send(embed=embeds.make("Slope", f"The line is vertical: **x = {x1:g}** (undefined slope)."))
            return
        m = (y2 - y1) / (x2 - x1)
        await ctx.send(embed=embeds.make("Slope", f"Slope **m = {m:g}**\nLine: **y = {m:g}x + {y1 - m * x1:g}**"))

    @commands.command(aliases=["ratio"])
    async def simplifyratio(self, ctx: commands.Context, a: int, b: int) -> None:
        """Simplify a ratio: simplifyratio 24 36"""
        x, y = calcx.simplify_ratio(a, b)
        await ctx.send(embed=embeds.make("Ratio", f"**{a}:{b}** simplifies to **{x}:{y}**."))

    @commands.command(aliases=["fraction"])
    async def tofraction(self, ctx: commands.Context, decimal: str) -> None:
        """Turn a decimal into a fraction: tofraction 0.375"""
        f = calcx.to_fraction(decimal)
        await ctx.send(embed=embeds.make("Fraction", f"`{decimal[:30]}` ≈ **{f.numerator}/{f.denominator}**"))

    @commands.command(aliases=["sci"])
    async def scinotation(self, ctx: commands.Context, number: float) -> None:
        """Write a number in scientific notation."""
        await ctx.send(embed=embeds.make("Scientific notation", f"`{number:g}` = **{calcx.sci_notation(number)}**"))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Tools(bot))
