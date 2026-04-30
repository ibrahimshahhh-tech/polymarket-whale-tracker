"""Honest edge sweep: given $11 on Binance, what strategy actually makes money?

Pulls real 30-day hourly + 90-day daily BTCUSDT candles from Binance public
data (no auth needed), then paper-tests every simple strategy category
against them. Reports:
  - win rate
  - avg return per trade
  - sharpe-ish
  - max drawdown
  - expected $ P&L on $11 equity at various leverages

No theory, only numbers.
"""
from __future__ import annotations
import math
import statistics
import time
import requests


def klines(symbol: str, interval: str, limit: int = 500) -> list[list]:
    r = requests.get(
        "https://api.binance.com/api/v3/klines",
        params={"symbol": symbol, "interval": interval, "limit": limit},
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def fees(notional: float, leverage: float = 1.0) -> float:
    """Binance futures: 0.05% maker / 0.05% taker open+close = 0.10% roundtrip.
    Plus ~0.05% slippage on $11 account (small book impact). Call it 0.15%."""
    return notional * leverage * 0.0015


def _summary(pnls: list[float], label: str) -> dict:
    if not pnls:
        return {"label": label, "n": 0, "wr": 0, "avg": 0, "sum": 0, "md": 0}
    wins = [p for p in pnls if p > 0]
    eq, peak, md = 0.0, 0.0, 0.0
    for p in pnls:
        eq += p
        peak = max(peak, eq)
        md = min(md, eq - peak)
    return {
        "label": label, "n": len(pnls), "wr": len(wins) / len(pnls),
        "avg": statistics.mean(pnls), "sum": sum(pnls), "md": md,
        "median": statistics.median(pnls),
    }


# ── strategy primitives (all return list of per-trade % returns) ────
def strat_hodl(c: list[list]) -> list[float]:
    """Buy-and-hold baseline over entire window."""
    open_p = float(c[0][1])
    close_p = float(c[-1][4])
    return [(close_p - open_p) / open_p]


def strat_weekly_hodl(c: list[list]) -> list[float]:
    """Buy every Sun 00:00 close, sell 7 days later (approximation on hourly)."""
    out = []
    step = 24 * 7
    for i in range(0, len(c) - step, step):
        p0 = float(c[i][4])
        p1 = float(c[i + step][4])
        out.append((p1 - p0) / p0)
    return out


def strat_breakout_24h(c: list[list]) -> list[float]:
    """Long when close > max(prev 24 highs); exit at +2% TP, -1% SL, or 24h."""
    out = []
    in_pos = None
    for i in range(24, len(c) - 1):
        h24 = max(float(c[j][2]) for j in range(i - 24, i))
        close = float(c[i][4])
        if in_pos is None:
            if close > h24:
                in_pos = {"entry": close, "entry_i": i}
        else:
            hi = float(c[i][2]); lo = float(c[i][3])
            ret = None
            if hi >= in_pos["entry"] * 1.02:  ret = 0.02
            elif lo <= in_pos["entry"] * 0.99: ret = -0.01
            elif i - in_pos["entry_i"] >= 24:  ret = (close - in_pos["entry"]) / in_pos["entry"]
            if ret is not None:
                out.append(ret - 0.0015)  # fees
                in_pos = None
    return out


def strat_mean_rev(c: list[list]) -> list[float]:
    """Long after -2% drop in 6h, TP +1%, SL -1%, 12h timeout."""
    out = []
    in_pos = None
    for i in range(6, len(c) - 1):
        close = float(c[i][4])
        past = float(c[i-6][4])
        if in_pos is None:
            if close < past * 0.98:
                in_pos = {"entry": close, "entry_i": i}
        else:
            hi = float(c[i][2]); lo = float(c[i][3])
            ret = None
            if hi >= in_pos["entry"] * 1.01:  ret = 0.01
            elif lo <= in_pos["entry"] * 0.99: ret = -0.01
            elif i - in_pos["entry_i"] >= 12:  ret = (close - in_pos["entry"]) / in_pos["entry"]
            if ret is not None:
                out.append(ret - 0.0015)
                in_pos = None
    return out


def strat_funding_arb(c: list[list]) -> list[float]:
    """Static: funding on BTCUSDT is ~+0.01%/8h. Delta-neutral = 0.03%/day."""
    days = len(c) / 24
    weekly_yield = 0.0003 * 7
    return [weekly_yield] * max(1, int(days / 7))


def strat_grid_sideways(c: list[list]) -> list[float]:
    """Very rough grid proxy: count number of ±1% swings, each nets 0.4% after fees.
    Real grid bot would do similar but automated."""
    out = []
    anchor = float(c[0][4])
    for k in c[1:]:
        close = float(k[4])
        move = (close - anchor) / anchor
        if abs(move) >= 0.01:
            out.append(0.004)  # 0.4% per grid fill after fees
            anchor = close
    return out


# ── main sweep ──────────────────────────────────────────────────────
def sweep() -> None:
    print("pulling BTC 30d hourly + 90d daily from Binance…")
    c1h  = klines("BTCUSDT", "1h", 720)    # 30 days
    c1d  = klines("BTCUSDT", "1d", 90)     # 90 days
    print(f"  BTC hourly: {len(c1h)} bars  (latest close ${float(c1h[-1][4]):,.0f})")
    first_price = float(c1h[0][1])
    last_price  = float(c1h[-1][4])
    real_move = (last_price - first_price) / first_price * 100
    print(f"  BTC 30d realized move: {real_move:+.2f}%")
    vol_1d = statistics.stdev([
        (float(c1d[i][4]) - float(c1d[i-1][4])) / float(c1d[i-1][4])
        for i in range(1, len(c1d))
    ]) * 100
    print(f"  BTC daily vol (90d): {vol_1d:.2f}%")

    print("\n" + "=" * 74)
    print(f"{'strategy':<28} {'n':>4} {'WR':>6} {'avg%':>7} {'sum%':>7} {'MD%':>7}")
    print("=" * 74)

    results = []
    for name, fn in [
        ("hodl-whole-30d-baseline", strat_hodl),
        ("weekly-hodl (7d rotations)", strat_weekly_hodl),
        ("24h-breakout +2%TP/-1%SL",  strat_breakout_24h),
        ("mean-rev -2% drop in 6h",   strat_mean_rev),
        ("grid ±1% sideways proxy",   strat_grid_sideways),
        ("funding-arb delta-neutral", strat_funding_arb),
    ]:
        pnls = fn(c1h)
        s = _summary(pnls, name)
        results.append(s)
        print(f"{name:<28} {s['n']:>4} {s['wr']*100:>5.1f}% "
              f"{s['avg']*100:>6.2f}% {s['sum']*100:>6.2f}% {s['md']*100:>6.2f}%")

    print("=" * 74)
    print("\n$11 equity — expected weekly outcome by path (at implied leverage):")
    print("-" * 74)
    # translate sum% to $ on $11, rounded to 7-day equivalent
    for s in results:
        if s["n"] == 0:
            continue
        # rescale sum to 1 week
        if s["label"] == "hodl-whole-30d-baseline":
            weekly_ret = s["sum"] / 30 * 7
        elif s["label"] == "weekly-hodl (7d rotations)":
            weekly_ret = s["avg"]
        elif s["label"] == "funding-arb delta-neutral":
            weekly_ret = s["avg"]
        else:
            # assume signals spread over 30d; scale sum to 7d
            weekly_ret = s["sum"] / 30 * 7
        for lev in [1, 5, 20]:
            exp = 11 * weekly_ret * lev
            print(f"  {s['label']:<28} {lev:>3}x  expected: ${exp:+.2f}   "
                  f"worst-case MD: ${11 * s['md'] * lev:+.2f}")
        print()


if __name__ == "__main__":
    sweep()
