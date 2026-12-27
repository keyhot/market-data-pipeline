"""Character reactions v0 (Sprint 12): the mapping from "what happened" to
"what the room shows". Deliberately a data table, not logic — Sprint 13's
personalities differ by *thresholds* over these same reactions, so the
descriptors stay neutral about who is reacting.

The registry invariant (every KNOWN_EVENT_TYPES member has an entry) is
enforced by test, mirroring the subset check in tests/unit/test_stream_events.py.
"""

import math

_FALLBACK = ("neutral", "idle")

# event_type -> (mood, animation)
REACTIONS: dict[str, tuple[str, str]] = {
    "big_move": ("startled", "jolt"),
    "volatility_spike": ("anxious", "shake"),
    "gap_open": ("surprised", "hop"),
    "volume_anomaly": ("alert", "pulse"),
    "streak": ("focused", "lean"),
    "signal_resolved": ("resigned", "shrug"),
    "model_losing_streak": ("dejected", "slump"),
    "stream_started": ("relieved", "wave"),
    "stream_stopped": ("idle", "sleep"),
    "stream_dropped": ("alarmed", "flicker"),
    # KI-021: the ingest dropped and came back on its own in ~2.5s. A blink,
    # not an alarm — the room should show it happened, not panic about it.
    "stream_reconnected": ("startled", "flicker"),
    "trader_opened": ("decisive", "step"),
    "trader_closed": ("weighing", "turn"),
    "trader_milestone": ("proud", "cheer"),
    # director actions (Sprint 13) — the room acknowledges the camera + voice
    "scene_switched": ("attentive", "pan"),
    "commentary_spoken": ("speaking", "talk"),
    # broadcast lifecycle (Sprint 14) — "are we public?" is the stream's own
    # heartbeat, so it reads like the stream_* pair it parallels.
    "broadcast_created": ("attentive", "pan"),
    "broadcast_live": ("relieved", "wave"),
    "broadcast_ended": ("idle", "sleep"),
}

# Types whose meaning genuinely flips on payload content.
_SIGNAL_OUTCOMES = {
    "win": ("elated", "cheer"),
    "loss": ("dejected", "slump"),
}
_STREAK_DIRECTIONS = {
    "up": ("eager", "lean"),
    "down": ("grim", "lean"),
}

# --- the 3D room only (Sprint 24 T33) ---------------------------------------
# What a closed trade did to the money, by the sign of `swing_pct` (KI-123). The
# PixiJS room keeps the one reaction above for every `trader_closed`: this table
# reaches the 3D room on the event itself (world/room.py `stage_event`) and is
# not in the registry the page's config carries.
_TRADE_OUTCOMES = {
    "gain": ("proud", "cheer"),
    "loss": ("dejected", "slump"),
}
# The robot's face while it makes a guess, and before it knows how one came out.
GUESS_MOOD = "focused"
VERDICT_MOOD = "alert"


# Every animation name the registry can emit (Sprint 14, B1). The renderer
# implements one behaviour per name; this set is what the page is held to, so a
# new reaction can't silently fall back to standing still on a 24/7 stream.
ANIMATIONS: frozenset[str] = frozenset(
    animation
    for _mood, animation in (
        *REACTIONS.values(),
        *_SIGNAL_OUTCOMES.values(),
        *_STREAK_DIRECTIONS.values(),
        _FALLBACK,
    )
)

# Likewise for moods: the face has an expression per mood, and the fallback
# keeps an unknown mood renderable rather than blank.
MOODS: frozenset[str] = frozenset(
    mood
    for mood, _animation in (
        *REACTIONS.values(),
        *_SIGNAL_OUTCOMES.values(),
        *_STREAK_DIRECTIONS.values(),
        _FALLBACK,
    )
)


def reaction_for(event_type: str, tier: int, payload: dict | None = None) -> dict:
    """Mood/animation descriptor for one event at one severity tier."""
    payload = payload or {}
    mood, animation = REACTIONS.get(event_type, _FALLBACK)

    if event_type == "signal_resolved":
        mood, animation = _SIGNAL_OUTCOMES.get(
            payload.get("outcome"), (mood, animation)
        )
    elif event_type == "streak":
        mood, animation = _STREAK_DIRECTIONS.get(
            payload.get("direction"), (mood, animation)
        )

    tier = max(0, min(int(tier), 3))
    return {
        "mood": mood,
        "animation": animation,
        "intensity": round((tier + 1) / 4, 2),
        "duration_ms": 800 + 400 * tier,
    }


def trade_reaction(payload) -> dict | None:
    """{mood, animation} for a closed trade that made or lost money, else None: the
    registry's own reaction then holds. The number is `swing_pct`, what THIS close
    did to the closed profit; `profit_pct` beside it is the running total of all
    trades, and says nothing about the one that just closed."""
    swing = payload.get("swing_pct") if isinstance(payload, dict) else None
    if isinstance(swing, bool) or not isinstance(swing, (int, float)) \
            or not math.isfinite(swing) or swing == 0:
        return None
    mood, animation = _TRADE_OUTCOMES["gain" if swing > 0 else "loss"]
    return {"mood": mood, "animation": animation}


def trader_moment(event_type: str, tier: int, payload) -> str | None:
    """What the trader of the 3D room does about one event (S24 R3), or None:

    * ``pleased`` / ``tense``: a closed trade made or lost money, by its own number.
      Nothing else may show him glad or sorry about a trade. An unknown profit says
      nothing, and neither does a milestone: it is passed on the way down too.
    * ``tense``: a big fall, or prices jumping about more than ever.
    * ``working``: he has opened a trade. ``look``: something big, neither good nor bad.
    """
    payload = payload if isinstance(payload, dict) else {}
    if event_type == "trader_closed":
        own = trade_reaction(payload)
        if own is None:
            return "look"
        return "pleased" if own["mood"] == _TRADE_OUTCOMES["gain"][0] else "tense"
    if event_type == "trader_opened":
        return "working"
    if event_type == "trader_milestone":
        return "look"
    if tier < 2:
        return None
    move = payload.get("return")
    if event_type in ("big_move", "gap_open") and isinstance(move, (int, float)):
        return "tense" if move < 0 else "look"
    if event_type == "volatility_spike" and tier >= 3:
        return "tense"
    if event_type in ("big_move", "gap_open", "volatility_spike", "volume_anomaly",
                      "streak"):
        return "look"
    return None


# From here on a run of wrong guesses is a losing streak, and shows while it lasts.
LOW_FROM = 3


def cast_facts(state: dict) -> dict:
    """How the two characters of the 3D room are between events: the robot's lasting
    mood and how lively the market is, ``quiet``, ``normal`` or ``nervous``, which sets
    what the trader does with his time. From the market and the robot alone: the trader
    need not have traded for this."""
    symbols = (state.get("symbols") or {}).values()
    moods = {(data or {}).get("mood") for data in symbols}
    market = ("nervous" if "panicked" in moods
              else "normal" if moods & {"bullish", "bearish"} else "quiet")
    model = state.get("model") or {}
    low = (model.get("streak_outcome") == "loss"
           and model.get("current_streak", 0) >= LOW_FROM)
    robot = "dejected" if low else "anxious" if market == "nervous" else "calm"
    return {"market": market, "robot": robot}


def attach_reactions(state: dict) -> dict:
    """Enrich a projected state with reaction descriptors. Returns a new dict;
    the canvas should never have to compute any of this itself."""
    enriched = dict(state)
    enriched["recent"] = [
        {
            **event,
            "reaction": reaction_for(
                event["event_type"], event.get("tier", 0), event.get("payload")
            ),
        }
        for event in state.get("recent", [])
    ]

    model = dict(state.get("model", {}))
    if model:
        outcome = model.get("streak_outcome")
        model["reaction"] = reaction_for(
            "signal_resolved",
            min(model.get("current_streak", 0), 3),
            {"outcome": outcome} if outcome else None,
        )
    enriched["model"] = model

    enriched["symbols"] = {
        symbol: {**data, "reaction": reaction_for("streak", data.get("tier", 0),
                                                  {"direction": _direction(data)})}
        for symbol, data in state.get("symbols", {}).items()
    }
    return enriched


def _direction(symbol_state: dict) -> str:
    return "up" if symbol_state.get("pressure", 0.0) >= 0 else "down"
