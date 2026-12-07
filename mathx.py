"""Safe expression evaluator and number helpers (pure)."""
from __future__ import annotations

import ast
import math
import operator
import statistics
from typing import Dict, List

MAX_EXPONENT = 1000
MAX_ABS = 1e300


class MathError(ValueError):
    """Message is safe to show to users."""


_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos,
          "atan": math.atan, "log": math.log, "ln": math.log, "log10": math.log10, "log2": math.log2, "abs": abs,
          "round": round, "floor": math.floor, "ceil": math.ceil, "exp": math.exp, "radians": math.radians,
          "degrees": math.degrees, "factorial": math.factorial, "min": min, "max": max}
_CONSTS = {"pi": math.pi, "e": math.e, "tau": math.tau}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > MAX_EXPONENT or abs(left) > MAX_ABS):
            raise MathError("That exponent is too large.")
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise MathError("Division by zero.")
        return _BIN[type(node.op)](left, right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
        args = [_eval(a) for a in node.args]
        if node.func.id == "factorial" and (len(args) != 1 or args[0] > 170 or args[0] < 0 or args[0] != int(args[0])):
            raise MathError("factorial needs a whole number from 0 to 170.")
        if len(args) > 10:
            raise MathError("Too many arguments.")
        try:
            return _FUNCS[node.func.id](*args)
        except (ValueError, TypeError, OverflowError) as exc:
            raise MathError("That function can't be applied to those values.") from exc
    raise MathError("I only understand numbers, + - * / // % **, parentheses, pi, e, tau and functions like sqrt(), sin(), log().")


def calculate(expression: str):
    expression = expression.replace("^", "**").replace("×", "*").replace("÷", "/").replace(",", "").strip()
    if not expression or len(expression) > 200:
        raise MathError("Give an expression up to 200 characters.")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise MathError("I couldn't parse that expression.") from exc
    try:
        result = _eval(tree)
    except (OverflowError, ZeroDivisionError) as exc:
        raise MathError("That result is out of range.") from exc
    if isinstance(result, float) and (math.isnan(result) or math.isinf(result) or abs(result) > MAX_ABS):
        raise MathError("That result is out of range.")
    return result


def format_result(value) -> str:
    if isinstance(value, float):
        if value == int(value) and abs(value) < 1e15:
            return f"{int(value):,}"
        return f"{value:,.10g}"
    return f"{value:,}"


def is_prime(n: int) -> bool:
    if n < 2:
        return False
    if n % 2 == 0:
        return n == 2
    for i in range(3, int(math.isqrt(n)) + 1, 2):
        if n % i == 0:
            return False
    return True


def primes_up_to(n: int, cap: int = 100_000) -> List[int]:
    n = min(n, cap)
    if n < 2:
        return []
    sieve = bytearray([1]) * (n + 1)
    sieve[0:2] = b"\x00\x00"
    for i in range(2, math.isqrt(n) + 1):
        if sieve[i]:
            sieve[i * i :: i] = bytearray(len(sieve[i * i :: i]))
    return [i for i, f in enumerate(sieve) if f]


def prime_factors(n: int) -> List[int]:
    if n < 2:
        return []
    out, d = [], 2
    while d * d <= n:
        while n % d == 0:
            out.append(d)
            n //= d
        d += 1 if d == 2 else 2
    if n > 1:
        out.append(n)
    return out


def fibonacci(n: int) -> int:
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a


_ROMAN = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]


def to_roman(n: int) -> str:
    if not 1 <= n <= 3999:
        raise MathError("Roman numerals cover 1 to 3999.")
    out = ""
    for value, sym in _ROMAN:
        while n >= value:
            out += sym
            n -= value
    return out


def from_roman(s: str) -> int:
    s = s.upper().strip()
    total, i = 0, 0
    for value, sym in _ROMAN:
        while s.startswith(sym, i):
            total += value
            i += len(sym)
    if i != len(s) or not s or to_roman(total) != s:
        raise MathError("That isn't a valid Roman numeral.")
    return total


_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
         "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = [(10 ** 12, "trillion"), (10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")]


def number_to_words(n: int) -> str:
    if abs(n) >= 10 ** 15:
        raise MathError("Numbers up to 999 trillion are supported.")
    if n < 0:
        return "minus " + number_to_words(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return _ONES[n // 100] + " hundred" + (" and " + number_to_words(n % 100) if n % 100 else "")
    for scale, name in _SCALES:
        if n >= scale:
            rest = n % scale
            return number_to_words(n // scale) + " " + name + ((" and " if rest < 100 else " ") + number_to_words(rest) if rest else "")
    raise MathError("Out of range.")


_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def convert_base(text: str, src: int, dst: int) -> str:
    if not (2 <= src <= 36 and 2 <= dst <= 36):
        raise MathError("Bases must be between 2 and 36.")
    try:
        n = int(text.strip().lower().replace("_", ""), src)
    except ValueError as exc:
        raise MathError(f"`{text[:30]}` isn't a valid base-{src} number.") from exc
    if n == 0:
        return "0"
    sign, n = ("-" if n < 0 else ""), abs(n)
    out = ""
    while n:
        n, r = divmod(n, dst)
        out = _DIGITS[r] + out
    return sign + out


def describe(numbers: List[float]) -> Dict[str, float]:
    if not numbers:
        raise MathError("Give at least one number.")
    result = {"count": len(numbers), "sum": sum(numbers), "mean": statistics.fmean(numbers), "median": statistics.median(numbers),
              "min": min(numbers), "max": max(numbers), "range": max(numbers) - min(numbers)}
    if len(numbers) > 1:
        result["std dev"] = statistics.stdev(numbers)
    modes = statistics.multimode(numbers)
    if len(modes) < len(set(numbers)):
        result["mode"] = modes[0]
    return result


def parse_numbers(text: str, limit: int = 200) -> List[float]:
    parts = text.replace(",", " ").split()
    if len(parts) > limit:
        raise MathError(f"At most {limit} numbers.")
    try:
        return [float(p) for p in parts]
    except ValueError as exc:
        raise MathError("Only numbers separated by spaces or commas, please.") from exc
