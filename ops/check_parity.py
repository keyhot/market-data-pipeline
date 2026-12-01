"""Compare the latest CSV snapshot per symbol against Postgres price_bars.

Run before flipping storage defaults (Sprint 7 cutover): exit 0 means every
bar in the newest CSV snapshot of each symbol exists in Postgres with the
same close and volume.

Usage: python ops/check_parity.py [--data-root PATH]
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.contracts import market  # noqa: E402
from core.db.pool import ping  # noqa: E402

_CLOSE_TOLERANCE = 1e-4

# Snapshot-reading helpers. Review finding 1 (P0-P6): they used to be imported from
# scripts/backfill_postgres.py, a cross-group import of three private names. Copied
# here (P9) so ops imports nothing from scripts/ or ingestion; backfill_postgres
# keeps its own, byte-unchanged. tests/ops/test_check_parity_helpers.py pins the two
# copies to the same behaviour. `_REJECTIONS` is this copy's own sink (nothing
# here reads it, as before).
_TIMESTAMP_PARTS = 2

_REJECTIONS: dict[Path, str] = {}


def _reject(path: Path, reason: str) -> None:
    _REJECTIONS[path] = reason


def _snapshots_oldest_first(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(directory.glob("*.csv"), key=lambda p: p.stem.split("_")[-1])


def _parse_name(path: Path) -> tuple[str, str]:
    parts = path.stem.split("_")
    symbol = "_".join(parts[:-_TIMESTAMP_PARTS])
    kind = parts[-_TIMESTAMP_PARTS]
    return symbol, kind


def _read_csv(path: Path) -> pd.DataFrame | None:
    """Parse a snapshot, or record why it could not be and return None."""
    try:
        df = pd.read_csv(path, index_col=0)
    except Exception as e:
        _reject(path, f"unreadable: {type(e).__name__}: {e}")
        return None
    if df.index.dtype != object:
        _reject(path, f"index is {df.index.dtype}, not ISO-date strings")
        return None
    index = pd.to_datetime(df.index, utc=True, errors="coerce")
    if index.isna().any():
        bad = int(index.isna().sum())
        _reject(path, f"{bad} of {len(index)} timestamps unparseable")
        return None
    df.index = index
    return df


def compare_bars(symbol: str, csv_df: pd.DataFrame, stored: list[dict]) -> list[str]:
    """Every CSV bar must exist in `stored` with matching close and volume."""
    stored_by_ts = {pd.Timestamp(bar["timestamp"]): bar for bar in stored}
    mismatches = []
    for ts, row in csv_df.iterrows():
        bar = stored_by_ts.get(pd.Timestamp(ts))
        if bar is None:
            mismatches.append(f"{symbol} {ts.date()}: missing from Postgres")
            continue
        if abs(float(row["Close"]) - float(bar["close"])) > _CLOSE_TOLERANCE:
            mismatches.append(
                f"{symbol} {ts.date()}: close CSV={row['Close']} PG={bar['close']}"
            )
        elif int(row["Volume"]) != int(bar["volume"]):
            mismatches.append(
                f"{symbol} {ts.date()}: volume CSV={row['Volume']} PG={bar['volume']}"
            )
    return mismatches


def _latest_snapshot_per_symbol(tickers_dir: Path) -> dict[str, Path]:
    latest: dict[str, Path] = {}
    # oldest-first, so later assignments win = newest snapshot per symbol.
    for path in _snapshots_oldest_first(tickers_dir):
        symbol, _ = _parse_name(path)
        latest[symbol] = path
    return latest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "data" / "raw",
    )
    args = parser.parse_args()

    if not ping():
        print("Postgres is not reachable — is the container up? (docker compose up -d)")
        return 1

    all_mismatches: list[str] = []
    checked = 0
    for symbol, path in _latest_snapshot_per_symbol(args.data_root / "tickers").items():
        csv_df = _read_csv(path)
        if csv_df is None:
            print(f"skipped (not a valid snapshot): {path}")
            continue
        stored = market.get_price_bars(symbol, limit=len(csv_df) + 100)
        all_mismatches.extend(compare_bars(symbol, csv_df, stored))
        checked += 1

    for line in all_mismatches:
        print(f"MISMATCH: {line}")
    print(f"checked {checked} symbols, {len(all_mismatches)} mismatches")
    return 1 if all_mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
