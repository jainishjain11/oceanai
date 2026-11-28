"""Tool registry. Each tool has `triggers`: regex evidence that a brief genuinely needs it.
The generator only attaches a tool if the LLM proposes it AND the evidence gate agrees."""
from __future__ import annotations
import ast, csv, datetime as dt, json, operator, os, re, urllib.parse, urllib.request
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Tool:
    name: str
    description: str
    args: dict
    triggers: str
    fn: Callable
    needs_csv: bool = False


# ---- calculator (AST-whitelisted; never uses eval) ----
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Mod: operator.mod, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


def safe_eval(expr: str) -> float:
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 100:
                raise ValueError("exponent too large")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise ValueError("unsupported expression")
    return ev(ast.parse(expr.replace("^", "**").replace(",", "").replace("%", "/100"), mode="eval"))


def calculator(ctx, expression: str = "") -> str:
    try:
        v = safe_eval(str(expression))
        return f"{expression} = {round(v, 6) if isinstance(v, float) else v}"
    except Exception as e:
        return f"calculator error: {e}"


def current_date(ctx, **_) -> str:
    d = dt.date.today()
    return f"Today is {d.isoformat()} ({d.strftime('%A')})."


def csv_lookup(ctx, filename: str = "", column: str = "", value: str = "", **_) -> str:
    files = ctx.get("csv_files", [])
    if filename:
        files = [f for f in files if os.path.basename(f) == filename] or files
    rows_out = []
    for f in files:
        with open(f, encoding="utf-8", errors="replace") as fh:
            for row in csv.DictReader(fh):
                hay = [row.get(column, "")] if column in row else list(row.values())
                if value and any(str(value).lower() in str(h).lower() for h in hay):
                    rows_out.append(" | ".join(f"{k}: {v}" for k, v in row.items()))
    return "\n".join(rows_out[:5]) if rows_out else f"No rows matched '{value}'."


def weather_forecast(ctx, city: str = "", **_) -> str:
    try:
        g = json.load(urllib.request.urlopen(
            "https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + urllib.parse.quote(city), timeout=10))
        r = g["results"][0]
        w = json.load(urllib.request.urlopen(
            "https://api.open-meteo.com/v1/forecast?current=temperature_2m,wind_speed_10m,precipitation"
            f"&latitude={r['latitude']}&longitude={r['longitude']}", timeout=10))["current"]
        return (f"{r['name']}: {w['temperature_2m']}°C, wind {w['wind_speed_10m']} km/h, "
                f"precipitation {w['precipitation']} mm")
    except Exception as e:
        return f"weather error: {e}"


REGISTRY: dict[str, Tool] = {t.name: t for t in [
    Tool("csv_lookup", "Look up rows in a CSV file shipped with the documents (exact/partial match on a column).",
         {"filename": "csv file name", "column": "column to search (optional)", "value": "text to look for"},
         r"\b(?:catalog(?:ue)?|look ?up|part numbers?|skus?|inventory|stock|price list|spares?|spreadsheet)\b",
         csv_lookup, needs_csv=True),
    Tool("calculator", "Evaluate an arithmetic expression exactly (quotes, totals, unit conversions, pro-rata).",
         {"expression": "arithmetic expression, e.g. 12*45.5"},
         r"\b(?:calculat\w*|compute|totals?|quot(?:e|es|ing)|convert\w*|discounts?|budget|percentage|pro.?rata|multipl\w*|costs?|prices?)\b",
         calculator),
    Tool("current_date", "Return today's date (for deadlines, expiry, 'days until' questions).",
         {}, r"\b(?:today|current date|deadlines?|due dates?|expir\w*|days until|days left|overdue|renewals?)\b",
         current_date),
    Tool("weather_forecast", "Current weather for a city via the keyless open-meteo API.",
         {"city": "city name"}, r"\b(?:weather|forecast|temperature|wind|rain|sea state|swell|storm)\b", weather_forecast),
]}


def evidence(tool: Tool, text: str) -> str | None:
    m = re.search(tool.triggers, text.lower())
    return m.group(0) if m else None


def run_tool(name: str, ctx: dict, args: dict) -> str:
    tool = REGISTRY[name]
    try:
        return tool.fn(ctx, **{k: v for k, v in (args or {}).items() if k in tool.args})
    except Exception as e:
        return f"{name} error: {e}"
