"""Hard caps that gate execution. None of this is fancy — it just prevents
the bot from running off a cliff on a bad day.
"""
from __future__ import annotations
import json
import time
from pathlib import Path

from .config import DATA, PLAY


_STATE = DATA / "risk_state.json"


def _load() -> dict:
    if not _STATE.exists():
        return {"day": "", "realized_loss_usd": 0.0, "open_positions": {}}
    return json.loads(_STATE.read_text())


def _save(s: dict) -> None:
    _STATE.write_text(json.dumps(s, indent=2))


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def _refresh_day(s: dict) -> dict:
    if s.get("day") != _today():
        s["day"] = _today()
        s["realized_loss_usd"] = 0.0
    return s


def can_open_new() -> tuple[bool, str]:
    s = _refresh_day(_load())
    if len(s["open_positions"]) >= PLAY["max_open_positions"]:
        return False, f"max_open_positions reached ({PLAY['max_open_positions']})"
    if s["realized_loss_usd"] >= PLAY["daily_loss_usd_cap"]:
        return False, (f"daily loss cap hit "
                       f"(${s['realized_loss_usd']:.0f} / ${PLAY['daily_loss_usd_cap']})")
    _save(s)
    return True, ""


def record_open(market_key: str, entry_price: float, size_shares: float, plan_dict: dict) -> None:
    s = _refresh_day(_load())
    s["open_positions"][market_key] = {
        "opened_ts":   int(time.time()),
        "entry_price": entry_price,
        "size_shares": size_shares,
        "plan":        plan_dict,
    }
    _save(s)


def record_close(market_key: str, exit_price: float) -> float:
    s = _refresh_day(_load())
    pos = s["open_positions"].pop(market_key, None)
    if not pos:
        _save(s)
        return 0.0
    pnl = (exit_price - pos["entry_price"]) * pos["size_shares"]
    if pnl < 0:
        s["realized_loss_usd"] += -pnl
    _save(s)
    return pnl


def open_positions() -> dict:
    return _refresh_day(_load())["open_positions"]
