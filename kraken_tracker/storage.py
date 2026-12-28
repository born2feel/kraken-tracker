"""CSV storage of candles: one row per (pair, time)."""

import csv
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from stat import S_IMODE
from tempfile import NamedTemporaryFile

from .models import Candle
from .pairs import normalize

FIELDS = ["pair", "time", "open", "high", "low", "close", "vwap", "volume", "trades", "closed"]


def _to_row(c: Candle) -> dict[str, str]:
    return {
        "pair": c.pair,
        "time": c.time.isoformat(),
        "open": str(c.open),
        "high": str(c.high),
        "low": str(c.low),
        "close": str(c.close),
        "vwap": str(c.vwap),
        "volume": str(c.volume),
        "trades": str(c.trades),
        "closed": "1" if c.closed else "0",
    }


def _from_row(r: dict[str, str]) -> Candle:
    return Candle(
        pair=r["pair"],
        time=datetime.fromisoformat(r["time"]),
        open=Decimal(r["open"]),
        high=Decimal(r["high"]),
        low=Decimal(r["low"]),
        close=Decimal(r["close"]),
        vwap=Decimal(r["vwap"]),
        volume=Decimal(r["volume"]),
        trades=int(r["trades"]),
        closed=r["closed"] == "1",
    )


def _load_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def save(path: Path, candles: list[Candle]) -> int:
    """Merge candles into the CSV file. Returns how many new rows were added.

    Rows are keyed by (pair, time), so running the job again never duplicates data.
    Pair spellings that name the same API symbol (``BTCUSD`` / ``BTC/USD``) keep
    the label already present in the file.
    It also fixes the last candle: saved while still open, it is overwritten with
    its final values on the next run.
    """
    destination = path.resolve()
    rows = {}
    symbol_labels: dict[str, str] = {}
    for row in _load_rows(destination):
        rows[(row["pair"], row["time"])] = row
        symbol_labels.setdefault(normalize(row["pair"])[0], row["pair"])
    before = len(rows)
    for candle in candles:
        label = symbol_labels.setdefault(normalize(candle.pair)[0], candle.pair)
        row = _to_row(candle)
        row["pair"] = label
        rows[(label, row["time"])] = row

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=destination.parent, delete=False
    )
    temporary_path = Path(temporary.name)
    try:
        with temporary:
            # Keep line endings consistent across Windows and CI.
            writer = csv.DictWriter(temporary, fieldnames=FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows[key] for key in sorted(rows))
        if destination.exists():
            temporary_path.chmod(S_IMODE(destination.stat().st_mode))
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)
    return len(rows) - before


def load(path: Path, pair: str | None = None) -> list[Candle]:
    """Candles from the file, oldest first, optionally only for one pair.

    ``pair`` matches by API symbol, so ``BTCUSD`` and ``BTC/USD`` select the
    same rows whichever label the file uses.
    """
    symbol = normalize(pair)[0] if pair is not None else None
    candles = [
        _from_row(r)
        for r in _load_rows(path)
        if symbol is None or normalize(r["pair"])[0] == symbol
    ]
    return sorted(candles, key=lambda c: (c.pair, c.time))
