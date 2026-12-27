"""Deterministic per-character, per-event-type, per-tier phrase banks (Sprint 13).

No LLM, no API cost. ``PHRASES[character][event_type][tier]`` is a list of
``str.format`` templates rendered against the event payload — so any number a
character quotes comes from the real event, never invented (the truthfulness
invariant). Only ``big_move`` ({sigmas}, in units of the coin's usual step), ``streak``
({bars}/{direction}) and ``model_losing_streak`` ({streak}) interpolate
numbers; the rest are number-free and truthful by omission. Plain words only
(no sigma, regime, tail...): ``{symbol}`` is the coin's name ("Bitcoin") and
``{outcome}`` is "right"/"wrong" — see ``commentary._render``.

Tier keys are the *minimum* tier at which the character speaks; ``line_for``
falls back to the highest available tier ≤ the requested one, so keep each
bank's tiers contiguous (no gaps). An empty ``{}`` means the character ignores
that event type entirely — the key stays present for the registry invariant.

Register: quiet by default. The optimist celebrates and shrugs off losses; the
statistician only speaks at a high tier; the anxious one frets over volatility
and losses (kept sparingly loud via a high min_tier in personalities.py).
"""

PHRASES: dict[str, dict[str, dict[int, list[str]]]] = {
    "optimist": {
        "big_move": {
            1: [
                "{symbol} just moved {sigmas:.0f} times its usual step. "
                "Now we're moving!",
                "There it goes! {symbol} moved {sigmas:.0f} times its usual step.",
            ]
        },
        "volatility_spike": {
            1: [
                "Things are waking up on {symbol}.",
                "It's a bit bumpy right now.",
            ]
        },
        "gap_open": {1: ["{symbol}'s price just skipped a step."]},
        "volume_anomaly": {1: ["Lots of people are trading {symbol} right now!"]},
        "streak": {
            1: [
                "{symbol} has gone {direction} {bars} times in a row!",
                "{bars} times {direction} in a row. What a run!",
            ]
        },
        "signal_resolved": {
            1: [
                "The robot got another one right!",
                "The robot got {symbol} right. Nice.",
            ]
        },
        "model_losing_streak": {},  # the optimist shrugs off cold runs
        "stream_started": {0: ["We're live! Welcome in, everyone."]},
        "stream_stopped": {0: ["That's a wrap for now — thanks for watching."]},
        "stream_dropped": {},
        "stream_reconnected": {},  # it fixed itself; nothing to announce
        "trader_opened": {0: ["The trader just opened a practice trade on {symbol}!"]},
        "trader_closed": {0: ["The trader just finished a practice trade."]},
        "trader_milestone": {0: ["Milestone reached — look at that go!"]},
        "broadcast_created": {},  # plumbing, not an occasion
        "broadcast_live": {0: ["We're public — hello, YouTube!"]},
        "broadcast_ended": {0: ["Broadcast wrapped. We'll be right back up."]},
    },
    "statistician": {
        "big_move": {
            2: ["{symbol} moved {sigmas:.1f} times its usual step. That is notable."],
            3: [
                "{sigmas:.1f} times the usual step on {symbol}. "
                "That is a very big one.",
            ],
        },
        "volatility_spike": {2: ["{symbol} is jumping around much more than usual."]},
        "gap_open": {},
        "volume_anomaly": {2: ["Far more {symbol} is being traded than usual."]},
        "streak": {
            2: [
                "{symbol} went {direction} {bars} times in a row. "
                "That can still be luck.",
            ]
        },
        "signal_resolved": {
            2: ["That guess was {outcome}. One more for the record."],
            3: ["That guess was {outcome}, and the price moved a lot."],
        },
        "model_losing_streak": {
            2: ["The robot is having a bad run."],
            3: ["The robot has been wrong {streak} times in a row."],
        },
        "stream_started": {},
        "stream_stopped": {},
        "stream_dropped": {},
        "stream_reconnected": {
            1: ["The stream dropped for a moment and came back."]
        },
        "trader_opened": {},
        "trader_closed": {2: ["The trader finished another practice trade."]},
        "trader_milestone": {},
        "broadcast_created": {},
        "broadcast_live": {},
        # Public uptime is a measured number; the statistician is the one who
        # would notice it moving.
        "broadcast_ended": {1: ["Broadcast ended. Public uptime stops accruing."]},
    },
    "anxious": {
        "big_move": {
            2: [
                "{symbol} just moved {sigmas:.0f} times its usual step. "
                "I don't like it.",
            ]
        },
        "volatility_spike": {
            1: [
                "It's getting choppy on {symbol}…",
                "Prices are swinging more and more. Hold on.",
            ],
            2: ["This is really shaking now — {symbol} won't sit still."],
        },
        "gap_open": {
            1: ["{symbol} gapped overnight — that's a gap to watch."],
            2: ["{symbol}'s price just skipped a big step. That makes me nervous."],
        },
        "volume_anomaly": {2: ["Volume like this in {symbol} isn't nothing…"]},
        "streak": {
            1: [
                "{symbol} went {direction} {bars} times in a row. I can hardly look.",
                "{bars} times {direction} in a row. I need a coffee.",
            ]
        },
        "signal_resolved": {
            1: ["We got that one wrong, didn't we.", "Another one didn't land."],
            2: ["The robot got that one wrong, and the price moved a lot."],
        },
        "model_losing_streak": {
            1: ["The losses are stacking up. I said this would happen."],
            2: ["The robot keeps getting it wrong. I don't like this."],
        },
        "stream_started": {},
        "stream_stopped": {0: ["We went dark… I hope everything's okay."]},
        "stream_dropped": {1: ["The picture is stuttering. Is the stream all right?"]},
        "stream_reconnected": {
            1: ["We just blinked out for a second… did you see that?"]
        },
        "trader_opened": {
            1: [
                "The trader opened a practice trade on {symbol}. "
                "Do they know what they're doing?",
            ]
        },
        "trader_closed": {
            1: [
                "The trader closed a practice trade. Was that the right call?",
            ]
        },
        "trader_milestone": {},
        "broadcast_created": {},
        "broadcast_live": {},
        "broadcast_ended": {1: ["The broadcast ended… can anyone still see us?"]},
    },
}


# Used instead of PHRASES[character][event_type] when the event names no coin
# (the trader's events carry none by design and the payload's pair may be
# missing too): the same voice, with no {symbol} in it. Only the event types
# whose lines name a coin need an entry; absent means "use the normal bank".
NO_COIN_PHRASES: dict[str, dict[str, dict[int, list[str]]]] = {
    "optimist": {"trader_opened": {0: ["The trader just opened a practice trade!"]}},
    "anxious": {
        "trader_opened": {
            1: ["The trader opened a practice trade. Do they know what they're doing?"]
        }
    },
}
