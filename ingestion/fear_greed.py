"""The public Crypto Fear & Greed index, fetched in the background (Sprint 24 T35).

Source: https://alternative.me/crypto/fear-and-greed-index/ (free, no key). Its
terms require the source to be named "right next to the display of the data", so
the fact built from this carries ``source: "alternative.me"`` and the screen must
draw it beside the number. The index covers BITCOIN sentiment only and updates
once a day; nothing here may word it as "the market".

Rules, each pinned by tests/ingestion/test_fear_greed.py:

* Never in the request path. ``get_fear_greed`` returns what is cached and, when
  the cache is due (30 minutes since the last ATTEMPT, success or not), starts
  one daemon thread to refresh it. The HTTP call runs outside every lock, so a
  site that hangs costs one idle thread, never a request.
* No table, no migration, no user data sent. The request carries `Accept` and
  urllib's own default `User-Agent` (`Python-urllib/3.x`), nothing that names us.
* ``FEAR_GREED_ENABLED`` switches it off (0/false/no/off); tests/conftest.py does.
* Parsing is strict: a malformed reply is None, never a half-trusted number.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import urllib.request
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

URL = "https://api.alternative.me/fng/?limit=2"
SOURCE = "alternative.me"
ENABLED_ENV = "FEAR_GREED_ENABLED"
REFRESH_EVERY = timedelta(minutes=30)
TIMEOUT_S = 5.0
MAX_BYTES = 16_384
_WORDS = re.compile(r"[A-Za-z]+( [A-Za-z]+)?")
_FUTURE_SKEW = timedelta(minutes=5)
_DAY_SKEW = timedelta(hours=4)


def enabled() -> bool:
    return os.environ.get(ENABLED_ENV, "").strip().lower() not in (
        "0", "false", "no", "off")


def parse(body) -> dict | None:
    """``{"number", "classification", "as_of", "before"}`` from the site's
    JSON, or None.
    `before` is the reading of the day before, None when the site sent none.

    Anything unexpected is None: a metadata error, no data, a value that is not
    a whole number 0-100, a classification that is not plain words, a timestamp
    that is missing or lies in the future. The site's own classification word is
    kept as sent; no band limits are invented here."""
    try:
        doc = json.loads(body) if isinstance(body, (str, bytes, bytearray)) else body
        if not isinstance(doc, dict):
            return None
        meta = doc.get("metadata")
        if isinstance(meta, dict) and meta.get("error"):
            return None
        rows = doc.get("data")
        if not isinstance(rows, list) or not rows:
            return None
        today = _reading(rows[0])
        last = _reading(rows[1]) if today and len(rows) > 1 else None
        gap = last and today["as_of"] - last["as_of"] - timedelta(days=1)
        a_day = last and abs(gap) <= _DAY_SKEW
        return today and {**today, "before": last["number"] if a_day else None}
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def _reading(row) -> dict | None:
    try:
        if not isinstance(row, dict):
            return None
        raw = row.get("value")
        if isinstance(raw, bool) or not isinstance(raw, (str, int)):
            return None
        if isinstance(raw, str) and not re.fullmatch(r"\d{1,3}", raw.strip()):
            return None
        number = int(raw)
        word = row.get("value_classification")
        if not isinstance(word, str) or not _WORDS.fullmatch(word.strip()) \
                or len(word.strip()) > 20:
            return None
        stamp = row.get("timestamp")
        if isinstance(stamp, bool) or not isinstance(stamp, (str, int)):
            return None
        if isinstance(stamp, str) and not re.fullmatch(r"\d{9,11}", stamp.strip()):
            return None
        as_of = datetime.fromtimestamp(int(stamp), tz=timezone.utc)
        if not 0 <= number <= 100 or as_of > _utcnow() + _FUTURE_SKEW:
            return None
        return {"number": number, "classification": word.strip(), "as_of": as_of}
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def fetch_body() -> bytes:
    """One GET. No cookies, no key, urllib's default User-Agent, a short timeout, a
    size cap."""
    request = urllib.request.Request(URL, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as reply:  # noqa: S310
        return reply.read(MAX_BYTES)


class FearGreedCache:
    def __init__(self, fetch=fetch_body, clock=_utcnow):
        self._fetch, self._clock = fetch, clock
        self._lock = threading.Lock()
        self._data: dict | None = None
        self._last_attempt: datetime | None = None
        self._inflight = False

    def get(self) -> dict | None:
        """The cached reading (with ``fetched_at``) or None. Never waits."""
        now = self._clock()
        start = False
        with self._lock:
            due = (self._last_attempt is None
                   or now - self._last_attempt >= REFRESH_EVERY)
            if due and not self._inflight:
                self._inflight, self._last_attempt, start = True, now, True
            data = self._data
        if start:
            threading.Thread(target=self._refresh, name="fear-greed",
                             daemon=True).start()
        return dict(data) if data else None

    def _refresh(self) -> None:
        parsed = None
        try:
            parsed = parse(self._fetch())     # outside the lock, on purpose
        except Exception as exc:
            logger.warning("Fear and greed fetch failed: %s", type(exc).__name__)
        finally:
            with self._lock:
                if parsed:
                    self._data = {**parsed, "fetched_at": self._clock()}
                self._inflight = False


_cache = FearGreedCache()


def get_fear_greed() -> dict | None:
    """What `/world/state` reads: the cached reading, or None when the switch is
    off or nothing has been fetched yet."""
    return _cache.get() if enabled() else None
