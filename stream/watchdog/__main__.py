"""`python -m stream.watchdog`: the watchdog's runner loop (restructure P4).

`main` is defined here (design 4.3) and re-exported lazily by the package, so the
package attribute `stream.watchdog.main` is the one function that `python -m
stream.watchdog` and the P3 shim `scripts/stream_watchdog.py` both call. Importing
this module runs nothing.
"""

import logging
import os
import time

from config.logging import init_logging
from stream.watchdog.actions import _program_scene, execute_actions
from stream.watchdog.config import WatchdogConfig, seed_state
from stream.watchdog.probes import (
    probe_content,
    probe_obs,
    renderer_config_warnings,
)
from stream.watchdog.tick import tick

logger = logging.getLogger(__name__)


def main() -> None:
    init_logging()
    # KI-046: which shard is on air is deployment configuration, not a
    # constant — `world-room` is on 127.0.0.4:8000 today (stream/obs/scene.py).
    # Unset means "judge nothing new", the behaviour every deployment has now.
    config = WatchdogConfig(
        renderer_host=os.environ.get("WATCHDOG_RENDERER_HOST") or None
    )
    # Look before assuming (KI-038): one probe seeds the state, so a restart
    # into a stream that never stopped announces nothing.
    state = seed_state(probe_obs(), program_scene=_program_scene())
    logger.info(
        "Stream watchdog started",
        extra={
            "poll_seconds": config.poll_seconds,
            "streaming": state.streaming,
            "renderer_host": config.renderer_host,
        },
    )
    for warning in renderer_config_warnings(config):
        logger.warning(warning)
    while True:
        probe = probe_obs()
        # Only when OBS is up and pushing: during an OBS outage the stream is
        # already correctly counted as down, and a second overlapping outage
        # (plus the `stream_started` that closes it on recovery) would muddy
        # the fold rather than sharpen it.
        if probe.get("reachable") and probe.get("streaming"):
            probe.update(probe_content(config))
        state, actions = tick(probe, state, config, now=time.time())
        followups = execute_actions(actions, config, state)
        if followups:
            execute_actions(followups, config, state)
        time.sleep(config.poll_seconds)


if __name__ == "__main__":
    import stream.watchdog as _package

    _package.main()
