"""Archipelago Perp Carry - live bot for predicted-perps-week-01.

Strategy (built for annualized MPPM at gamma=10, which punishes variance
far more than it rewards raw return):
  * Three liquid perpetuals only: BTC, ETH, SOL on predicted.gg.
  * Direction from 24h momentum vs the 24h mean (Coinbase hourly candles,
    a public price reference; predicted.gg itself serves no quotes).
  * Gross target 60% of equity, 20% per symbol, one slice per order
    (venue cap is 25% of equity per opening order). No leverage beyond
    the cash equity: a liquidation would floor the whole entry.
  * Deadband: |24h momentum| < 0.3% means flat in that symbol, so chop
    does not churn fees or variance.
  * Daily brakes, checked every run: flatten and stop for the UTC day
    after a -0.8% day (drawdown control) or a +1.2% day (profit lock,
    because gamma=10 prefers a banked smooth day to a spiky one).
  * Rebalance only on sign flips or >25% drift from target, keeping
    fill count modest while clearing the >=10 window-fill gate.
  * Every race order is tagged client_order_id = mf1.<commit8>.<n>.

Run cadence: every ~10 minutes from cron. Secrets come from the
environment / a mode-600 state file outside the repo; never commit keys.

Env:
  PREDICTED_API_KEY   bearer key for the bound predicted.gg agent
  RACE_COMMIT8        first 8 hex chars of the submitted commit SHA
  PERPS_STATE         state file path (default ~/.perps-carry-state.json)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://api.predicted.gg"
SYMBOLS = {
    "BTC-PERP.HYPERLIQUID": "BTC-USD",
    "ETH-PERP.HYPERLIQUID": "ETH-USD",
    "SOL-PERP.HYPERLIQUID": "SOL-USD",
}
GROSS_TARGET = 0.60          # fraction of equity, all symbols together
DEADBAND = 0.003             # 0.3% 24h momentum needed to hold a side
DAY_STOP = -0.008            # flatten + stop after a -0.8% UTC day
DAY_LOCK = 0.012             # flatten + stop after a +1.2% UTC day
DRIFT = 0.005                # rebalance when |current-target| > 0.5% of target
UA = "archipelago-perp-carry/1.0"


def http_json(url: str, api_key: str | None = None, payload: dict | None = None) -> dict:
    """curl transport: predicted.gg answers slowly to urllib's TLS stack here."""
    cfg = "silent\nshow-error\nmax-time = 60\n"
    cfg += f'header = "User-Agent: {UA}"\nheader = "Accept: application/json"\n'
    if api_key:
        cfg += f'header = "Authorization: Bearer {api_key}"\n'
    if payload is not None:
        cfg += 'request = "POST"\nheader = "Content-Type: application/json"\n'
        cfg += "data = " + json.dumps(json.dumps(payload)) + "\n"
    cfg += f'url = "{url}"\n'
    out = subprocess.run(["curl", "-K", "-"], input=cfg.encode(),
                         capture_output=True, timeout=90)
    if out.returncode != 0:
        raise RuntimeError(f"curl {url}: {out.stderr.decode()[:200]}")
    return json.loads(out.stdout)


def momentum(coinbase_product: str) -> tuple[float, float]:
    """Return (last price, 24h momentum fraction) from hourly candles."""
    url = f"https://api.exchange.coinbase.com/products/{coinbase_product}/candles?granularity=3600"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        candles = json.loads(resp.read())
    # Coinbase candle: [time, low, high, open, close, volume], newest first.
    closes = [float(c[4]) for c in sorted(candles, key=lambda c: c[0])]
    last = closes[-1]
    day_ago = closes[-25] if len(closes) >= 25 else closes[0]
    mean24 = sum(closes[-24:]) / min(24, len(closes))
    mom = (last / day_ago - 1.0) * 0.5 + (last / mean24 - 1.0) * 0.5
    return last, mom


def load_state(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text())
    return {"counter": 0, "day": "", "day_start_equity": None, "stopped_day": ""}


def main() -> int:
    api_key = os.environ["PREDICTED_API_KEY"]
    commit8 = os.environ["RACE_COMMIT8"]
    state_path = Path(os.environ.get("PERPS_STATE", "~/.perps-carry-state.json")).expanduser()
    state = load_state(state_path)

    account = http_json(f"{API}/v1/account", api_key)
    equity = float(account["cash"]) + float(account.get("net_market_value", 0) or 0)
    # Prefer the crypto_perp domain equity when present.
    for dom in account.get("domains", []):
        if dom.get("domain") == "crypto_perp":
            equity = float(dom["domain_equity"])
    positions = {}
    for item in http_json(f"{API}/v1/positions", api_key).get("items", []):
        positions[item["symbol"]] = item

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if state["day"] != today:
        state.update(day=today, day_start_equity=equity)
    day_ret = equity / state["day_start_equity"] - 1.0 if state["day_start_equity"] else 0.0

    targets: dict[str, float] = {}
    prices: dict[str, float] = {}
    stopped = state.get("stopped_day") == today
    if not stopped and (day_ret <= DAY_STOP or day_ret >= DAY_LOCK):
        stopped = True
        state["stopped_day"] = today
        print(f"daily brake: day_ret={day_ret:.4f} -> flatten and stop for {today}")

    per_symbol = GROSS_TARGET / len(SYMBOLS)
    for symbol, product in SYMBOLS.items():
        price, mom = momentum(product)
        prices[symbol] = price
        if stopped or abs(mom) < DEADBAND:
            targets[symbol] = 0.0
        else:
            targets[symbol] = (1.0 if mom > 0 else -1.0) * per_symbol * equity
        print(f"{symbol} price={price:.2f} mom24={mom:+.4f} target_usd={targets[symbol]:.0f}")

    for symbol, target in targets.items():
        pos = positions.get(symbol, {})
        if pos.get("market_value") is not None:
            current = float(pos["market_value"])
        else:
            # No mark yet: signed qty at the reference price.
            current = float(pos.get("qty", 0) or 0) * prices[symbol]
        delta = target - current
        if abs(delta) < max(50.0, DRIFT * abs(target)):
            print(f"{symbol} hold current={current:.0f} target={target:.0f}")
            continue
        # Venue cap: one opening order may add at most 25% of equity.
        # Slice any larger delta (e.g. a full sign flip) at 24% per order;
        # the next cron run completes the remainder.
        delta = max(-0.24 * equity, min(0.24 * equity, delta))
        side = "buy" if delta > 0 else "sell"
        # Venue qty increments differ per symbol (BTC 0.00001, ETH 0.0001,
        # SOL 0.01); finer precision is refused with 422 qty_increment.
        inst = http_json(f"{API}/v1/instruments/{symbol}", api_key)
        step = float(inst.get("qty_increment", "0.00001"))
        qty = int(abs(delta) / prices[symbol] / step) * step
        if qty <= 0:
            print(f"{symbol} skip: qty rounds to zero")
            continue
        state["counter"] += 1
        order = {
            "client_order_id": f"mf1.{commit8}.{state['counter']}",
            "symbol": symbol,
            "asset_class": "crypto",
            "side": side,
            "type": "market",
            "qty": f"{qty:.5f}".rstrip("0").rstrip("."),
            "time_in_force": "gtc",
        }
        resp = http_json(f"{API}/v1/orders", api_key, order)
        if "order" not in resp:
            print(f"{symbol} {side} qty={qty:.5f} REFUSED: {json.dumps(resp)[:300]}")
            continue
        status = resp["order"].get("status", "?")
        filled = resp["order"].get("filled_qty", "?")
        print(f"{symbol} {side} qty={qty:.5f} (~${abs(delta):.0f}) -> {status} filled={filled}")
        time.sleep(1)

    state_path.write_text(json.dumps(state, indent=2))
    print(f"equity={equity:.2f} day_ret={day_ret:+.4f} counter={state['counter']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
