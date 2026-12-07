"""Roleplay action table. API shape verified against the nekos.best docs (GET /api/v2/<action> -> results[0].url)."""
from __future__ import annotations

API_BASE = "https://nekos.best/api/v2"

# name: (text with a target, text without a target or None when a target is required)
ACTIONS = {
    "hug": ("{a} hugs {b}", None),
    "pat": ("{a} pats {b}", None),
    "kiss": ("{a} kisses {b}", None),
    "cuddle": ("{a} cuddles {b}", None),
    "slap": ("{a} slaps {b}", None),
    "poke": ("{a} pokes {b}", None),
    "bite": ("{a} bites {b}", None),
    "bonk": ("{a} bonks {b}", None),
    "tickle": ("{a} tickles {b}", None),
    "highfive": ("{a} high-fives {b}", None),
    "yeet": ("{a} yeets {b}", None),
    "wave": ("{a} waves at {b}", "{a} waves"),
    "wink": ("{a} winks at {b}", "{a} winks"),
    "blush": ("{a} blushes at {b}", "{a} blushes"),
    "cry": ("{a} cries because of {b}", "{a} cries"),
    "dance": ("{a} dances with {b}", "{a} dances"),
    "angry": ("{a} is angry at {b}", "{a} is angry"),
    "baka": ("{a} calls {b} a baka!", None),
    "bleh": ("{a} sticks their tongue out at {b}", "{a} sticks their tongue out"),
    "blowkiss": ("{a} blows a kiss to {b}", None),
    "bored": ("{a} is bored of {b}", "{a} is bored"),
    "carry": ("{a} carries {b}", None),
    "confused": ("{a} is confused by {b}", "{a} is confused"),
    "facepalm": ("{a} facepalms at {b}", "{a} facepalms"),
    "feed": ("{a} feeds {b}", None),
    "handhold": ("{a} holds hands with {b}", None),
    "handshake": ("{a} shakes hands with {b}", None),
    "happy": ("{a} is happy with {b}", "{a} is happy"),
    "laugh": ("{a} laughs at {b}", "{a} laughs"),
    "lurk": ("{a} lurks near {b}", "{a} lurks"),
    "nod": ("{a} nods at {b}", "{a} nods"),
    "nom": ("{a} nibbles {b}", "{a} goes nom nom"),
    "nope": ("{a} says nope to {b}", "{a} says nope"),
    "peck": ("{a} gives {b} a peck on the cheek", None),
    "pout": ("{a} pouts at {b}", "{a} pouts"),
    "punch": ("{a} punches {b}", None),
    "run": ("{a} runs away from {b}", "{a} runs away"),
    "salute": ("{a} salutes {b}", "{a} salutes"),
    "shocked": ("{a} is shocked by {b}", "{a} is shocked"),
    "shrug": ("{a} shrugs at {b}", "{a} shrugs"),
    "sleep": ("{a} sleeps next to {b}", "{a} falls asleep"),
    "smile": ("{a} smiles at {b}", "{a} smiles"),
    "smug": ("{a} is smug about {b}", "{a} looks smug"),
    "spin": ("{a} spins around {b}", "{a} spins"),
    "stare": ("{a} stares at {b}", "{a} stares"),
    "tableflip": ("{a} flips the table because of {b}", "{a} flips the table"),
    "teehee": ("{a} giggles at {b}", "{a} giggles"),
    "think": ("{a} thinks about {b}", "{a} thinks"),
    "thumbsup": ("{a} gives {b} a thumbs up", "{a} gives a thumbs up"),
    "wag": ("{a} wags at {b}", "{a} wags their tail"),
    "yawn": ("{a} yawns at {b}", "{a} yawns"),
}


def first_result(payload: dict):
    """Returns (gif_url, anime_name) from a nekos.best response, or None if it has no result."""
    results = payload.get("results") if isinstance(payload, dict) else None
    if not results or not isinstance(results, list):
        return None
    item = results[0]
    url = item.get("url")
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    return url, item.get("anime_name")
