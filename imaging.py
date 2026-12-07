"""Image helpers (Pillow only, no Discord dependency)."""
from __future__ import annotations

import io
from typing import List, Optional

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 25_000_000
MAX_SIDE = 1024
BASIC_EFFECTS = ("invert", "grayscale", "sepia", "blur", "pixelate", "flip", "mirror", "rotate")
EXTRA_EFFECTS = ("emboss", "contour", "sharpen", "edges", "posterize", "solarize", "equalize", "autocontrast", "brighten", "darken", "contrast",
                 "saturate", "sketch", "hue", "duotone", "noise", "vignette", "glitch", "wide", "tall", "tiny", "circle", "rounded", "border", "rotate180")
EFFECTS = BASIC_EFFECTS + EXTRA_EFFECTS
FONT_CANDIDATES = ("impact.ttf", "Impact.ttf", "/Library/Fonts/Impact.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf")


class ImageError(ValueError):
    """Message is safe to show to the user."""


def load_image(data: bytes) -> Image.Image:
    if len(data) > MAX_BYTES:
        raise ImageError("That image is larger than 8 MB.")
    try:
        probe = Image.open(io.BytesIO(data))
        width, height = probe.size
        if width * height > MAX_PIXELS:
            raise ImageError("That image has too many pixels.")
        probe.seek(0)  # first frame of animated images
        img = ImageOps.exif_transpose(probe).convert("RGBA")
    except ImageError:
        raise
    except Exception as exc:  # Pillow raises many different errors for bad files
        raise ImageError("I couldn't read that as an image.") from exc
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    return img


def to_png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def apply_effect(img: Image.Image, name: str) -> Image.Image:
    if name not in EFFECTS:
        raise ImageError(f"Unknown effect {name!r}.")
    rgba = img.convert("RGBA")
    alpha = rgba.getchannel("A")
    rgb = rgba.convert("RGB")
    if name == "invert":
        out = ImageOps.invert(rgb)
    elif name == "grayscale":
        out = ImageOps.grayscale(rgb).convert("RGB")
    elif name == "sepia":
        gray = ImageOps.grayscale(rgb)
        out = ImageOps.colorize(gray, black="#1b0e00", white="#ffe9c2", mid="#8a6a45")
    elif name == "blur":
        out = rgb.filter(ImageFilter.GaussianBlur(radius=max(2, rgb.width // 100)))
    elif name == "pixelate":
        small = (max(1, rgb.width // 12), max(1, rgb.height // 12))
        out = rgb.resize(small, Image.BILINEAR).resize(rgb.size, Image.NEAREST)
    elif name in EXTRA_EFFECTS:
        return _extra_effect(rgba, rgb, alpha, name)
    elif name == "flip":
        out, alpha = ImageOps.flip(rgb), ImageOps.flip(alpha)
    elif name == "mirror":
        out, alpha = ImageOps.mirror(rgb), ImageOps.mirror(alpha)
    else:  # rotate 90 degrees clockwise
        out, alpha = rgb.rotate(-90, expand=True), alpha.rotate(-90, expand=True)
    result = out.convert("RGBA")
    result.putalpha(alpha)
    return result


def _with_alpha(rgb: Image.Image, alpha: Image.Image) -> Image.Image:
    out = rgb.convert("RGBA")
    out.putalpha(alpha)
    return out


def _extra_effect(rgba: Image.Image, rgb: Image.Image, alpha: Image.Image, name: str) -> Image.Image:
    w, h = rgb.size
    if name == "emboss":
        out = rgb.filter(ImageFilter.EMBOSS)
    elif name == "contour":
        out = rgb.filter(ImageFilter.CONTOUR)
    elif name == "sharpen":
        out = rgb.filter(ImageFilter.SHARPEN).filter(ImageFilter.SHARPEN)
    elif name == "edges":
        out = rgb.filter(ImageFilter.FIND_EDGES)
    elif name == "posterize":
        out = ImageOps.posterize(rgb, 3)
    elif name == "solarize":
        out = ImageOps.solarize(rgb, 128)
    elif name == "equalize":
        out = ImageOps.equalize(rgb)
    elif name == "autocontrast":
        out = ImageOps.autocontrast(rgb)
    elif name == "brighten":
        out = ImageEnhance.Brightness(rgb).enhance(1.5)
    elif name == "darken":
        out = ImageEnhance.Brightness(rgb).enhance(0.6)
    elif name == "contrast":
        out = ImageEnhance.Contrast(rgb).enhance(1.8)
    elif name == "saturate":
        out = ImageEnhance.Color(rgb).enhance(2.2)
    elif name == "sketch":
        out = ImageOps.invert(ImageOps.grayscale(rgb).filter(ImageFilter.FIND_EDGES)).convert("RGB")
    elif name == "hue":
        hh, ss, vv = rgb.convert("HSV").split()
        out = Image.merge("HSV", (hh.point(lambda x: (x + 64) % 256), ss, vv)).convert("RGB")
    elif name == "duotone":
        out = ImageOps.colorize(ImageOps.grayscale(rgb), black="#1a1a40", white="#ff6ec7")
    elif name == "noise":
        out = Image.blend(rgb, Image.effect_noise((w, h), 64).convert("RGB"), 0.25)
    elif name == "vignette":
        mask = Image.radial_gradient("L").resize((w, h))  # black centre, white edges
        out = Image.composite(Image.new("RGB", (w, h), "black"), rgb, mask.point(lambda v: int(v * 0.85)))
    elif name == "glitch":
        r, g, b = rgb.split()
        shift = max(2, w // 40)
        out = Image.merge("RGB", (ImageChops.offset(r, shift, 0), g, ImageChops.offset(b, -shift, 0)))
        for k in range(1, 6):  # a few displaced bands
            top, band = (h * k) // 7, max(2, h // 25)
            out.paste(ImageChops.offset(out.crop((0, top, w, top + band)), shift * 3 * (1 if k % 2 else -1), 0), (0, top))
    elif name == "wide":
        return rgba.resize((min(w * 2, 2048), h))
    elif name == "tall":
        return rgba.resize((w, min(h * 2, 2048)))
    elif name == "tiny":
        small = rgba.resize((max(8, w // 8), max(8, h // 8)), Image.BILINEAR)
        return small.resize((max(8, w // 4), max(8, h // 4)), Image.NEAREST)
    elif name == "circle":
        side = min(w, h)
        square = rgba.crop(((w - side) // 2, (h - side) // 2, (w - side) // 2 + side, (h - side) // 2 + side))
        mask = Image.new("L", (side, side), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, side - 1, side - 1), fill=255)
        square.putalpha(ImageChops.multiply(square.getchannel("A"), mask))
        return square
    elif name == "rounded":
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=min(w, h) // 8, fill=255)
        out = rgba.copy()
        out.putalpha(ImageChops.multiply(alpha, mask))
        return out
    elif name == "border":
        width = max(4, w // 30)
        return ImageOps.expand(rgba, border=width, fill=(255, 255, 255, 255))
    else:  # rotate180
        out, alpha = rgb.rotate(180), alpha.rotate(180)
    return _with_alpha(out, alpha)


def palette(img: Image.Image, count: int = 5) -> List[tuple]:
    """Most common colours of an image as RGB tuples (most frequent first)."""
    small = img.convert("RGB").resize((96, 96))
    quant = small.quantize(colors=max(1, min(count, 12)), method=Image.MEDIANCUT)
    colors = quant.getcolors() or []
    pal = quant.getpalette() or []
    out = []
    for freq, idx in sorted(colors, reverse=True):
        out.append(tuple(pal[idx * 3: idx * 3 + 3]))
    return out


def palette_image(colors: List[tuple]) -> Image.Image:
    swatch = 80
    img = Image.new("RGB", (swatch * max(1, len(colors)), swatch), "black")
    for i, c in enumerate(colors):
        img.paste(c, (i * swatch, 0, (i + 1) * swatch, swatch))
    return img


def resize_to(img: Image.Image, width: int, height: int) -> Image.Image:
    if not (1 <= width <= 2048 and 1 <= height <= 2048):
        raise ImageError("Width and height must be between 1 and 2048 pixels.")
    return img.resize((width, height), Image.LANCZOS)


def load_font(size: int) -> ImageFont.ImageFont:
    for name in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def wrap_text(text: str, font, max_width: int, measure=None) -> List[str]:
    """Greedy word wrap. `measure(str) -> width` is injectable so it can be tested without fonts."""
    measure = measure or (lambda s: font.getlength(s))
    lines: List[str] = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}".strip()
        if measure(candidate) <= max_width or not line:
            line = candidate
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def meme(img: Image.Image, top: str = "", bottom: str = "") -> Image.Image:
    out = img.convert("RGBA").copy()
    draw = ImageDraw.Draw(out)
    size = max(18, out.width // 9)
    font = load_font(size)
    stroke = max(2, size // 12)
    margin = max(6, out.height // 40)
    max_w = int(out.width * 0.94)

    def block(text: str, from_top: bool) -> None:
        lines = wrap_text(text.upper(), font, max_w)[:4]
        line_h = int(size * 1.15)
        total = line_h * len(lines)
        y = margin if from_top else out.height - margin - total
        for line in lines:
            draw.text((out.width / 2, y), line, font=font, fill="white", stroke_width=stroke, stroke_fill="black", anchor="mt")
            y += line_h

    if top.strip():
        block(top.strip(), True)
    if bottom.strip():
        block(bottom.strip(), False)
    return out


def process_effect(data: bytes, name: str) -> bytes:
    return to_png(apply_effect(load_image(data), name))


def process_meme(data: bytes, top: str, bottom: str) -> bytes:
    return to_png(meme(load_image(data), top, bottom))
