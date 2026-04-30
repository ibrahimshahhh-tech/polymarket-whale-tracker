"""Build a top-N leaderboard from recent trade volume.

Polymarket's public leaderboard page is geo-blocked from many networks and
isn't exposed in the data API. Building from `/trades` is better anyway:
* It gives you who's *trading right now*, not who once made $22M and retired.
* It's self-updating — fresh whales appear as they appear.
"""
from __future__ import annotations
import json
import time
from collections import defaultdict
from pathlib import Path

from . import poly_data, trade_store
from .config import DATA, LB


def _trades_in_window(window_hours: int, min_usd: float) -> list[dict]:
    """Pull from local jsonl (collected continuously by main loop).

    Polymarket /trades caps offset at ~3500 (≈5min). We can't get 24h via
    a one-shot pull; we collect continuously to trade_store and read here.
    On first run, we top up with whatever live pages we can grab so the
    bot has *something* to work with from minute 1.
    """
    # top up live so even a cold start has something
    for batch in poly_data.trades_pages(pages=4):
        trade_store.append_new(batch)
    cutoff = time.time() - window_hours * 3600
    return [
        t for t in trade_store.load_window(window_hours)
        if float(t.get("size", 0)) * float(t.get("price", 0)) >= min_usd
        and float(t.get("timestamp", 0)) >= cutoff
    ]


def build_leaderboard(window_hours: int | None = None,
                      top_n: int | None = None,
                      min_usd: float | None = None) -> list[dict]:
    window_hours = window_hours or LB["window_hours"]
    top_n        = top_n        or LB["top_n"]
    min_usd      = min_usd      or LB["min_trade_usd"]

    trades = _trades_in_window(window_hours, min_usd)
    by_wallet: dict[str, dict] = defaultdict(
        lambda: {"volume_usd": 0.0, "n_trades": 0, "name": "", "pseudonym": ""}
    )
    for t in trades:
        w = (t.get("proxyWallet") or "").lower()
        if not w:
            continue
        usd = float(t.get("size", 0)) * float(t.get("price", 0))
        d = by_wallet[w]
        d["volume_usd"] += usd
        d["n_trades"]   += 1
        d["name"]       = t.get("name") or d["name"]
        d["pseudonym"]  = t.get("pseudonym") or d["pseudonym"]

    ranked = sorted(by_wallet.items(), key=lambda kv: -kv[1]["volume_usd"])[:top_n]
    return [
        {"wallet": w, **info, "rank": i + 1}
        for i, (w, info) in enumerate(ranked)
    ]


def save(lb: list[dict], path: Path | None = None) -> Path:
    p = path or (DATA / "leaderboard.json")
    p.write_text(json.dumps({"updated": int(time.time()), "leaderboard": lb}, indent=2))
    return p


def load(path: Path | None = None) -> tuple[int, list[dict]]:
    p = path or (DATA / "leaderboard.json")
    if not p.exists():
        return 0, []
    d = json.loads(p.read_text())
    return d.get("updated", 0), d.get("leaderboard", [])


def whale_set(lb: list[dict]) -> set[str]:
    return {w["wallet"].lower() for w in lb}


if __name__ == "__main__":
    lb = build_leaderboard()
    save(lb)
    print(f"top {len(lb)} traders by USD volume in last {LB['window_hours']}h:")
    for w in lb:
        n = w["name"] or w["pseudonym"] or w["wallet"][:10]
        print(f"  #{w['rank']:>2}  ${w['volume_usd']:>12,.0f}  "
              f"{w['n_trades']:>4} trades  {n}  {w['wallet']}")
