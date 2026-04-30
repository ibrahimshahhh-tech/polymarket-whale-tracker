"""Append-only rolling jsonl of trades, with cheap age-based pruning.

Why: Polymarket's /trades caps offset at ~3500 (≈5 min of live volume). To
have a 24h leaderboard we have to *collect* continuously. Each cycle we
fetch the latest pages, dedupe by transactionHash, append new ones, and
prune anything past `LB.window_hours`.
"""
from __future__ import annotations
import json
import time
from pathlib import Path

from .config import DATA, LB

_PATH = DATA / "trades.jsonl"
_SEEN_PATH = DATA / "trades_seen.json"   # transactionHash → ts


def _load_seen() -> dict[str, int]:
    if not _SEEN_PATH.exists():
        return {}
    try:
        return json.loads(_SEEN_PATH.read_text())
    except Exception:
        return {}


def _save_seen(d: dict[str, int]) -> None:
    _SEEN_PATH.write_text(json.dumps(d))


def append_new(trades: list[dict]) -> int:
    """Returns count of newly appended trades."""
    seen = _load_seen()
    cutoff = time.time() - LB["window_hours"] * 3600
    new = 0
    with _PATH.open("a") as f:
        for t in trades:
            h = t.get("transactionHash") or ""
            if not h or h in seen:
                continue
            ts = float(t.get("timestamp", 0))
            if ts < cutoff:
                continue
            f.write(json.dumps(t) + "\n")
            seen[h] = int(ts)
            new += 1
    # prune seen map
    seen = {h: ts for h, ts in seen.items() if ts >= cutoff}
    _save_seen(seen)
    return new


def load_window(hours: int | None = None) -> list[dict]:
    """Read jsonl, return trades within [now - hours, now]."""
    h = hours or LB["window_hours"]
    cutoff = time.time() - h * 3600
    out: list[dict] = []
    if not _PATH.exists():
        return out
    with _PATH.open() as f:
        for line in f:
            try:
                t = json.loads(line)
            except Exception:
                continue
            if float(t.get("timestamp", 0)) >= cutoff:
                out.append(t)
    return out


def prune(hours: int | None = None) -> int:
    """Rewrite jsonl keeping only last `hours`. Returns kept count.
    Cheap enough at 24h × ~50k trades = a few MB."""
    if not _PATH.exists():
        return 0
    kept = load_window(hours)
    tmp = _PATH.with_suffix(".jsonl.tmp")
    with tmp.open("w") as f:
        for t in kept:
            f.write(json.dumps(t) + "\n")
    tmp.replace(_PATH)
    return len(kept)


def stats() -> dict:
    if not _PATH.exists():
        return {"count": 0, "oldest_min_ago": None, "size_kb": 0}
    n = 0
    oldest = None
    with _PATH.open() as f:
        for line in f:
            try:
                t = json.loads(line)
            except Exception:
                continue
            n += 1
            ts = float(t.get("timestamp", 0))
            if oldest is None or ts < oldest:
                oldest = ts
    age_min = int((time.time() - oldest) / 60) if oldest else None
    return {"count": n, "oldest_min_ago": age_min,
            "size_kb": int(_PATH.stat().st_size / 1024)}
