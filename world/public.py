"""Public interface of the world group (restructure P9, design section 5).

Other groups import world through this module only. It re-exports the names they
call today (the api routes and templates, the scheduler jobs, the soak report, the
director) and holds no logic. The `light`, `monitors`, `reactions`, `text_layout` and
`visuals` entries are the module objects themselves.
"""

from world import light, monitors, reactions, text_layout, visuals
from world.captions import waiting_facts
from world.daylight import daylight_for
from world.events import record_model_events, record_salient_events
from world.liveness import world_liveness
from world.plate import glow_chart_overlaps, load_manifest, watchlist_disagreements
from world.reactions import attach_reactions
from world.renderer_health import record_beat, renderer_status
from world.resolver import resolve_pending
from world.room import build_room_block, stage_event
from world.salience import KNOWN_EVENT_TYPES, salience_enabled
from world.screens import LOG_EVENTS, LOG_TITLE, log_column
from world.state import (
    GENERIC_TIER_CUTS,
    is_degraded_stream_event,
    project_state,
    tier_cuts,
    tier_of_js,
)
from world.trader_events import (
    record_trader_events,
    trader_book,
    trader_mirror_enabled,
)

__all__ = [
    "GENERIC_TIER_CUTS",
    "KNOWN_EVENT_TYPES",
    "LOG_EVENTS",
    "LOG_TITLE",
    "attach_reactions",
    "build_room_block",
    "daylight_for",
    "glow_chart_overlaps",
    "is_degraded_stream_event",
    "light",
    "load_manifest",
    "log_column",
    "monitors",
    "project_state",
    "reactions",
    "record_beat",
    "record_model_events",
    "record_salient_events",
    "record_trader_events",
    "trader_book",
    "renderer_status",
    "resolve_pending",
    "salience_enabled",
    "stage_event",
    "text_layout",
    "tier_cuts",
    "tier_of_js",
    "trader_mirror_enabled",
    "visuals",
    "waiting_facts",
    "watchlist_disagreements",
    "world_liveness",
]
