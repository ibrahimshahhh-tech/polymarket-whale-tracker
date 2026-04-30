# polymarket-whale-tracker

Builds a **dynamic leaderboard** of the top Polymarket traders by recent USD volume, watches their trades in real time, and fires a signal when ≥N of them concentrate on the same market+outcome inside a short window.

Optionally executes the trade for you via the Polymarket CLOB.

> **Status:** research / personal-use code. Read [DISCLAIMER.md](DISCLAIMER.md) before running anything.

---

## Why dynamic leaderboards

Polymarket has no public leaderboard endpoint. Lifetime PnL whales are often retired — **recent volume is a much better signal**. We rebuild the top-30 every 15 minutes from the public trades API.

## Signal logic

A signal fires when:
- ≥ `min_whales` (default 3) of the current top-30 traders enter the **same market + outcome**
- inside a `window_minutes` window (default 60)
- with aggregate USD ≥ `min_consensus_usd` (default 5,000)
- in a market with `min_market_volume_24h` ≥ 50,000 (so we can actually fill)

## Layout

```
src/
  main.py            entry point: signal loop
  poly_data.py       Polymarket public API (trades, markets, value)
  leaderboard.py     dynamic top-N by recent volume
  signals.py         consensus detector
  playbook.py        per-trade rules (size, TP/SL, max hold)
  trader.py          CLOB order placement
  risk.py            daily loss caps, position caps
  trade_store.py     trade journal (sqlite)
  balance.py         on-chain USDC + Polymarket value report
  telegram_bot.py    alerts
  config.py          env loader
  backtest.py        replay over historical trades
research/            edge sweeps
config.yaml          all knobs
```

## Setup

### 1. Install
```bash
pip install -r requirements.txt
```

### 2. Credentials
```bash
cp .env.example .env
# fill in your Polymarket signer + Telegram
```

You need:
- A Polymarket account (funder address + signer address + private key)
- A relayer API key + auth token (from Polymarket developer portal)
- A Telegram bot token from [@BotFather](https://t.me/botfather)

### 3. Tune `config.yaml`
Edit thresholds: number of whales required, window length, position size, TP/SL, daily loss cap.

By default `AUTO_TRADE=false` — alerts only. Flip to `true` in `.env` once you trust it.

### 4. Run
```bash
./run.sh
# or: python3 -m src.main
```

### 5. Check on-chain balances
```bash
python3 -m src.balance
```

## Honest notes

- This is a "follow the smart money" play — its edge depends on the assumption that the leaderboard tail actually has predictive power. Test on history first.
- `dry_run_log_orders: true` in `config.yaml` prints what *would* be sent, even with `AUTO_TRADE=false`. Use that.
- Polymarket is gasless on Polygon for trading, but you need USDC (not MATIC) on the funder address.

## License

MIT — see [LICENSE](LICENSE).
