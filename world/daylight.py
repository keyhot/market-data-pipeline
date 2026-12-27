"""Time of day for the 3D room (Sprint 24 T32). Pure.

The room keeps simple, fixed hours, the same every day of the year:

    dawn 06:00 to 08:00, day to 18:00, dusk to 21:00, then night

and each passes into the next over an hour, half of it before the full hour and
half after, so nothing ever jumps. `mix` says how much of each phase there is right
now; the four shares add up to 1 and at most two of them are above 0. The page draws
it: the colours of the window and the light in the room (`api/static/world3d/hours.js`).

These are NOT the sun's hours of any real place, and nothing here knows one: the
stream is public, and a real sunrise would say where it comes from. For the same
reason the block names neither the zone nor the zone's clock text.

Configuration (optional, documented in `.env.example`):
  WORLD_TIMEZONE       IANA zone the room's clock is in (default UTC). A value that
                       is no zone means UTC (logged), never an error.
  WORLD_TIME_OVERRIDE  ISO time pinned for tests and screenshots; a time with no
                       zone is read in WORLD_TIMEZONE. A value that does not parse
                       is ignored (logged), never fatal.
"""

import logging
import os
from datetime import datetime, timezone, tzinfo
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

logger = logging.getLogger(__name__)

DEFAULT_ZONE = "UTC"
PHASES = ("night", "dawn", "day", "dusk")
# The hour each phase starts.
STARTS = (("dawn", 6.0), ("day", 8.0), ("dusk", 18.0), ("night", 21.0))
# Hours one phase takes to become the next, centred on the start.
BLEND = 1.0


@lru_cache(maxsize=32)
def _say_once(message: str, value: str) -> None:
    """A wrong setting is read again on every `/world/state`: it is logged once."""
    logger.warning(message, extra={"value": value})


def resolve_zone(name: str | None = None) -> tzinfo:
    """`name`, else WORLD_TIMEZONE, else UTC; an unknown zone is UTC as well
    (logged) because the room must still have a sky."""
    wanted = (name or os.environ.get("WORLD_TIMEZONE") or DEFAULT_ZONE).strip()
    if wanted.upper() == DEFAULT_ZONE or not wanted:
        return timezone.utc                    # needs no zone database
    try:
        return ZoneInfo(wanted)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        _say_once("Unknown WORLD_TIMEZONE, using UTC", wanted[:40])
        return timezone.utc


def _smoothstep(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def mix_at(hour: float) -> dict[str, float]:
    """How much of each phase there is at `hour` (0 to 24)."""
    mix = dict.fromkeys(PHASES, 0.0)
    before = STARTS[-1][0]
    for name, start in STARTS:
        if hour < start + BLEND / 2:
            share = round(_smoothstep((hour - start + BLEND / 2) / BLEND), 4)
            mix[name] = share
            mix[before] = round(1 - share, 4)
            return mix
        before = name
    mix[before] = 1.0
    return mix


def phase_at(hour: float) -> str:
    """The phase by the clock alone: the one whose hours these are."""
    return next((name for name, start in reversed(STARTS) if hour >= start),
                STARTS[-1][0])


def daylight_for(
    now: datetime,
    *,
    zone: str | None = None,
    override: str | None = None,
) -> dict:
    """The room's time at `now`: {hour, phase, mix, overridden}. `override` (or
    WORLD_TIME_OVERRIDE) replaces `now`."""
    tz = resolve_zone(zone)
    pinned = override or os.environ.get("WORLD_TIME_OVERRIDE") or None
    overridden = False
    if pinned:
        try:
            parsed = datetime.fromisoformat(pinned)
            now = parsed if parsed.tzinfo else parsed.replace(tzinfo=tz)
            overridden = True
        except ValueError:
            _say_once("WORLD_TIME_OVERRIDE does not parse, ignored", pinned[:40])
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    # Minute precision: a refresh a moment later must read the same.
    local = now.astimezone(tz)
    hour = round(local.hour + local.minute / 60, 3)
    return {
        "hour": hour,
        "phase": phase_at(hour),
        "mix": mix_at(hour),
        "overridden": overridden,
    }
