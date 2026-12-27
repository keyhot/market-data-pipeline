"""Weather outside the window, decided in Python (Sprint 24 T28). Pure.

One value, `{"kind", "intensity", "wind"}`, from the market's recent events and
the clock. No process memory and no randomness that is not seeded: the same log
and the same minute give the same sky on every refresh and in every process.

Quiet market: a seeded pick, held for four hours (clear, haze, light rain, and
snow only in December to February). Agitated market: the weather follows `heat`,
a sum of the market's recent shocks that holds ten minutes and then fades with a
half-life, so it goes out gradually. Because the heat is computed from the event
log at the given time (and a held peak from ten minutes earlier), a frozen log
can only ever make the weather calmer as time passes, never flip it back.
"""

import hashlib
from datetime import datetime, timedelta, timezone

from world.daylight import resolve_zone

KINDS = ("clear", "haze", "rain", "snow", "storm")
KIND_RANK = {"clear": 0, "haze": 1, "rain": 2, "snow": 2, "storm": 3}

# The events that shake a market (the same set `world.state` counts as agitation).
HEAT_TYPES = frozenset({"big_move", "volatility_spike", "gap_open", "volume_anomaly"})
# What one event adds to the heat, by its tier 0..3. Doubling per tier, so a single
# top-tier event alone is a storm and two routine ones are not.
_TIER_HEAT = (1.0, 2.0, 4.0, 8.0)
HALF_LIFE = timedelta(minutes=30)
# A shock is held at full strength for ten minutes before it starts to fade. (A
# first version took max(now, 90% of ten minutes ago); with the event itself
# arriving inside that lag the heat jumped UP ten minutes after a burst, which is
# exactly the flip back that the hold exists to prevent. Clipping each event's
# age is monotone: with the log frozen the heat can only fall.)
HOLD_LAG = timedelta(minutes=10)

RAIN_AT = 0.5       # heat at which a quiet sky turns to real rain
STORM_AT = 6.0      # heat at which it becomes a storm
QUIET_BLOCK_S = 4 * 3600
_WINTER_MONTHS = (12, 1, 2)


def _parse(value) -> datetime | None:
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _heat_at(events: list, at: datetime) -> float:
    total = 0.0
    for event in events:
        if not isinstance(event, dict) or event.get("event_type") not in HEAT_TYPES:
            continue
        tier = event.get("tier")
        occurred = _parse(event.get("occurred_at"))
        if not isinstance(tier, int) or isinstance(tier, bool) or not 0 <= tier <= 3:
            continue
        if occurred is None or occurred > at:
            continue
        faded = max(timedelta(0), at - occurred - HOLD_LAG)
        total += _TIER_HEAT[tier] * 0.5 ** (faded / HALF_LIFE)
    return total


def market_heat(state: dict, now: datetime) -> float:
    """How shaken the market is right now, 0 and up, derived only from the log."""
    events = (state or {}).get("recent") or []
    now = _parse(now) or now
    return _heat_at(events, now)


def _seed(block: int) -> list[float]:
    digest = hashlib.sha256(f"room-weather:{block}".encode()).digest()
    return [b / 256 for b in digest[:4]]


def _quiet(now: datetime) -> tuple[str, float, float]:
    block = int(now.timestamp() // QUIET_BLOCK_S)
    pick, strength, breeze, _ = _seed(block)
    winter = now.astimezone(resolve_zone()).month in _WINTER_MONTHS
    snow = 0.15 if winter else 0.0
    # the share snow cannot have in summer goes to clear skies
    table = (("clear", 0.45 + (0.15 - snow)), ("haze", 0.25), ("rain", 0.15),
             ("snow", snow))
    acc, kind = 0.0, "clear"
    for name, weight in table:
        acc += weight
        if pick < acc:
            kind = name
            break
    intensity = 0.0 if kind == "clear" else (
        0.2 + 0.2 * strength)                       # 0.2..0.4, below real rain
    return kind, intensity, 0.15 * breeze


def weather_for(state: dict, now: datetime) -> dict:
    """The sky for a market state at `now` (timezone-aware)."""
    now = _parse(now) or now
    heat = market_heat(state, now)
    kind, intensity, base_wind = _quiet(now)
    if heat >= STORM_AT:
        kind = "storm"
        intensity = 0.85 + 0.15 * min(1.0, (heat - STORM_AT) / STORM_AT)
    elif heat >= RAIN_AT:
        kind = "rain"
        intensity = 0.45 + 0.4 * (heat - RAIN_AT) / (STORM_AT - RAIN_AT)
    wind = base_wind + 0.85 * min(heat, 8.0) / 8.0
    return {
        "kind": kind,
        "intensity": round(min(1.0, max(0.0, intensity)), 3),
        "wind": round(min(1.0, max(0.0, wind)), 3),
    }
