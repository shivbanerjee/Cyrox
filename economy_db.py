"""Synchronous economy SQL helpers. Call them inside `Database.transaction(fn)` so every change is atomic."""
from __future__ import annotations

import sqlite3
from typing import Dict, Tuple

from .economy_logic import START_WALLET, EconomyError


def ensure(conn: sqlite3.Connection, guild_id: int, user_id: int) -> None:
    conn.execute("INSERT OR IGNORE INTO economy (guild_id, user_id, wallet) VALUES (?, ?, ?)", (guild_id, user_id, START_WALLET))


def balances(conn: sqlite3.Connection, guild_id: int, user_id: int) -> Tuple[int, int]:
    ensure(conn, guild_id, user_id)
    row = conn.execute("SELECT wallet, bank FROM economy WHERE guild_id=? AND user_id=?", (guild_id, user_id)).fetchone()
    return row["wallet"], row["bank"]


def add_wallet(conn: sqlite3.Connection, guild_id: int, user_id: int, delta: int) -> int:
    """Adds (or subtracts) from the wallet; refuses to go below zero. Returns the new wallet."""
    ensure(conn, guild_id, user_id)
    cur = conn.execute("UPDATE economy SET wallet = wallet + ? WHERE guild_id=? AND user_id=? AND wallet + ? >= 0",
                       (delta, guild_id, user_id, delta))
    if cur.rowcount == 0:
        raise EconomyError("You don't have enough coins in your wallet for that.")
    return conn.execute("SELECT wallet FROM economy WHERE guild_id=? AND user_id=?", (guild_id, user_id)).fetchone()["wallet"]


def deposit(conn: sqlite3.Connection, guild_id: int, user_id: int, amount: int) -> None:
    ensure(conn, guild_id, user_id)
    cur = conn.execute("UPDATE economy SET wallet = wallet - ?, bank = bank + ? WHERE guild_id=? AND user_id=? AND wallet >= ?",
                       (amount, amount, guild_id, user_id, amount))
    if cur.rowcount == 0:
        raise EconomyError("You don't have that much in your wallet.")


def withdraw(conn: sqlite3.Connection, guild_id: int, user_id: int, amount: int) -> None:
    ensure(conn, guild_id, user_id)
    cur = conn.execute("UPDATE economy SET wallet = wallet + ?, bank = bank - ? WHERE guild_id=? AND user_id=? AND bank >= ?",
                       (amount, amount, guild_id, user_id, amount))
    if cur.rowcount == 0:
        raise EconomyError("You don't have that much in your bank.")


def transfer(conn: sqlite3.Connection, guild_id: int, from_id: int, to_id: int, amount: int) -> None:
    if from_id == to_id:
        raise EconomyError("You can't send coins to yourself.")
    add_wallet(conn, guild_id, from_id, -amount)
    add_wallet(conn, guild_id, to_id, amount)


def claim_cooldown(conn: sqlite3.Connection, guild_id: int, user_id: int, key: str, seconds: int, now: float) -> int:
    """Returns 0 and starts the cooldown when it is free, otherwise the whole seconds that remain."""
    row = conn.execute("SELECT until FROM cooldowns WHERE guild_id=? AND user_id=? AND key=?", (guild_id, user_id, key)).fetchone()
    if row is not None and row["until"] > now:
        return int(row["until"] - now) + 1
    conn.execute("INSERT INTO cooldowns (guild_id, user_id, key, until) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT(guild_id, user_id, key) DO UPDATE SET until=excluded.until", (guild_id, user_id, key, now + seconds))
    return 0


def inv_get(conn: sqlite3.Connection, guild_id: int, user_id: int, item: str) -> int:
    row = conn.execute("SELECT qty FROM inventory WHERE guild_id=? AND user_id=? AND item=?", (guild_id, user_id, item)).fetchone()
    return row["qty"] if row else 0


def inv_add(conn: sqlite3.Connection, guild_id: int, user_id: int, item: str, qty: int = 1) -> None:
    conn.execute("INSERT INTO inventory (guild_id, user_id, item, qty) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT(guild_id, user_id, item) DO UPDATE SET qty = qty + excluded.qty", (guild_id, user_id, item, qty))


def inv_remove(conn: sqlite3.Connection, guild_id: int, user_id: int, item: str, qty: int = 1) -> None:
    cur = conn.execute("UPDATE inventory SET qty = qty - ? WHERE guild_id=? AND user_id=? AND item=? AND qty >= ?",
                       (qty, guild_id, user_id, item, qty))
    if cur.rowcount == 0:
        raise EconomyError("You don't have enough of that item.")
    conn.execute("DELETE FROM inventory WHERE guild_id=? AND user_id=? AND item=? AND qty <= 0", (guild_id, user_id, item))


def inv_all(conn: sqlite3.Connection, guild_id: int, user_id: int) -> Dict[str, int]:
    rows = conn.execute("SELECT item, qty FROM inventory WHERE guild_id=? AND user_id=? ORDER BY item", (guild_id, user_id)).fetchall()
    return {r["item"]: r["qty"] for r in rows}


def buy(conn: sqlite3.Connection, guild_id: int, user_id: int, key: str, price: int, qty: int) -> None:
    add_wallet(conn, guild_id, user_id, -price * qty)
    inv_add(conn, guild_id, user_id, key, qty)


def sell(conn: sqlite3.Connection, guild_id: int, user_id: int, key: str, unit_price: int, qty: int) -> int:
    inv_remove(conn, guild_id, user_id, key, qty)
    add_wallet(conn, guild_id, user_id, unit_price * qty)
    return unit_price * qty


def claim_daily(conn: sqlite3.Connection, guild_id: int, user_id: int, now: float) -> Tuple[int, int, int]:
    """Returns (remaining_seconds, reward, streak). remaining > 0 means it is still on cooldown."""
    from .economy_logic import daily_amount, next_streak

    ensure(conn, guild_id, user_id)
    row = conn.execute("SELECT streak, last_daily FROM economy WHERE guild_id=? AND user_id=?", (guild_id, user_id)).fetchone()
    if row["last_daily"] and now - row["last_daily"] < 86400:
        return int(86400 - (now - row["last_daily"])) + 1, 0, row["streak"]
    streak = next_streak(row["last_daily"], row["streak"], now)
    reward = daily_amount(streak)
    conn.execute("UPDATE economy SET wallet = wallet + ?, streak=?, last_daily=? WHERE guild_id=? AND user_id=?",
                 (reward, streak, now, guild_id, user_id))
    return 0, reward, streak
