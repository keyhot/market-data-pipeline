import logging
import os
import threading
from datetime import UTC, datetime, timedelta
from typing import Callable

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from core.db.guard import postgres_write_enabled
from core.watchlist import Watchlist, load_watchlist
from scheduler import jobs
from scheduler.repo import latest_success_times, record_ingestion_run
from world.public import salience_enabled, trader_mirror_enabled

SCHEDULER_ENABLED_ENV = "SCHEDULER_ENABLED"
SIZE_SHADOW_ENABLED_ENV = "SIZE_SHADOW_ENABLED"

logger = logging.getLogger(__name__)

# A fire picked up at most this many seconds after its scheduled time still
# runs. APScheduler's default is 1 s, which drops a fire that merely waited for
# a free worker or a slow tick. With coalesce, a backlog of missed fires
# collapses into the latest one, and that one must itself be within the grace:
# after a stall longer than this past the latest missed fire the run is dropped
# and the next grid fire, at most one interval away, takes over.
MISFIRE_GRACE_SECONDS = 60

# First fires are spread this far apart so the jobs do not all hit their
# upstreams (Yahoo, Binance, freqtrade) in the same millisecond every tick; the
# fixed interval grid keeps the spread. Kept short: start() stays "run
# immediately" for practical purposes (12 jobs finish starting in 11 s).
START_STAGGER_SECONDS = 1

# The hidden size jobs run every minute, the first one at this second. A closed 1m
# bar is stored about 0.3 s after its minute, so it is there and only just over.
SIZE_JOB_SECOND = 5


def _env_on(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes"}


def scheduler_enabled() -> bool:
    return _env_on(SCHEDULER_ENABLED_ENV)


def size_shadow_enabled() -> bool:
    """The hidden "big or quiet" run (Sprint 25 T6); off unless asked for."""
    return _env_on(SIZE_SHADOW_ENABLED_ENV)


class SchedulerService:
    def __init__(self, watchlist: Watchlist | None = None):
        self._watchlist = watchlist
        # job_id -> ISO start of its newest success in a previous process, read
        # once at start(). Not updated by this process's own runs (see _run_job).
        self._state: dict[str, str] = {}
        # Jobs whose startup fire has not happened yet; only that fire consults
        # _state.
        self._startup_pending: set[str] = set()
        self._scheduler: BackgroundScheduler | None = None
        self._interval_seconds: int | None = None
        self._job_ids: list[str] = []
        self._job_results: dict[str, dict] = {}
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._scheduler is not None and self._scheduler.running

    def start(self) -> None:
        if self.running:
            return

        watchlist = self._watchlist or load_watchlist()
        self._interval_seconds = watchlist.interval_seconds
        self._state = self._load_last_success()
        self._job_ids = []
        self._startup_pending = set()
        self._scheduler = BackgroundScheduler()

        for spec in watchlist.tickers:
            self._add_job(
                f"ticker:{spec.symbol}:{spec.time_range}",
                jobs.run_ticker_job,
                (spec.symbol, spec.time_range, spec.market),
                watchlist.interval_seconds,
            )
        if salience_enabled():
            crypto_symbols = dict.fromkeys(
                spec.symbol for spec in watchlist.tickers if spec.market == "crypto"
            )
            for symbol in crypto_symbols:
                self._add_job(
                    f"salience:{symbol}:1m",
                    jobs.run_salience_job,
                    (symbol, "1m"),
                    watchlist.interval_seconds,
                )
            if postgres_write_enabled():
                self._add_job(
                    "resolver:signals",
                    jobs.run_resolver_job,
                    (),
                    watchlist.interval_seconds,
                )
            if trader_mirror_enabled():
                self._add_job(
                    "trader:mirror",
                    jobs.run_trader_mirror_job,
                    (),
                    watchlist.interval_seconds,
                )
        predict_specs = dict.fromkeys(
            (spec.symbol, spec.market)
            for spec in watchlist.tickers
            if spec.predict
        )
        for symbol, market in predict_specs:
            # Crypto models run on the websocket 1m stream; equities on 1d.
            interval = "1m" if market == "crypto" else "1d"
            self._add_job(
                f"inference:{symbol}:{interval}",
                jobs.run_inference_job,
                (symbol, interval, market),
                watchlist.interval_seconds,
            )
        for spec in watchlist.events:
            self._add_job(
                f"events:{spec.symbol}:{spec.event_type}",
                jobs.run_event_job,
                (spec.symbol, spec.event_type),
                watchlist.interval_seconds,
            )

        # Last, so that the jobs above keep their first fires.
        if size_shadow_enabled() and postgres_write_enabled():
            coins = [symbol for symbol, market in predict_specs if market == "crypto"]
            hidden = [(f"size_guess:{coin}:1m", jobs.run_size_guess_job, (coin,))
                      for coin in coins]
            hidden.append(("size_judge:1m", jobs.run_size_judge_job, ()))
            for i, (job_id, func, args) in enumerate(hidden):
                self._add_job(job_id, func, args, 60, second=SIZE_JOB_SECOND + i)

        # One worker per job. Each job has max_instances=1, so at most
        # len(self._job_ids) runs are in flight and none ever queues for a
        # worker (APScheduler's default pool of 10 left the 11th and 12th job
        # waiting, where the 1 s misfire grace dropped them without a trace).
        # Added before start(), which only creates its default pool if none
        # is registered. max(1, ...): ThreadPoolExecutor rejects 0 workers.
        self._scheduler.add_executor(
            ThreadPoolExecutor(max_workers=max(1, len(self._job_ids))), "default"
        )
        self._scheduler.start()
        logger.info(
            "Scheduler started",
            extra={
                "jobs": len(self._job_ids),
                "interval_seconds": watchlist.interval_seconds,
            },
        )

    def _load_last_success(self) -> dict[str, str]:
        """Seed skip-logic from ingestion_runs; on any failure start empty —
        re-running a job is safe because every write is an idempotent upsert."""
        if not postgres_write_enabled():
            return {}
        try:
            return latest_success_times()
        except Exception as e:
            logger.warning(
                "Could not load last-success times from Postgres",
                extra={"error": str(e)},
            )
            return {}

    def shutdown(self) -> None:
        if self._scheduler is not None:
            self._scheduler.shutdown(wait=True)
            self._scheduler = None
            logger.info("Scheduler stopped")

    def _add_job(
        self, job_id: str, func: Callable, args: tuple, interval_seconds: int,
        second: int | None = None,
    ) -> None:
        """`second` pins the first fire to that second of the minute. Such a job is
        safe to run again at once, so the restart guard is not used for it."""
        now = datetime.now(UTC)
        if second is None:
            # First run at startup instead of waiting a full interval, spread by
            # START_STAGGER_SECONDS per job.
            stagger = len(self._job_ids) * START_STAGGER_SECONDS
            first = now + timedelta(seconds=stagger)
            self._startup_pending.add(job_id)
        else:
            first = now.replace(second=second, microsecond=0)
            if first <= now:
                first += timedelta(minutes=1)
        self._job_ids.append(job_id)
        self._scheduler.add_job(
            self._run_job,
            trigger=IntervalTrigger(seconds=interval_seconds),
            args=(job_id, func, args),
            id=job_id,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=MISFIRE_GRACE_SECONDS,
            next_run_time=first,
        )

    def _run_job(self, job_id: str, func: Callable, args: tuple) -> None:
        started_at = datetime.now(UTC)

        # The skip guard is for a restart: a previous process already ran this
        # job within the interval. It must not run on later fires. APScheduler
        # fires on a fixed grid, interval apart, so a stamp taken at completion
        # is always a little under one interval old at the next fire and the
        # guard skipped every second run (audit-4 F1). The grid and
        # max_instances=1 keep runs one interval apart, give or take dispatch
        # jitter (APScheduler drops a fire picked up more than
        # MISFIRE_GRACE_SECONDS late).
        with self._lock:
            startup_fire = job_id in self._startup_pending
            self._startup_pending.discard(job_id)

        if startup_fire and self._recently_succeeded(job_id):
            logger.info(
                "Skipping job, last success within interval",
                extra={"job_id": job_id},
            )
            self._record(job_id, "last_skipped", started_at.isoformat())
            self._record_run(job_id, started_at, "skipped")
            return

        try:
            result = func(*args)
        except Exception as e:
            self._record(job_id, "last_error", str(e))
            self._record(job_id, "last_error_at", datetime.now(UTC).isoformat())
            self._record_run(job_id, started_at, "error", error=str(e))
            logger.error(
                "Scheduled job failed", extra={"job_id": job_id, "error": str(e)}
            )
            return

        rows = result.get("rows", result.get("events")) if result else None
        self._record_run(job_id, started_at, "success", rows_written=rows)

        self._record(job_id, "last_success", datetime.now(UTC).isoformat())

    def _record_run(
        self,
        job_id: str,
        started_at: datetime,
        status: str,
        rows_written: int | None = None,
        error: str | None = None,
    ) -> None:
        """Best-effort run history; never lets a Postgres hiccup fail the job."""
        if not postgres_write_enabled():
            return
        try:
            record_ingestion_run(
                job_id,
                started_at,
                datetime.now(UTC),
                status,
                rows_written=rows_written,
                error=error,
            )
        except Exception as e:
            logger.warning(
                "Failed to record ingestion run",
                extra={"job_id": job_id, "error": str(e)},
            )

    def _recently_succeeded(self, job_id: str) -> bool:
        with self._lock:
            raw = self._state.get(job_id)
        if not raw:
            return False
        try:
            last_success = datetime.fromisoformat(raw)
        except ValueError:
            return False
        elapsed = (datetime.now(UTC) - last_success).total_seconds()
        return elapsed < self._interval_seconds

    def _record(self, job_id: str, key: str, value) -> None:
        with self._lock:
            self._job_results.setdefault(job_id, {})[key] = value

    def status(self) -> dict:
        with self._lock:
            return {
                "enabled": scheduler_enabled(),
                "running": self.running,
                "interval_seconds": self._interval_seconds,
                "jobs": {
                    job_id: dict(self._job_results.get(job_id, {}))
                    for job_id in self._job_ids
                },
            }
