"""E19 "big or quiet": the walk-forward on used years, and the one read.

    poetry run python scripts/move_size_report.py walk       # T4, 2023 to 2025
    poetry run python scripts/move_size_report.py rehearse   # T5's code, 2025 data
    poetry run python scripts/move_size_report.py confirm    # T5, once

Frozen design: vault `Docs/e19-move-size-preregistration.md`. `confirm` reads
2026-09-28 to 2026-12-27 from Postgres, refuses to run when its result exists,
and never loads a bar from the sealed part of 2026. The 1m history comes from
`scripts/fetch_spot_klines.py --intervals 1m --start 2022-01 --end 2025-12`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.db.pool import get_pool  # noqa: E402
from model import move_size as ms  # noqa: E402
from model import move_size_score as judge  # noqa: E402
from model.features import _compute_features  # noqa: E402
from model.spot_archive import load_spot_klines  # noqa: E402
from model.train import _NUM_ROUNDS, _PARAMS  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "scripts" / "results"
DEFAULT_ARCHIVE = ROOT / "data" / "archive" / "binance_spot" / "klines"
SYMBOLS = ("BTCUSDT", "ETHUSDT")
TEST_YEARS = (2023, 2024, 2025)
_DAY = pd.Timedelta("1D")
_ANSWER = pd.Timedelta(minutes=ms.HORIZON)
_MINUTE = pd.Timedelta("1min")


def _utc(text: str) -> pd.Timestamp:
    return pd.Timestamp(text, tz="UTC")


@dataclass(frozen=True)
class Window:
    """Bars in [load_from, end); guesses scored from `score_from` on; training
    answers all known before `train_until`."""
    train_until: pd.Timestamp
    load_from: pd.Timestamp
    score_from: pd.Timestamp
    end: pd.Timestamp


CONFIRM = Window(_utc("2026-01-01"), _utc("2026-09-28"), _utc("2026-10-06"),
                 _utc("2026-12-28"))
REHEARSAL = Window(_utc("2025-10-01"), _utc("2025-09-28"), _utc("2025-10-06"),
                   _utc("2025-12-28"))


# --- loading ---

def load_archive(root: Path, symbol: str) -> pd.DataFrame:
    bars = load_spot_klines(root, symbol, "1m")
    if bars.empty:
        raise SystemExit(f"no 1m history for {symbol} under {root}")
    ms.refuse_sealed(bars.index)
    return bars


def load_stored(symbol: str, window: Window) -> pd.DataFrame:
    """The window's 1m bars from Postgres, and no other bar."""
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT bar_timestamp, close, volume FROM price_bars"
            " WHERE symbol = %s AND interval = '1m'"
            " AND bar_timestamp >= %s AND bar_timestamp < %s ORDER BY 1",
            (symbol, window.load_from.to_pydatetime(), window.end.to_pydatetime()),
        ).fetchall()
    stamps = pd.DatetimeIndex(pd.to_datetime([r[0] for r in rows], utc=True))
    bars = pd.DataFrame({"close": [float(r[1]) for r in rows],
                         "volume": [float(r[2]) for r in rows]}, index=stamps)
    ms.refuse_sealed(bars.index)
    return bars


def training_rows(table: pd.DataFrame, until: pd.Timestamp) -> pd.DataFrame:
    """Rows whose judged bar has closed by `until`."""
    return table[table.index + _ANSWER + _MINUTE <= until].dropna()


def scored_rows(bars: pd.DataFrame, window: Window) -> pd.DataFrame:
    """Guess minutes of the window whose judged bar lies inside it."""
    if bars.index.min() < window.load_from or bars.index.max() >= window.end:
        raise ValueError("bars from outside the window")
    table = ms.table(bars)
    return table[(table.index >= window.score_from)
                 & (table.index + _ANSWER < window.end)]


def write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1, default=lambda v: v.item()) + "\n")


# --- the walk-forward, T4 ---

def quarter_hours(rows: pd.DataFrame, chance: np.ndarray, cutoff: float) -> dict:
    """The sizing table's view: guesses on :00, :15, :30 and :45 only."""
    on = (rows.index.minute % 15 == 14) & np.isfinite(chance) & rows["big"].notna()
    big, p = rows["big"].to_numpy()[on], chance[on]
    right, gated = (p >= 0.5) == (big == 1), np.abs(p - 0.5) >= cutoff
    return {"n": int(on.sum()), "auc": float(roc_auc_score(big, p)),
            "right_all": float(right.mean()), "right_confident":
            float(right[gated].mean()), "share_confident": float(gated.mean())}


def with_answer_ahead(bars: pd.DataFrame) -> pd.DataFrame:
    """The table plus `ahead`, the next move in the units of `last`: a leak."""
    table = ms.table(bars)
    ahead = (table["close"].shift(-ms.HORIZON) / table["close"] - 1).abs()
    table["ahead"] = np.log(ahead + 1e-5) - np.log(
        table["usual"].where(table["usual"] > 0))
    return table


def controls(table: pd.DataFrame, until: pd.Timestamp, start: pd.Timestamp,
             end: pd.Timestamp) -> tuple[float, float]:
    """Share of published guesses that are right when one input is the answer,
    and when the training answers are shuffled."""
    train = training_rows(table, until)
    test = table[(table.index >= start) & (table.index < end)].dropna()

    def right(train_rows, test_rows):
        rule = ms.fit(train_rows)
        result = judge.score(test_rows, ms.chance_big(test_rows, rule), rule)
        return result["published"]["right"][0]

    leaked = right(train.assign(last=train["ahead"]), test.assign(last=test["ahead"]))
    mixed = np.random.default_rng(0).permutation(train["big"].to_numpy())
    return leaked, right(train.assign(big=mixed), test)


def lightgbm_gain(bars: pd.DataFrame, table: pd.DataFrame, chance: pd.Series,
                  until: pd.Timestamp, start: pd.Timestamp, end: pd.Timestamp) -> dict:
    """Brier gain of LightGBM over the rule on the same quarter hours."""
    quarter = bars.resample("15min").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last",
         "volume": "sum"})
    wide = _compute_features(quarter)
    wide.index = wide.index + pd.Timedelta("14min")
    wide = wide.join(table[[*ms.INPUTS, "big"]], how="inner").dropna()
    wide["hour"], wide["day"] = wide.index.hour, wide.index.dayofweek
    train = wide[wide.index + _ANSWER + _MINUTE <= until]
    test = wide[(wide.index >= start) & (wide.index < end)]
    test = test[chance.reindex(test.index).notna()]
    booster = lgb.train({**_PARAMS, "num_threads": 2},
                        lgb.Dataset(train.drop(columns="big"), label=train["big"]),
                        num_boost_round=_NUM_ROUNDS)
    p, big = booster.predict(test.drop(columns="big")), test["big"].to_numpy()
    gain = (chance.reindex(test.index).to_numpy() - big) ** 2 - (p - big) ** 2
    return {"n": len(test), "gain": judge.day_ci(gain, test.index)}


def walk_year(archive: Path, symbol: str, year: int) -> dict:
    start, end = _utc(f"{year}-01-01"), _utc(f"{year + 1}-01-01")
    until = start - _DAY
    bars = load_archive(archive, symbol)
    bars = bars[bars.index < end]
    table = with_answer_ahead(bars)
    rule = ms.fit(training_rows(table, until))
    test = table[(table.index >= start) & (table.index + _ANSWER < end)]
    chance = ms.chance_big(test, rule)
    result = judge.score(test, chance, rule)
    leaked, shuffled = controls(table, until, start, end)
    return {"symbol": symbol, "year": year, "verdict": judge.verdict(result),
            "score": result,
            "quarter_hours": quarter_hours(test, chance, rule["cutoff"]),
            "lightgbm": lightgbm_gain(bars, table, pd.Series(chance, test.index),
                                      until, start, end),
            "control_leaked": leaked, "control_shuffled": shuffled, "rule": rule}


def walk(archive: Path, out: Path) -> dict:
    jobs = [(archive, s, y) for y in reversed(TEST_YEARS) for s in SYMBOLS]
    with ProcessPoolExecutor(max_workers=3) as pool:
        years = list(pool.map(walk_year, *zip(*jobs)))
    payload = {"experiment": "E19 T4 walk-forward, used years", "years": years}
    write(out, payload)
    return payload


# --- the one read, T5 ---

def confirm_symbol(archive: Path, symbol: str, window: Window) -> dict:
    history = load_archive(archive, symbol)
    rule = ms.fit(training_rows(
        ms.table(history[history.index < window.train_until]), window.train_until))
    if window == CONFIRM:
        bars = load_stored(symbol, window)
    else:
        bars = history[(history.index >= window.load_from)
                       & (history.index < window.end)]
    rows = scored_rows(bars, window)
    chance = ms.chance_big(rows, rule)
    result = judge.score(rows, chance, rule)
    return {"symbol": symbol, "verdict": judge.verdict(result), "score": result,
            "quarter_hours": quarter_hours(rows, chance, rule["cutoff"]),
            "rule": rule}


def confirm(archive: Path, out: Path, window: Window) -> dict:
    if out.exists():
        raise SystemExit(f"{out} exists: this window was already read")
    with ProcessPoolExecutor(max_workers=2) as pool:
        coins = list(pool.map(confirm_symbol, [archive] * 2, SYMBOLS, [window] * 2))
    passed = all(all(c["verdict"].values()) for c in coins)
    payload = {"experiment": "E19 T5", "window": {k: str(v) for k, v in
                                                  vars(window).items()},
               "result": "PASS" if passed else "FAIL", "coins": coins}
    write(out, payload)
    return payload


# --- printing ---

def line(name: str, part: dict) -> str:
    g, q, s = part["score"]["published"], part["quarter_hours"], part["score"]
    big, quiet = g["words"]["big"], g["words"]["quiet"]
    failed = [k for k, ok in part["verdict"].items() if not ok]
    return (
        f"{name}: {'PASS' if not failed else 'FAIL ' + ','.join(failed)}\n"
        f"  published {g['n']} ({g['per_day']:.1f} a day, {g['no_answer']} without"
        f" an answer) right {g['right'][0]:.3f} [{g['right'][1]:.3f},"
        f" {g['right'][2]:.3f}], stated {g['stated']:.3f}\n"
        f"  big {big['right']:.3f} (share {big['share']:.2f}), quiet"
        f" {quiet['right']:.3f} ({quiet['share']:.2f}); Brier gain"
        f" {s['brier']['gain'][0]:+.4f} [{s['brier']['gain'][1]:+.4f},"
        f" {s['brier']['gain'][2]:+.4f}]; miss autocorrelation"
        f" {g['miss_autocorrelation']:+.3f}, longest miss run"
        f" {g['longest_miss_run']}\n"
        f"  quarter hours: AUC {q['auc']:.4f}, all {q['right_all']:.3f}, confident"
        f" {q['right_confident']:.3f} (share {q['share_confident']:.2f})")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["walk", "rehearse", "confirm"])
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    args = parser.parse_args(argv)
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    if args.step == "walk":
        for part in walk(args.archive, RESULTS / "e19_walk.json")["years"]:
            print(line(f"{part['symbol']} {part['year']}", part))
            gain = part["lightgbm"]["gain"]
            print(f"  LightGBM Brier gain {gain[0]:+.5f} [{gain[1]:+.5f},"
                  f" {gain[2]:+.5f}]; controls: leaked"
                  f" {part['control_leaked']:.3f}, shuffled"
                  f" {part['control_shuffled']:.3f}")
        return
    window = REHEARSAL if args.step == "rehearse" else CONFIRM
    result = confirm(args.archive, RESULTS / f"e19_{args.step}.json", window)
    for part in result["coins"]:
        print(line(part["symbol"], part))
    print(result["result"])


if __name__ == "__main__":
    main()
