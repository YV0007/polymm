# Predict.fun copy-trade review

> Moved into the project 2026-11-26 (D-067). The raw data (7.3 GB) stays in the first run's workspace and is found through
> `DATA_DIR`; the API key stays in that workspace's `.env` and is never copied into the repo. Run from this folder:
>
> ```
> D="$HOME/Library/Application Support/Claude/scratch-workspaces/c47200c9-b2b0-4433-aa99-e18c59ec187b/d42531ee-373f-45ef-8abe-71c898181dc4/scratch-2026-11-08-a028af"
> set -a; . "$D/.env"; set +a; export DATA_DIR="$D/data" REPORTS_DIR="$PWD/out"
> python3 fetch_fills.py                                   # incremental after the first pass
> TAPE_SINCE=2026-11-08T21:00:00Z TAPE_PRE_S=300 TAPE_POST_S=900 TAPE_MAX_MARKETS=600 python3 fetch_tape.py
> python3 analyze.py                                       # ~3 min, 2.1 GB peak
> ```
>
> Verdicts: `verdict_2026-11-08.md` (first review), `verdict_2026-11-26.md` (refresh). The scripts sit flat in this folder (`src/` in the commands below).

Downloads and analyses one Predict.fun trader (BNB Chain prediction market) to decide whether
their trades are worth copy-trading. Read-only: the code only sends `GET` requests and never
creates or cancels orders.

## Setup

```
pip install requests pandas
cp .env.example .env      # then paste your key into PREDICT_API_KEY
```

`.env`:
```
PREDICT_API_KEY=...        # from https://developers.predict.fun - never printed, never committed
TARGET_ADDRESS=0x37ad5104056F6C158D305c50577aca5515Ca20ae
```

## Run

```
python src/inspect_format.py   # Step 1: checks the match format on the target's own fills
python src/fetch_fills.py      # Step 2a: all target matches -> data/raw/fills.jsonl (+ pnl.json)
python src/fetch_tape.py       # Step 2b: market tape around each fill + market metadata (resumable)
python src/analyze.py          # Step 3: reports/report.md + CSVs
```
or `./run_pipeline.sh`, which waits for a real key in `.env` and then runs all four.

Both fetchers are resumable (state in `data/raw/*_state.json`) and paced under 220 req/min
(the non-trading limit is 240/min on legacy keys, 250/min on console keys). They back off on
`429` using `RateLimit-Reset`. Re-running `fetch_fills.py` after a full pass only pulls new fills.

## Data conventions (verified, Step 1)

Source: `GET /v1/orders/matches?signerAddress=<addr>`. Each event is one settled match: one
`taker` leg and one or more `makers` legs, each with `quoteType`, `amount`, `price`,
`outcome {name, indexSet}`, `signer`, `hash`, `fee {amount, type}`.

| Question | Answer | How checked |
|---|---|---|
| Which leg is the target? | `taker.signer` or `makers[].signer` equal to the target, **lower-cased** (the API returns checksummed mixed case) | `inspect_format.py` counts both |
| Units | integer wei strings, 1e18 = 1 USDT or 1 share | no decimal strings seen |
| Bid / Ask | `Bid` = buy, `Ask` = sell | buys always carry `fee.type = SHARES`, sells `COLLATERAL`, matching the fee docs |
| Price axis | **per the order's own outcome** | cross-outcome matches: taker `Bid Yes 0.37` vs maker `Bid No 0.63` - prices sum to 1 (a mint); same-outcome matches have equal prices |
| `priceExecuted` | equals `taker.price` | |
| `taker.amount` | equals sum of maker amounts (shares) | |
| Taker fee | `feeRateBps x min(p, 1-p) x shares` in USDT; buys pay it in shares (`fee_usdt = fee_shares x p`) | testnet, 200 bps: 0.6 -> 1.33% of shares, 0.4 -> 2%, 0.99 -> 0.02% |

The order book (`/orderbook`, `/quote`, WebSocket) is quoted on the Yes axis (`indexSet` 1); match
legs are not. The analysis converts everything to the Yes axis:
`yes_price = p` if `indexSet == 1` else `1 - p`; `d = +1` for buy Yes / sell No, `-1` for sell Yes / buy No.

## Analysis (src/analyze.py)

- **legs.csv**: one row per target order leg (time, market id/title/category/marketType, role,
  side, outcome, price, shares, notional, fee, yes_price, d, final value, PnL, markouts).
- **Overview**: counts, date range, volume, maker vs taker by count and notional, breakdown by
  category / marketType / marketVariant.
- **PnL**: each leg valued to resolution (`outcomes[].status == WON`) or, if open, to the market's
  last sale: `pnl = d x (yes_final - yes_price) x shares - fee`. Conversions, merges and redemptions
  don't change payouts, so they don't change this number. Cross-checked against
  `GET /v1/account/{addr}/pnl`.
- **Markouts** at 1m / 5m / 15m / 1h / 6h from the market tape, by role, with t-stats over
  per-market sums.
- **Copy simulation**: copy each leg as a taker after a delay of 0 s to 15 min. The copier gets the
  worse of the target's price and the last print, and pays the taker fee. Ignores depth, so it is an upper bound.
- **Behaviour**: one-sidedness (market-maker detector), holding span, hours, size distribution.

## Terms

The API is the sanctioned access route (key from the developer console). The Predict
[Terms of Service](https://docs.predict.fun/terms-of-service) prohibit scraping the *site*, overloading the service,
and trading from restricted jurisdictions (US, UK, France, Ontario, Singapore, Poland, Thailand,
Australia, Belgium, Taiwan, sanctioned regions). This project uses only the documented API, stays
under the published rate limits, and is for private analysis. No redistribution of the data.
Acting on the results (actually copy-trading) is subject to the jurisdiction rules above.
