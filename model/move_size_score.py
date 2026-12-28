"""How E19's guesses are judged: the frozen pass rule of the vault's
`Docs/e19-move-size-preregistration.md`. Pure: rows and chances in, numbers out.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from model.move_size import published

DRAWS = 2000
SEED = 0

RIGHT_AT_LEAST, RIGHT_LOW_END = 0.70, 0.65
WORD_RIGHT, WORD_SHARE = 0.65, 0.20
CHANCE_WITHIN = 0.05


def day_ci(values, stamps) -> list[float]:
    """Mean and 95 % interval, drawing whole UTC days with replacement."""
    values = np.asarray(values, dtype=float)
    if len(values) == 0:
        return [float("nan")] * 3
    day, _ = pd.factorize(pd.DatetimeIndex(stamps).floor("D"))
    total, count = np.bincount(day, values), np.bincount(day)
    drawn = np.random.default_rng(SEED).integers(0, len(count), (DRAWS, len(count)))
    means = total[drawn].sum(axis=1) / count[drawn].sum(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return [float(values.mean()), float(low), float(high)]


def score(rows: pd.DataFrame, chance: np.ndarray, rule: dict) -> dict:
    """`rows["big"]` (1, 0 or NaN) against the rule's chances for the same
    minutes. A minute whose chance is NaN had no inputs and is no guess."""
    able = np.isfinite(chance)
    rows, chance = rows[able], np.asarray(chance)[able]
    big, stamps = rows["big"].to_numpy(), rows.index

    known = np.isfinite(big)
    gain = (rule["base_rate"] - big[known]) ** 2 - (chance[known] - big[known]) ** 2

    out = published(stamps, chance, rule["cutoff"])
    judged = out[np.isfinite(big[out])]
    says_big = chance[judged] >= 0.5
    right = (says_big == (big[judged] == 1)).astype(float)
    when = stamps[judged]
    words = {name: {"n": int(said.sum()), "share": _mean(said),
                    "right": _mean(right[said])}
             for name, said in (("big", says_big), ("quiet", ~says_big))}
    return {
        "minutes": len(rows),
        "days": int(stamps.floor("D").nunique()),
        "above_gate": _mean(np.abs(chance - 0.5) >= rule["cutoff"]),
        "brier": {"n": int(known.sum()),
                  "rule": _mean((chance[known] - big[known]) ** 2),
                  "gain": day_ci(gain, stamps[known])},
        "published": {
            "n": len(judged), "no_answer": len(out) - len(judged),
            "per_day": len(out) / max(stamps.floor("D").nunique(), 1),
            "right": day_ci(right, when),
            "stated": _mean(np.maximum(chance[judged], 1 - chance[judged])),
            "words": words,
            "miss_autocorrelation": _autocorrelation(1 - right),
            "longest_miss_run": _longest_run(right == 0),
            "by_month": _by(right, when.strftime("%Y-%m")),
            "by_hour": _by(right, when.hour)},
    }


def verdict(result: dict) -> dict[str, bool]:
    """The four conditions; a coin passes when all are true."""
    guesses = result["published"]
    right, low, _ = guesses["right"]
    words = guesses["words"].values()
    return {
        "brier": bool(result["brier"]["gain"][1] > 0),
        "right": bool(right >= RIGHT_AT_LEAST and low > RIGHT_LOW_END),
        "both_words": all(bool(w["right"] >= WORD_RIGHT and w["share"] >= WORD_SHARE)
                          for w in words),
        "honest_chance": bool(abs(guesses["stated"] - right) <= CHANCE_WITHIN),
    }


def _mean(values) -> float:
    return float(np.mean(values)) if len(values) else float("nan")


def _by(right: np.ndarray, key) -> dict:
    grouped = pd.Series(right).groupby(np.asarray(key)).agg(["mean", "size"])
    return {str(k): [float(m), int(n)] for k, m, n in grouped.itertuples()}


def _autocorrelation(miss: np.ndarray) -> float:
    if len(miss) < 3 or miss[1:].std() == 0 or miss[:-1].std() == 0:
        return float("nan")
    return float(np.corrcoef(miss[1:], miss[:-1])[0, 1])


def _longest_run(flags: np.ndarray) -> int:
    longest = run = 0
    for flag in flags:
        run = run + 1 if flag else 0
        longest = max(longest, run)
    return longest
