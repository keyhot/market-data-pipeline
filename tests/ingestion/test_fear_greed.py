"""T35: the Fear & Greed fetcher. A fake fetch stands in for the site, so no test
touches the network, and none waits on a clock it does not own."""

import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

import ingestion.fear_greed as fg
from ingestion.fear_greed import FearGreedCache, parse

NOW = datetime.now(timezone.utc)
STAMP = str(int((NOW - timedelta(hours=3)).timestamp()))


def _reply(value="29", word="Fear", stamp=STAMP, error=None, extra=None):
    row = {"value": value, "value_classification": word, "timestamp": stamp,
           "time_until_update": "40000"}
    row.update(extra or {})
    return json.dumps({"name": "Fear and Greed Index", "data": [row],
                       "metadata": {"error": error}})


def test_a_real_shaped_reply_parses():
    got = parse(_reply())
    assert got["number"] == 29 and got["classification"] == "Fear"
    assert got["as_of"] == datetime.fromtimestamp(int(STAMP), tz=timezone.utc)


@pytest.mark.parametrize("body", [
    _reply(error="rate limited"), _reply(value="101"), _reply(value="-3"),
    _reply(value="abc"), _reply(value="29.5"), _reply(value=None),
    _reply(word="<b>Fear</b>"), _reply(word=""), _reply(word="A" * 30),
    _reply(stamp="soon"), _reply(stamp=None),
    _reply(stamp=str(int((NOW + timedelta(days=2)).timestamp()))),
    "", "not json", "null", "[]", "{}", '{"data": []}', '{"data": "x"}',
    '{"data": [5]}', '{"data": [{"value": "5"}]}', b"\xff\xfe", None, 12,
])
def test_a_malformed_reply_is_none_never_a_guess(body):
    assert parse(body) is None


def _two(value="58", hours=24, **kw):
    """Today's row and the one before it, `hours` earlier."""
    before = str(int(STAMP) - hours * 3600)
    rows = [json.loads(_reply())["data"][0],
            json.loads(_reply(value=value, stamp=before, **kw))["data"][0]]
    return json.dumps({"data": rows, "metadata": {"error": None}})


def test_yesterday_comes_along_only_when_it_really_is_yesterday():
    assert parse(_two())["before"] == 58
    assert parse(_reply())["before"] is None
    for body in (_two(value="x"), _two(value="101"), _two(hours=48), _two(hours=0),
                 _two(word="<b>")):
        got = parse(body)
        assert got["number"] == 29 and got["before"] is None


def test_the_sites_word_is_kept_as_sent():
    for word in ("Extreme Fear", "Fear", "Neutral", "Greed", "Extreme Greed"):
        assert parse(_reply(word=word))["classification"] == word


class _Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


def _wait(cond, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


def test_the_first_read_returns_at_once_and_the_reading_arrives_in_the_background():
    gate, calls = threading.Event(), []

    def fetch():
        calls.append(1)
        gate.wait(5)
        return _reply()

    cache = FearGreedCache(fetch, _Clock())
    start = time.perf_counter()
    assert cache.get() is None and cache.get() is None
    assert time.perf_counter() - start < 0.2          # a hanging site costs nothing
    assert _wait(lambda: calls)
    assert cache.get() is None and len(calls) == 1    # one fetch in flight, not many
    gate.set()
    assert _wait(lambda: cache.get() is not None)
    got = cache.get()
    assert got["number"] == 29 and got["fetched_at"] == NOW


def test_it_asks_at_most_every_30_minutes_success_or_failure():
    clock, calls = _Clock(), []

    def fetch():
        calls.append(clock.now)
        if len(calls) == 2:
            raise OSError("site down")
        return _reply(value=str(10 * len(calls)))

    cache = FearGreedCache(fetch, clock)
    cache.get()
    assert _wait(lambda: cache.get() and len(calls) == 1)
    for minutes in range(1, 30, 4):
        clock.now = NOW + timedelta(minutes=minutes)
        cache.get()
    time.sleep(0.05)
    assert len(calls) == 1
    clock.now = NOW + timedelta(minutes=30)
    cache.get()
    assert _wait(lambda: len(calls) == 2)
    time.sleep(0.05)
    # the failed attempt keeps the old reading and still waits another 30 minutes
    assert cache.get()["number"] == 10
    clock.now = NOW + timedelta(minutes=45)
    cache.get()
    time.sleep(0.05)
    assert len(calls) == 2
    clock.now = NOW + timedelta(minutes=61)
    cache.get()
    assert _wait(lambda: cache.get()["number"] == 30)


def test_a_garbage_reply_never_replaces_a_good_reading():
    clock, bodies = _Clock(), [_reply(), "garbage"]
    cache = FearGreedCache(lambda: bodies.pop(0), clock)
    cache.get()
    assert _wait(lambda: cache.get() is not None)
    clock.now = NOW + timedelta(minutes=31)
    cache.get()
    assert _wait(lambda: not bodies)
    time.sleep(0.05)
    assert cache.get()["number"] == 29


def test_the_switch_turns_it_off_and_it_is_off_in_tests(monkeypatch):
    class Boom:
        def get(self):
            raise AssertionError("fetched while switched off")

    monkeypatch.setattr(fg, "_cache", Boom())
    assert fg.get_fear_greed() is None            # conftest set FEAR_GREED_ENABLED=0
    for off in ("0", "false", "No", "OFF"):
        monkeypatch.setenv("FEAR_GREED_ENABLED", off)
        assert not fg.enabled()
    for on in ("", "1", "true", "yes"):
        monkeypatch.setenv("FEAR_GREED_ENABLED", on)
        assert fg.enabled()
    monkeypatch.delenv("FEAR_GREED_ENABLED")
    assert fg.enabled()                           # default on in production


def test_the_request_sends_nothing_about_us(monkeypatch):
    seen = {}

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            return b"{}"

    def fake_open(request, timeout):
        seen["req"], seen["timeout"] = request, timeout
        return Reply()

    monkeypatch.setattr(fg.urllib.request, "urlopen", fake_open)
    fg.fetch_body()
    req = seen["req"]
    assert req.full_url == "https://api.alternative.me/fng/?limit=2"
    assert {k.lower() for k in req.headers} <= {"accept"}
    assert req.data is None and seen["timeout"] <= 10
