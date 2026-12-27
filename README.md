# Archipelago Perp Carry

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/Pras454/archipelago-perp-carry/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/Pras454/archipelago-perp-carry/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

Live crypto perpetuals bot for the predicted.gg seven-day race
(`predicted-perps-week-01`), scored by annualized MPPM at gamma = 10.

## Strategy

Gamma = 10 punishes variance far more than it rewards raw return, so this
bot is built for a smooth, bankable equity curve rather than a spiky one:

- **Three liquid perps only** — BTC, ETH, SOL (`*-PERP.HYPERLIQUID`).
- **Direction** from 24h momentum blended with distance from the 24h mean
  (Coinbase hourly candles as the public price reference; predicted.gg
  serves no quotes).
- **Sizing** — 60% gross target, 20% of equity per symbol, one slice per
  order (venue cap: 25% of equity per opening order). No leverage beyond
  cash equity, so liquidation (which floors the entry) is not in play.
- **Deadband** — under 0.3% 24h momentum a symbol stays flat; chop does
  not churn fees or variance.
- **Daily brakes** — flatten and stop for the UTC day after −0.8%
  (drawdown control) or +1.2% (profit lock: gamma = 10 prefers a banked
  smooth day).
- **Rebalance discipline** — trade only on sign flips or >25% drift from
  target, keeping fills modest while clearing the ≥10 window-fill gate.
- **Tagging** — every race order carries `client_order_id = mf1.<commit8>.<n>`.

## Layout

- `main.py` — sandbox entrypoint: copies `PREDICTED.json` to `/output/`.
- `bot.py` — the live trading loop (run every ~10 minutes from cron).
- `PREDICTED.json` — bind-by-receipt file linking the predicted.gg agent
  `archipelago-perp-carry` to this make.fun entry.

Secrets (the predicted.gg API key) live outside the repo in a mode-600
file and reach `bot.py` via the environment; nothing secret is committed.
