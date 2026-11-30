"""Finding, clearing and launching OBS (`stream/watchdog/obs_process.py`).

Restructure P4: split out of the old test_stream_watchdog.py.
"""

import itertools
import logging
import signal
import tempfile

import pytest

from stream.watchdog.config import WatchdogConfig
from stream.watchdog.obs_process import (
    DISPLAY_VARS,
    _launch_obs,
    clear_wedged_obs,
    desktop_env,
    live_obs_pids,
    parse_manager_environment,
    relaunch_obs,
)


@pytest.mark.parametrize("verify_s,make_answers,expected", [
    # The whole bug: Popen returning is not evidence OBS started.
    pytest.param(
        3, lambda: itertools.repeat({"reachable": False}), False,
        id="relaunch_reports_failure_when_obs_never_answers",
    ),
    pytest.param(
        10, lambda: iter([{"reachable": False}, {"reachable": True}]), True,
        id="relaunch_reports_success_once_obs_answers",
    ),
])
def test_relaunch_obs_verification(verify_s, make_answers, expected):
    launched, it = [], make_answers()
    ok = relaunch_obs(
        WatchdogConfig(relaunch_verify_seconds=verify_s, relaunch_poll_seconds=1),
        launch=launched.append, probe=lambda: next(it),
        sleep=lambda _s: None, clear=lambda config, **kw: 0,
    )
    assert ok is expected
    assert launched, "it should still have attempted the launch"


def test_relaunch_clears_a_wedged_obs_before_launching():
    """A previous OBS that is running but not answering makes every relaunch a
    no-op — OBS refuses to start a second instance. Clearing has to happen
    before the launch, not after."""
    order = []
    relaunch_obs(
        WatchdogConfig(relaunch_verify_seconds=1, relaunch_poll_seconds=1),
        launch=lambda cmd: order.append("launch"),
        probe=lambda: {"reachable": True},
        sleep=lambda _s: None,
        clear=lambda config, **kw: order.append("clear") or 1,
    )
    assert order[:2] == ["clear", "launch"]


def test_clear_wedged_obs_terminates_only_what_is_there():
    killed = []
    assert clear_wedged_obs(
        WatchdogConfig(), list_procs=lambda: [], kill=_recorder(killed)
    ) == 0
    assert killed == []
    # gone after the first poll
    procs = iter([[(4242, "Sl"), (4243, "Sl")], []])
    assert clear_wedged_obs(
        WatchdogConfig(),
        list_procs=lambda: next(procs, []),
        kill=_recorder(killed),
        sleep=lambda _s: None,
    ) == 2
    assert [pid for pid, _sig in killed] == [4242, 4243]


# --- KI-017: the relaunched OBS inherits an environment with no display ---

@pytest.mark.parametrize("base,session", [
    # KI-017: user service starts before WAYLAND_DISPLAY/DISPLAY/XAUTHORITY are
    # exported, so Popen gave OBS no display (Qt failed, 266 silent attempts).
    pytest.param(
        {"HOME": "/home/keyhot", "XDG_RUNTIME_DIR": "/run/user/1000"},
        {
            "WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0",
            "XAUTHORITY": "/run/user/1000/.mutter-Xwaylandauth.XZXKT3",
        },
        id="desktop_env_supplies_the_session_display",
    ),
    pytest.param(
        {"DISPLAY": ":0", "HOME": "/home/keyhot"}, {},
        id="desktop_env_keeps_inherited_values_when_the_session_is_silent",
    ),
])
def test_desktop_env_merges_session_display(base, session):
    env = desktop_env(base, session)
    assert env["DISPLAY"] == ":0"
    assert env["HOME"] == "/home/keyhot", "must not drop the inherited env"
    for key, val in session.items():
        assert env[key] == val


def test_manager_environment_unquotes_shell_quoted_values():
    """`systemctl --user show-environment` shell-quotes values that need it —
    this machine really does report `QT_IM_MODULES=$'wayland;ibus'`. A naive
    split hands OBS a literally-quoted value."""
    parsed = parse_manager_environment(
        "WAYLAND_DISPLAY=wayland-0\n"
        "QT_IM_MODULES=$'wayland;ibus'\n"
        "XAUTHORITY='/run/user/1000/.mutter Xwaylandauth'\n"
        "DISPLAY=:0\n"
    )
    assert parsed["WAYLAND_DISPLAY"] == "wayland-0"
    assert parsed["QT_IM_MODULES"] == "wayland;ibus"
    assert parsed["XAUTHORITY"] == "/run/user/1000/.mutter Xwaylandauth"
    assert parsed["DISPLAY"] == ":0"


def test_launch_passes_a_display_env_to_the_process():
    """The seam that was never exercised: the whole suite passed while the real
    launcher handed OBS an environment it could not start in."""
    calls = {}

    def fake_popen(command, **kwargs):
        calls["command"] = command
        calls["env"] = kwargs.get("env")
        return object()

    _launch_obs(
        ["obs", "--startstreaming"],
        popen=fake_popen,
        read_manager_env=lambda: {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"},
    )
    assert calls["command"] == ["obs", "--startstreaming"]
    assert calls["env"] is not None, "must not inherit the watchdog's env blindly"
    assert calls["env"]["WAYLAND_DISPLAY"] == "wayland-0"


def test_display_vars_cover_what_qt_needs():
    for name in ("WAYLAND_DISPLAY", "DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR"):
        assert name in DISPLAY_VARS


class _DeadProcess:
    """A launched OBS that exited immediately — KI-017's actual signature."""

    def poll(self):
        return 1

    def stderr_tail(self, limit=800):
        return 'qt.qpa.xcb: could not connect to display'


def test_relaunch_fails_fast_and_reports_why_when_obs_exits_immediately(caplog):
    """Waiting the full verify window for a process that is already dead turned
    a diagnosable crash into a blind 'did not come up' — for 12 hours."""
    slept = []
    with caplog.at_level(logging.ERROR):
        ok = relaunch_obs(
            WatchdogConfig(relaunch_verify_seconds=25, relaunch_poll_seconds=1),
            launch=lambda cmd: _DeadProcess(),
            probe=lambda: {"reachable": False},
            sleep=slept.append,
            clear=lambda config, **kw: 0,
        )
    assert ok is False
    assert len(slept) < 5, "must not wait out the window on a dead process"
    assert "could not connect to display" in caplog.text, (
        "OBS's own error is the diagnosis — it must reach the journal"
    )


def test_live_obs_pids_skips_zombies():
    """A zombie still matches `pgrep -x obs`, so the watchdog kept logging
    'Clearing unresponsive OBS' at a corpse that no signal can clear."""
    assert live_obs_pids([(844453, "Z"), (850210, "Sl")]) == [850210]
    assert live_obs_pids([(844453, "Z+")]) == []


def test_clear_wedged_obs_does_not_signal_a_zombie():
    killed = []
    procs = iter([[(844453, "Z"), (850210, "Sl")], [(844453, "Z")]])
    cleared = clear_wedged_obs(
        WatchdogConfig(),
        list_procs=lambda: next(procs, []),
        kill=_recorder(killed),
        sleep=lambda _s: None,
    )
    assert [pid for pid, _sig in killed] == [850210]
    assert cleared == 1


# --- KI-017: launching into a still-shutting-down OBS stalls on a modal ---


def _recorder(sink):
    return lambda pid, sig: sink.append((pid, sig))


def test_clear_waits_for_the_old_obs_to_actually_exit():
    """OBS's single-instance check is a MODAL DIALOG ('OBS is already
    running… Launch Anyway / Cancel'), not an instant exit. SIGTERM then
    launching immediately races the old instance's shutdown, and the new one
    stops dead waiting for a human — on an unattended 24/7 stream, forever."""
    killed, slept = [], []
    # alive, alive, then finally gone
    procs = iter([[(4242, "Sl")], [(4242, "Sl")], [(4242, "Sl")], []])
    cleared = clear_wedged_obs(
        WatchdogConfig(obs_terminate_grace_seconds=10, obs_terminate_poll_seconds=1),
        list_procs=lambda: next(procs, []),
        kill=_recorder(killed),
        sleep=slept.append,
    )
    assert cleared == 1
    assert slept, "must poll until the process is really gone"
    assert [sig for _pid, sig in killed] == [signal.SIGTERM]


def test_launch_clears_the_crash_sentinel_first(tmp_path):
    """OBS writes `.sentinel` at startup and removes it on a CLEAN exit. Left
    behind, the next launch shows a modal 'OBS Studio Crash Detected — Run in
    Safe Mode?' and waits for a human. Safe Mode disables WebSockets, so even
    the wrong answer removes the control plane entirely.

    Every unclean exit leaves it: the SIGKILL escalation above, a host reboot,
    and the soak's deliberate kill-OBS recovery drill. Without this the
    watchdog can never bring OBS back from the exact failure it exists for."""
    sentinel = tmp_path / ".sentinel"
    sentinel.mkdir()
    (sentinel / "run_ec84d699-2c48-4c0a-bfdd-9b35f467d3fb").write_text("")
    (sentinel / "run_867edf19-0d00-4085-924c-b9bcf70642b9").write_text("")
    order = []

    def fake_popen(command, **kwargs):
        order.append("launch")
        return object()

    _launch_obs(
        ["obs"],
        popen=fake_popen,
        read_manager_env=lambda: {"WAYLAND_DISPLAY": "wayland-0"},
        sentinel_path=str(sentinel),
    )
    assert list(sentinel.glob("run_*")) == [], (
        "stale run markers are what trigger the crash prompt"
    )
    assert sentinel.is_dir(), "OBS owns the directory — only its markers go"
    assert order == ["launch"]


def test_launch_leaves_unknown_files_in_the_sentinel_dir_alone(tmp_path):
    """Only OBS's own run markers are ours to remove."""
    sentinel = tmp_path / ".sentinel"
    sentinel.mkdir()
    (sentinel / "run_abc").write_text("")
    (sentinel / "something-else").write_text("keep me")
    _launch_obs(
        ["obs"],
        popen=lambda command, **kw: object(),
        read_manager_env=lambda: {"WAYLAND_DISPLAY": "wayland-0"},
        sentinel_path=str(sentinel),
    )
    assert (sentinel / "something-else").exists()


def test_launch_clears_a_plain_file_sentinel(tmp_path):
    """Older OBS layouts use a single file rather than a directory."""
    sentinel = tmp_path / ".sentinel"
    sentinel.write_text("")
    _launch_obs(
        ["obs"],
        popen=lambda command, **kw: object(),
        read_manager_env=lambda: {"WAYLAND_DISPLAY": "wayland-0"},
        sentinel_path=str(sentinel),
    )
    assert not sentinel.exists()


def test_launch_survives_a_missing_sentinel(monkeypatch, tmp_path, caplog):
    """A clean previous exit leaves no sentinel — that is the normal case, and
    OBS must still be launched. Surviving the missing file is not the property:
    a launcher that gave up when there was nothing to clear would "survive" it
    too, so this asserts the launch happened. It also asserts the clear was
    attempted (a launcher that skipped the call reads green) and that the
    missing file took the quiet path: `clear_crash_sentinel` returns False
    both there and when it hits a real error, so only the absence of a
    warning (the real error logs "Could not clear...") tells them apart."""
    from stream.watchdog import obs_process as wd

    # _launch_obs keeps OBS's stderr in a temp file; keep it out of /tmp.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    absent = tmp_path / "absent"
    process = object()
    popen_calls = []

    def fake_popen(command, **kwargs):
        popen_calls.append(command)
        return process

    # `_launch_obs` looks the function up in the module at call time, so wrap
    # the real one there and record what it was asked and what it answered.
    clear_calls = []
    real_clear = wd.clear_crash_sentinel

    def spy_clear(path):
        result = real_clear(path)
        clear_calls.append((path, result))
        return result

    monkeypatch.setattr(wd, "clear_crash_sentinel", spy_clear)

    with caplog.at_level(logging.WARNING, logger=wd.logger.name):
        launched = _launch_obs(
            ["obs", "--startstreaming"],
            popen=fake_popen,
            read_manager_env=lambda: {"WAYLAND_DISPLAY": "wayland-0"},
            sentinel_path=str(absent),
        )
    assert popen_calls == [["obs", "--startstreaming"]], (
        "OBS is launched once, with the command, though there was no sentinel"
    )
    assert launched.process is process, "the caller gets a handle on that process"
    assert clear_calls == [(str(absent), False)], (
        "the launch asked for the missing sentinel to be cleared, once, and "
        "was told there was nothing to clear"
    )
    warned = [r.getMessage() for r in caplog.records if r.name == wd.logger.name]
    assert warned == [], (
        f"a missing sentinel is the normal case, not an error to warn about: {warned}"
    )


def test_obs_command_suppresses_startup_dialogs():
    """Any modal on the startup path is a permanent stall for an unattended
    stream, not a slow start."""
    assert "--disable-missing-files-check" in WatchdogConfig().obs_command
    assert "--safe-mode" not in WatchdogConfig().obs_command, (
        "safe mode disables the websocket the whole control plane needs"
    )


def test_clear_escalates_to_sigkill_when_obs_ignores_sigterm():
    """A wedged OBS is exactly the case this function exists for, and a wedged
    process is the one most likely to ignore SIGTERM. Without escalation the
    launch proceeds into the modal dialog anyway."""
    killed = []
    cleared = clear_wedged_obs(
        WatchdogConfig(obs_terminate_grace_seconds=3, obs_terminate_poll_seconds=1),
        list_procs=lambda: [(4242, "Sl")],  # never dies
        kill=_recorder(killed),
        sleep=lambda _s: None,
    )
    assert cleared == 1
    assert (4242, signal.SIGKILL) in killed, "SIGKILL cannot be ignored"
