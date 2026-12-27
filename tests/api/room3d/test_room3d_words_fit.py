# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""R6a: every line the director can say fits the speech bubble (4 rows) with the longest
numbers and names its payload can carry."""

import json
import random

from stream.director.commentary import line_for
from stream.director.phrases import PHRASES
from tests.room3d_node import run_room3d
from tests.world_node import needs_node
from world.captions import spoken_text

pytestmark = needs_node

LONGEST = {"sigmas": 999.9, "bars": 99, "direction": "down", "outcome": "loss", "streak": 99,
           "pair": "ETH/USDT"}


def test_every_spoken_line_fits_the_bubble_with_the_longest_values():
    lines = set()
    for character, banks in PHRASES.items():
        for event_type, tiers in banks.items():
            for symbol in ("ETHUSDT", None):
                event = {"event_type": event_type, "symbol": symbol, "payload": dict(LONGEST)}
                for tier in tiers:
                    for seed in range(8):
                        said = line_for(character, event, tier, random.Random(seed), [])
                        if said:
                            lines.add(spoken_text(said, {}) or said)
    assert len(lines) > 40
    bad = run_room3d(f"""const S = await R("speech.js"); out({json.dumps(sorted(lines))}.filter((t) => S.wording([t])?.join(" ") !== t));""")
    assert bad == []
