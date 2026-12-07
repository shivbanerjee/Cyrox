"""Pure text transformations (no Discord dependency). Every function maps str -> str."""
from __future__ import annotations

import base64
import binascii
import random
import re
import string
from typing import Callable, Dict

MORSE = {
    "a": ".-", "b": "-...", "c": "-.-.", "d": "-..", "e": ".", "f": "..-.", "g": "--.", "h": "....", "i": "..",
    "j": ".---", "k": "-.-", "l": ".-..", "m": "--", "n": "-.", "o": "---", "p": ".--.", "q": "--.-", "r": ".-.",
    "s": "...", "t": "-", "u": "..-", "v": "...-", "w": ".--", "x": "-..-", "y": "-.--", "z": "--..",
    "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....", "7": "--...",
    "8": "---..", "9": "----.", ".": ".-.-.-", ",": "--..--", "?": "..--..", "!": "-.-.--", "'": ".----.", "/": "-..-.",
    "(": "-.--.", ")": "-.--.-", "&": ".-...", ":": "---...", ";": "-.-.-.", "=": "-...-", "+": ".-.-.", "-": "-....-",
    "_": "..--.-", '"': ".-..-.", "@": ".--.-.",
}
MORSE_REV = {v: k for k, v in MORSE.items()}


def _range_map(upper: int, lower: int, digits: int = 0) -> Dict[str, str]:
    m = {chr(65 + i): chr(upper + i) for i in range(26)}
    m.update({chr(97 + i): chr(lower + i) for i in range(26)})
    if digits:
        m.update({str(i): chr(digits + i) for i in range(10)})
    return m


_BOLD = _range_map(0x1D5D4, 0x1D5EE, 0x1D7EC)          # sans-serif bold
_ITALIC = _range_map(0x1D608, 0x1D622)                  # sans-serif italic
_BOLD_ITALIC = _range_map(0x1D63C, 0x1D656)
_SCRIPT = _range_map(0x1D4D0, 0x1D4EA)                  # bold script (no gaps in the block)
_MONO = _range_map(0x1D670, 0x1D68A, 0x1D7F6)
_BUBBLE = _range_map(0x24B6, 0x24D0)
_BUBBLE.update({str(i): chr(0x2460 + i - 1) for i in range(1, 10)})
_BUBBLE["0"] = "\u24EA"
_SMALL_CAPS = dict(zip("abcdefghijklmnopqrstuvwxyz", "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ"))
_FLIP = dict(zip("abcdefghijklmnopqrstuvwxyz", "ɐqɔpǝɟƃɥᴉɾʞlɯuodbɹsʇnʌʍxʎz"))
_FLIP.update({"1": "Ɩ", "2": "ᄅ", "3": "Ɛ", "4": "ㄣ", "5": "ϛ", "6": "9", "7": "ㄥ", "8": "8", "9": "6", "0": "0",
              ".": "˙", ",": "'", "?": "¿", "!": "¡", "'": ",", "(": ")", ")": "(", "[": "]", "]": "[", "<": ">", ">": "<", "_": "‾"})
_LEET = str.maketrans({"a": "4", "e": "3", "i": "1", "o": "0", "s": "5", "t": "7", "b": "8", "g": "9"})
_PIG_VOWELS = "aeiou"


def _translate(mapping: Dict[str, str]) -> Callable[[str], str]:
    return lambda text: "".join(mapping.get(c, c) for c in text)


def bold(t): return _translate(_BOLD)(t)
def italic(t): return _translate(_ITALIC)(t)
def bolditalic(t): return _translate(_BOLD_ITALIC)(t)
def script(t): return _translate(_SCRIPT)(t)
def mono(t): return _translate(_MONO)(t)
def bubble(t): return _translate(_BUBBLE)(t)
def smallcaps(t): return _translate(_SMALL_CAPS)(t.lower())
def flip(t): return "".join(_FLIP.get(c, c) for c in reversed(t.lower()))
def reverse(t): return t[::-1]
def reversewords(t): return " ".join(reversed(t.split()))
def upper(t): return t.upper()
def lower(t): return t.lower()
def title(t): return string.capwords(t)
def swapcase(t): return t.swapcase()
def sentence(t): return ". ".join(s.strip().capitalize() for s in re.split(r"[.!?]+\s*", t) if s.strip())
def leet(t): return t.lower().translate(_LEET)
def strike(t): return "".join(c + "\u0336" if not c.isspace() else c for c in t)
def underline(t): return "".join(c + "\u0332" if not c.isspace() else c for c in t)
def spaced(t): return " ".join(t)
def shout(t): return t.upper().rstrip("!.? ") + "!!!"
def whisper(t): return "*" + t.lower().rstrip("!.? ") + "...*"
def clap(t): return " 👏 ".join(t.split()) + " 👏"
def spoiler(t): return "".join(f"||{c}||" if not c.isspace() else c for c in t)
def snake(t): return "_".join(re.findall(r"[A-Za-z0-9]+", t)).lower()
def kebab(t): return "-".join(re.findall(r"[A-Za-z0-9]+", t)).lower()
def camel(t):
    words = re.findall(r"[A-Za-z0-9]+", t)
    return (words[0].lower() + "".join(w.capitalize() for w in words[1:])) if words else ""
def pascal(t): return "".join(w.capitalize() for w in re.findall(r"[A-Za-z0-9]+", t))
def slugify(t): return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", t.lower())).strip("-")
def squash(t): return re.sub(r"\s+", " ", t).strip()
def nospaces(t): return re.sub(r"\s+", "", t)
def sortwords(t): return " ".join(sorted(t.split(), key=str.lower))
def uniquewords(t): return " ".join(dict.fromkeys(t.split()))
def stutter(t): return " ".join(f"{w[0]}-{w}" if w[:1].isalpha() else w for w in t.split())


def mock(t: str) -> str:
    out, up = [], False
    for c in t:
        if c.isalpha():
            out.append(c.upper() if up else c.lower())
            up = not up
        else:
            out.append(c)
    return "".join(out)


def vaporwave(t: str) -> str:
    return "".join("\u3000" if c == " " else chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in t)


def owo(t: str) -> str:
    t = re.sub(r"[rl]", "w", t)
    t = re.sub(r"[RL]", "W", t)
    t = re.sub(r"n([aeiou])", r"ny\1", t)
    t = re.sub(r"N([aeiouAEIOU])", r"Ny\1", t)
    return t.replace("ove", "uv") + " owo"


def uwu(t: str) -> str:
    return owo(t).replace(" owo", " uwu")


def zalgo(t: str, rng: random.Random | None = None) -> str:
    rng = rng or random
    marks = [chr(c) for c in range(0x0300, 0x036F)]
    return "".join(c + "".join(rng.choice(marks) for _ in range(rng.randint(1, 4))) if not c.isspace() else c for c in t)


def emojify(t: str) -> str:
    out = []
    for c in t.lower():
        if "a" <= c <= "z":
            out.append(chr(0x1F1E6 + ord(c) - 97) + "\u200b")
        elif c.isdigit():
            out.append(f"{c}\ufe0f\u20e3")
        elif c == " ":
            out.append("   ")
        else:
            out.append(c)
    return "".join(out)


def pig_latin(t: str) -> str:
    def word(w: str) -> str:
        m = re.fullmatch(r"([A-Za-z]+)(\W*)", w)
        if not m:
            return w
        core, tail = m.groups()
        low = core.lower()
        if low[0] in _PIG_VOWELS:
            return core + "way" + tail
        i = next((k for k, ch in enumerate(low) if ch in _PIG_VOWELS), len(low))
        return core[i:] + core[:i] + "ay" + tail
    return " ".join(word(w) for w in t.split())


def morse(t: str) -> str:
    return " ".join("/" if c == " " else MORSE.get(c, "?") for c in t.lower())


def unmorse(t: str) -> str:
    return "".join(" " if code == "/" else MORSE_REV.get(code, "?") for code in t.split())


def to_binary(t: str) -> str:
    return " ".join(f"{b:08b}" for b in t.encode("utf-8"))


def from_binary(t: str) -> str:
    t = t.strip()
    if " " in t:
        parts = t.split()
    else:
        parts = re.findall(r"[01]{8}", t) if re.fullmatch(r"(?:[01]{8})+", t) else []
    if not parts or not all(re.fullmatch(r"[01]{1,8}", p) for p in parts):
        raise ValueError("That isn't valid 8-bit binary text.")
    try:
        return bytes(int(p, 2) for p in parts).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("That isn't valid 8-bit binary text.") from exc


def to_hex(t: str) -> str:
    return t.encode("utf-8").hex(" ")


def from_hex(t: str) -> str:
    try:
        return bytes.fromhex(t).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("That isn't valid hexadecimal text.") from exc


def b64encode(t: str) -> str:
    return base64.b64encode(t.encode("utf-8")).decode("ascii")


def b64decode(t: str) -> str:
    try:
        return base64.b64decode(t.encode("ascii"), validate=True).decode("utf-8")
    except (binascii.Error, ValueError, UnicodeDecodeError) as exc:
        raise ValueError("That isn't valid Base64 text.") from exc


def rot13(t: str) -> str:
    return caesar(t, 13)


def caesar(t: str, shift: int) -> str:
    shift %= 26
    def rot(c: str) -> str:
        if "a" <= c <= "z":
            return chr((ord(c) - 97 + shift) % 26 + 97)
        if "A" <= c <= "Z":
            return chr((ord(c) - 65 + shift) % 26 + 65)
        return c
    return "".join(rot(c) for c in t)


def atbash(t: str) -> str:
    def rot(c: str) -> str:
        if "a" <= c <= "z":
            return chr(122 - (ord(c) - 97))
        if "A" <= c <= "Z":
            return chr(90 - (ord(c) - 65))
        return c
    return "".join(rot(c) for c in t)


# ---- analysis helpers (return text for display)
def is_palindrome(t: str) -> bool:
    s = re.sub(r"[^a-z0-9]", "", t.lower())
    return bool(s) and s == s[::-1]


def is_anagram(a: str, b: str) -> bool:
    clean = lambda s: sorted(re.sub(r"[^a-z0-9]", "", s.lower()))
    return bool(clean(a)) and clean(a) == clean(b)


def text_stats(t: str) -> Dict[str, int]:
    words = t.split()
    return {"characters": len(t), "without spaces": len(re.sub(r"\s", "", t)), "words": len(words),
            "lines": t.count("\n") + 1 if t else 0, "vowels": sum(c in "aeiouAEIOU" for c in t),
            "uppercase": sum(c.isupper() for c in t), "digits": sum(c.isdigit() for c in t)}


# name -> (function, one-line description). Each becomes a bot command.
TRANSFORMS: Dict[str, tuple] = {
    "reverse": (reverse, "Reverse your text."), "reversewords": (reversewords, "Reverse the order of the words."),
    "mock": (mock, "aLtErNaTiNg CaPs (sarcasm)."), "clap": (clap, "Put 👏 claps 👏 between words."),
    "owo": (owo, "Translate to owo speak."), "uwu": (uwu, "Translate to uwu speak."),
    "vaporwave": (vaporwave, "ｆｕｌｌｗｉｄｔｈ ａｅｓｔｈｅｔｉｃ text."), "leet": (leet, "Convert to 1337 speak."),
    "upper": (upper, "UPPERCASE your text."), "lower": (lower, "lowercase your text."),
    "titlecase": (title, "Title Case Your Text."), "swapcase": (swapcase, "sWAP tHE cASE."),
    "sentencecase": (sentence, "Sentence case your text."), "fliptext": (flip, "Flip text upside down."),
    "smallcaps": (smallcaps, "ꜱᴍᴀʟʟ ᴄᴀᴘꜱ text."), "bold": (bold, "𝗕𝗼𝗹𝗱 unicode text."),
    "italic": (italic, "𝘐𝘵𝘢𝘭𝘪𝘤 unicode text."), "bolditalic": (bolditalic, "𝘽𝙤𝙡𝙙 𝙞𝙩𝙖𝙡𝙞𝙘 unicode text."),
    "script": (script, "𝓢𝓬𝓻𝓲𝓹𝓽 unicode text."), "mono": (mono, "𝚖𝚘𝚗𝚘𝚜𝚙𝚊𝚌𝚎 unicode text."),
    "bubble": (bubble, "Ⓑⓤⓑⓑⓛⓔ text."), "strike": (strike, "S̶t̶r̶i̶k̶e̶t̶h̶r̶o̶u̶g̶h̶ text."),
    "underline": (underline, "U̲n̲d̲e̲r̲l̲i̲n̲e̲ text."), "spaced": (spaced, "S P A C E  O U T your text."),
    "shout": (shout, "SHOUT your text!!!"), "whisper": (whisper, "whisper your text..."),
    "spoiler": (spoiler, "Hide every character behind spoilers."), "snakecase": (snake, "convert_to_snake_case."),
    "kebabcase": (kebab, "convert-to-kebab-case."), "camelcase": (camel, "convertToCamelCase."),
    "pascalcase": (pascal, "ConvertToPascalCase."), "slugify": (slugify, "Make a URL-friendly slug."),
    "squash": (squash, "Collapse extra whitespace."), "nospaces": (nospaces, "Remove all spaces."),
    "sortwords": (sortwords, "Sort the words alphabetically."), "uniquewords": (uniquewords, "Remove duplicate words."),
    "stutter": (stutter, "S-stutter your t-text."), "zalgo": (zalgo, "Z̷a̶l̸g̴o̷ glitch text."),
    "emojify": (emojify, "Turn letters into regional-indicator emoji."), "piglatin": (pig_latin, "Translate to Pig Latin."),
    "morse": (morse, "Encode text as Morse code."), "unmorse": (unmorse, "Decode Morse code."),
    "binary": (to_binary, "Encode text as binary."), "unbinary": (from_binary, "Decode binary to text."),
    "hex": (to_hex, "Encode text as hexadecimal."), "unhex": (from_hex, "Decode hexadecimal to text."),
    "base64": (b64encode, "Encode text as Base64."), "unbase64": (b64decode, "Decode Base64 to text."),
    "rot13": (rot13, "Apply the ROT13 cipher (run again to decode)."), "atbash": (atbash, "Apply the Atbash cipher (run again to decode)."),
}
