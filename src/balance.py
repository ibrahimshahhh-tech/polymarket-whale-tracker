"""Check the funder's on-chain balances + Polymarket value.

Run: python3 -m src.balance
"""
from __future__ import annotations
import requests

from .config import POLY_FUNDER

RPC = "https://polygon.drpc.org"
USDC_E   = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"   # bridged
USDC_NEW = "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359"   # native

def _erc20_balance(token: str, owner: str) -> float:
    data = "0x70a08231" + owner.lower().replace("0x", "").rjust(64, "0")
    r = requests.post(RPC, timeout=10, json={
        "jsonrpc":"2.0","id":1,"method":"eth_call",
        "params":[{"to": token, "data": data},"latest"]
    }).json()
    return int(r["result"], 16) / 1e6

def _native_balance(addr: str) -> float:
    r = requests.post(RPC, timeout=10, json={
        "jsonrpc":"2.0","id":1,"method":"eth_getBalance",
        "params":[addr,"latest"]
    }).json()
    return int(r["result"], 16) / 1e18

def _is_proxy(addr: str) -> bool:
    r = requests.post(RPC, timeout=10, json={
        "jsonrpc":"2.0","id":1,"method":"eth_getCode",
        "params":[addr,"latest"]
    }).json()
    return "44e999d5c2f66ef0861317f9a4805ac2e90aeb4f" in r.get("result","").lower()

def _poly_value(addr: str) -> float:
    r = requests.get("https://data-api.polymarket.com/value",
                     params={"user": addr}, timeout=10).json()
    if isinstance(r, list) and r:
        return float(r[0].get("value", 0))
    return 0.0

def report() -> None:
    a = POLY_FUNDER
    print(f"funder: {a}")
    print(f"  Polymarket proxy contract: {'YES' if _is_proxy(a) else 'NO  ⚠️'}")
    print(f"  USDC.e (bridged, what Polymarket uses): ${_erc20_balance(USDC_E, a):,.4f}")
    print(f"  USDC (native):                          ${_erc20_balance(USDC_NEW, a):,.4f}")
    print(f"  MATIC (NOT needed — Polymarket is gasless): {_native_balance(a):.4f}")
    print(f"  Polymarket positions value:             ${_poly_value(a):,.2f}")

if __name__ == "__main__":
    report()
