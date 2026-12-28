"""The hidden run of E19's "big or quiet" rule (Sprint 25 T6).

Once a minute per coin the rule is asked and its answer stored, published or not;
a second job compares each guess with what came. Nothing on air reads the table.
Design and pass rule: vault `Docs/e19-move-size-preregistration.md`.
"""

import json
from pathlib import Path

import pandas as pd

from core.contracts.market import get_price_bars
from model import move_size as ms
from model.repo import (
    due_size_guesses,
    last_published,
    write_size_answers,
    write_size_guess,
)

RULES = Path(__file__).with_name("move_size_rules.json")
_MINUTE = pd.Timedelta("1min")


def load_rules() -> tuple[str, dict[str, dict]]:
    """The version and the rule per coin, as confirmed by E19's one read."""
    shipped = json.loads(RULES.read_text())
    return shipped["version"], shipped["coins"]


def guess_size(symbol: str, now: pd.Timestamp | None = None) -> dict:
    """Ask the rule after the minute that just closed and store what it says.
    {"rows": 1}, or {"rows": 0, "held": why} when there is nothing to store."""
    symbol = symbol.upper()
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    version, rules = load_rules()
    if symbol not in rules:
        return {"rows": 0, "held": "no_rule"}
    bars = pd.DataFrame(get_price_bars(symbol, "1m", ms.HISTORY_BARS))
    if bars.empty:
        return {"rows": 0, "held": "no_history"}
    # After a sleep or a dropped stream the newest bar is old, and a guess from it
    # would be about minutes that are already over.
    if pd.Timestamp(bars["timestamp"].iloc[-1]) < now.floor("min") - _MINUTE:
        return {"rows": 0, "held": "stale_bars"}
    said = ms.guess(bars, rules[symbol])
    if said is None:
        return {"rows": 0, "held": "no_history"}
    last = last_published(symbol)
    still_open = (last is not None
                  and said["stamp"] < last + pd.Timedelta(minutes=ms.HORIZON))
    write_size_guess({
        "symbol": symbol, "guess_timestamp": said["stamp"].to_pydatetime(),
        "rule_version": version, "horizon_minutes": ms.HORIZON,
        "chance_big": said["chance_big"], "cutoff": rules[symbol]["cutoff"],
        "usual": said["usual"], "close": float(bars["close"].iloc[-1]),
        "confident": said["confident"],
        "published": said["confident"] and not still_open})
    return {"rows": 1}


def judge_sizes() -> dict:
    """Answer every guess whose fifteen minutes are over; a tie is quiet."""
    answers = []
    for guess in due_size_guesses():
        move = abs(guess["later"] / guess["close"] - 1)
        answers.append({**guess, "move": move, "big": move > guess["usual"]})
    if answers:
        write_size_answers(answers)
    return {"rows": len(answers)}
