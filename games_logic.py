"""Game rules (pure, injectable randomness)."""
from __future__ import annotations

import hashlib
import random
from typing import List, Optional, Tuple

# ---- tic-tac-toe -----------------------------------------------------------
TTT_LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]


def ttt_winner(board: List[str]) -> Optional[str]:
    """'X', 'O', 'draw' or None while the game goes on. Empty cells are ''."""
    for a, b, c in TTT_LINES:
        if board[a] and board[a] == board[b] == board[c]:
            return board[a]
    return "draw" if all(board) else None


# ---- connect four ----------------------------------------------------------
class Connect4:
    ROWS, COLS = 6, 7

    def __init__(self) -> None:
        self.grid = [[0] * self.COLS for _ in range(self.ROWS)]  # row 0 is the top

    def drop(self, col: int, piece: int) -> Optional[int]:
        """Returns the row the piece lands in, or None when the column is full/invalid."""
        if not 0 <= col < self.COLS:
            return None
        for row in range(self.ROWS - 1, -1, -1):
            if self.grid[row][col] == 0:
                self.grid[row][col] = piece
                return row
        return None

    def full(self) -> bool:
        return all(self.grid[0][c] != 0 for c in range(self.COLS))

    def winner(self) -> int:
        g = self.grid
        for r in range(self.ROWS):
            for c in range(self.COLS):
                p = g[r][c]
                if not p:
                    continue
                for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                    cells = [(r + dr * i, c + dc * i) for i in range(4)]
                    if all(0 <= rr < self.ROWS and 0 <= cc < self.COLS and g[rr][cc] == p for rr, cc in cells):
                        return p
        return 0

    def render(self) -> str:
        sym = {0: "⚪", 1: "🔴", 2: "🟡"}
        rows = ["".join(sym[v] for v in row) for row in self.grid]
        return "\n".join(rows) + "\n1️⃣2️⃣3️⃣4️⃣5️⃣6️⃣7️⃣"


# ---- minesweeper -----------------------------------------------------------
KEYCAPS = ["0️⃣", "1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣"]


def minesweeper(width: int, height: int, mines: int, rng: random.Random) -> List[List[int]]:
    """-1 marks a mine; other cells hold the neighbouring mine count."""
    if not (2 <= width <= 10 and 2 <= height <= 10) or not (1 <= mines < width * height):
        raise ValueError("Board must be 2-10 wide/high with at least one mine and at least one safe cell.")
    cells = rng.sample(range(width * height), mines)
    grid = [[0] * width for _ in range(height)]
    for idx in cells:
        grid[idx // width][idx % width] = -1
    for y in range(height):
        for x in range(width):
            if grid[y][x] == -1:
                continue
            grid[y][x] = sum(grid[yy][xx] == -1 for yy in range(max(0, y - 1), min(height, y + 2))
                             for xx in range(max(0, x - 1), min(width, x + 2)))
    return grid


def render_minesweeper(grid: List[List[int]]) -> str:
    return "\n".join("".join("||" + ("💣" if v == -1 else KEYCAPS[v]) + "||" for v in row) for row in grid)


# ---- rock paper scissors ---------------------------------------------------
RPS_BEATS = {"rock": "scissors", "paper": "rock", "scissors": "paper"}


def rps_result(a: str, b: str) -> int:
    """1 if a wins, -1 if b wins, 0 for a tie."""
    if a == b:
        return 0
    return 1 if RPS_BEATS[a] == b else -1


# ---- blackjack -------------------------------------------------------------
RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
SUITS = ["♠️", "♥️", "♦️", "♣️"]


def new_deck(rng: random.Random) -> List[Tuple[str, str]]:
    deck = [(r, s) for r in RANKS for s in SUITS]
    rng.shuffle(deck)
    return deck


def hand_value(hand: List[Tuple[str, str]]) -> int:
    total, aces = 0, 0
    for rank, _ in hand:
        if rank == "A":
            aces += 1
            total += 11
        elif rank in ("J", "Q", "K"):
            total += 10
        else:
            total += int(rank)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


def is_blackjack(hand: List[Tuple[str, str]]) -> bool:
    return len(hand) == 2 and hand_value(hand) == 21


def dealer_play(deck: List[Tuple[str, str]], hand: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    while hand_value(hand) < 17:
        hand.append(deck.pop())
    return hand


def blackjack_outcome(player: List[Tuple[str, str]], dealer: List[Tuple[str, str]]) -> str:
    """'blackjack', 'win', 'push' or 'lose'."""
    p, d = hand_value(player), hand_value(dealer)
    if p > 21:
        return "lose"
    if is_blackjack(player) and not is_blackjack(dealer):
        return "blackjack"
    if d > 21 or p > d:
        return "win"
    return "push" if p == d else "lose"


def show_hand(hand: List[Tuple[str, str]]) -> str:
    return " ".join(f"`{r}{s}`" for r, s in hand)


# ---- word games ------------------------------------------------------------
HANGMAN_STAGES = [
    "```\n  +---+\n      |\n      |\n      |\n     ===\n```",
    "```\n  +---+\n  O   |\n      |\n      |\n     ===\n```",
    "```\n  +---+\n  O   |\n  |   |\n      |\n     ===\n```",
    "```\n  +---+\n  O   |\n /|   |\n      |\n     ===\n```",
    "```\n  +---+\n  O   |\n /|\\  |\n      |\n     ===\n```",
    "```\n  +---+\n  O   |\n /|\\  |\n /    |\n     ===\n```",
    "```\n  +---+\n  O   |\n /|\\  |\n / \\  |\n     ===\n```",
]


def hangman_mask(word: str, guessed: set) -> str:
    return " ".join(c if c in guessed else "_" for c in word)


def scramble_word(word: str, rng: random.Random) -> str:
    if len(set(word)) < 2:
        return word
    letters = list(word)
    for _ in range(20):
        rng.shuffle(letters)
        if "".join(letters) != word:
            break
    return "".join(letters)


def math_question(rng: random.Random) -> Tuple[str, int]:
    kind = rng.choice(["+", "-", "*"])
    if kind == "*":
        a, b = rng.randint(2, 12), rng.randint(2, 12)
        return f"{a} × {b}", a * b
    a, b = rng.randint(10, 99), rng.randint(10, 99)
    if kind == "-":
        a, b = max(a, b), min(a, b)
        return f"{a} − {b}", a - b
    return f"{a} + {b}", a + b


def seeded_percent(*parts: object) -> int:
    """Stable 0-100 value for the same inputs (used by ship/rate commands)."""
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(digest[:4], "big") % 101


def ship_name(a: str, b: str) -> str:
    a, b = a.strip() or "A", b.strip() or "B"
    return a[: max(1, len(a) // 2)] + b[len(b) // 2:]
