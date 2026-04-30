"""Telegram alerter. Synchronous wrapper around python-telegram-bot's HTTP API.

We avoid the heavy async Application machinery — just POST to sendMessage.
That keeps the main loop simple and lets us alert from anywhere.
"""
from __future__ import annotations
import datetime as dt
import time
import requests

from .config import TG_BOT_TOKEN, TG_CHAT_ID, ALERT, AUTO_TRADE
from .playbook import Plan
from .signals import Signal


_API = f"https://api.telegram.org/bot{TG_BOT_TOKEN}"


def _send(text: str, disable_preview: bool = True) -> bool:
    """Returns True iff Telegram accepted the message. Prints the real error
    on failure — silent failures are how the previous build looked fine while
    delivering nothing."""
    if ALERT.get("quiet_hours_local"):
        h = dt.datetime.now().hour
        if h in ALERT["quiet_hours_local"]:
            return False
    try:
        r = requests.post(
            f"{_API}/sendMessage",
            json={
                "chat_id": TG_CHAT_ID,
                "text": text,
                "parse_mode": "Markdown",
                "disable_web_page_preview": disable_preview,
            },
            timeout=10,
        )
        body = {}
        try:
            body = r.json()
        except Exception:
            pass
        if r.status_code != 200 or not body.get("ok"):
            print(f"[tg] send FAILED ({r.status_code}): {body or r.text[:200]}")
            return False
        return True
    except Exception as e:
        print(f"[tg] send error: {e}")
        return False


def hello() -> None:
    _send(
        "🤖 *poly_bot online*\n"
        f"AUTO_TRADE = `{AUTO_TRADE}`\n"
        f"started {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}"
    )


def heartbeat(top_n: int, signals_today: int, last_signal_ago_min: int | None) -> None:
    last = f"{last_signal_ago_min}min ago" if last_signal_ago_min is not None else "—"
    _send(
        f"💓 heartbeat • top {top_n} whales tracked • "
        f"{signals_today} signals today • last: {last}"
    )


def signal_alert(plan: Plan) -> None:
    s = plan.signal
    whale_lines = "\n".join(
        f"  • {w['name']:<14} ${w['usd']:>8,.0f} @ {w['price']:.3f}  "
        f"({_ago(w['ts'])})"
        for w in s.whales[:6]
    )
    extra = "" if len(s.whales) <= 6 else f"  …and {len(s.whales)-6} more\n"

    spread = (plan.best_ask - plan.best_bid) if plan.best_ask and plan.best_bid else 0
    book_line = (f"book: bid `{plan.best_bid:.3f}` / ask `{plan.best_ask:.3f}` "
                 f"(spread {spread*100:.1f}c)" if plan.best_ask else "book: empty")

    if plan.skip_reason:
        body = (
            f"🐋 *WHALE CONSENSUS — but skip*\n"
            f"*{s.title}*\n"
            f"side: *{s.outcome}* "
            f"({len(s.whales)} whales, ${s.aggregate_usd:,.0f}, "
            f"avg {s.avg_whale_price:.3f})\n"
            f"{book_line}\n"
            f"⚠️ skip: _{plan.skip_reason}_\n\n"
            f"*whales*:\n{whale_lines}\n{extra}"
        )
    else:
        body = (
            f"🐋 *WHALE CONSENSUS — TRADE*\n"
            f"*{s.title}*\n"
            f"side: *{s.outcome}* — "
            f"{len(s.whales)} whales loaded ${s.aggregate_usd:,.0f}\n"
            f"whale avg: `{s.avg_whale_price:.3f}` • "
            f"{book_line}\n\n"
            f"*plan*\n"
            f"  BUY {plan.size_shares:.2f} shares @ `{plan.entry_price:.3f}` "
            f"(=${plan.size_usd:.0f})\n"
            f"  TP `{plan.tp_price:.3f}` (+{int(plan.tp_price/plan.entry_price*100-100)}%)  •  "
            f"SL `{plan.sl_price:.3f}` (-{int(100-plan.sl_price/plan.entry_price*100)}%)\n"
            f"  max hold: {plan.max_hold_hours}h\n\n"
            f"*whales*:\n{whale_lines}\n{extra}"
            f"_market: polymarket.com/event/{s.slug}_"
        )
    _send(body)


def execution_log(text: str) -> None:
    _send(f"⚙️ {text}")


def error_alert(text: str) -> None:
    _send(f"🚨 {text}")


def _ago(ts: int) -> str:
    s = max(0, int(time.time() - ts))
    if s < 60:  return f"{s}s ago"
    if s < 3600: return f"{s//60}m ago"
    return f"{s//3600}h{(s%3600)//60}m ago"
