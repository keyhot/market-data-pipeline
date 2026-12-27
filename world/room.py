"""The `room` block of `/world/state` (Sprint 24 T28): everything the 3D room
writes on its objects and shows outside its window, assembled from pure parts.
Pure: the caller supplies the clock and the (optional) open-call rows."""

from datetime import datetime

from world.captions import (
    FACTS_KEEP_SECONDS,
    headline_facts,
    later_facts,
    room_facts,
    speaker_of,
    spoken_text,
    verdict_facts,
)
from world.daylight import daylight_for
from world.market_facts import TUBE_SCALE, market_facts
from world.reactions import cast_facts, trade_reaction, trader_moment
from world.screens import later_screens, log_line, room_screens
from world.state import severity_tier
from world.weather import weather_for

# 2: `time` is {hour, phase, mix, overridden}; zone, clock text and sun went (T32).
# 3: `facts.panels` is what stands on the seven smaller screens; `facts.log` went (R2).
# 4: `cast`, how the robot and the trader are between events (R3).
ROOM_BLOCK_VERSION = 4


def build_room_block(state: dict, *, now: datetime,
                     open_calls: list[dict] | None = None,
                     names: dict | None = None, watched=None, fear=None,
                     day_stats=None, wipeout=None, judged=None, trades=None,
                     price_times=None,
                     clock: datetime | None = None) -> dict:
    """`fear`, `day_stats` and `wipeout` are the raw inputs of the T35 market
    facts; None means "not known", and that fact is then absent. So with `judged`, the
    newest judged guesses, and `trades`, the trader's book (R2). `price_times` and
    `clock` say which price is old (`room_facts`)."""
    market = market_facts(state, now=now, names=names, fear=fear,
                          day_stats=day_stats, wipeout=wipeout)
    swing = market.pop("swing")
    facts = room_facts(state, now=now, names=names, open_calls=open_calls,
                       watched=watched, price_times=price_times, clock=clock,
                       swing=swing)
    # A coin with an old price has had 24 hours that nobody has seen the end of.
    old = {symbol for symbol, item in facts["screens"].items() if item["old"]}
    for day in ("range_24h", "change_24h"):
        market[day] = {symbol: item for symbol, item in market[day].items()
                       if symbol not in old}
    panels = room_screens(state, {**market, "swing": swing}, now=now, names=names,
                          coins=list(facts["call_lines"]), old=old, judged=judged,
                          trades=trades)
    facts.update(market, tube_scale=TUBE_SCALE, keeps=FACTS_KEEP_SECONDS, panels=panels,
                 later={**later_facts(facts["call_lines"], names),
                        "panels": later_screens(panels)})
    return {
        "version": ROOM_BLOCK_VERSION,
        "facts": facts,
        "cast": cast_facts(state),
        "weather": weather_for(state, now),
        "time": daylight_for(now),
    }


def stage_event(event: dict, *, now: datetime, names: dict | None = None) -> dict:
    """A live event as the 3D room gets it: with a `room` key when Python has
    something to say about it, else unchanged. The key is `{"verdict": ...}` for a
    judged guess (`verdict_facts`) and `{"reaction": ...}` for a trade that made or
    lost money. `trader` says what the trader does about it, `by` who speaks a line of
    the director (S24 R3). A tier 3 event brings the words of the big callout
    (`headline_facts`).
    A verdict brings its entry for the room's log, so that the log and the stamp can
    say it at the same moment, and a spoken line comes with the coins' names in it.
    Every other reader of the stream ignores it."""
    room = {}
    kind = event.get("event_type")
    payload = event.get("payload")
    tier = severity_tier(kind, float(event.get("severity") or 0))
    room["trader"] = trader_moment(kind, tier, payload)
    if tier >= 3:
        room.update(headline_facts(event, names))
    if kind == "signal_resolved":
        room["verdict"] = verdict_facts(event, now=now, names=names)
        if room["verdict"]:
            room["verdict"]["log"] = log_line(event, now)
    elif kind == "commentary_spoken":
        room["said"] = spoken_text((payload or {}).get("text"), names)
        room["by"] = speaker_of(payload)
    elif kind == "trader_closed":
        room["reaction"] = trade_reaction(payload)
    room = {key: value for key, value in room.items() if value}
    return {**event, "room": room} if room else event
