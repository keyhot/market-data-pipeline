"""The hidden run's jobs (Sprint 25 T6): off unless asked for, once a minute at a
fixed second, and apart from the twelve jobs of the live stream."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from core.watchlist import load_watchlist
from scheduler import jobs, service
from scheduler.service import SchedulerService

HIDDEN = {"size_guess:BTCUSDT:1m", "size_guess:ETHUSDT:1m", "size_judge:1m"}


class Recorder:
    """Stands in for BackgroundScheduler: keeps what would have been registered."""

    running = False

    def __init__(self):
        self.jobs = {}

    def add_job(self, func, **settings):
        self.jobs[settings["id"]] = settings

    def add_executor(self, *a):
        pass

    def start(self):
        self.running = True

    def shutdown(self, wait=True):
        self.running = False


def registered(monkeypatch, flag, writes="1"):
    monkeypatch.setenv("POSTGRES_WRITE_ENABLED", writes)
    if flag is None:
        monkeypatch.delenv("SIZE_SHADOW_ENABLED", raising=False)
    else:
        monkeypatch.setenv("SIZE_SHADOW_ENABLED", flag)
    monkeypatch.setattr(service, "BackgroundScheduler", Recorder)
    monkeypatch.setattr(service, "latest_success_times", dict)
    svc = SchedulerService(watchlist=load_watchlist())
    svc.start()
    return svc, svc._scheduler.jobs


@pytest.mark.parametrize("flag, writes, hidden", [
    pytest.param(None, "1", set(), id="off_by_default"),
    pytest.param("0", "1", set(), id="off"),
    pytest.param("1", "1", HIDDEN, id="on"),
    pytest.param("1", "0", set(), id="nothing_to_write_to"),
])
def test_the_flag_adds_the_hidden_jobs_and_no_other(monkeypatch, flag, writes, hidden):
    _, plain = registered(monkeypatch, None, writes)
    _, got = registered(monkeypatch, flag, writes)
    assert set(got) - set(plain) == hidden
    assert set(plain) <= set(got)


def test_the_live_jobs_keep_their_first_fire_and_interval(monkeypatch):
    fixed = datetime(2026, 12, 29, 10, 0, 40, tzinfo=UTC)
    with patch.object(service, "datetime", wraps=datetime) as clock:
        clock.now.return_value = fixed
        _, plain = registered(monkeypatch, None)
        _, got = registered(monkeypatch, "1")
    for job_id, settings in plain.items():
        assert got[job_id]["next_run_time"] == settings["next_run_time"], job_id
        assert got[job_id]["trigger"].interval == timedelta(seconds=300), job_id


@pytest.mark.parametrize("second", [0, 4, 5, 40, 59])
def test_a_hidden_job_runs_every_minute_just_after_the_bar_closes(monkeypatch, second):
    start = datetime(2026, 12, 29, 10, 0, second, 250_000, tzinfo=UTC)
    with patch.object(service, "datetime", wraps=datetime) as clock:
        clock.now.return_value = start
        _, got = registered(monkeypatch, "1")
    for job_id in HIDDEN:
        first = got[job_id]["next_run_time"]
        assert timedelta(0) < first - start <= timedelta(seconds=60), job_id
        assert 5 <= first.second <= 10 and first.microsecond == 0, job_id
        assert got[job_id]["trigger"].interval == timedelta(seconds=60), job_id
        assert got[job_id]["max_instances"] == 1 and got[job_id]["coalesce"], job_id


def test_a_restart_never_costs_a_hidden_minute(monkeypatch):
    # The restart guard skips a first fire within one 300 s interval of the last
    # success. A hidden row is written once whatever happens, so it needs no guard.
    svc, _ = registered(monkeypatch, "1")
    svc._state = {job_id: datetime.now(UTC).isoformat() for job_id in HIDDEN}
    ran = []
    monkeypatch.setattr(service, "record_ingestion_run", lambda *a, **k: None)
    for job_id in sorted(HIDDEN):
        svc._run_job(job_id, lambda j=job_id: ran.append(j) or {"rows": 1}, ())
    assert ran == sorted(HIDDEN)


@patch("model.public.guess_size", return_value={"rows": 1})
def test_the_guess_job_asks_the_model(mock_guess):
    assert jobs.run_size_guess_job("BTCUSDT") == {"rows": 1}
    mock_guess.assert_called_once_with("BTCUSDT")


@patch("model.public.judge_sizes", return_value={"rows": 3})
def test_the_judge_job_reports_its_rows(mock_judge):
    assert jobs.run_size_judge_job() == {"rows": 3}
