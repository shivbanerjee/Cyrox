from __future__ import annotations

import asyncio
import io
from typing import Optional

import discord
from discord.ext import commands
from PIL import Image

from .. import embeds, imaging

_SEM = asyncio.Semaphore(2)  # image work is CPU-heavy; keep at most two jobs running


def _effect_command(name: str):
    @commands.command(name=name, help=f"Apply the {name} effect to an image.\n\nUses an attached image, the image of the message you reply to, "
                                      f"a mentioned member's avatar, or your own avatar.")
    @commands.guild_only()
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def command(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        await self._run(ctx, member, lambda data: imaging.process_effect(data, name))

    return command


class ImageTools(commands.Cog):
    category = "imagetools"

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _source(self, ctx: commands.Context, member: Optional[discord.Member]) -> bytes:
        """Image bytes from an attachment, a replied-to message, a member avatar or the author's avatar.
        Only Discord-hosted data is read (Attachment.read / Asset.read); no user-supplied URLs are fetched."""
        candidates = list(ctx.message.attachments)
        ref = ctx.message.reference
        if not candidates and ref is not None and isinstance(ref.resolved, discord.Message):
            candidates = list(ref.resolved.attachments)
        for att in candidates:
            if (att.content_type or "").startswith("image/") or att.filename.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
                if att.size > imaging.MAX_BYTES:
                    raise imaging.ImageError("That image is larger than 8 MB.")
                return await att.read()
        target = member or ctx.author
        return await target.display_avatar.replace(size=512, static_format="png").read()

    async def _run(self, ctx: commands.Context, member: Optional[discord.Member], func) -> None:
        try:
            data = await self._source(ctx, member)
            async with _SEM:
                png = await asyncio.to_thread(func, data)
        except imaging.ImageError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        except discord.HTTPException:
            await ctx.send(embed=embeds.error("I couldn't download that image."))
            return
        await ctx.send(embed=embeds.make(image="attachment://result.png"), file=discord.File(io.BytesIO(png), filename="result.png"))

    invert = _effect_command("invert")
    grayscale = _effect_command("grayscale")
    sepia = _effect_command("sepia")
    blur = _effect_command("blur")
    pixelate = _effect_command("pixelate")
    flip = _effect_command("flip")
    mirror = _effect_command("mirror")
    rotate = _effect_command("rotate")
    emboss = _effect_command("emboss")
    contour = _effect_command("contour")
    sharpen = _effect_command("sharpen")
    edges = _effect_command("edges")
    posterize = _effect_command("posterize")
    solarize = _effect_command("solarize")
    equalize = _effect_command("equalize")
    autocontrast = _effect_command("autocontrast")
    brighten = _effect_command("brighten")
    darken = _effect_command("darken")
    contrast = _effect_command("contrast")
    saturate = _effect_command("saturate")
    sketch = _effect_command("sketch")
    hue = _effect_command("hue")
    duotone = _effect_command("duotone")
    noise = _effect_command("noise")
    vignette = _effect_command("vignette")
    glitch = _effect_command("glitch")
    wide = _effect_command("wide")
    tall = _effect_command("tall")
    tiny = _effect_command("tiny")
    circle = _effect_command("circle")
    rounded = _effect_command("rounded")
    border = _effect_command("border")
    rotate180 = _effect_command("rotate180")

    @commands.command(name="colorpalette", aliases=["palette"])
    @commands.guild_only()
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def colorpalette(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Find the main colours of an image (attachment, reply, avatar)."""
        try:
            data = await self._source(ctx, member)
            async with _SEM:
                colors, png = await asyncio.to_thread(lambda: (lambda cs: (cs, imaging.to_png(imaging.palette_image(cs))))(imaging.palette(imaging.load_image(data))))
        except imaging.ImageError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        hexes = ", ".join("`#{:02x}{:02x}{:02x}`".format(*c) for c in colors)
        await ctx.send(embed=embeds.make("🎨 Colour palette", hexes, image="attachment://palette.png"), file=discord.File(io.BytesIO(png), filename="palette.png"))

    @commands.command(name="imageinfo", aliases=["imginfo"])
    @commands.guild_only()
    async def imageinfo(self, ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
        """Show the size and format of an image (attachment, reply, avatar)."""
        try:
            data = await self._source(ctx, member)
            img = await asyncio.to_thread(lambda: Image.open(io.BytesIO(data)))
            w, h, fmt = img.size[0], img.size[1], img.format
        except imaging.ImageError as exc:
            await ctx.send(embed=embeds.error(str(exc)))
            return
        except Exception:
            await ctx.send(embed=embeds.error("I couldn't read that as an image."))
            return
        await ctx.send(embed=embeds.make("🖼️ Image info", fields=[("Size", f"{w} × {h} px", True), ("Format", str(fmt), True), ("File size", f"{len(data) / 1024:.1f} KB", True)]))

    @commands.command(name="resize")
    @commands.guild_only()
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def resize(self, ctx: commands.Context, width: int, height: int, member: Optional[discord.Member] = None) -> None:
        """Resize an image: resize 512 512 (attachment, reply or avatar; max 2048)."""
        await self._run(ctx, member, lambda data: imaging.to_png(imaging.resize_to(imaging.load_image(data), width, height)))

    @commands.command(name="meme")
    @commands.guild_only()
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def meme(self, ctx: commands.Context, *, text: str) -> None:
        """Make a meme: meme top text | bottom text (attach an image, reply to one, or it uses your avatar)."""
        top, _, bottom = text.partition("|")
        if len(top) > 120 or len(bottom) > 120:
            await ctx.send(embed=embeds.error("Keep each line under 120 characters."))
            return
        await self._run(ctx, None, lambda data: imaging.process_meme(data, top, bottom))

    @commands.command(name="enlarge", aliases=["emoji", "bigemoji"])
    @commands.guild_only()
    async def enlarge(self, ctx: commands.Context, emoji: discord.PartialEmoji) -> None:
        """Show a custom emoji as a large image."""
        if not emoji.is_custom_emoji():
            await ctx.send(embed=embeds.error("That's a standard emoji. I can only enlarge custom server emojis."))
            return
        await ctx.send(embed=embeds.make(f":{emoji.name}:", image=emoji.url, fields=[("Link", f"[Open image]({emoji.url})", False)]))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ImageTools(bot))
