"""Carrying out the actions `tick` decided (restructure P4).

`execute_actions` is the only place the watchdog writes: OBS scene and stream calls,
the relaunch, the browser-source refresh and the stream-event records.
"""

import logging

from stream.obs import control as stream_ctl
from stream.obs.events import record_stream_event
from stream.watchdog.config import WatchdogConfig, WatchdogState
from stream.watchdog.obs_process import relaunch_obs
from stream.watchdog.probes import refresh_source
from stream.watchdog.tick import note_relaunch_result

logger = logging.getLogger(__name__)


def execute_actions(
    actions: list[tuple], config: WatchdogConfig, state: WatchdogState | None = None
) -> list[tuple]:
    """Perform decided actions. Returns any follow-up actions produced by their
    *outcomes* — today only the KI-015 relaunch escalation, which the caller
    executes in turn."""
    followups: list[tuple] = []
    for action in actions:
        kind = action[0]
        try:
            if kind == "record":
                record_stream_event(action[1], action[2])
            elif kind == "relaunch_obs":
                ok = relaunch_obs(config)
                if state is not None:
                    followups.extend(note_relaunch_result(state, ok, config))
            elif kind == "rebuild_scene":
                stream_ctl.build_scene(stream_ctl.make_client())
                logger.info("Scene rebuilt after OBS recovery")
            elif kind == "start_stream":
                stream_ctl.start_stream(stream_ctl.make_client())
                logger.warning("Stream inactive — StartStream issued")
            elif kind == "switch_scene":
                stream_ctl.switch_scene(stream_ctl.make_client(), action[1])
                logger.info("Scene switched", extra={"scene": action[1]})
            elif kind == "refresh_source":
                ok = refresh_source(action[1])
                if state is not None and not ok:
                    # A latch is spent by a refresh that HAPPENED. Only a
                    # recovery clears it otherwise — and the recovery is the
                    # thing the press was for, so a swallowed error would
                    # disarm the self-heal for the rest of the outage.
                    state.renderer_refreshed_at = None
        except Exception:
            logger.exception("Watchdog action failed", extra={"action": kind})
    return followups


def _program_scene() -> str | None:
    """What OBS is showing, or None if it will not say. Never raises: a
    watchdog that cannot read the scene must still start."""
    try:
        return stream_ctl.current_scene(stream_ctl.make_client())
    except Exception:
        return None
