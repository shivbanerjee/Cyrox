"""Economy rules: pure functions driven by an injectable random generator."""
from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

DEFAULT_SYMBOL = "🪙"
START_WALLET = 100
COOLDOWNS = {"daily": 86400, "weekly": 604800, "work": 3600, "beg": 45, "crime": 7200, "rob": 1800,
             "fish": 90, "hunt": 90, "mine": 90, "slots": 5, "gamble": 5, "roulette": 8, "coinflip": 5}
MAX_BET = 1_000_000


class EconomyError(ValueError):
    """Message is safe to show to users."""


@dataclass(frozen=True)
class Item:
    key: str
    name: str
    emoji: str
    price: Optional[int]        # None = cannot be bought
    sell: int
    description: str


ITEMS: Dict[str, Item] = {i.key: i for i in [
    Item("fishing_rod", "Fishing Rod", "🎣", 500, 250, "Lets you use `fish`."),
    Item("hunting_bow", "Hunting Bow", "🏹", 700, 350, "Lets you use `hunt`."),
    Item("pickaxe", "Pickaxe", "⛏️", 800, 400, "Lets you use `mine`."),
    Item("laptop", "Laptop", "💻", 1500, 750, "Permanently boosts `work` pay by 25%."),
    Item("padlock", "Padlock", "🔒", 600, 300, "Blocks the next robbery against you (used up)."),
    Item("lucky_charm", "Lucky Charm", "🍀", 2000, 1000, "Improves your odds on `crime` and `beg`. It may break after use (25% chance)."),
    Item("old_boot", "Old Boot", "👢", None, 5, "Junk from the water."),
    Item("sardine", "Sardine", "🐟", None, 40, "A small fish."),
    Item("salmon", "Salmon", "🐠", None, 90, "A tasty fish."),
    Item("pufferfish", "Pufferfish", "🐡", None, 160, "Handle with care."),
    Item("golden_fish", "Golden Fish", "✨", None, 600, "Extremely rare."),
    Item("rabbit", "Rabbit", "🐇", None, 70, "Quick, but you were quicker."),
    Item("deer", "Deer", "🦌", None, 180, "A fine catch."),
    Item("boar", "Boar", "🐗", None, 260, "Tough and valuable."),
    Item("coal", "Coal", "⚫", None, 25, "Common ore."),
    Item("iron", "Iron Ore", "🔩", None, 80, "Useful ore."),
    Item("gold", "Gold Nugget", "🥇", None, 220, "Shiny."),
    Item("gem", "Gemstone", "💎", None, 700, "Very valuable."),
]}
LOOT = {
    "fish": ("fishing_rod", [("old_boot", 20), ("sardine", 40), ("salmon", 25), ("pufferfish", 10), ("golden_fish", 5)]),
    "hunt": ("hunting_bow", [("rabbit", 55), ("deer", 30), ("boar", 15)]),
    "mine": ("pickaxe", [("coal", 50), ("iron", 30), ("gold", 15), ("gem", 5)]),
}
ALIASES = {"rod": "fishing_rod", "bow": "hunting_bow", "charm": "lucky_charm", "boot": "old_boot", "golden": "golden_fish",
           "fishing": "fishing_rod", "hunting": "hunting_bow", "lock": "padlock", "ore": "iron", "nugget": "gold"}


def resolve_item(text: str) -> Optional[Item]:
    key = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")
    key = ALIASES.get(key, key)
    if key in ITEMS:
        return ITEMS[key]
    for item in ITEMS.values():
        if item.name.lower() == text.strip().lower():
            return item
    return None


def format_money(amount: int, symbol: str = DEFAULT_SYMBOL) -> str:
    return f"{symbol} {amount:,}"


_SUFFIX = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def parse_amount(text: str, available: int) -> int:
    """'all', 'half', '25%', '10k', '1.5m', '1,000' -> a positive whole number."""
    t = text.strip().lower().replace(",", "").replace("_", "")
    if t == "all":
        value = available
    elif t == "half":
        value = available // 2
    elif t.endswith("%"):
        try:
            pct = float(t[:-1])
        except ValueError as exc:
            raise EconomyError("That isn't a valid percentage.") from exc
        if not 0 < pct <= 100:
            raise EconomyError("Percentages must be between 0 and 100.")
        value = int(available * pct / 100)
    else:
        mult = 1
        if t and t[-1] in _SUFFIX:
            mult, t = _SUFFIX[t[-1]], t[:-1]
        try:
            value = int(round(float(t) * mult))
        except ValueError as exc:
            raise EconomyError("Give a number like `500`, `10k`, `25%`, `half` or `all`.") from exc
    if value <= 0:
        raise EconomyError("The amount must be at least 1.")
    return value


def daily_amount(streak: int) -> int:
    return 500 + 50 * min(max(streak, 1) - 1, 19)


def next_streak(last_daily: float, streak: int, now: float) -> int:
    return streak + 1 if last_daily and now - last_daily < 2 * 86400 else 1


WEEKLY_AMOUNT = 3500


def work_payout(rng: random.Random, has_laptop: bool) -> Tuple[int, str]:
    jobs = ["delivered packages", "debugged some code", "walked dogs", "washed cars", "served coffee", "tutored a student",
            "repaired bikes", "designed a logo", "streamed for a few hours", "organized a warehouse"]
    pay = rng.randint(120, 380)
    if has_laptop:
        pay = int(pay * 1.25)
    return pay, rng.choice(jobs)


def beg_outcome(rng: random.Random, lucky: bool) -> Tuple[int, str]:
    if rng.random() < (0.8 if lucky else 0.65):
        return rng.randint(15, 90), rng.choice(["a kind stranger", "a passing musician", "a shopkeeper", "a friendly cat lady"])
    return 0, rng.choice(["a mysterious figure", "a busy commuter", "a grumpy pigeon"])


def crime_outcome(rng: random.Random, lucky: bool) -> Tuple[bool, int, str]:
    crimes = ["hacked a vending machine", "sold fake concert tickets", "swapped the price tags at a store",
              "picked a very small lock", "ran an illegal lemonade stand"]
    if rng.random() < (0.55 if lucky else 0.45):
        return True, rng.randint(250, 900), rng.choice(crimes)
    return False, rng.randint(120, 450), rng.choice(crimes)


def rob_outcome(rng: random.Random, robber_wallet: int, victim_wallet: int, victim_has_padlock: bool) -> Tuple[str, int]:
    """Returns (result, amount); result is 'blocked', 'success' or 'caught'."""
    if victim_has_padlock:
        return "blocked", 0
    if rng.random() < 0.40:
        return "success", max(1, int(victim_wallet * rng.uniform(0.10, 0.30)))
    return "caught", min(robber_wallet, max(50, int(robber_wallet * 0.15)))


def loot_roll(rng: random.Random, activity: str) -> Item:
    table = LOOT[activity][1]
    key = rng.choices([k for k, _ in table], weights=[w for _, w in table], k=1)[0]
    return ITEMS[key]


SLOT_SYMBOLS = [("🍒", 30, 5), ("🍋", 25, 8), ("🍇", 20, 12), ("🔔", 14, 20), ("7️⃣", 8, 50), ("💎", 3, 100)]


def slots_spin(rng: random.Random) -> Tuple[List[str], int]:
    """Returns (reels, payout multiplier). Three of a kind pays the symbol's multiplier; exactly two of a kind returns the bet."""
    symbols = [s for s, _, _ in SLOT_SYMBOLS]
    weights = [w for _, w, _ in SLOT_SYMBOLS]
    reels = rng.choices(symbols, weights=weights, k=3)
    return reels, slots_multiplier(reels)


def slots_multiplier(reels: List[str]) -> int:
    pays = {s: m for s, _, m in SLOT_SYMBOLS}
    if reels[0] == reels[1] == reels[2]:
        return pays[reels[0]]
    if len(set(reels)) == 2:
        return 1
    return 0


def slots_rtp() -> float:
    total_w = sum(w for _, w, _ in SLOT_SYMBOLS)
    rtp = 0.0
    for a, wa, _ in SLOT_SYMBOLS:
        for b, wb, _ in SLOT_SYMBOLS:
            for c, wc, _ in SLOT_SYMBOLS:
                rtp += (wa / total_w) * (wb / total_w) * (wc / total_w) * slots_multiplier([a, b, c])
    return rtp


def roulette_spin(rng: random.Random) -> Tuple[int, str]:
    n = rng.randint(0, 36)
    red = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}
    return n, ("green" if n == 0 else "red" if n in red else "black")


def roulette_payout(bet_on: str, number: int, color: str) -> int:
    """Multiplier applied to the stake (0 = lose)."""
    bet_on = bet_on.lower()
    if bet_on in ("red", "black"):
        return 2 if color == bet_on else 0
    if bet_on == "green":
        return 36 if color == "green" else 0
    if bet_on.isdigit() and 0 <= int(bet_on) <= 36:
        return 36 if int(bet_on) == number else 0
    raise EconomyError("Bet on `red`, `black`, `green` or a number from 0 to 36.")
