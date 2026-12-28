"""E19 "big or quiet": will the next 15 minutes move more than usual?

One small logistic rule per coin. The frozen design is the vault's
`Docs/e19-move-size-preregistration.md`; every constant and formula here is
pinned there and changes only with a dated amendment to that note.

Pure and DB-free: bars in, numbers out. The report over years and the live
guess share `inputs`, so they cannot drift apart. A row is stamped with the
open time of its last 1m bar, as in the `signals` table: a guess stamped `s` is
made one minute later and judged on the close stamped `s + 15 min`.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

HORIZON = 15                        # minutes ahead, and the length of one move
MOVES = 672                         # non-overlapping moves in seven days
PRESENT = 0.95                      # share of a window that must exist
WINDOWS = (15, 60, 1440, 10080)     # minutes of realized volatility
HISTORY_BARS = HORIZON * MOVES + 1  # one more close than there are minutes
GATE_QUANTILE = 0.8
FIRST_FIT = 0.8

# The size question may not read these bars (E15's unread range data).
SEALED = (pd.Timestamp("2026-01-01", tz="UTC"), pd.Timestamp("2026-09-28", tz="UTC"))

INPUTS = ("last", *(f"rv{w}" for w in WINDOWS))
_TINY = 1e-5
_MINUTE = pd.Timedelta("1min")


def refuse_sealed(index: pd.DatetimeIndex) -> None:
    """Raises if any bar lies in the sealed window."""
    held = (index >= SEALED[0]) & (index < SEALED[1])
    if held.any():
        raise ValueError(f"{int(held.sum())} sealed bars, first {index[held][0]}")


def closes(bars: pd.DataFrame) -> pd.Series:
    """Closes on a full minute grid. A minute without a bar, or without a
    trade, is NaN; nothing is filled."""
    stamps = bars["timestamp"] if "timestamp" in bars.columns else bars.index
    index = pd.DatetimeIndex(pd.to_datetime(stamps, utc=True))
    traded = bars["volume"].to_numpy(dtype=float) > 0
    close = pd.Series(
        np.where(traded, bars["close"].to_numpy(dtype=float), np.nan), index=index)
    close = close[~close.index.duplicated(keep="last")].sort_index()
    if close.empty:
        return close
    return close.reindex(
        pd.date_range(close.index[0], close.index[-1], freq=_MINUTE, name=None))


def inputs(bars: pd.DataFrame) -> pd.DataFrame:
    """`close`, `usual` and the five inputs for every minute, NaN where the
    history does not allow a guess. Row s uses only bars stamped s or earlier."""
    close = closes(bars)
    move = (close / close.shift(HORIZON) - 1).abs()
    usual = _usual(move)
    log_usual = np.log(usual.where(usual > 0))
    out = pd.DataFrame({"close": close, "usual": usual,
                        "last": np.log(move + _TINY) - log_usual})
    squared = np.log(close).diff() ** 2
    for w in WINDOWS:
        mean = squared.rolling(w, min_periods=int(np.ceil(PRESENT * w))).mean()
        # Rolling sums can leave a hair below zero after a violent minute.
        rv = np.sqrt(HORIZON * mean.clip(lower=0.0))
        out[f"rv{w}"] = np.log(rv + _TINY) - log_usual
    out.iloc[: HISTORY_BARS - 1, 1:] = np.nan
    return out


def _usual(move: pd.Series) -> pd.Series:
    """Median of the 672 moves ending at s, s-15, s-30, ...: one rolling median
    per minute offset, so no two of them share a minute."""
    short = -len(move) % HORIZON
    grid = np.append(move.to_numpy(), np.full(short, np.nan)).reshape(-1, HORIZON)
    median = pd.DataFrame(grid).rolling(
        MOVES, min_periods=int(np.ceil(PRESENT * MOVES))).median()
    return pd.Series(median.to_numpy().ravel()[: len(move)], index=move.index)


def table(bars: pd.DataFrame) -> pd.DataFrame:
    """`inputs` plus the answer: `big` is 1.0 when the next move is larger than
    the usual one, 0.0 when it is not (a tie is quiet), NaN when unknown."""
    out = inputs(bars)
    ahead = (out["close"].shift(-HORIZON) / out["close"] - 1).abs()
    big = (ahead > out["usual"]).astype(float)
    out["big"] = big.where(ahead.notna() & out["usual"].notna())
    return out


def hour_of_week(stamps: pd.DatetimeIndex) -> np.ndarray:
    """0..167 UTC, Monday first, for the start of the guessed window."""
    start = pd.DatetimeIndex(stamps) + _MINUTE
    return (24 * start.dayofweek + start.hour).to_numpy()


def fit_rule(rows: pd.DataFrame) -> dict:
    """The rule without its gate, fitted on every row that has an answer."""
    # Here, not at the top: guessing needs no sklearn, and the image has none.
    from sklearn.linear_model import LogisticRegression

    rows = rows.dropna(subset=["usual", *INPUTS, "big"])
    big = rows["big"].to_numpy()
    share = pd.Series(big).groupby(hour_of_week(rows.index)).mean()
    share = share.reindex(range(168)).fillna(big.mean()).clip(0.001, 0.999)
    rule = {"hours": np.log(share / (1 - share)).tolist(),
            "base_rate": float(big.mean()), "rows": len(rows),
            "first": rows.index[0].isoformat(), "last": rows.index[-1].isoformat()}
    X = _matrix(rows, rule)
    mean, scale = X.mean(axis=0), X.std(axis=0)
    scale = np.where(scale > 0, scale, 1.0)
    fitted = LogisticRegression(max_iter=300).fit((X - mean) / scale, big)
    return {**rule, "mean": mean.tolist(), "scale": scale.tolist(),
            "weights": fitted.coef_[0].tolist(),
            "intercept": float(fitted.intercept_[0])}


def fit(rows: pd.DataFrame) -> dict:
    """The rule and its gate: the cutoff is what the most confident fifth had on
    the last 20 % of the rows, under a fit that never saw them."""
    rows = rows.dropna(subset=["usual", *INPUTS, "big"])
    cut = int(len(rows) * FIRST_FIT)
    purge = pd.Timedelta(minutes=HORIZON)
    first = rows[rows.index <= rows.index[cut] - purge]
    held_out = chance_big(rows.iloc[cut:], fit_rule(first))
    cutoff = float(np.quantile(np.abs(held_out - 0.5), GATE_QUANTILE))
    return {**fit_rule(rows), "cutoff": cutoff}


def _matrix(rows: pd.DataFrame, rule: dict) -> np.ndarray:
    hour = np.asarray(rule["hours"])[hour_of_week(rows.index)]
    return np.column_stack([rows[list(INPUTS)].to_numpy(), hour])


def chance_big(rows: pd.DataFrame, rule: dict) -> np.ndarray:
    """The stated chance that the next move is big; NaN where an input is."""
    X = (_matrix(rows, rule) - np.asarray(rule["mean"])) / np.asarray(rule["scale"])
    return 1 / (1 + np.exp(-(X @ np.asarray(rule["weights"]) + rule["intercept"])))


def guess(bars: pd.DataFrame, rule: dict) -> dict | None:
    """What the rule says after the newest bar; None when it may not say
    anything. `line` is the usual move in dollars, the number said on air."""
    if bars.empty:
        return None
    newest = inputs(bars).iloc[[-1]]
    chance = chance_big(newest, rule)[0]
    if not np.isfinite(chance):
        return None
    usual, close = float(newest["usual"].iloc[0]), float(newest["close"].iloc[0])
    return {"stamp": newest.index[0], "chance_big": float(chance), "usual": usual,
            "line": usual * close,
            "confident": bool(abs(chance - 0.5) >= rule["cutoff"])}


def published(stamps: pd.DatetimeIndex, chance: np.ndarray,
              cutoff: float) -> np.ndarray:
    """Positions of the guesses a viewer would see: confident, and made while
    no earlier guess is still open."""
    out, free_from = [], None
    for i in np.flatnonzero(np.abs(np.asarray(chance) - 0.5) >= cutoff):
        if free_from is None or stamps[i] >= free_from:
            out.append(i)
            free_from = stamps[i] + pd.Timedelta(minutes=HORIZON)
    return np.array(out, dtype=int)
