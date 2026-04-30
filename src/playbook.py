"""Per-signal trading rules — the 'how to trade' baked into every alert.

The playbook is intentionally simple and explicit. Every alert shows the
exact entry, TP, SL, and exit triggers. You can read an alert and act
manually, or AUTO_TRADE=true to fire it.
"""
from __future__ import annotations
from dataclasses import dataclass

from . import poly_data
from .config import PLAY
from .signals import Signal


@dataclass
class Plan:
    signal:        Signal
    entry_price:   float          # planned limit price (ask + 1 tick to ensure fill)
    size_usd:      float
    size_shares:   float
    tp_price:      float
    sl_price:      float
    max_hold_hours: int
    skip_reason:   str | None = None   # if non-None, do not enter
    best_bid:      float = 0.0
    best_ask:      float = 0.0


def make_plan(s: Signal) -> Plan:
    bid, ask = poly_data.best_prices(s.asset)
    size_usd = float(PLAY["position_size_usd"])

    skip = None
    if ask <= 0:
        skip = "no asks on book"
    elif ask >= 0.99:
        skip = f"ask too high ({ask:.2f}) — no upside"
    else:
        slip = (ask - s.avg_whale_price) / max(s.avg_whale_price, 1e-6)
        if slip > PLAY["entry_slippage_pct"]:
            skip = (f"slippage {slip*100:.1f}% > limit "
                    f"{PLAY['entry_slippage_pct']*100:.1f}% "
                    f"(whale_avg={s.avg_whale_price:.3f}, ask={ask:.3f})")

    entry = ask
    shares = round(size_usd / entry, 2) if entry > 0 else 0
    return Plan(
        signal         = s,
        entry_price    = entry,
        size_usd       = size_usd,
        size_shares    = shares,
        tp_price       = round(entry * (1 + PLAY["tp_pct"]), 3),
        sl_price       = round(entry * (1 - PLAY["sl_pct"]), 3),
        max_hold_hours = int(PLAY["max_hold_hours"]),
        skip_reason    = skip,
        best_bid       = bid,
        best_ask       = ask,
    )
