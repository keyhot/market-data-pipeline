"""What stands on the seven smaller screens of the 3D room (Sprint 24 R2). Pure.

fear, log, record, day, swing, bets, trades: Python writes every word and
number, and the page (`api/static/world3d/screens.js`) only draws them. The two charts
and the sign have their own words (`world/captions.py`). Rules:

* Every screen is always there. One whose source is missing is ``{title, quiet}``: its
  title and a few calm words. Unknown is never zero, and never a number.
* Where a text may be too long for its glass there is a list of ways to say it, longest
  first. The page takes the first that fits and never cuts one. The last way must fit:
  tests/api/room3d/test_room3d_screens.py counts the pixels.
* A row about a coin brings ``later``: the row to show once that coin's price is old.
  The page needs it when it hears nothing more (`fresh.js`).
* Guesses are called guesses, and nothing here tells anybody what to do.
"""

from datetime import datetime, timedelta

from world.captions import (
    _described_events,
    _name,
    _number,
    _parse,
    _price_text,
    _ticker,
)
from world.market_facts import money_text
from world.resolver import INTERVAL_DELTAS

ROWS = 2  # coins, or open trades, a small screen has room for
LOG_ROWS = 7
MARKS = 100  # guesses in the robot's grid
UNKNOWN = "not known now"
OLD = ("no new price", "no price")


def _quiet(title: str, *words: str, **more) -> dict:
    return {"title": title, "quiet": list(words), **more}


def _coin(symbol: str) -> str:
    return (_ticker(symbol) or "?")[:5]


def _tone(number: float) -> str:
    return "good" if number > 0 else "bad" if number < 0 else "neutral"


def _signed(number: float, digits: int = 2) -> str:
    text = f"{number:+.{digits}f}%"
    return text[1:] if not float(text[1:-1]) else text


def fear_screen(item: dict | None) -> dict:
    title = "FEAR & GREED"
    if item is None:
        return _quiet(title, "no reading today")
    before = item.get("before")
    return {
        "title": title,
        "about": "mood of Bitcoin traders",
        "value": item["number"],
        "word": item["value"].lower().split(),
        "ends": ["fear", "greed"],
        "before": None if before is None else f"yesterday {before}",
        "source": item["source"],
    }


def _judged_at(row) -> datetime | None:
    if not isinstance(row, dict) or row.get("outcome") not in ("win", "loss"):
        return None
    made, step = (
        _parse(row.get("signal_timestamp")),
        INTERVAL_DELTAS.get(row.get("interval")),
    )
    bars = row.get("horizon_bars")
    return made + step * bars if made and step and isinstance(bars, int) else None


def record_screen(judged: list[dict] | None) -> dict:
    """`judged`: the newest judged guesses of all coins, at most MARKS, or None when
    nobody could look. The numbers are the marks', counted, so they agree."""
    title = "ROBOT'S GUESSES"
    if judged is None:
        return _quiet(title, UNKNOWN)
    rows = [(when, row) for row in judged if (when := _judged_at(row))]
    if not rows:
        return _quiet(title, "none judged yet")
    rows.sort(key=lambda pair: (pair[0], str(pair[1].get("symbol"))))
    marks = [int(row["outcome"] == "win") for _, row in rows[-MARKS:]]
    return {
        "title": title,
        "marks": marks,
        "of": MARKS,
        "right": sum(marks),
        "wrong": len(marks) - sum(marks),
        "words": ["right", "wrong"],
        "note": ["last", str(MARKS)]
        if len(marks) == MARKS
        else [str(len(marks)), "so far"],
    }


def _coin_rows(title: str, facts: dict, coins, old, names, build) -> dict:
    """One row per coin the room shows: what is known of it, or that nothing is."""
    rows = []
    for symbol in coins[:ROWS]:
        base = {
            "symbol": symbol,
            "name": list(dict.fromkeys([_name(symbol, names), _coin(symbol)])),
        }
        later = {**base, "quiet": list(OLD)}
        rows.append(
            later
            if symbol in old
            else {**base, **build(facts[symbol]), "later": later}
            if symbol in facts
            else {**base, "quiet": ["not known", "?"]}
        )
    if not any(row["symbol"] in facts or row["symbol"] in old for row in rows):
        return _quiet(title, UNKNOWN)
    return {"title": title, "rows": rows}


def day_screen(change: dict, ranges: dict, coins, old=(), names=None) -> dict:
    def build(item):
        row = {
            "change": item["value"],
            "tone": item["tone"],
            "low": None,
            "high": None,
            "at": None,
        }
        span = ranges.get(item["key"].partition(":")[2])
        if span:
            gauge = span["gauge"]
            row["low"], row["high"] = (
                _price_text(gauge[end])[0] for end in ("min", "max")
            )
            row["at"] = round(
                (gauge["value"] - gauge["min"]) / (gauge["max"] - gauge["min"]), 3
            )
        return row

    got = _coin_rows("LAST 24 HOURS", change, coins, old, names, build)
    return got if got.get("quiet") else {**got, "ends": ["low", "high"]}


_SWINGS = {
    "wilder than usual": "wild",
    "calmer than usual": "calm",
    "a usual day": "usual",
}


def swing_screen(swing: dict, coins, old=(), names=None) -> dict:
    return _coin_rows(
        "SWINGS VS USUAL",
        swing,
        coins,
        old,
        names,
        lambda item: {"word": _SWINGS[item["value"]], "share": item["height"]},
    )


def bets_screen(item: dict | None) -> dict:
    title = "BETS LOST, 1 H"
    if item is None:
        return _quiet(title, UNKNOWN)
    steps, most = item.get("steps"), max(item.get("steps") or [0])
    side = "both ways alike" if item["side"] is None else f"mostly bet {item['side']}"
    return {
        "title": title,
        "sum": money_text(item["number"]),
        "lost": "by other people",
        "side": side if item["number"] >= 0.5 else None,
        "bars": [round(step / most, 3) for step in steps] if steps and most else None,
    }


def _pair(pair) -> str:
    """ "BTC/USDT" -> "BTCUSDT"; "" for anything that is not a pair."""
    clean = pair.replace("/", "") if isinstance(pair, str) else ""
    return clean if _ticker(clean) else ""


def trades_screen(book: dict | None, prices: dict, now: datetime) -> dict:
    """`book`: world/trader_events.py `trader_book`, None when nobody could look.
    `prices`: only those that are not old. A gain is told only when the price the trade
    began at was recorded, and leaves the exchange's fee out."""
    title, note = "TRADER", "practice money"
    if book is None:
        return _quiet(title, UNKNOWN, note=note)
    if not book.get("seen"):
        return _quiet(title, "no trades yet", note=note)
    rows = []
    for trade in book.get("open") or []:
        symbol, since = _pair(trade.get("pair")), _parse(trade.get("since"))
        rate, price = _number(trade.get("open_rate")), _number(prices.get(symbol))
        row = {
            "symbol": symbol,
            "name": _coin(symbol) if symbol else "coin",
            "tone": "neutral",
            "result": [f"open {_when(since, now)}", "open"]
            if since and not trade.get("baseline")
            else ["open"],
        }
        row["later"] = {**row, "result": ["open"]}
        if rate and rate > 0 and price:
            gain = (price / rate - 1) * 100
            row.update(result=[_signed(gain)], tone=_tone(round(gain, 2)))
        rows.append(row)
    profit = _number(book.get("profit_pct"))
    total = (
        None
        if profit is None
        else {
            "label": "total profit",
            "value": _signed(profit),
            "tone": _tone(round(profit, 2)),
            "note": "closed trades",
        }
    )
    return {
        "title": title,
        "note": note,
        "open": rows[:ROWS],
        "more": f"+{len(rows) - ROWS} more" if len(rows) > ROWS else None,
        "none": None if rows else "no trade now",
        "total": total,
    }


def _when(then: datetime, now: datetime) -> str:
    minutes = max(0, int((now - then) / timedelta(minutes=1)))
    if minutes < 1:
        return "now"
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h" if minutes < 24 * 60 else f"{minutes // 1440} d"


def _said(event: dict) -> tuple[list[str], str] | None:
    """(ways to say it, tone) in a few words. Only for an event that
    `captions._describe` can say, so its numbers are there and make sense."""
    kind, payload = event["event_type"], event.get("payload") or {}
    coin = _coin(event["symbol"]) if event.get("symbol") else None
    if kind == "signal_resolved":
        right = payload["outcome"] == "win"
        return [
            f"robot {'right' if right else 'wrong'}: {coin}"
        ], "good" if right else "bad"
    if kind == "big_move":
        move = payload["return"] * 100
        size = (
            f"{abs(move):.1f}"
            if abs(move) >= 0.095
            else f"{abs(move):.2f}"
            if abs(move) >= 0.005
            else "under 0.01"
        )
        return (
            [
                f"{coin} {'rose' if move > 0 else 'fell'} {size}%",
                f"{coin} {'up' if move > 0 else 'down'} {size}%",
            ],
            _tone(move),
        )
    if kind == "streak":
        up, bars = payload["direction"] == "up", payload["bars"]
        word = "rose" if up else "fell"
        return (
            # Its bars are minutes: that many closes in a row, one a minute.
            [f"{coin} {word} {bars} min"],
            "good" if up else "bad",
        )
    if kind == "model_losing_streak":
        return [f"robot: {payload['streak']} wrong"], "bad"
    if kind in ("trader_opened", "trader_closed"):
        coin = (
            _coin(_pair(payload.get("pair")))
            if _pair(payload.get("pair"))
            else "a coin"
        )
        word = (
            "sells"
            if kind == "trader_closed"
            else "holds"
            if payload.get("baseline")
            else "buys"
        )
        return [f"trader {word} {coin}"], "trader"
    if kind == "trader_milestone":
        profit = _number(payload.get("profit_pct"))
        return (
            [f"trader at {_signed(profit, 1)}"]
            if profit is not None
            else ["trader milestone"]
        ), "trader"
    return {
        "volatility_spike": ([f"{coin} got jumpy"], "neutral"),
        "volume_anomaly": ([f"busy {coin} trading"], "neutral"),
        "gap_open": ([f"{coin} skipped"], "neutral"),
    }.get(kind)


def _log_lines(state, now: datetime) -> list[dict]:
    lines = []
    for index, (_, when, event, _d) in enumerate(
        _described_events(state or {}, None, now)
    ):
        said = _said(event)
        if said:
            ident = event.get("id") if isinstance(event.get("id"), int) else f"i{index}"
            lines.append(
                {
                    "key": f"log:{ident}",
                    "when": _when(when, now),
                    "said": said[0],
                    "tone": said[1],
                }
            )
    return lines[:LOG_ROWS]


def log_line(event: dict, now: datetime) -> dict | None:
    """The one line the log will have for this event."""
    return next(iter(_log_lines({"recent": [event]}, now)), None)


def log_screen(state, now: datetime) -> dict:
    title, lines = LOG_TITLE, _log_lines(state, now)
    return {"title": title, "lines": lines} if lines else _quiet(title, "nothing yet")


LOG_TITLE = "LATEST EVENTS"
LOG_EVENTS = 150  # stored events looked through for the column
COLUMN_ROWS = 20  # more than the tallest column has room for


def log_column(events: list[dict], now: datetime) -> dict:
    """The log as a page of its own (`/overlay/events`): whole sentences, and what was
    said aloud. Stream repairs and scene changes stay out, as in the room."""
    told = []
    for (when, ident), then, event, said in _described_events(
        {"recent": events}, None, now
    ):
        text, tone = said["text"], said["tone"]
        if event["event_type"].startswith("trader_"):
            text, tone = _said(event)[0][0], "trader"  # which coin, or how much
            text = text[0].upper() + text[1:]
        told.append(((when, ident), then, text, tone))
    for index, event in enumerate(events):
        payload = event.get("payload")
        then = _parse(event.get("occurred_at"))
        if event.get("event_type") != "commentary_spoken" or then is None:
            continue
        text = payload.get("text") if isinstance(payload, dict) else None
        if isinstance(text, str) and text.strip():
            ident = event.get("id") if isinstance(event.get("id"), int) else -index
            told.append(((then, ident), then, f'"{text.strip()}"', "said"))
    told.sort(key=lambda row: row[0], reverse=True)
    lines = [
        {"key": f"{then.isoformat()}/{ident}", "when": _ago(then, now),
         "text": text, "tone": tone}
        for (_, ident), then, text, tone in told[:COLUMN_ROWS]
    ]
    if not lines:
        return {"title": LOG_TITLE, "quiet": "nothing has happened yet"}
    return {"title": LOG_TITLE, "lines": lines}


def _ago(then: datetime, now: datetime) -> str:
    when = _when(then, now)
    return "just now" if when == "now" else f"{when} ago"


def later_screens(screens: dict) -> dict:
    """What replaces a screen once nobody has answered for `FACTS_KEEP_SECONDS`: the
    ones whose words hold a time. What happened stays, without how long ago."""
    log = screens["log"]
    if "lines" in log:
        log = {**log, "lines": [{**line, "when": None} for line in log["lines"]]}
    return {"log": log, "bets": _quiet(screens["bets"]["title"], UNKNOWN)}


def room_screens(
    state: dict,
    market: dict,
    *,
    coins,
    now: datetime,
    old=(),
    names=None,
    judged=None,
    trades=None,
) -> dict:
    """`market`: `market_facts`, the days of coins with an old price already taken out;
    `old`: those coins."""
    prices = {s: p for s, p in (state.get("prices") or {}).items() if s not in old}
    return {
        "fear": fear_screen(market["market_fear"]),
        "log": log_screen(state, now),
        "record": record_screen(judged),
        "day": day_screen(market["change_24h"], market["range_24h"], coins, old, names),
        "swing": swing_screen(market["swing"], coins, old, names),
        "bets": bets_screen(market["wiped_out"]),
        "trades": trades_screen(trades, prices, now),
    }
