"""Does the hidden "big or quiet" run do what a replay of its minutes does?

    poetry run python scripts/size_shadow_check.py parity   # any time
    poetry run python scripts/size_shadow_check.py read     # T7, once

`parity` recomputes every stored guess from the stored bars and says nothing about
right or wrong, so it may run from the first hour on. `read` is the one look at how
often the guesses were right, after ten good days. Both only read the database.
Rules: vault `Docs/e19-move-size-preregistration.md`, amendment 1.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.db.pool import get_pool  # noqa: E402
from model import move_size as ms  # noqa: E402
from model import move_size_score as judge  # noqa: E402
from model.repo import read_size_guesses  # noqa: E402
from model.size_shadow import load_rules  # noqa: E402

RESULT = Path(__file__).resolve().parent / "results" / "e19_shadow.json"
SAME = 1e-6
DAYS, COVERED = 10, 0.80
RIGHT_AT_LEAST = 0.65
_DAY = pd.Timedelta("1D")
_WEEK = pd.Timedelta(minutes=ms.HISTORY_BARS - 1)
_JUDGED = pd.Timedelta(minutes=ms.HORIZON + 5)


def load_rows(symbol: str, version: str) -> pd.DataFrame:
    rows = pd.DataFrame(read_size_guesses(symbol, version))
    if rows.empty:
        raise SystemExit(f"no hidden guesses for {symbol} yet")
    rows = rows.set_index(pd.DatetimeIndex(pd.to_datetime(rows["stamp"], utc=True)))
    return rows.assign(big=rows["big"].astype(float),
                       created=pd.to_datetime(rows["created"], utc=True))


def load_bars(symbol: str, start: pd.Timestamp) -> pd.DataFrame:
    with get_pool().connection() as conn:
        found = conn.execute(
            "SELECT bar_timestamp, close::float8, volume::float8, fetched_at"
            " FROM price_bars WHERE symbol = %s AND interval = '1m'"
            " AND bar_timestamp >= %s ORDER BY 1",
            (symbol, start.to_pydatetime())).fetchall()
    bars = pd.DataFrame(found, columns=["stamp", "close", "volume", "written"])
    bars = bars.set_index(pd.DatetimeIndex(pd.to_datetime(bars["stamp"], utc=True)))
    ms.refuse_sealed(bars.index)
    return bars.assign(written=pd.to_datetime(bars["written"], utc=True))


def parity(rows: pd.DataFrame, bars: pd.DataFrame, rule: dict) -> dict:
    """Every stored row against the same minute recomputed from `bars`."""
    table = ms.table(bars).reindex(rows.index)
    chance = ms.chance_big(table, rule)
    shown = np.zeros(len(rows), dtype=bool)
    # From the stored chances: one changed chance must not blame later guesses.
    shown[ms.published(rows.index, rows["chance_big"].to_numpy(),
                       rule["cutoff"])] = True
    chance_gap = np.abs(chance - rows["chance_big"].to_numpy())
    usual_gap = np.abs(table["usual"] - rows["usual"]).to_numpy()
    stored, came = rows["big"].to_numpy(dtype=float), table["big"].to_numpy()
    answered = np.isfinite(stored)
    # `not (gap < SAME)`, so that a minute the replay cannot guess counts too.
    differs = (~(chance_gap < SAME) | ~(usual_gap < SAME)
               | (shown != rows["published"].to_numpy(dtype=bool))
               | (answered & (stored != came)))
    overdue = rows.index + _JUDGED <= bars.index[-1]
    unanswered = int((~answered & np.isfinite(came) & overdue).sum())
    different = [{"stamp": str(s), "bars_written_later":
                  _written_later(bars, s, rows.at[s, "created"])}
                 for s in rows.index[differs]]
    unexplained = [d for d in different if not d["bars_written_later"]]
    return {"rows": len(rows), "same": not unexplained and unanswered == 0,
            "largest_chance_gap": float(np.nanmax(chance_gap)),
            "largest_usual_gap": float(np.nanmax(usual_gap)),
            "unanswered": unanswered, "different": different}


def _written_later(bars: pd.DataFrame, stamp: pd.Timestamp,
                   created: pd.Timestamp) -> int:
    """How many bars of the guess's own week were stored or changed after it."""
    return int((bars.loc[stamp - _WEEK: stamp, "written"] > created).sum())


def window(stamps: list[pd.DatetimeIndex], now: pd.Timestamp) -> list[pd.Timestamp]:
    """The first ten whole days, after the first day, that every coin covers."""
    first = max(s.min().floor("D") for s in stamps) + _DAY
    counts = [s.floor("D").value_counts() for s in stamps]
    return [day for day in pd.date_range(first, now.floor("D"), freq="D")
            if day + _DAY + _JUDGED <= now
            and all(c.get(day, 0) >= COVERED * 1440 for c in counts)][:DAYS]


def verdict(rows: pd.DataFrame, days: list[pd.Timestamp]) -> dict:
    """How often the published guesses of `days` were right."""
    rows = rows[rows.index.floor("D").isin(days)]
    out = rows[rows["published"].astype(bool)]
    judged = out[out["big"].notna()]
    says_big = judged["chance_big"] >= 0.5
    right = (says_big == (judged["big"] == 1)).to_numpy(dtype=float)
    result = judge.day_ci(right, judged.index)
    return {"passed": bool(result[0] >= RIGHT_AT_LEAST), "right": result,
            "published": len(judged), "no_answer": len(out) - len(judged),
            "said_big": float(says_big.mean()),
            "minutes_without_a_row": 1440 * len(days) - len(rows)}


def load_all() -> dict[str, tuple[pd.DataFrame, pd.DataFrame, dict]]:
    version, rules = load_rules()
    out = {}
    for symbol, rule in rules.items():
        rows = load_rows(symbol, version)
        out[symbol] = rows, load_bars(symbol, rows.index[0] - _WEEK), rule
    return out


def read(path: Path) -> dict:
    if path.exists():
        raise SystemExit(f"{path} exists: the hidden run was already read")
    coins, now = load_all(), pd.Timestamp.now(tz="UTC")
    days = window([rows.index for rows, _, _ in coins.values()], now)
    if len(days) < DAYS:
        raise SystemExit(f"{len(days)} of {DAYS} good days so far; nothing was read")
    parts = {symbol: {"replay": parity(rows, bars, rule), **verdict(rows, days)}
             for symbol, (rows, bars, rule) in coins.items()}
    passed = all(p["passed"] and p["replay"]["same"] for p in parts.values())
    payload = {"experiment": "E19 T7, the hidden run",
               "days": [f"{d:%Y-%m-%d}" for d in days],
               "result": "PASS" if passed else "FAIL", "coins": parts}
    path.write_text(json.dumps(payload, indent=1) + "\n")
    return payload


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["parity", "read"])
    if parser.parse_args(argv).step == "read":
        print(json.dumps(read(RESULT), indent=1))
        return
    for symbol, (rows, bars, rule) in load_all().items():
        result = parity(rows, bars, rule)
        shown, total = result["different"][:5], len(result["different"])
        print(f"{symbol}: {result['rows']} rows since {rows.index[0]}, "
              f"{'same as the replay' if result['same'] else 'NOT the same'}; "
              f"{total} differ, {result['unanswered']} unanswered; largest gap "
              f"chance {result['largest_chance_gap']:.1e}, "
              f"usual {result['largest_usual_gap']:.1e}")
        for row in shown:
            print(f"  {row['stamp']}: {row['bars_written_later']} bars written later")


if __name__ == "__main__":
    main()
