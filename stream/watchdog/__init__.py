"""Stream watchdog (Sprint 11): notices OBS or the stream dying and brings it
back without a human. Detector only — stream/obs/events.py is the recorder.

Pure state machine (tick) + thin runner loop, so the logic is tested with no
OBS, no clock, and no DB. Compose restart policies already self-heal the
api/scheduler containers; this covers the host-side pieces compose can't.

Restructure P4 split the one module into a package: `config.py` (thresholds,
state, `seed_state`), `tick.py` (the decision loop), `obs_process.py` (finding,
clearing and launching OBS), `probes.py` (what it reads), `actions.py` (what it
does) and `__main__.py` (the runner, `python -m stream.watchdog`).
"""

from stream.watchdog.actions import execute_actions
from stream.watchdog.config import WatchdogConfig, WatchdogState, seed_state
from stream.watchdog.obs_process import (
    DISPLAY_VARS,
    _launch_obs,
    clear_crash_sentinel,
    clear_wedged_obs,
    desktop_env,
    live_obs_pids,
    parse_manager_environment,
    relaunch_obs,
)
from stream.watchdog.probes import (
    probe_content,
    probe_obs,
    renderer_config_warnings,
)
from stream.watchdog.tick import note_relaunch_result, tick

# Re-export until P10: the names tests and the P3 shim (scripts/stream_watchdog.py)
# import from `stream.watchdog` today. Tests that patch a name patch the module that
# looks it up (stream.watchdog.<submodule>), not this package. `main` is defined in
# `__main__.py` and resolved lazily below: importing it here would run runpy's
# "found in sys.modules" RuntimeWarning on every `python -m stream.watchdog`.
__all__ = [
    "DISPLAY_VARS",
    "WatchdogConfig",
    "WatchdogState",
    "_launch_obs",
    "clear_crash_sentinel",
    "clear_wedged_obs",
    "desktop_env",
    "execute_actions",
    "live_obs_pids",
    "main",
    "note_relaunch_result",
    "parse_manager_environment",
    "probe_content",
    "probe_obs",
    "relaunch_obs",
    "renderer_config_warnings",
    "seed_state",
    "tick",
]


def __getattr__(name):
    if name == "main":
        from stream.watchdog.__main__ import main

        return main
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
