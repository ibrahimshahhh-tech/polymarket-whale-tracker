"""CLOB execution. Wraps py-clob-client.

Auth model for proxy-funded accounts (which is what you have):
  L1 = funder address (`POLY_FUNDER`) holds the USDC
  L2 = signer (`POLY_SIGNER_ADDRESS`) signs orders with `POLY_PRIVATE_KEY`
  signature_type = 1   (POLY_PROXY)

Orders are gasless (relayed). Everything goes through clob.polymarket.com.
"""
from __future__ import annotations
import time
from typing import Any

from .config import (POLY_FUNDER, POLY_PRIVATE_KEY, AUTO_TRADE, EXEC, LOGS)
from .playbook import Plan
from . import poly_data, risk, telegram_bot


_CLIENT = None


def _client():
    """Lazy-init so the bot can run alerts-only without ever touching the key."""
    global _CLIENT
    if _CLIENT is not None:
        return _CLIENT
    from py_clob_client.client import ClobClient
    from py_clob_client.constants import POLYGON

    c = ClobClient(
        host         = "https://clob.polymarket.com",
        key          = POLY_PRIVATE_KEY,
        chain_id     = POLYGON,
        signature_type = 1,            # POLY_PROXY
        funder       = POLY_FUNDER,
    )
    creds = c.create_or_derive_api_creds()
    c.set_api_creds(creds)
    _CLIENT = c
    return c


def _log(line: str) -> None:
    (LOGS / "executor.log").open("a").write(
        f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {line}\n"
    )


def execute_buy(plan: Plan) -> dict[str, Any]:
    """Place a BUY (taker GTC at ask) for `plan.size_shares` of `plan.signal.asset`.
    Returns {success, ...}. If AUTO_TRADE is false, logs and returns dry-run."""
    s = plan.signal
    line = (f"BUY  {plan.size_shares:.2f} @ {plan.entry_price:.3f}  "
            f"{s.asset[:10]}…  '{s.title[:50]}' / {s.outcome}")
    if not AUTO_TRADE:
        _log(f"[DRY] {line}")
        return {"success": True, "dry_run": True, "line": line}

    can, why = risk.can_open_new()
    if not can:
        _log(f"[BLOCK] {why}  ({line})")
        telegram_bot.execution_log(f"blocked: {why}")
        return {"success": False, "reason": why}

    try:
        from py_clob_client.clob_types import OrderArgs, OrderType
        c = _client()
        args = OrderArgs(
            price = plan.entry_price,
            size  = plan.size_shares,
            side  = "BUY",
            token_id = s.asset,
        )
        signed = c.create_order(args)
        resp   = c.post_order(signed, OrderType.GTC)
        ok = bool(resp.get("success"))
        _log(f"[LIVE] resp={resp}  ({line})")
        if ok:
            risk.record_open(
                s.market_key(),
                plan.entry_price,
                plan.size_shares,
                {"title": s.title, "outcome": s.outcome,
                 "tp": plan.tp_price, "sl": plan.sl_price,
                 "max_hold_hours": plan.max_hold_hours,
                 "whales": [w["wallet"] for w in s.whales]},
            )
        return resp
    except Exception as e:
        _log(f"[ERR] {e}  ({line})")
        telegram_bot.error_alert(f"order failed: {e}")
        return {"success": False, "error": str(e)}


def execute_sell(market_key: str, asset: str, size_shares: float, price: float) -> dict[str, Any]:
    line = f"SELL {size_shares:.2f} @ {price:.3f}  {asset[:10]}…"
    if not AUTO_TRADE:
        _log(f"[DRY] {line}")
        return {"success": True, "dry_run": True}
    try:
        from py_clob_client.clob_types import OrderArgs, OrderType
        c = _client()
        args = OrderArgs(price=price, size=size_shares, side="SELL", token_id=asset)
        signed = c.create_order(args)
        resp = c.post_order(signed, OrderType.GTC)
        _log(f"[LIVE] resp={resp}  ({line})")
        risk.record_close(market_key, price)
        return resp
    except Exception as e:
        _log(f"[ERR] {e}  ({line})")
        return {"success": False, "error": str(e)}


# ── manage open positions: TP / SL / max_hold / whales-reverse ───────
def manage_open_positions(whale_set: set[str], recent_trades: list[dict]) -> None:
    """Called every loop. Closes positions whose exit conditions are met."""
    open_pos = risk.open_positions()
    if not open_pos:
        return

    # build "whales who SOLD this market in last hour" map
    sells_by_market: dict[str, set[str]] = {}
    cutoff = time.time() - 3600
    for t in recent_trades:
        if (t.get("side") or "").upper() != "SELL":
            continue
        if float(t.get("timestamp", 0)) < cutoff:
            continue
        w = (t.get("proxyWallet") or "").lower()
        if w not in whale_set:
            continue
        k = f"{t.get('conditionId')}:{t.get('outcomeIndex')}"
        sells_by_market.setdefault(k, set()).add(w)

    for mkey, pos in list(open_pos.items()):
        plan = pos["plan"]
        asset = None  # not stored; recover via mkey -> conditionId -> tokens
        try:
            cid, oi = mkey.split(":")
            tokens = poly_data.tokens_for_condition(cid)
            tok = next((t for t in tokens if int(t.get("outcome_index", -1)) == int(oi)), None)
            if not tok:
                continue
            asset = tok["token_id"]
            bid, ask = poly_data.best_prices(asset)
            mid = (bid + ask) / 2 if (bid and ask) else (bid or ask)
            entry = pos["entry_price"]
            held_h = (time.time() - pos["opened_ts"]) / 3600

            reason = None
            if mid >= plan["tp"]:
                reason = f"TP ({mid:.3f} ≥ {plan['tp']:.3f})"
            elif mid <= plan["sl"]:
                reason = f"SL ({mid:.3f} ≤ {plan['sl']:.3f})"
            elif held_h >= plan["max_hold_hours"]:
                reason = f"max_hold ({held_h:.1f}h)"
            else:
                rev = sells_by_market.get(mkey, set())
                # only count reversers who were original whales on this signal
                rev = rev & set(plan.get("whales", []))
                from .config import PLAY
                if len(rev) >= PLAY["exit_if_n_whales_sell"]:
                    reason = f"whales reversed ({len(rev)})"

            if reason:
                exit_price = bid if bid > 0 else mid
                resp = execute_sell(mkey, asset, pos["size_shares"], exit_price)
                pnl = (exit_price - entry) * pos["size_shares"]
                telegram_bot.execution_log(
                    f"closed `{mkey[:14]}…` ({reason}) @ {exit_price:.3f}  "
                    f"P&L ${pnl:+.2f}"
                )
        except Exception as e:
            _log(f"[manage_err] {mkey} {e}")
