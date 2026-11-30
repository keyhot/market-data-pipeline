"""Fakes and constants the stream-watchdog test files share (restructure P4).

Defined once here; `test_stream_watchdog_{tick,obs_process,probes,actions}.py` import
them. Anything used by one file only stays in that file.
"""

from stream.watchdog.config import WatchdogConfig

CFG = WatchdogConfig()


def _actions_of(actions, kind):
    return [a for a in actions if a[0] == kind]


# KI-082: the renderer rule only has an opinion while the room is on program,
# so every probe below that expects a verdict says where the program is.
_ROOM_ON_AIR = {"program_scene": "world-focus"}


def _blank_probe():
    return {"reachable": True, "streaming": True, "dropped_ratio": 0.0,
            "content_ok": True, **_ROOM_ON_AIR,
            "renderer_ok": False, "renderer_detail": "frozen"}
