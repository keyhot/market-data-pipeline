"""T32: the room's time of day, on fixed hours in a configurable zone."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from world.daylight import BLEND, PHASES, STARTS, daylight_for, mix_at
from world.weather import weather_for

DAY = datetime(2026, 3, 20, tzinfo=timezone.utc)


def at(hour: float, **more) -> dict:
    return daylight_for(DAY + timedelta(hours=hour), **more)


@pytest.fixture(autouse=True)
def _no_clock_settings(monkeypatch):
    monkeypatch.delenv("WORLD_TIMEZONE", raising=False)
    monkeypatch.delenv("WORLD_TIME_OVERRIDE", raising=False)


@pytest.mark.parametrize("hour, phase", [
    (0, "night"), (3, "night"), (7, "dawn"), (12, "day"), (17, "day"),
    (19.5, "dusk"), (22, "night"), (23.98, "night")])
def test_the_middle_of_a_phase_is_that_phase_and_nothing_else(hour, phase):
    told = at(hour)
    assert told["phase"] == phase
    assert told["mix"] == {name: float(name == phase) for name in PHASES}


def test_a_day_runs_through_the_phases_in_order():
    seen = []
    for minute in range(1440):
        phase = at(minute / 60)["phase"]
        if not seen or seen[-1] != phase:
            seen.append(phase)
    assert seen == ["night", "dawn", "day", "dusk", "night"]


def test_the_shares_add_up_and_never_jump_midnight_included():
    last = at(-1 / 60)["mix"]
    for minute in range(1441):
        mix = at(minute / 60)["mix"]
        assert set(mix) == set(PHASES)
        assert sum(mix.values()) == pytest.approx(1, abs=1e-9)
        assert all(0 <= share <= 1 for share in mix.values())
        assert sum(share > 0 for share in mix.values()) <= 2
        # A blend of an hour: no minute may take more than a fortieth of it.
        assert max(abs(mix[name] - last[name]) for name in PHASES) <= 0.026
        last = mix


def test_half_way_through_a_blend_is_the_full_hour():
    before = "night"
    for name, start in STARTS:
        assert mix_at(start)[name] == mix_at(start)[before] == 0.5
        assert mix_at(start - BLEND / 2)[before] == 1
        assert mix_at(start + BLEND / 2)[name] == 1
        before = name


def test_every_day_of_the_year_has_the_same_hours():
    """The sun's own hours would say where the stream comes from."""
    summer = datetime(2026, 6, 21, 7, 10, tzinfo=timezone.utc)
    winter = datetime(2026, 12, 21, 7, 10, tzinfo=timezone.utc)
    assert daylight_for(summer) == daylight_for(winter)


def test_the_clock_is_utc_unless_a_zone_is_set(monkeypatch):
    assert at(12)["hour"] == 12
    monkeypatch.setenv("WORLD_TIMEZONE", "Asia/Tokyo")
    assert (at(12)["hour"], at(12)["phase"]) == (21, "night")
    assert at(12, zone="UTC")["hour"] == 12


@pytest.mark.parametrize("bad", ["Not/AZone", "", "  ", "../../etc/passwd", "utc"])
def test_a_bad_zone_means_utc_and_is_never_an_error(monkeypatch, bad):
    monkeypatch.setenv("WORLD_TIMEZONE", bad)
    assert at(12) == at(12, zone="UTC")


def test_what_is_served_names_no_place(monkeypatch):
    monkeypatch.setenv("WORLD_TIMEZONE", "Asia/Tokyo")
    told = at(12)
    assert set(told) == {"hour", "phase", "mix", "overridden"}
    assert "Tokyo" not in json.dumps(told) and "+09" not in json.dumps(told)


def test_override_wins_and_a_time_without_a_zone_is_the_rooms_own(monkeypatch):
    assert at(0, override="2026-06-21T12:00:00")["phase"] == "day"
    assert at(0, override="2026-06-21T12:00:00")["overridden"] is True
    assert at(0)["overridden"] is False
    assert at(0, override="garbage") == at(0)
    monkeypatch.setenv("WORLD_TIMEZONE", "Asia/Tokyo")
    assert at(0, override="2026-06-21T12:00:00")["hour"] == 12
    monkeypatch.setenv("WORLD_TIME_OVERRIDE", "2026-12-21T03:00:00")
    assert at(12)["hour"] == 3


def test_a_refresh_within_the_same_minute_reads_the_same_sky():
    a = datetime(2026, 5, 5, 5, 45, 3, 10, tzinfo=timezone.utc)
    b = datetime(2026, 5, 5, 5, 45, 58, 900000, tzinfo=timezone.utc)
    assert daylight_for(a) == daylight_for(b)


def test_a_bad_setting_is_said_once_and_not_on_every_request(monkeypatch, caplog):
    """`/world/state` reads both on every call, and the weather reads the zone again."""
    monkeypatch.setenv("WORLD_TIMEZONE", "Not/OnceOnly")
    monkeypatch.setenv("WORLD_TIME_OVERRIDE", "not a time, once")
    now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
    for _ in range(3):
        daylight_for(now)
        weather_for({"recent": [], "symbols": {}}, now)
    said = [r.getMessage() for r in caplog.records]
    assert len([m for m in said if "WORLD_TIMEZONE" in m]) == 1
    assert len([m for m in said if "WORLD_TIME_OVERRIDE" in m]) == 1
    monkeypatch.setenv("WORLD_TIMEZONE", "Another/BadOne")     # another mistake is news
    daylight_for(now)
    assert len([r for r in caplog.records if "WORLD_TIMEZONE" in r.getMessage()]) == 2
