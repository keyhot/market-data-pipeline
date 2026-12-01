"""What the watchdog reads (`stream/watchdog/probes.py`): the `/health` content and
renderer probe, the OBS probe, the renderer-config warnings.

Restructure P4: split out of the old test_stream_watchdog.py.
"""

import json

import pytest
from _watchdog_fakes import CFG, _actions_of

from stream.watchdog.config import WatchdogConfig, WatchdogState
from stream.watchdog.probes import probe_content
from stream.watchdog.tick import tick

# --- KI-024: /health answers 200 during a Postgres outage -----------------

class _FakeResp:
    """Enough of an http response to stand in for urlopen's context manager."""

    def __init__(self, body, status=200):
        self._body, self.status = body, status

    def read(self):
        return json.dumps(self._body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _opener_returning(body, status=200):
    return lambda url, timeout=None: _FakeResp(body, status)


def test_content_probe_fails_when_postgres_is_down_despite_http_200():
    # THE trap. `/health` hardcodes `status: 200` in its body and FastAPI
    # returns HTTP 200 — during the exact 12h outage KI-024 describes. A probe
    # that checked the status code would have passed all the way through it, so
    # the body is the check.
    body = {
        "status": 200,
        "message": "API is healthy",
        "data": {"scheduler": {}, "postgres": {"enabled": True, "connected": False}},
    }
    result = probe_content(CFG, opener=_opener_returning(body))
    assert result["content_ok"] is False
    assert "connected=False" in result["content_detail"]


def test_content_probe_rejects_unmeasured_postgres():
    # connected=None means writes are disabled — for a stream whose world log
    # IS the show, that is not healthy either, and it must not read as healthy
    # just because the key is present.
    body = {"data": {"postgres": {"enabled": False, "connected": None}}}
    assert probe_content(CFG, opener=_opener_returning(body))["content_ok"] is False


def test_content_probe_passes_on_a_genuinely_healthy_stack():
    body = {"data": {"postgres": {"enabled": True, "connected": True}}}
    # KI-046 added a renderer verdict to the same response, but only for a
    # named shard. `CFG` names none, so the probe says nothing about the room —
    # and an API that reports no `renderer` block at all (an older build) is not
    # evidence of a blank one either.
    assert probe_content(CFG, opener=_opener_returning(body)) == {"content_ok": True}


def test_content_probe_reports_unreachable_rather_than_raising():
    def refuse(url, timeout=None):
        raise OSError("[Errno 111] Connection refused")

    result = probe_content(CFG, opener=refuse)
    assert result["content_ok"] is False
    assert "Connection refused" in result["content_detail"]


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload
        self.status = 200
    def read(self):
        import json
        return json.dumps(self._payload).encode()
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return False


def _health(pages, healthy=True):
    return {"data": {"postgres": {"connected": True},
                     "renderer": {"healthy": healthy, "detail": "x", "pages": pages}}}


def test_the_probe_judges_the_named_shard_and_ignores_a_dev_tab():
    config = WatchdogConfig(renderer_host="127.0.0.5:8000")
    payload = _health(
        {"localhost:8000": {"healthy": True, "age_seconds": 1.0, "frozen": False},
         "127.0.0.5:8000": {"healthy": False, "age_seconds": 90.0, "frozen": False}},
        healthy=False,
    )
    probe = probe_content(config, opener=lambda *a, **k: _FakeResponse(payload))
    assert probe["renderer_ok"] is False


def test_a_dead_dev_tab_does_not_condemn_a_live_on_air_page():
    config = WatchdogConfig(renderer_host="127.0.0.5:8000")
    payload = _health(
        {"localhost:8000": {"healthy": False, "age_seconds": 600.0, "frozen": True},
         "127.0.0.5:8000": {"healthy": True, "age_seconds": 2.0, "frozen": False}},
        healthy=False,
    )
    probe = probe_content(config, opener=lambda *a, **k: _FakeResponse(payload))
    assert probe["renderer_ok"] is True


def test_a_shard_that_never_posted_is_a_dead_renderer_not_an_unknown():
    """The literal KI-046 signature. `world.html` registers the heartbeat's
    setInterval *after* PixiJS boots, so a room that failed to initialise never
    posts a first beat and never appears in `pages` at all. Reading the
    fleet-wide `healthy` here (as an earlier draft did) would let a developer
    tab on localhost vouch for a shard that has never drawn a frame — blind to
    exactly the bug this rule exists for."""
    config = WatchdogConfig(renderer_host="127.0.0.4:8000")
    payload = _health({"localhost:8000": {"healthy": True, "age_seconds": 1.0,
                                          "frozen": False}}, healthy=True)
    probe = probe_content(config, opener=lambda *a, **k: _FakeResponse(payload))
    assert probe["renderer_ok"] is False
    assert "127.0.0.4:8000" in probe["renderer_detail"]


def test_with_no_host_configured_the_probe_offers_no_verdict_at_all():
    """`renderer_host=None` is the state every deployment is in until an
    operator names the on-air shard, and in it this rule must record NOTHING.
    That is only true if the probe declines to answer: `/health`'s fleet-wide
    `healthy` is documented as advisory, and anything the probe puts in
    `renderer_ok` is not advisory — `_check_renderer` records on it."""
    config = WatchdogConfig()
    payload = _health({"127.0.0.4:8000": {"healthy": True, "age_seconds": 2.0,
                                          "frozen": False}}, healthy=True)
    probe = probe_content(config, opener=lambda *a, **k: _FakeResponse(payload))
    assert "renderer_ok" not in probe


def test_a_closed_dev_tab_cannot_manufacture_an_outage_on_an_unconfigured_box():
    """The reason the unconfigured path may not speak. `renderer_status` folds
    every page that ever posted a beat with `all()`: a tab opened on
    localhost:8000 that beats once and closes goes stale at 45s and is not
    pruned until 600s, so the fleet verdict reads false for ~9 minutes while
    every on-air shard is fine. Recording that would put a `renderer_blank` row
    in an append-only log on a healthy stream — the KI-038 class of bug, and the
    exact thing WATCHDOG_RENDERER_HOST exists to prevent."""
    config = WatchdogConfig(renderer_failures_before_drop=1)
    payload = _health(
        {"localhost:8000": {"healthy": False, "age_seconds": 300.0, "frozen": False},
         "127.0.0.4:8000": {"healthy": True, "age_seconds": 2.0, "frozen": False}},
        healthy=False,
    )
    probe = probe_content(config, opener=lambda *a, **k: _FakeResponse(payload))
    assert "renderer_ok" not in probe

    state = WatchdogState(streaming=True)
    _s, actions = tick(
        {"reachable": True, "streaming": True, "dropped_ratio": 0.0, **probe},
        state, config, now=100.0,
    )
    assert _actions_of(actions, "record") == []
    assert state.renderer_ok is True and state.renderer_failures == 0


def test_an_unreadable_health_endpoint_returns_no_renderer_verdict_at_all():
    """A content outage is already recorded as one. Reporting it as a renderer
    fault too would double-count the same darkness — and claiming the renderer
    is *fine* would be worse still (see the next test)."""
    def _boom(*a, **k):
        raise OSError("connection refused")

    probe = probe_content(WatchdogConfig(renderer_host="127.0.0.4:8000"), opener=_boom)
    assert probe["content_ok"] is False
    assert "renderer_ok" not in probe


def _scene_spec(name, url):
    """The real `scenes_spec()` shape — the URL lives in `settings`, not at the
    top level. A fake that flattened it passed while the code read the wrong key
    and warned about every healthy deployment."""
    return [{"sources": [{"name": name, "kind": "browser_source",
                          "settings": {"url": url, "shutdown": False}}]}]


@pytest.mark.parametrize("has_spec,shutdown,checks", [
    # P3: renderer_host & renderer_source must agree; moving a shard without
    # updating both judges one page and reloads another healthy source forever.
    pytest.param(
        True, False,
        [
            ("127.0.0.4:8000", "world-room", ()),
            ("127.0.0.9:8000", "world-room", (("127.0.0.4:8000", "127.0.0.9:8000"),)),
        ],
        id="a_shard_the_watchdog_watches_but_never_reloads_is_a_startup_warning",
    ),
    # A source name matching nothing in the scene spec reloads nothing.
    pytest.param(
        True, False, [("127.0.0.4:8000", "room-2", (("room-2",),))],
        id="an_unnamed_source_is_a_warning_too",
    ),
    # Default is verdict-less (safe, silent); an unnoticed off guard is how
    # KI-046 lasted two hours.
    pytest.param(
        False, False, [(None, None, (("WATCHDOG_RENDERER_HOST",),))],
        id="an_unconfigured_watchdog_says_the_guard_is_off",
    ),
    # _BROWSER_DEFAULTS["shutdown"] in stream_scene.py must stay False: True tears
    # the source down off-program, causing false stream_dropped renderer_blank
    # outages spoken on air whenever dwelling away from world-focus.
    pytest.param(
        True, True, [("127.0.0.4:8000", "world-room", (("shutdown",),))],
        id="a_shutdown_source_flips_the_guard_to_a_false_outage",
    ),
])
def test_renderer_config_warnings_cases(has_spec, shutdown, checks):
    from stream.watchdog.probes import renderer_config_warnings

    spec = _scene_spec("world-room", "http://127.0.0.4:8000/world") if has_spec else []
    if shutdown:
        spec[0]["sources"][0]["settings"]["shutdown"] = True
    for host, source, expected in checks:
        kw = {"renderer_host": host, "renderer_source": source} if host else {}
        warnings = renderer_config_warnings(WatchdogConfig(**kw), spec=spec)
        assert isinstance(warnings, list) and len(warnings) == len(expected)
        for warning, needles in zip(warnings, expected):
            assert all(needle in warning for needle in needles)


def test_the_real_scene_spec_still_carries_the_room_where_the_guard_looks():
    """Both sides of the seam again, and this one is not a fake: if the scene
    spec ever stops naming `world-room` as a browser source with a URL, the
    self-heal has nothing to reload and the warning above is the only thing that
    would say so."""
    from stream.watchdog.probes import renderer_config_warnings

    config = WatchdogConfig(renderer_host="127.0.0.4:8000")
    assert renderer_config_warnings(config) == []


def test_the_obs_probe_reports_the_program_scene(monkeypatch):
    from stream.watchdog import probes as stream_watchdog

    status = {"streaming": True, "dropped_ratio": 0.0}
    monkeypatch.setattr(stream_watchdog.stream_ctl, "make_client", lambda: object())
    monkeypatch.setattr(stream_watchdog.stream_ctl, "get_status", lambda c: status)
    monkeypatch.setattr(
        stream_watchdog.stream_ctl, "current_scene", lambda c: "event-focus"
    )
    assert stream_watchdog.probe_obs()["program_scene"] == "event-focus"
