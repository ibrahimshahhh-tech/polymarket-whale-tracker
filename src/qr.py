"""Generate deposit QR codes.

These encode YOUR Polymarket funder address. The on-ramp service (Onramp,
Mudrex, etc.) or your Web3 wallet reads them — GPay does NOT scan these
to send USDC. UPI and crypto are separate rails. The on-ramp gives you a
UPI QR for GPay; this QR tells them where to deliver the USDC.
"""
from __future__ import annotations
from pathlib import Path
import qrcode

from .config import POLY_FUNDER, DATA


def _save(payload: str, path: Path, label: str) -> None:
    img = qrcode.make(payload, box_size=8, border=4)
    img.save(path)
    print(f"  {label:<32} → {path}")
    print(f"     payload: {payload}")


def make() -> None:
    out = DATA.parent / "qr"
    out.mkdir(exist_ok=True)

    # 1) plain address — paste into on-ramp service "destination" field
    _save(POLY_FUNDER, out / "deposit_address.png", "deposit_address.png")

    # 2) EIP-681 URL — Web3 wallets (MetaMask, Trust Wallet) recognize this.
    #    Scanning this in MetaMask Mobile pre-fills a USDC.e transfer to the
    #    funder. NOT GPay.
    USDC_E = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"
    eip681 = (f"ethereum:{USDC_E}@137/transfer"
              f"?address={POLY_FUNDER}&uint256=10000000")   # 10 USDC = 10*1e6
    _save(eip681, out / "metamask_send_10usdc.png", "metamask_send_10usdc.png")

    print()
    print(f"  saved to: {out}")


if __name__ == "__main__":
    make()
