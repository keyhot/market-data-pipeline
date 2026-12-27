"""Every documented setting of the room reaches the api container (Sprint 24 T25, I1).

The api service has no `env_file`, so a name that is missing from its `environment` is
silently without effect: the owner switches something off in `.env` and it stays on."""

import re
from pathlib import Path

import pytest
import yaml

from ingestion import fear_greed
from world.daylight import daylight_for

ROOT = Path(__file__).resolve().parents[2]
NAMES = ("WORLD_RENDERER", "WORLD_CLOSEUPS", "WORLD_TIMEZONE", "WORLD_TIME_OVERRIDE",
         "FEAR_GREED_ENABLED")


def _passed_on() -> dict:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    return compose["services"]["api"]["environment"]


def test_the_list_here_is_the_documented_one():
    documented = set(re.findall(r"^((?:WORLD|FEAR)_\w+)=",
                                (ROOT / ".env.example").read_text(), re.M))
    assert documented == set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_the_api_service_passes_the_setting_on(name):
    assert re.fullmatch(rf"\$\{{{name}:-[^}}]*\}}", _passed_on()[name])


def test_what_compose_sends_for_an_unset_name_is_the_documented_default(monkeypatch):
    for name in ("WORLD_TIME_OVERRIDE", "FEAR_GREED_ENABLED"):
        monkeypatch.setenv(name, re.search(r":-(.*)\}", _passed_on()[name]).group(1))
    assert fear_greed.enabled()
    from datetime import datetime, timezone
    assert not daylight_for(datetime.now(timezone.utc))["overridden"]
