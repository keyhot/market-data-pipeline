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

# P10 removed every re-export of the P4 split; import a name from the module that
# defines it (`stream.watchdog.config`, `.tick`, `.obs_process`, `.probes`, `.actions`).
# `main` is the one name kept, until P11: `__main__.py` is defined there and resolved
# lazily below, because importing it here would run runpy's "found in sys.modules"
# RuntimeWarning on every `python -m stream.watchdog`.
__all__ = ["main"]


def __getattr__(name):
    # kept until P11: stream/watchdog/__main__.py tail and scripts/stream_watchdog.py
    # resolve main through it; review finding 2
    if name == "main":
        from stream.watchdog.__main__ import main

        return main
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
