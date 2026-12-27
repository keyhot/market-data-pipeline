"""Market facts for more screens in the room (Sprint 24 T35). Pure.

Same item shape as `world/captions.py` ({key, title, value, short, tone, detail})
plus a plain `number` and, where a gauge could be drawn, `gauge`
({value, min, max}). Same rules: plain words, never advice, nothing the data does
not support, and a fact whose data is missing, stale or incomplete is ABSENT
(None, or missing from its dict), never a made-up value.

Each builder takes raw inputs and the clock, and each is isolated: one that
raises drops its own fact only.

Wording cuts that are ours (the site's own classification word is kept as sent):

* swing: ratio of the last 24 hours' high-to-low range to the MEDIAN daily range
  of the last 31 completed days. 1.25 or more is "wilder than usual", 0.8 or less
  "calmer than usual", between is "a usual day".
* a tube's height (`tube_height`): the same ratio, 0 to 1 of the glass. A usual day
  is exactly the middle; twice as much and half as much stand at the WILD and CALM
  marks; it never fills the glass nor empties it.
* range: lowest and highest price of the same 24 hours, only while at most
  RANGE_GAP of their minutes are missing.
* change gauge: drawn from -10 to +10 percent; the number itself is not clipped.
"""

import logging
import math
import statistics
from datetime import datetime, timedelta

from world.captions import (
    _count,
    _item,
    _name,
    _price_text,
    _ticker,
)

logger = logging.getLogger(__name__)

FEAR_SOURCE = "alternative.me"
FEAR_MAX_AGE = timedelta(hours=48)

MIN_DAY_BARS = 1296               # 90% of the 1440 one-minute bars in 24 hours
DAY_SPAN = timedelta(hours=22)    # the bars must really reach back about a day
BAR_MAX_AGE = timedelta(minutes=30)
MIN_DAYS = 14                     # completed daily bars needed for a "usual day"
WILD_AT, CALM_AT = 1.25, 0.8
TUBE_REACH = 0.38                 # how far from the middle a tube's height can get
RANGE_GAP = 15                    # minutes of the 1440 that may be missing from a range
CHANGE_GAUGE = 10.0

VENUE_NAMES = {"binance": "Binance", "okx": "OKX", "bybit": "Bybit",
               "kraken": "Kraken"}
VENUE_ORDER = tuple(VENUE_NAMES)


def _gauge(value, lo, hi) -> dict:
    return {"value": value, "min": lo, "max": hi}


def _num(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) \
        and not isinstance(value, bool) and math.isfinite(value) else None


def fear_item(fear, now: datetime) -> dict | None:
    """The Crypto Fear & Greed reading. `fear` is `{number, before, classification,
    as_of, fetched_at}` (ingestion.fear_greed). Absent when never fetched or when
    the reading, or our copy of it, is older than 48 hours."""
    if not isinstance(fear, dict):
        return None
    number, word = fear.get("number"), fear.get("classification")
    as_of, fetched = fear.get("as_of"), fear.get("fetched_at")
    if (not isinstance(number, int) or isinstance(number, bool)
            or not 0 <= number <= 100 or not isinstance(word, str) or not word
            or not isinstance(as_of, datetime) or not isinstance(fetched, datetime)):
        return None
    if now - as_of > FEAR_MAX_AGE or now - fetched > FEAR_MAX_AGE \
            or as_of > now + timedelta(minutes=5):
        return None
    item = _item("market_fear", "FEAR OR GREED", word, f"{number} of 100", "neutral",
                 "mood of Bitcoin traders, once a day")
    # The index's terms: the source must be shown right next to the number.
    before = fear.get("before")
    item.update({"number": number, "before": before, "gauge": _gauge(number, 0, 100),
                 "source": FEAR_SOURCE, "scope": "Bitcoin only",
                 "credit": f"Bitcoin, {FEAR_SOURCE}"})
    return item


def tube_height(ratio: float) -> float:
    """How full the glass stands on a day that swung `ratio` times a usual one.

    By doublings, because that is how the words count: as far down for half a usual
    day as up for twice one. It rises all the way but ever slower, so that no day is
    wild enough to overflow and none calm enough to look empty."""
    doublings = math.log2(ratio) if ratio > 0 else -math.inf
    return round(0.5 + TUBE_REACH * math.tanh(doublings), 3)


# The marks painted on a tube, from the top down.
TUBE_SCALE = [{"word": "WILD", "height": tube_height(2)},
              {"word": "USUAL", "height": tube_height(1)},
              {"word": "CALM", "height": tube_height(0.5)}]


def _day_numbers(stat, now: datetime):
    """The bars of one coin if they are enough and fresh, else None."""
    if not isinstance(stat, dict):
        return None
    high, low = _num(stat.get("high")), _num(stat.get("low"))
    first, last = _num(stat.get("first_open")), _num(stat.get("last_close"))
    count = stat.get("count")
    first_ts, last_ts = stat.get("first_ts"), stat.get("last_ts")
    if None in (high, low, first, last) or first <= 0 or last <= 0 or low <= 0 \
            or high < low or _count(count) is None or count < MIN_DAY_BARS \
            or not isinstance(first_ts, datetime) or not isinstance(last_ts, datetime):
        return None
    if now - last_ts > BAR_MAX_AGE or now - first_ts < DAY_SPAN:
        return None
    return high, low, first, last


def _usual_range(days) -> float | None:
    ranges = []
    for day in days or ():
        if not isinstance(day, dict):
            continue
        o, hi = _num(day.get("open")), _num(day.get("high"))
        lo = _num(day.get("low"))
        if o and o > 0 and hi is not None and lo is not None and hi >= lo > 0:
            ranges.append((hi - lo) / o)
    if len(ranges) < MIN_DAYS:
        return None
    usual = statistics.median(ranges)
    return usual if usual > 0 else None


def day_facts(stats, now: datetime, names=None) -> tuple[dict, dict]:
    """(swing, change_24h), each keyed by symbol, from `get_day_stats` output."""
    swing: dict = {}
    change: dict = {}
    bars = (stats or {}).get("bars") if isinstance(stats, dict) else None
    daily = (stats or {}).get("daily") if isinstance(stats, dict) else None
    for symbol, stat in (bars or {}).items():
        try:
            if not isinstance(symbol, str) or not _ticker(symbol):
                continue
            nums = _day_numbers(stat, now)
            if nums is None:
                continue
            high, low, first, last = nums
            title = _name(symbol, names).upper()
            pct = (last / first - 1) * 100
            shown = "0.0%" if round(pct, 1) == 0 else f"{pct:+.1f}%"
            change[symbol] = _item(
                f"change_24h:{symbol}", f"{title} 24 H", shown, shown,
                "neutral" if shown == "0.0%" else "good" if pct > 0 else "bad",
                "in the last 24 hours")
            change[symbol].update({"number": round(pct, 2),
                                   "gauge": _gauge(round(pct, 2), -CHANGE_GAUGE,
                                                   CHANGE_GAUGE)})
            usual = _usual_range((daily or {}).get(symbol))
            if usual is None:
                continue
            span = (high - low) / first
            ratio = span / usual
            word = ("wilder than usual" if ratio >= WILD_AT else
                    "calmer than usual" if ratio <= CALM_AT else "a usual day")
            swing[symbol] = _item(f"swing:{symbol}", f"{title} TODAY", word,
                                  f"{ratio:.1f}x usual", "neutral",
                                  f"{ratio:.1f}x a normal day")
            swing[symbol].update({
                "number": round(ratio, 2), "range_pct": round(span * 100, 2),
                "usual_pct": round(usual * 100, 2), "height": tube_height(ratio)})
        except Exception:
            logger.warning("Skipped a day fact", exc_info=True)
            swing.pop(symbol, None)
            change.pop(symbol, None)
    return swing, change


def range_facts(stats, now: datetime, names=None) -> dict:
    """The lowest and the highest price of the last 24 hours, by symbol. A
    coin with a gap in its day has none: the lowest price may lie in it."""
    out: dict = {}
    bars = stats.get("bars") if isinstance(stats, dict) else None
    for symbol, stat in (bars or {}).items():
        nums = _day_numbers(stat, now) if isinstance(symbol, str) \
            and _ticker(symbol) else None
        if nums is None or stat["count"] < 1440 - RANGE_GAP or nums[0] <= nums[1]:
            continue
        high, low, _first, last = nums
        ends = [list(pair)
                for pair in zip(_price_text(low), _price_text(high), strict=True)]
        title = f"{_name(symbol, names).upper()} 24 H"
        out[symbol] = _item(f"range_24h:{symbol}", title,
                            f"low {ends[0][0]}, high {ends[0][1]}", ends[1][0])
        # The two numbers, long and short, for the page to take the pair that fits, and
        # the words over them.
        out[symbol].update({"ends": ends, "over": ["lowest", "highest"],
                            "gauge": _gauge(min(max(last, low), high), low, high)})
    return out


def money_text(x: float) -> str:
    """"$4.2M". Rounded before its unit is chosen: "$1.0M", never "$1000K"."""
    if x >= 999.95e6:
        return f"${x / 1e9:.1f}B"
    if x >= 999.5e3:
        return f"${x / 1e6:.1f}M"
    if x >= 999.5:
        return f"${x / 1e3:.{0 if x >= 99.95e3 else 1}f}K"
    return f"${x:.0f}"


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else \
        ", ".join(names[:-1]) + " and " + names[-1]


def wiped_out_item(data) -> dict | None:
    """Forced liquidations in the last hour, from `get_hour_wipeout` output.

    Only an exchange whose recorder vouches for EVERY minute of the window, and
    whose rows all carry a value, is counted; an exchange with a gap is left out
    and not named. With none left the fact is absent: a gap must never read as
    "nothing happened". `up_lost` is the value of closed-out longs (bets on up),
    `down_lost` of closed-out shorts (bets on down)."""
    if not isinstance(data, dict) or not isinstance(data.get("venues"), dict):
        return None
    minutes = data.get("minutes")
    up = down = 0.0
    used, steps = [], []
    for venue in VENUE_ORDER:
        row = data["venues"].get(venue)
        if not isinstance(row, dict) or row.get("covered") != minutes or not minutes:
            continue
        a, b = _num(row.get("up_lost")), _num(row.get("down_lost"))
        if a is None or b is None or a < 0 or b < 0 or row.get("missing") != 0:
            continue
        up, down = up + a, down + b
        used.append(VENUE_NAMES[venue])
        steps.append(row.get("steps"))
    if not used:
        return None
    total = up + down
    where = f"BTC and ETH on {_join(used)}"
    side = "up" if up > down else "down" if down > up else None
    if total < 0.5:
        item = _item("wiped_out", "BETS LOST, 1 HOUR", "none",
                     "none", "neutral", where)
    else:
        lost = (f"bets on {side} lost most" if side else "both sides lost the same")
        item = _item("wiped_out", "BETS LOST, 1 HOUR",
                     money_text(total), money_text(total), "neutral",
                     f"{lost}, {where}")
    item.update({"number": round(total, 2), "up_lost": round(up, 2),
                 "down_lost": round(down, 2), "side": side,
                 "exchanges": used, "where": where,
                 # The same money in five-minute steps, oldest first, if it was counted.
                 "steps": [round(sum(each), 2) for each in zip(*steps, strict=True)]
                 if all(steps) else None})
    return item


def market_facts(state, *, now: datetime, names=None, fear=None, day_stats=None,
                 wipeout=None) -> dict:
    """The T35 facts. Every key is always present; an unknown fact is None, {} or []."""
    def safe(build, empty):
        try:
            return build()
        except Exception:
            logger.warning("Skipped a market fact", exc_info=True)
            return empty

    swing, change = safe(lambda: day_facts(day_stats, now, names), ({}, {}))
    return {
        "market_fear": safe(lambda: fear_item(fear, now), None),
        "swing": swing,
        "range_24h": safe(lambda: range_facts(day_stats, now, names), {}),
        "wiped_out": safe(lambda: wiped_out_item(wipeout), None),
        "change_24h": change,
    }
