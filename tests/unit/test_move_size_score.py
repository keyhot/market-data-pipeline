"""How E19 is judged (vault Docs/e19-move-size-preregistration.md)."""

import copy

import numpy as np
import pandas as pd
import pytest

from model import move_size_score as judge


def make_case(right=0.8, words=0.5, stated=0.8, days=60, seed=0, base_rate=0.5):
    """Quarter-hour rows, so every confident guess is published."""
    rng = np.random.default_rng(seed)
    stamps = pd.date_range("2024-01-01 00:14", periods=96 * days, freq="15min",
                           tz="UTC")
    says_big = rng.random(len(stamps)) < words
    is_right = rng.random(len(stamps)) < right
    rows = pd.DataFrame({"big": (says_big == is_right).astype(float)}, index=stamps)
    chance = np.where(says_big, stated, 1 - stated)
    return rows, chance, {"cutoff": 0.2, "base_rate": base_rate}


def test_a_good_rule_passes_all_four():
    result = judge.score(*make_case())
    assert result["published"]["n"] == 96 * 60
    assert result["published"]["right"][0] == pytest.approx(0.8, abs=0.02)
    assert judge.verdict(result) == {"brier": True, "right": True,
                                     "both_words": True, "honest_chance": True}


@pytest.mark.parametrize("change, fails", [
    ({"right": 0.68, "stated": 0.71}, {"right"}),
    ({"words": 0.15}, {"both_words"}),
    ({"stated": 0.9}, {"honest_chance"}),
    ({"stated": 0.72}, {"honest_chance"}),
    ({"right": 0.5}, {"brier", "right", "both_words", "honest_chance"}),
])
def test_each_condition_can_fail(change, fails):
    passed = judge.verdict(judge.score(*make_case(**change)))
    assert {name for name, ok in passed.items() if not ok} == fails


def test_one_word_that_is_often_wrong_fails_although_the_total_is_fine():
    rows, chance, rule = make_case(right=0.9, stated=0.8)
    big_said = np.flatnonzero(chance > 0.5)
    rows.iloc[big_said[: int(len(big_said) * 0.35)], 0] = 0.0
    result = judge.score(rows, chance, rule)
    assert result["published"]["right"][0] > 0.7
    assert not judge.verdict(result)["both_words"]


def test_a_wide_interval_fails_even_with_a_good_average():
    """70 % needs 65 % at the low end: a few days are not enough."""
    rows, chance, rule = make_case(right=0.75, stated=0.75, days=60)
    result = judge.score(rows, chance, rule)
    wide = copy.deepcopy(result)
    wide["published"]["right"] = [0.75, 0.64, 0.86]
    assert judge.verdict(result)["right"] and not judge.verdict(wide)["right"]
    wide["brier"]["gain"] = [0.01, -0.001, 0.02]
    assert judge.verdict(result)["brier"] and not judge.verdict(wide)["brier"]


def test_the_brier_score_counts_every_minute_not_only_published_ones():
    rows, chance, rule = make_case(days=10)
    chance = np.where(np.arange(len(chance)) % 2 == 0, chance, 0.5)
    result = judge.score(rows, chance, rule)
    assert result["brier"]["n"] == len(rows)
    assert result["published"]["n"] == len(rows) // 2


def test_a_guess_without_an_answer_is_counted_and_not_judged():
    rows, chance, rule = make_case(days=10)
    rows.iloc[5, 0] = np.nan
    result = judge.score(rows, chance, rule)
    assert result["published"]["no_answer"] == 1
    assert result["published"]["n"] == len(rows) - 1


def test_a_minute_without_inputs_is_not_a_guess():
    rows, chance, rule = make_case(days=10)
    chance[7] = np.nan
    assert judge.score(rows, chance, rule)["published"]["n"] == len(rows) - 1


def test_the_interval_draws_whole_days():
    """All misses on one day of ten is far less certain than misses spread out."""
    stamps = pd.date_range("2024-01-01", periods=1000, freq="864s", tz="UTC")
    one_day = np.ones(1000)
    one_day[:100] = 0
    spread = np.ones(1000)
    spread[::10] = 0
    _, low_one, _ = judge.day_ci(one_day, stamps)
    _, low_spread, _ = judge.day_ci(spread, stamps)
    assert low_one < 0.75 < 0.88 < low_spread


def test_the_longest_run_of_misses():
    rows, chance, rule = make_case(right=1.0, days=2)
    rows.iloc[10:14, 0] = 1 - rows.iloc[10:14, 0]
    assert judge.score(rows, chance, rule)["published"]["longest_miss_run"] == 4
