"""What the watchdog reads from the world (restructure P4).

The OBS probe, the `/health` content and renderer probe, the browser-source refresh
press (KI-046) and the renderer-config warnings.
"""

import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from stream.obs import control as stream_ctl
from stream.obs import scene as stream_scene
from stream.watchdog.config import WatchdogConfig

logger = logging.getLogger(__name__)


def probe_obs() -> dict:
    try:
        client = stream_ctl.make_client()
        status = stream_ctl.get_status(client)
    except Exception:
        return {"reachable": False}
    return {
        "reachable": True,
        "streaming": status["streaming"],
        "dropped_ratio": status["dropped_ratio"],
        # KI-021: the counters the reconnect detector reads.
        "total_frames": status.get("total_frames", 0),
        "skipped_frames": status.get("skipped_frames", 0),
        "reconnecting": status.get("reconnecting", False),
        "congestion": status.get("congestion", 0.0),
        # KI-082: the renderer rule only judges a room that is on screen.
        "program_scene": stream_ctl.current_scene(client),
    }


def probe_content(config: WatchdogConfig, opener=None) -> dict:
    """KI-024: can the pages on screen actually reach their data?

    **`/health` answers HTTP 200 during a Postgres outage** — `status: 200` is
    hardcoded in the response body and the endpoint's job is to report, not to
    fail. A probe that checked the status code would pass for exactly the
    failure class this exists to catch, so the *body* is the check:
    `data.postgres.connected` must be `True`. `None` there means writes are
    disabled, which for a stream whose world log is the show is not healthy
    either.

    KI-046: the same response also answers for the renderer, so that verdict is
    read here rather than in a second request. The failure paths below carry no
    renderer key on purpose — a probe that could not read the endpoint has no
    opinion about the room, and saying either "fine" or "blank" would be an
    invention. `_check_renderer` treats a missing key as "no verdict". An
    unconfigured `renderer_host` returns no key for the same reason: the only
    thing left to read there is the advisory fleet verdict, and this function's
    output is not advisory.
    """
    opener = opener or urllib.request.urlopen
    try:
        with opener(
            config.content_health_url, timeout=config.content_timeout_seconds
        ) as resp:
            status = getattr(resp, "status", 200)
            if status != 200:
                return {"content_ok": False, "content_detail": f"http {status}"}
            body = json.loads(resp.read().decode())
    except Exception as exc:
        return {"content_ok": False, "content_detail": f"{type(exc).__name__}: {exc}"}
    postgres = ((body.get("data") or {}).get("postgres") or {})
    if postgres.get("connected") is not True:
        return {
            "content_ok": False,
            "content_detail": f"postgres connected={postgres.get('connected')!r}",
        }

    renderer = ((body.get("data") or {}).get("renderer") or {})
    if not config.renderer_host:
        # No shard named, no opinion — a rule, not a shortcut. `/health`'s own
        # `healthy` folds every page that ever posted a beat with `all()`, so a
        # tab opened on localhost:8000 and closed goes stale at 45s and lingers
        # until the 600s prune, dragging the fleet verdict false for ~9 minutes
        # while every on-air shard is fine. Nothing this function returns is
        # advisory — `_check_renderer` RECORDS on it, into an append-only log
        # (the KI-038 class). So the unconfigured default says nothing at all
        # rather than something it cannot stand behind.
        return {"content_ok": True}

    # One host, named by config: a developer tab on localhost must never cover
    # for a dead on-air source, and a closed tab must never condemn a live one.
    page = (renderer.get("pages") or {}).get(config.renderer_host)
    if page is None:
        # Absent is the literal KI-046 signature, not an unknown: the page
        # registers its heartbeat *after* its renderer boots (either room), so
        # one that never rendered never posts a first beat and never appears
        # in `pages`.
        # Reading the fleet verdict here would let any other page vouch for a
        # shard that has never drawn a frame — blind to the whole bug. The
        # debounce carries the restart case: a beat arrives within 15s of the
        # page loading, well inside the ~90s the rule waits.
        renderer_ok = False
        detail = f"no beat from {config.renderer_host}"
    else:
        renderer_ok = bool(page.get("healthy"))
        detail = f"age {page.get('age_seconds')}s frozen={page.get('frozen')}"

    result = {"content_ok": True, "renderer_ok": renderer_ok}
    if not renderer_ok:
        result["renderer_detail"] = detail
    return result


def refresh_source(name: str, client=None) -> bool:
    """Press one browser source's refresh button. Returns whether it happened.

    Same contract as `relaunch_obs`: the caller needs the outcome, not an
    exception, because the outcome feeds back into state (KI-046 — the latch
    that makes this one attempt per outage may only be spent by an attempt that
    landed).
    """
    try:
        stream_ctl.refresh_browser_source(client or stream_ctl.make_client(), name)
    except Exception:
        logger.exception("Browser source refresh failed", extra={"source": name})
        return False
    logger.warning(
        "Browser source refreshed after a blank renderer (KI-046)",
        extra={"source": name},
    )
    return True


def renderer_config_warnings(
    config: WatchdogConfig, spec: list[dict] | None = None
) -> list[str]:
    """KI-046: do the two halves of the guard's configuration agree? Pure.

    `renderer_host` decides whose pulse is judged; `renderer_source` decides
    which OBS source is reloaded. Nothing but a comment in stream_scene.py ties
    them, so an operator who moves the room to another shard and updates only
    the env var gets a watchdog that judges one page and reloads another —
    reloading a healthy source once per outage, forever. Said out loud at
    startup rather than mis-handled silently, which is what P3 does for a
    watchlist disagreement.

    A third thing has to agree too: `_BROWSER_DEFAULTS["shutdown"]` in
    stream_scene.py must stay False. OBS tears a `shutdown: True` source down
    whenever its scene is off program, so the page would reload — and miss its
    heartbeats — on every switch back, and its SSE state would be rebuilt from
    nothing each time. (`shutdown: False` does NOT keep an off-program page
    drawing: OBS pauses it either way. That is KI-082, and why the rule judges
    the room only while `renderer_scenes` is on program.)
    """
    if not config.renderer_host:
        return [
            "KI-046 renderer guard is OFF: WATCHDOG_RENDERER_HOST is unset, so a "
            "blank room records nothing. Set it to the shard `"
            f"{config.renderer_source}` loads from (stream/obs/scene.py)."
        ]

    entries = [
        source.get("settings") or {}
        for scene in (spec if spec is not None else stream_scene.scenes_spec())
        for source in (scene.get("sources") or [])
        if source.get("name") == config.renderer_source
    ]
    entries = [settings for settings in entries if settings.get("url")]
    if not entries:
        return [
            f"KI-046: renderer_source `{config.renderer_source}` is not a browser "
            "source in the scene spec, so the self-heal would reload nothing."
        ]

    expected = urllib.parse.urlsplit(entries[0]["url"]).netloc
    if expected != config.renderer_host:
        return [
            f"KI-046: WATCHDOG_RENDERER_HOST is {config.renderer_host} but "
            f"`{config.renderer_source}` is loaded from {expected} — the watchdog "
            "would judge one page and reload another."
        ]

    if entries[0].get("shutdown") is not False:
        return [
            f"KI-046: `{config.renderer_source}`'s `shutdown` is not False — OBS "
            "tears the source down whenever its scene is off program, so every "
            "dwell away from world-focus would read as a dead renderer and the "
            "self-heal would fire on a perfectly healthy stream."
        ]
    return []
