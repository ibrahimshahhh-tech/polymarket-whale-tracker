"""Edge check — does copy-trading top whales actually work?

We can't easily replay the past since /trades only paginates ~recent. So we
do a forward-looking 'lookback edge' approximation:

  1. Pull the last 24h of trades.
  2. For each (whale, market, side) trade more than `min_age_hours` ago,
     look up the price `lookforward_hours` after the trade via
     /prices-history.
  3. Compute hypothetical P&L of buying at the whale's price and selling
     at the later price.

This is biased upward (whales that lost money may not be in the top-volume
list), but it tells you whether copying winning whales has positive
expected drift. It is *NOT* a proper backtest — that requires multi-day
trade collection (the live bot accumulates this in data/trades.jsonl).
"""
from __future__ import annotations
import time
from collections import defaultdict

from . import leaderboard as lb, poly_data, trade_store
from .config import LB, PLAY


def run(lookforward_hours: float = 6, min_age_hours: float = 6,
        top_n: int = 30) -> dict:
    print(f"building leaderboard ({LB['window_hours']}h window)…")
    board = lb.build_leaderboard()
    whales = lb.whale_set(board)
    print(f"  → {len(board)} whales")

    print("loading trade window from local store…")
    all_trades = trade_store.load_window(hours=LB["window_hours"])
    if not all_trades:
        print("  store is empty. Run main.py for a few hours first.")
        return {}
    print(f"  {len(all_trades)} trades in store "
          f"({trade_store.stats().get('oldest_min_ago')}min span)")

    whale_buys = [
        t for t in all_trades
        if (t.get("side") or "").upper() == "BUY"
        and (t.get("proxyWallet") or "").lower() in whales
        and float(t.get("size", 0)) * float(t.get("price", 0)) >= LB["min_trade_usd"]
        and time.time() - float(t.get("timestamp", 0)) >= min_age_hours * 3600
    ]
    print(f"  {len(whale_buys)} whale BUYs older than {min_age_hours}h")

    # cache price-history per token
    cache: dict[str, list[dict]] = {}
    def hist(tok: str) -> list[dict]:
        if tok not in cache:
            cache[tok] = poly_data.price_history(tok, interval="1w", fidelity=60)
            time.sleep(0.05)
        return cache[tok]

    pnl_per_trade = []
    for t in whale_buys:
        tok = t.get("asset")
        ts  = float(t.get("timestamp", 0))
        entry = float(t.get("price", 0))
        if not tok or entry <= 0:
            continue
        h = hist(tok)
        if not h:
            continue
        target_ts = ts + lookforward_hours * 3600
        later = next((p for p in h if p["t"] >= target_ts), None) or h[-1]
        exit_p = float(later["p"])
        pnl_pct = (exit_p - entry) / entry
        pnl_per_trade.append({
            "wallet": (t.get("name") or t.get("pseudonym") or t["proxyWallet"][:10]),
            "title": (t.get("title") or "")[:60],
            "outcome": t.get("outcome"),
            "entry": round(entry, 3),
            "exit":  round(exit_p, 3),
            "pnl_pct": round(pnl_pct * 100, 2),
        })

    if not pnl_per_trade:
        print("not enough data for backtest. Re-run after a day of live collection.")
        return {}

    wins = [p for p in pnl_per_trade if p["pnl_pct"] > 0]
    avg  = sum(p["pnl_pct"] for p in pnl_per_trade) / len(pnl_per_trade)
    median = sorted(p["pnl_pct"] for p in pnl_per_trade)[len(pnl_per_trade)//2]
    pnl_per_trade.sort(key=lambda p: -p["pnl_pct"])

    print(f"\n=== EDGE CHECK ===")
    print(f"trades: {len(pnl_per_trade)}    WR: {len(wins)/len(pnl_per_trade)*100:.1f}%")
    print(f"avg pnl per trade: {avg:+.2f}%   median: {median:+.2f}%")
    print(f"\ntop 5 winners:")
    for p in pnl_per_trade[:5]:
        print(f"  {p['pnl_pct']:>+6.1f}%  {p['wallet']:<14} {p['outcome']:<12} {p['title']}")
    print(f"\nbottom 5 losers:")
    for p in pnl_per_trade[-5:]:
        print(f"  {p['pnl_pct']:>+6.1f}%  {p['wallet']:<14} {p['outcome']:<12} {p['title']}")

    return {
        "n_trades": len(pnl_per_trade),
        "win_rate": len(wins) / len(pnl_per_trade),
        "avg_pnl_pct": avg,
        "median_pnl_pct": median,
    }


if __name__ == "__main__":
    run()
