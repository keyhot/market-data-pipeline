"""Carrying out what `tick` decided (`stream/watchdog/actions.py`).

Restructure P4: split out of the old test_stream_watchdog.py.
"""

import logging

from _watchdog_fakes import _actions_of, _blank_probe

from stream.watchdog.config import WatchdogConfig, WatchdogState
from stream.watchdog.tick import tick


def test_execute_actions_actually_dispatches_a_refresh(monkeypatch):
    """The seam `tick` cannot see. An action kind `execute_actions` does not
    know falls straight through its if/elif chain and does nothing, silently —
    a self-heal that only exists in the decision is not a self-heal."""
    from stream.watchdog import actions as wd

    pressed = []
    monkeypatch.setattr(wd.stream_ctl, "make_client", lambda *a, **k: "client")
    monkeypatch.setattr(
        wd.stream_ctl, "refresh_browser_source",
        lambda client, name: pressed.append((client, name)),
    )
    wd.execute_actions([("refresh_source", "world-room")], WatchdogConfig())
    assert pressed == [("client", "world-room")]


def test_a_refresh_that_never_happened_does_not_burn_the_one_attempt(monkeypatch):
    """The latch is spent by a refresh that HAPPENED. `execute_actions` swallows
    the exception a transient obs-websocket error raises, so without this the
    press that never occurred would still disarm the self-heal — and nothing
    would re-arm it, because only a recovery does, and the recovery is what the
    press was for. One flaky call would cost the whole outage its cheap fix."""
    from stream.watchdog import actions as wd

    def boom(*a, **k):
        raise OSError("obs-websocket went away")

    monkeypatch.setattr(wd.stream_ctl, "make_client", lambda *a, **k: "client")
    monkeypatch.setattr(wd.stream_ctl, "refresh_browser_source", boom)
    state = WatchdogState(streaming=True, renderer_ok=False, renderer_refreshed_at=10.0)
    wd.execute_actions([("refresh_source", "world-room")], WatchdogConfig(), state)
    assert state.renderer_refreshed_at is None


def test_the_next_tick_retries_a_refresh_that_failed(monkeypatch):
    """End to end: decide, fail, retry once — and still only once at a time.

    `record_stream_event` is stubbed with a spy. Unstubbed, the real `record`
    action reached the suite's DB refusal, which `stream/obs/events.py`
    swallows (the cooldown check fails open, the append is spooled), so a drop
    recorded a second time by the retry left no trace the test could see."""
    from stream.watchdog import actions as wd

    attempts = []
    recorded = []

    def flaky(client, name):
        attempts.append(name)
        if len(attempts) == 1:
            raise OSError("obs-websocket went away")

    monkeypatch.setattr(wd.stream_ctl, "make_client", lambda *a, **k: "client")
    monkeypatch.setattr(wd.stream_ctl, "refresh_browser_source", flaky)
    monkeypatch.setattr(
        wd, "record_stream_event", lambda kind, payload: recorded.append(kind)
    )

    config = WatchdogConfig(renderer_failures_before_drop=1)
    state = WatchdogState(streaming=True)
    _s, actions = tick(_blank_probe(), state, config, now=10.0)
    wd.execute_actions(actions, config, state)
    assert attempts == ["world-room"]
    assert recorded == ["stream_dropped"]

    _s, retry = tick(_blank_probe(), state, config, now=40.0)
    assert ("refresh_source", "world-room") in retry
    # ... and the drop is not recorded a second time by the retry.
    assert _actions_of(retry, "record") == []
    wd.execute_actions(retry, config, state)
    assert attempts == ["world-room", "world-room"]
    assert recorded == ["stream_dropped"], (
        "the drop was recorded again by the retry"
    )

    _s, third = tick(_blank_probe(), state, config, now=70.0)
    assert ("refresh_source", "world-room") not in third
    wd.execute_actions(third, config, state)
    assert attempts == ["world-room", "world-room"]
    assert recorded == ["stream_dropped"]


def test_end_to_end_a_permanently_failing_press_stops_hammering(
    monkeypatch, caplog
):
    """The shape the review actually found, through the real dispatch seam:
    a press that ALWAYS throws must stop being attempted rather than
    building a new websocket client and logging an exception every 30s for
    the whole outage.

    Counted at every step the hammering has: the offers `tick` makes, the
    presses, the clients built and the failures logged. `record_stream_event`
    is stubbed with a spy; unstubbed, the real `record` action reached the
    suite's DB refusal, which `stream/obs/events.py` swallows, and the
    outage's record went unseen."""
    from stream.watchdog import actions as wd
    from stream.watchdog import probes

    attempts = []
    clients = []
    recorded = []

    def always_fails(client, name):
        attempts.append(name)
        raise OSError("obs-websocket went away")

    def make_client(*a, **k):
        clients.append(1)
        return "client"

    monkeypatch.setattr(wd.stream_ctl, "make_client", make_client)
    monkeypatch.setattr(wd.stream_ctl, "refresh_browser_source", always_fails)
    monkeypatch.setattr(
        wd, "record_stream_event", lambda kind, payload: recorded.append(kind)
    )

    config = WatchdogConfig(
        renderer_failures_before_drop=1, max_renderer_refresh_attempts=2
    )
    state = WatchdogState(streaming=True)

    offered = []
    with caplog.at_level(logging.ERROR, logger=probes.logger.name):
        for now in (10.0, 40.0, 70.0, 100.0, 130.0):
            _s, actions = tick(_blank_probe(), state, config, now=now)
            offered.append(("refresh_source", "world-room") in actions)
            wd.execute_actions(actions, config, state)

    assert offered == [True, True, False, False, False], (
        "the press kept being offered past max_renderer_refresh_attempts"
    )
    assert len(attempts) == 2, (
        "the press kept being retried past max_renderer_refresh_attempts"
    )
    assert len(clients) == 2, "a websocket client was built for a press never made"
    failures = [
        r for r in caplog.records if r.getMessage() == "Browser source refresh failed"
    ]
    assert len(failures) == 2
    # Capped is not silent: the outage itself is still recorded, once.
    assert recorded == ["stream_dropped"]
