"""Consensus detector.

A signal fires when ≥`min_whales` distinct top-N traders enter the same
(conditionId, outcomeIndex) within `window_minutes` and the aggregate
USD ≥ `min_consensus_usd`. We dedupe per market with a cooldown.
"""
from __future__ import annotations
import json
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .config import DATA, SIG


@dataclass
class Signal:
    condition_id: str
    asset: str               # token_id (the outcome side)
    outcome: str             # "Yes" / "No" / team name
    outcome_index: int
    title: str
    slug: str
    whales: list[dict]       # [{wallet, name, usd, price, ts, side}, ...]
    aggregate_usd: float
    avg_whale_price: float
    first_ts: int
    last_ts: int

    def market_key(self) -> str:
        return f"{self.condition_id}:{self.outcome_index}"


def _key(t: dict) -> str:
    return f"{t.get('conditionId')}:{t.get('outcomeIndex')}"


def detect(trades: list[dict], whales: set[str]) -> list[Signal]:
    """Pure function — given a trade window and whale wallet set, emit signals."""
    window  = SIG["window_minutes"] * 60
    min_n   = SIG["min_whales"]
    min_usd = SIG["min_consensus_usd"]
    now     = time.time()

    # group whale BUYs by (conditionId, outcomeIndex)
    by_market: dict[str, list[dict]] = defaultdict(list)
    for t in trades:
        if (t.get("side") or "").upper() != "BUY":
            continue
        w = (t.get("proxyWallet") or "").lower()
        if w not in whales:
            continue
        ts = float(t.get("timestamp", 0))
        if now - ts > window:
            continue
        usd = float(t.get("size", 0)) * float(t.get("price", 0))
        by_market[_key(t)].append({
            "wallet": w,
            "name":   t.get("name") or t.get("pseudonym") or w[:10],
            "usd":    usd,
            "price":  float(t.get("price", 0)),
            "size":   float(t.get("size", 0)),
            "ts":     int(ts),
            "side":   "BUY",
            "asset":  t.get("asset"),
            "title":  t.get("title"),
            "slug":   t.get("slug"),
            "outcome":t.get("outcome"),
            "conditionId": t.get("conditionId"),
            "outcomeIndex":t.get("outcomeIndex"),
        })

    signals: list[Signal] = []
    for mkey, evs in by_market.items():
        wallets = {e["wallet"] for e in evs}
        if len(wallets) < min_n:
            continue
        agg = sum(e["usd"] for e in evs)
        if agg < min_usd:
            continue
        # one entry per wallet (largest)
        per_w: dict[str, dict] = {}
        for e in evs:
            cur = per_w.get(e["wallet"])
            if not cur or e["usd"] > cur["usd"]:
                per_w[e["wallet"]] = e
        whales_list = sorted(per_w.values(), key=lambda e: -e["usd"])
        first = min(e["ts"] for e in evs)
        last  = max(e["ts"] for e in evs)
        avg_p = sum(e["price"] * e["usd"] for e in whales_list) / max(agg, 1e-9)
        s0 = whales_list[0]
        signals.append(Signal(
            condition_id  = s0["conditionId"],
            asset         = s0["asset"],
            outcome       = s0["outcome"] or "",
            outcome_index = int(s0["outcomeIndex"] or 0),
            title         = s0["title"] or "",
            slug          = s0["slug"] or "",
            whales        = whales_list,
            aggregate_usd = agg,
            avg_whale_price = avg_p,
            first_ts      = first,
            last_ts       = last,
        ))
    return sorted(signals, key=lambda s: -s.aggregate_usd)


# ── dedup ────────────────────────────────────────────────────────────
_SEEN_PATH = DATA / "seen_signals.json"


def _load_seen() -> dict[str, int]:
    if not _SEEN_PATH.exists():
        return {}
    try:
        return json.loads(_SEEN_PATH.read_text())
    except Exception:
        return {}


def _save_seen(seen: dict[str, int]) -> None:
    _SEEN_PATH.write_text(json.dumps(seen))


def dedupe(signals: list[Signal]) -> list[Signal]:
    cool = SIG["cooldown_minutes_per_market"] * 60
    now  = int(time.time())
    seen = _load_seen()
    fresh: list[Signal] = []
    for s in signals:
        k = s.market_key()
        if now - seen.get(k, 0) < cool:
            continue
        fresh.append(s)
        seen[k] = now
    # purge entries older than 7d to keep file small
    seen = {k: v for k, v in seen.items() if now - v < 7 * 86400}
    _save_seen(seen)
    return fresh
