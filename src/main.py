"""Main loop.

Cycle (every EXEC.poll_seconds):
  1. Pull recent trades (latest N pages)
  2. Refresh leaderboard if stale
  3. Detect signals → dedupe
  4. For each signal: build plan → alert → optionally execute
  5. Manage open positions (TP/SL/whale-exit)
  6. Heartbeat every ALERT.send_heartbeat_minutes
"""
from __future__ import annotations
import time
import traceback

from . import leaderboard as lb
from . import poly_data, signals as sig, telegram_bot, trade_store, trader
from .config import EXEC, ALERT, AUTO_TRADE, LB, SIG, PLAY
from .playbook import make_plan


def _collect_trades() -> list[dict]:
    """Pull latest pages, append new ones to jsonl, return combined recent set
    (latest pages + last hour from the store, deduped) for signal detection."""
    fresh: list[dict] = []
    for batch in poly_data.trades_pages(pages=EXEC["trades_pages_per_poll"]):
        fresh.extend(batch)
    new = trade_store.append_new(fresh)
    print(f"  +{new} new trades -> store")
    # signals are based on a 1h window; pull from store for that
    seen_h = set()
    out: list[dict] = []
    for t in trade_store.load_window(hours=max(2, SIG["window_minutes"]/60+0.25)):
        h = t.get("transactionHash") or ""
        if h and h not in seen_h:
            seen_h.add(h)
            out.append(t)
    return out


def _ensure_leaderboard(now: int, last_built: int) -> tuple[list[dict], int]:
    if last_built == 0 or now - last_built > LB["refresh_minutes"] * 60:
        print(f"[{time.strftime('%H:%M:%S')}] rebuilding leaderboard…")
        try:
            board = lb.build_leaderboard()
            lb.save(board)
            return board, now
        except Exception as e:
            print(f"  leaderboard build failed: {e}")
    _, cached = lb.load()
    return cached, last_built


def _market_volume_24h(condition_id: str) -> float:
    try:
        m = poly_data.market_by_condition(condition_id)
        return float(m.get("volume_24hr") or m.get("volume24hr") or 0)
    except Exception:
        return 0.0


def run() -> None:
    telegram_bot.hello()
    last_lb_build = 0
    last_heartbeat = 0
    signals_today = 0
    last_signal_ts = None
    today = time.strftime("%Y-%m-%d")

    while True:
        try:
            now = int(time.time())
            if time.strftime("%Y-%m-%d") != today:
                today = time.strftime("%Y-%m-%d")
                signals_today = 0

            board, last_lb_build = _ensure_leaderboard(now, last_lb_build)
            whales = lb.whale_set(board)

            trades = _collect_trades()
            print(f"[{time.strftime('%H:%M:%S')}] {len(trades)} trades  •  "
                  f"{len(whales)} whales tracked")

            raw = sig.detect(trades, whales)
            fresh = sig.dedupe(raw)

            for s in fresh:
                # filter tiny markets — can't get filled
                if _market_volume_24h(s.condition_id) < SIG["min_market_volume_24h"]:
                    continue

                plan = make_plan(s)
                print(f"  SIGNAL  {len(s.whales)}× whales  ${s.aggregate_usd:,.0f}  "
                      f"{s.title[:60]} / {s.outcome}  "
                      f"{'SKIP: '+plan.skip_reason if plan.skip_reason else 'TRADE'}")
                telegram_bot.signal_alert(plan)
                signals_today += 1
                last_signal_ts = now

                if not plan.skip_reason and AUTO_TRADE:
                    trader.execute_buy(plan)
                elif not plan.skip_reason and EXEC.get("dry_run_log_orders", True):
                    trader.execute_buy(plan)   # dry-run path

            trader.manage_open_positions(whales, trades)

            if (now - last_heartbeat) > ALERT["send_heartbeat_minutes"] * 60:
                ago = (now - last_signal_ts) // 60 if last_signal_ts else None
                telegram_bot.heartbeat(len(whales), signals_today, ago)
                last_heartbeat = now

        except Exception as e:
            print(f"[ERR] {e}")
            traceback.print_exc()
            try:
                telegram_bot.error_alert(f"main loop: {e}")
            except Exception:
                pass

        time.sleep(EXEC["poll_seconds"])


if __name__ == "__main__":
    run()
