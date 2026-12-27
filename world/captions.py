"""Plain-word facts for the room's screens and tubes (Sprint 24 T28). Pure.

Everything the 3D room writes on its objects is decided here, once, so that the
renderer draws strings and never composes a sentence about the market. Rules:

* Structured items, not bare strings: ``{key, title, value, short, tone, detail}``.
  ``short`` is at most SHORT_MAX characters, for narrow places; ``tone`` is
  good / bad / neutral; ``detail`` is an optional second line.
* Never invent. A missing or malformed input drops its item (or gives null); a
  guess is never described as certain; confidence is only ever "close to a coin
  flip" because the model's measured edge is about zero.
* Plain words for someone who knows nothing about trading: none of
  FORBIDDEN_WORDS, no markup characters. Names are sanitised, so a hostile
  symbol cannot smuggle HTML into a label.
* Deterministic: the same state and the same ``now`` give the same dictionary.
"""

import math
import re
from datetime import datetime, timedelta, timezone

from core.coins import COIN_NAMES
from world.monitors import STALE_AFTER_SECONDS
from world.reactions import GUESS_MOOD, VERDICT_MOOD
from world.resolver import INTERVAL_DELTAS

SHORT_MAX = 14
EVENT_LIMIT = 4
# A call whose verdict is this overdue is not "open" any more; the resolver is
# behind or the bars are missing, and saying "waiting" would be a guess.
STALE_CALL = timedelta(hours=6)
# A guess is written a minute or two after the bar it is made on, and a page asks
# once a minute: one older than this when it is first seen was missed, not made now.
FRESH_CALL = timedelta(minutes=6)
# The last stretch before a guess is judged.
SOON = timedelta(minutes=3)

# Words a newcomer would not understand (the model's and the market's jargon).
FORBIDDEN_WORDS = ("pressure", "sigma", "hit rate", "signal", "tier",
                   "agitation", "probability", "bps")

# How long after Python's last answer a page may still show a price as fresh: what is
# left of STALE_AFTER_SECONDS, and this. A page asks once a minute, so the slack lets it
# miss one answer and no more.
PRICE_SLACK = 75
# The same for the words that grow old by themselves ("answer in 13 min", "just now",
# "last hour"), in seconds after Python's last answer. The page asks every 60 s, so the
# next answer after a missed one comes at 120 s; 30 s more is for a slow one. Longer
# would leave a wrong number of minutes on show, shorter would blank the screens
# whenever the API restarts.
FACTS_KEEP_SECONDS = 150
NO_NEW_PRICE = "No new price"
OLD_MOOD = "neutral"

# The line on a coin's nameplate about this very moment: a direction or an alarm, never
# that all is calm. The room's mood fades with the next events and not with time, so a
# plate asks how long ago something of the kind really happened, and which way it went.
_MOOD_WORDS = {"bullish": ("rising now", "good"), "bearish": ("falling now", "bad"),
               "panicked": ("jumpy now", "bad")}
MOOD_NOW = timedelta(minutes=15)
_MOVES = ("big_move", "streak")
_ALARMS = (*_MOVES, "volatility_spike", "volume_anomaly", "gap_open")
# What the page writes under a chart, with the minutes its candles span for "#": it
# alone knows how many it has room for.
CHART_SPAN = "last # min"
# A coin's exchange symbol inside a sentence: BTCUSDT, BTC/USDT.
_PAIR_RE = re.compile(r"\b([A-Z0-9]{2,12})/?(USDT|USDC|USD)\b")
_SYMBOL_RE = re.compile(r"[A-Z0-9]{1,20}")


def _clip(text: str, limit: int = SHORT_MAX) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "."


def _ticker(symbol: str) -> str | None:
    """A short ticker ("BTC") from a symbol, or None for anything that is not a
    plain upper-case symbol: a symbol with markup in it is not a market."""
    clean = str(symbol)
    if not _SYMBOL_RE.fullmatch(clean):
        return None
    for quote in ("USDT", "USDC", "USD"):
        if clean.endswith(quote) and len(clean) > len(quote):
            clean = clean[: -len(quote)]
            break
    return clean[:10] or None


def _name(symbol: str, names: dict | None) -> str | None:
    if _ticker(symbol) is None:
        return None
    given = (names or {}).get(symbol) or COIN_NAMES.get(symbol)
    if given:
        clean = re.sub(r"[^A-Za-z0-9 .\-]", "", str(given)).strip()
        if clean:
            return clean
    return _ticker(symbol)


def _item(key, title, value, short, tone="neutral", detail=None) -> dict:
    return {"key": key, "title": title, "value": value,
            "short": _clip(short), "tone": tone, "detail": detail}


def _parse(value) -> datetime | None:
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _age(then: datetime, now: datetime) -> str:
    seconds = max(0, int((now - then).total_seconds()))
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} d ago"


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _count(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) \
        and value >= 0 else None


def _price_text(price: float) -> tuple[str, str]:
    """A price, long and short. One above 0 never reads as 0: a very cheap coin keeps
    three digits that count (0.0000123)."""
    if price >= 1000:
        return f"{price:,.0f}", f"{price / 1000:.1f}k"
    if price >= 100:
        return f"{price:,.0f}", f"{price:.0f}"
    if 0 < price < 0.1:
        # Below this the digits would not fit a narrow place (SHORT_MAX).
        text = f"{price:.{2 - math.floor(math.log10(price))}f}" \
            if price >= 1e-8 else "almost 0"
        return text, text
    return f"{price:,.2f}", f"{price:.2f}"


def _coins(state: dict, watched) -> dict:
    """symbol -> its state, or None for a coin with no recent event. Every coin
    the room shows, first those it watches in their own order."""
    seen = state.get("symbols") or {}
    order = dict.fromkeys([*(watched or []), *seen])
    return {symbol: seen.get(symbol) for symbol in order
            if isinstance(symbol, str) and _ticker(symbol)}


def _price_age(symbol: str, times, clock: datetime) -> dict:
    """What a coin's monitor says about the age of its price, by the server's clock.

    * ``old``: the line under the chart when it is old, else None. `times` None means
      that the caller knows no times: then nothing is claimed.
    * ``keeps``, ``later``: a page that hears nothing more shows ``later`` after that
      many seconds. It cannot know by itself how old the price is.
    """
    key, old, age = f"call_line:{symbol}", None, 0
    if times is not None:
        when = _parse(times.get(symbol))
        if when is None:
            old, age = _item(key, "PRICE", "Price may be old", "Old price?"), None
        else:
            age = max(0, (clock - when).total_seconds())
            if age > STALE_AFTER_SECONDS:
                old = _item(key, "PRICE", NO_NEW_PRICE, NO_NEW_PRICE, "neutral",
                            f"last one {_age(when, clock)}")
    left = 0 if age is None else max(0, STALE_AFTER_SECONDS - age)
    return {"old": old, "keeps": round(left) + PRICE_SLACK,
            "later": _item(key, "PRICE", NO_NEW_PRICE, NO_NEW_PRICE, "neutral",
                           "for a few minutes")}


def _mood_line(symbol: str, state: dict, now: datetime) -> dict | None:
    """What the coin does just now, {value, tone}, or None: nothing worth a word, or
    nothing that is still true."""
    sym = (state.get("symbols") or {}).get(symbol)
    mood = sym.get("mood") if isinstance(sym, dict) else None
    if mood not in _MOOD_WORDS:
        return None
    kinds = _ALARMS if mood == "panicked" else _MOVES
    last = None
    for event in state.get("recent") or []:
        if isinstance(event, dict) and event.get("symbol") == symbol \
                and event.get("event_type") in kinds:
            when = _parse(event.get("occurred_at"))
            if when and (last is None or when > last[0]):
                last = when, event.get("payload")
    if last is None or now - last[0] > MOOD_NOW:
        return None
    if mood != "panicked":
        payload = last[1] if isinstance(last[1], dict) else {}
        move = _number(payload.get("return"))
        up = move > 0 if move else payload.get("direction") == "up"
        if up != (mood == "bullish"):
            return None
    word, tone = _MOOD_WORDS[mood]
    return {"value": word, "tone": tone}


def _coin_items(state: dict, coins: dict, names, screens: dict, tubes: dict,
                times, clock: datetime, swing: dict, now: datetime) -> None:
    prices = state.get("prices") or {}
    for symbol in coins:
        title = _name(symbol, names).upper()
        price = _number(prices.get(symbol)) if isinstance(prices, dict) else None
        if price is not None and price > 0:
            text, short = _price_text(price)
            screens[symbol] = {**_item(f"screen:{symbol}", title, text, short),
                               **_price_age(symbol, times, clock)}
            screens[symbol]["span"] = None if screens[symbol]["old"] else CHART_SPAN
        # A tube says how much the price has swung today. While nobody knows the price,
        # or a usual day, there is nothing to say: no words, no height.
        day = swing.get(symbol)
        if (screens.get(symbol) or {}).get("old"):
            day = None
        tubes[symbol] = {
            "key": f"tube:{symbol}", "title": title,
            "value": day and day["value"], "short": day and day["short"],
            "tone": "neutral", "detail": None, "height": day and day["height"],
            "mood": _mood_line(symbol, state, now) if day else None}


def _score(state: dict) -> dict | None:
    model = state.get("model") or {}
    for source in (model.get("accuracy"), model):
        if not isinstance(source, dict):
            continue
        wins, losses = _count(source.get("wins")), _count(source.get("losses"))
        if wins is None or losses is None or wins + losses == 0:
            continue
        total = wins + losses
        gap = (wins - losses) / total
        tone = "neutral" if abs(gap) <= 0.2 else "good" if gap > 0 else "bad"
        return _item("score", "ROBOT'S SCORE", f"{wins} right, {losses} wrong",
                     f"{wins} / {losses}", tone, f"out of {total} guesses")
    return None


def _strip(score: dict | None) -> dict:
    """The one line at the foot of the picture: the robot's record in words."""
    if score is None:
        return _item("strip", "Robot:", "no guesses judged yet", "none yet")
    total = score["detail"].split()[2]
    many = "guess" if total == "1" else f"{total} guesses"
    return _item("strip", f"Robot's last {many}:", score["value"], score["short"])


def _described_events(state: dict, names, now: datetime) -> list[dict]:
    """Every recent event we can word, newest first, with its own sort key."""
    out = []
    for index, event in enumerate(state.get("recent") or []):
        if not isinstance(event, dict):
            continue
        when = _parse(event.get("occurred_at"))
        text = _describe(event, names)
        if when is None or text is None:
            continue
        out.append(((when, event.get("id") if isinstance(event.get("id"), int)
                     else -index), when, event, text))
    out.sort(key=lambda row: row[0], reverse=True)
    return out


def _describe(event: dict, names) -> dict | None:
    """(actor, sentence, short, tone) for an event we can say plainly, else None."""
    etype, payload = event.get("event_type"), event.get("payload") or {}
    if not isinstance(payload, dict):
        return None
    symbol = event.get("symbol")
    name = _name(symbol, names) if symbol else None
    ticker = _ticker(symbol) if symbol else None
    if etype in ("trader_opened", "trader_closed", "trader_milestone"):
        text, short = {
            "trader_opened": ("Trader opened a trade", "Trade opened"),
            "trader_closed": ("Trader closed a trade", "Trade closed"),
            "trader_milestone": ("Trader reached a milestone", "Milestone"),
        }[etype]
        return {"actor": "TRADER", "text": text, "short": short, "tone": "neutral"}
    if etype == "model_losing_streak":
        n = _count(payload.get("streak"))
        if n is None or n < 2:
            return None
        return {"actor": "ROBOT", "text": f"Robot missed {n} guesses in a row",
                "short": f"{n} misses", "tone": "bad"}
    if not name or not ticker:
        return None
    if etype == "signal_resolved":
        direction, outcome = payload.get("direction"), payload.get("outcome")
        if direction not in ("up", "down") or outcome not in ("win", "loss"):
            return None
        right = outcome == "win"
        return {"actor": "ROBOT", "tone": "good" if right else "bad",
                "text": f"Robot's {name} {direction} guess was "
                        f"{'right' if right else 'wrong'}",
                "short": f"{ticker} {direction} {'right' if right else 'wrong'}",
                "brief": f"{ticker} {direction} guess {'right' if right else 'wrong'}"}
    if etype == "big_move":
        move = _number(payload.get("return"))
        if move is None or move == 0:
            return None
        up = move > 0
        pct = abs(move) * 100
        return {"actor": name.upper(), "tone": "good" if up else "bad",
                "text": f"{name} {'jumped' if up else 'dropped'} {pct:.1f}%",
                "short": f"{ticker} {'+' if up else '-'}{pct:.1f}%",
                "brief": f"{ticker} {'jumped' if up else 'dropped'} {pct:.1f}%"}
    if etype == "streak":
        direction, bars = payload.get("direction"), _count(payload.get("bars"))
        if direction not in ("up", "down") or not bars:
            return None
        up = direction == "up"
        return {"actor": name.upper(), "tone": "good" if up else "bad",
                "text": f"{name} kept {'rising' if up else 'falling'}: "
                        f"{bars} in a row",
                "short": f"{ticker} {'up' if up else 'down'} x{bars}",
                "brief": f"{ticker} {'rising' if up else 'falling'} {bars} in a row"}
    plain = {"volatility_spike": ("got jumpy", "jumpy", "got jumpy"),
             "volume_anomaly": ("had unusually heavy trading", "busy",
                                "trading was heavy"),
             "gap_open": ("opened with a gap", "gap", "opened with a gap")}.get(etype)
    if plain:
        return {"actor": name.upper(), "tone": "neutral",
                "text": f"{name} {plain[0]}", "short": f"{ticker} {plain[1]}",
                "brief": f"{ticker} {plain[2]}"}
    return None


def _event_item(index: int, when: datetime, event: dict, d: dict, now) -> dict:
    ident = event.get("id") if isinstance(event.get("id"), int) else f"i{index}"
    return _item(f"event:{ident}", d["actor"], d["text"], d["short"], d["tone"],
                 _age(when, now))


def _last_verdict(rows, now) -> dict | None:
    for _, when, event, d in rows:
        if event.get("event_type") == "signal_resolved":
            name = _name(event["symbol"], None)
            direction = event["payload"]["direction"]
            right = event["payload"]["outcome"] == "win"
            return _item("last_verdict", "ROBOT'S LAST GUESS",
                         f"{name} {direction}: {'right' if right else 'wrong'}",
                         d["short"], d["tone"], _age(when, now))
    return None


# Signs the room's pixel letters do not have, in ones they do.
_PLAIN_SIGNS = str.maketrans({
    "\u2014": "-", "\u2013": "-", "\u2026": "...", "\u03c3": " sigma",
    "\u2019": "'", "\u201c": '"', "\u201d": '"'})


def spoken_text(text, names=None) -> str | None:
    """A line of the director with the coins called by their names ("Bitcoin", not
    "BTCUSDT") and in letters the room has, or None when there is nothing to change."""
    if not isinstance(text, str):
        return None
    said = _PAIR_RE.sub(lambda m: _name(m[1] + m[2], names) or m[0], text)
    said = said.translate(_PLAIN_SIGNS)
    return said if said != text else None


def speaker_of(payload) -> str:
    """Who of the 3D room says a line of the director: the voice that counts is the
    robot's, the two that hope and fret are the trader's. A line about the trader is
    never his own."""
    payload = payload if isinstance(payload, dict) else {}
    his = payload.get("character") in ("optimist", "anxious", "trader")
    about_him = "trader" in str(payload.get("text", "")).lower()
    return "trader" if his and not about_him else "robot"


def headline_facts(event: dict, names=None) -> dict:
    """What the callout over the room says of a big event: {"headline"} with the log's
    own sentence, or, when it cannot be said plainly, {"coin"} with the name alone."""
    said, symbol = _describe(event, names), event.get("symbol")
    if said:
        return {"headline": said["text"]}
    name = _name(symbol, names) if symbol else None
    return {"coin": name} if name else {}


def verdict_facts(event: dict, *, now: datetime, names=None) -> dict | None:
    """What the room says when the robot's guess is judged, from one
    `signal_resolved` event, or None when the event does not say plainly what
    came out: no outcome, or an outcome its own numbers contradict. The room then
    shows no verdict at all. A move that is not known is left out, not guessed."""
    if event.get("event_type") != "signal_resolved":
        return None
    d, when = _describe(event, names), _parse(event.get("occurred_at"))
    if d is None or when is None:
        return None
    payload, symbol = event["payload"], event["symbol"]
    direction, right = payload["direction"], payload["outcome"] == "win"
    move = _number(payload.get("realized_return"))
    went = detail = brief = None
    if move is not None:
        # The resolver's own rule. A move of 0 was rounded: it contradicts nothing.
        if move and ((move > 0) == (direction == "up")) != right:
            return None
        went = "up" if move > 0 else "down" if move < 0 else "flat"
        pct = abs(move) * 100
        moved = "it hardly moved" if pct < 0.005 else \
            f"it {'rose' if move > 0 else 'fell'} {pct:.2f}%"
        detail, brief = f"guessed {direction}, {moved}", moved
    name = _name(symbol, names)
    item = _item(f"verdict:{symbol}", f"{name.upper()} GUESS",
                 f"Robot was {'right' if right else 'wrong'}",
                 "Right" if right else "Wrong", d["tone"], detail)
    item.update({
        "mark": "RIGHT" if right else "WRONG",
        "brief": brief,
        "direction": direction,
        "went": went,
        "judged_at": when.isoformat(),
        "mood": VERDICT_MOOD,           # its face until it has seen the result
        # Under the chart from now until it is told: not that there is no guess.
        "line": _item(f"call_line:{symbol}", "ROBOT", f"Robot's guess: {direction}",
                      f"Guess: {direction}", "neutral", "checking now"),
        "board": _last_verdict([(None, when, event, d)], now),
    })
    return item


def _trader(state: dict) -> tuple[dict | None, dict | None]:
    trader = state.get("trader")
    if not isinstance(trader, dict):
        return None, None
    opened = _count(trader.get("open_trades"))
    profit = _number(trader.get("profit_pct"))
    held = None
    if opened is not None:
        text = f"{opened} open" if opened else "no trade now"
        held = _item("trader", "TRADER", text, text)
    gain = None
    if profit is not None:
        shown = "0.00%" if round(profit, 2) == 0 else f"{profit:+.2f}%"
        tone = "neutral" if shown == "0.00%" else "good" if profit > 0 else "bad"
        gain = _item("trader_profit", "TRADER'S PROFIT", shown, shown, tone)
    return held, gain


def _memory(state: dict) -> dict | None:
    history = state.get("history") or {}
    total = _count(history.get("total_events")) if isinstance(history, dict) else None
    if not total:
        return None
    since = _parse(history.get("first_seen"))
    detail = f"since {since:%b} {since.day}" if since else None
    # The state is folded over the newest events only (KI-120): this is the size
    # of that window, never the size of the log, and the words say so.
    return _item("memory", "RECENT MEMORY", f"latest {total:,} events", f"{total:,}",
                 "neutral", detail)


def open_call_facts(rows: list[dict], *, now: datetime, names=None) -> dict:
    """The robot's newest still-unjudged call per coin, as items.

    `rows` are unresolved `signals` rows (the shape of
    `core.contracts.signals.get_open_calls`). A coin with no usable open call is
    absent: the caller turns that into null, never into a made-up call.
    """
    best: dict[str, tuple[datetime, dict]] = {}
    for row in rows or []:
        if not isinstance(row, dict) or not isinstance(row.get("symbol"), str):
            continue
        made = _parse(row.get("signal_timestamp"))
        step = INTERVAL_DELTAS.get(row.get("interval"))
        horizon = row.get("horizon_bars")
        if (made is None or step is None or row.get("direction") not in ("up", "down")
                or not isinstance(horizon, int) or isinstance(horizon, bool)
                or horizon <= 0):
            continue
        judge = made + step * horizon
        if now - judge > STALE_CALL:
            continue
        symbol = row["symbol"].upper()
        if symbol not in best or made > best[symbol][0]:
            best[symbol] = (made, {**row, "_judge": judge})
    out = {}
    for symbol, (made, row) in best.items():
        name = _name(symbol, names)
        if not name:
            continue
        judge = row["_judge"]
        remaining = (judge - now).total_seconds()
        due = remaining <= 0
        mins = max(1, math.ceil(remaining / 60))
        detail = ("checking now" if due else
                  f"answer in {mins} min" if mins < 60 else
                  f"answer in {math.ceil(mins / 60)} h")
        word = "Up" if row["direction"] == "up" else "Down"
        p = _number(row.get("probability"))
        item = _item(f"call:{symbol}", f"{name.upper()} GUESS", f"{word} guess",
                     f"{word} guess", "neutral", detail)
        item.update({
            "direction": row["direction"],
            "made_at": made.isoformat(),
            "judge_at": judge.isoformat(),
            "made_ago": _age(made, now),
            "status": "due" if due else "open",
            # Written by hand beside the arrow, ahead of the last candle.
            "mark": f"{word.upper()}?",
            # Whole minutes left, of how many: what the bar under the chart shows.
            "gauge": {"value": 0 if due else mins, "min": 0,
                      "max": max(1, math.ceil((judge - made).total_seconds() / 60))},
            "soon": remaining <= SOON.total_seconds(),
            "fresh": not due and now - made <= FRESH_CALL,
            "mood": GUESS_MOOD,
            # Under the chart while the robot makes up its mind.
            "before": _item(f"call_line:{symbol}", "ROBOT", "Robot is thinking",
                            "Thinking"),
            # Only ever "coin flip": the measured edge is about zero, so any
            # stronger wording would promise what the model has not shown.
            "confidence": ("close to a coin flip"
                           if p is not None and 0.5 <= p < 0.6 else None),
        })
        out[symbol] = item
    return out


def _call_line(symbol: str, call: dict | None, known: bool) -> dict:
    """The line under a coin's chart: the robot's open guess, or that there is
    none. `known` is False when nobody could look, which is not the same."""
    key = f"call_line:{symbol}"
    if call:
        return {**_item(key, "ROBOT", f"Robot's guess: {call['direction']}",
                        f"Guess: {call['direction']}", "neutral", call["detail"]),
                "mid": f"Robot guess: {call['direction']}",
                "brief": call["detail"].removeprefix("answer in ") + " left"
                if call["status"] == "open" else None}
    if known:
        return _item(key, "ROBOT", "Robot: no guess right now", "No guess now")
    return _item(key, "ROBOT", "Robot: guess not known", "Not known")


def _boards(score, verdict, held, gain) -> dict:
    """What the three fact screens say, each always something: a screen with no
    fact to show says so instead of hanging there empty."""
    desk = _item("desk", "TRADER", "no news yet", "no news yet")
    if held:
        count = held["value"].split()[0].replace("none", "no")
        desk = _item("desk", "TRADER",
                     f"{count} open trade{'' if count == '1' else 's'}", held["short"])
    # `profit_pct` is the trader's own running total over every trade it has closed.
    # The world state starts it at 0 before it has heard one (KI-127), so a bare zero
    # may mean "not known": then the desk says nothing about it.
    told = gain and gain["value"].strip("+-0.%\u2212")
    desk["side"] = {"title": "profit on all closed trades", "value": gain["value"],
                    "tone": gain["tone"]} if told else None
    return {
        "score": score or _item("score", "ROBOT'S SCORE", "no score yet",
                                "no score yet"),
        "last_verdict": verdict or _item("last_verdict", "ROBOT'S LAST GUESS",
                                         "none judged lately", "none lately"),
        "desk": desk,
    }


def room_facts(state: dict, *, now: datetime, names: dict | None = None,
               open_calls: list[dict] | None = None, watched=None,
               price_times: dict | None = None,
               clock: datetime | None = None, swing: dict | None = None) -> dict:
    """Every fact the room shows, from a `/world/state` dict.

    `watched` are the symbols the room has a place for. Each gets its name and its
    lines even if nothing has happened to it lately.

    `open_calls` is None when the lookup was not made or failed (``calls`` is then
    empty: unknown), and a list, possibly empty, when it was (each coin then gets
    its call or an explicit None).

    `price_times` is when each coin's newest bar began, and `clock` the server's time to
    the second, which alone decides whether a price is old (`now` may be cut to whole
    minutes, for words that do not change at every request).

    `swing` is how much each coin's price has moved today against a usual day
    (`world.market_facts.day_facts`): the height and the words of its tube.
    """
    state = state or {}
    screens: dict = {}
    tubes: dict = {}
    coins = _coins(state, watched)
    _coin_items(state, coins, names, screens, tubes, price_times, clock or now,
                swing or {}, now)
    rows = _described_events(state, names, now)
    held, gain = _trader(state)
    calls: dict = {}
    if open_calls is not None:
        found = open_call_facts(open_calls, now=now, names=names)
        calls = {symbol: found.get(symbol) for symbol in coins}
    score, verdict = _score(state), _last_verdict(rows, now)
    return {
        "screens": screens,
        "tubes": tubes,
        "strip": _strip(score),
        # The robot's face as long as a price in the room is old: a plain one.
        "old_mood": OLD_MOOD,
        "robot_mood": OLD_MOOD if any(s["old"] for s in screens.values()) else None,
        "score": score,
        "last_verdict": verdict,
        "trader": held,
        "trader_profit": gain,
        "memory": _memory(state),
        "events": [_event_item(i, when, event, d, now)
                   for i, (_, when, event, d) in enumerate(rows[:EVENT_LIMIT])],
        "calls": calls,
        "call_lines": {symbol: _call_line(symbol, calls.get(symbol),
                                          open_calls is not None)
                       for symbol in coins},
        "boards": _boards(score, verdict, held, gain),
    }


# What the room says before it knows anything (S24 T20): no `/world/state` yet, or one
# without facts. The same item shapes as `room_facts` and `market_facts`, so the page
# draws them with the code that draws the real ones. The room says once per chart that
# it is starting; its other screens are off until there is something on them (R2).
WAITING = ("waiting for data", "waiting")
STARTING = ("Robot is starting up", "Starting up")


def waiting_facts(symbols, names: dict | None = None) -> dict:
    """Every screen and nameplate of the room saying plainly that it waits, with
    the coin's own name on the ones that belong to a coin. Pure; no clock."""
    value, short = WAITING
    coins = {symbol: _name(symbol, names).upper() for symbol in symbols
             if isinstance(symbol, str) and _ticker(symbol)}
    one = lambda key, title: _item(key, title, value, short)  # noqa: E731
    return {
        "tubes": {s: one(f"tube:{s}", title) for s, title in coins.items()},
        "call_lines": {s: _item(f"call_line:{s}", "ROBOT", *STARTING) for s in coins},
        "change_24h": {s: one(f"change_24h:{s}", f"{t} 24 H")
                       for s, t in coins.items()},
        "range_24h": {s: one(f"range_24h:{s}", f"{t} 24 H") for s, t in coins.items()},
        "market_fear": one("market_fear", "FEAR OR GREED"),
        "wiped_out": one("wiped_out", "BETS LOST, 1 HOUR"),
        "strip": one("strip", "Robot:"),
        "boards": {"desk": {**one("desk", "TRADER"), "side": None},
                   "last_verdict": one("last_verdict", "ROBOT'S LAST GUESS")},
    }


def later_facts(symbols, names: dict | None = None) -> dict:
    """What the page shows in place of the same keys once Python's last answer is older
    than `FACTS_KEEP_SECONDS`: no open guess any more, and nothing said that had a time
    in it. What has none (the record, the trader's trades) stays,
    and a price has its own, `later`. Pure; no clock."""
    waiting = waiting_facts(symbols, names)
    return {
        "calls": {},
        "call_lines": {s: _call_line(s, None, False) for s in waiting["call_lines"]},
        "wiped_out": waiting["wiped_out"],
        "boards": {"last_verdict": waiting["boards"]["last_verdict"]},
    }
