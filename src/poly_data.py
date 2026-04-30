"""Read-only Polymarket data client (Gamma + Data + CLOB read endpoints).

No authentication needed for any of these. Polymarket leaves the data plane
fully open; auth is only for placing/cancelling orders on CLOB.
"""
import time
from typing import Iterator
import requests

DATA_API  = "https://data-api.polymarket.com"
GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API  = "https://clob.polymarket.com"

UA = {"User-Agent": "poly_bot/1.0"}


def _get(url: str, params: dict | None = None, retries: int = 3,
         allow_4xx: bool = False) -> dict | list:
    for i in range(retries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=15)
            if 400 <= r.status_code < 500:
                if allow_4xx:
                    return []
                # most 4xx here mean "out of range" for offset/limit — stop
                return []
            r.raise_for_status()
            return r.json()
        except requests.HTTPError:
            if i == retries - 1:
                return []
            time.sleep(1.5 ** i)
        except Exception:
            if i == retries - 1:
                return []
            time.sleep(1.5 ** i)
    return []


# ── trades stream ────────────────────────────────────────────────────
def recent_trades(limit: int = 500, offset: int = 0, min_size: float = 0) -> list[dict]:
    """Each item: proxyWallet, side, asset, conditionId, size, price, timestamp,
    title, slug, outcome, outcomeIndex, name (username), pseudonym."""
    p = {"limit": limit, "offset": offset}
    if min_size:
        p["min_size"] = min_size
    out = _get(f"{DATA_API}/trades", p)
    return out if isinstance(out, list) else []


def trades_pages(pages: int = 4, page_size: int = 500) -> Iterator[list[dict]]:
    for i in range(pages):
        batch = recent_trades(limit=page_size, offset=i * page_size)
        if not batch:
            return
        yield batch


# ── per-user ─────────────────────────────────────────────────────────
def user_positions(addr: str, limit: int = 100) -> list[dict]:
    out = _get(f"{DATA_API}/positions", {"user": addr, "limit": limit})
    return out if isinstance(out, list) else []


def user_activity(addr: str, limit: int = 100) -> list[dict]:
    out = _get(f"{DATA_API}/activity", {"user": addr, "limit": limit})
    return out if isinstance(out, list) else []


def user_value(addr: str) -> float:
    out = _get(f"{DATA_API}/value", {"user": addr})
    if isinstance(out, list) and out:
        return float(out[0].get("value", 0))
    if isinstance(out, dict):
        return float(out.get("value", 0))
    return 0.0


# ── markets ──────────────────────────────────────────────────────────
def market_by_condition(condition_id: str) -> dict:
    return _get(f"{CLOB_API}/markets/{condition_id}")


def gamma_markets(active=True, closed=False, limit=50, order="volume24hr",
                  ascending=False) -> list[dict]:
    p = {"active": str(active).lower(), "closed": str(closed).lower(),
         "limit": limit, "order": order, "ascending": str(ascending).lower()}
    out = _get(f"{GAMMA_API}/markets", p)
    return out if isinstance(out, list) else []


def market_holders(condition_id: str, limit: int = 50) -> list[dict]:
    out = _get(f"{DATA_API}/holders", {"market": condition_id, "limit": limit})
    return out if isinstance(out, list) else []


# ── prices / orderbook ───────────────────────────────────────────────
def price_history(token_id: str, interval: str = "1w", fidelity: int = 60) -> list[dict]:
    out = _get(f"{CLOB_API}/prices-history",
               {"market": token_id, "interval": interval, "fidelity": fidelity})
    return out.get("history", []) if isinstance(out, dict) else []


def orderbook(token_id: str) -> dict:
    return _get(f"{CLOB_API}/book", {"token_id": token_id})


def best_prices(token_id: str) -> tuple[float, float]:
    """Returns (best_bid, best_ask). 0.0 if missing."""
    ob = orderbook(token_id)
    bids = ob.get("bids") or []
    asks = ob.get("asks") or []
    bb = float(bids[0]["price"]) if bids else 0.0
    ba = float(asks[0]["price"]) if asks else 0.0
    return bb, ba


def tokens_for_condition(condition_id: str) -> list[dict]:
    """Returns [{token_id, outcome, outcomeIndex, ...}]."""
    m = market_by_condition(condition_id)
    return m.get("tokens", []) if isinstance(m, dict) else []
