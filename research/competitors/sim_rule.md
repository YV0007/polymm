# Cancel rule and minute stand-aside: measured-fill approximation (NOT a simulation)

**Status: partial.** The 15-minute budget was cut before any simulator run started. The table applies the rules to the realised maker fills of D-056 restricted to rung-3-like fills (at the touch, 1-tick book), 13 days. It assumes a cancelled quote is simply not filled and nothing else changes (no queue position, no re-entry, no fills gained): a ceiling, not a Gate B number. Gate B for rung 3 + rule still has to be run through `polymm sim` (rungs come from the fixed ladder in `sim/experiments.py`; the hook is the jump guard's fair-value detector in `sim/engine.py`, which needs a Binance-move detector beside it).

| rule | fills | vol_pct_kept | maker_net60_c | a60_c | net60_usd |
|---|---|---|---|---|---|
| rung3-like: touch, 1-tick (all) | 1540177 | 100.0 | -0.06 | 0.504 | -15396.0 |
| +cancel x=1bp d=1000ms | 1397863 | 88.9 | 0.026 | 0.417 | 5848.0 |
| +cancel x=2bp d=1000ms | 1484668 | 95.5 | -0.018 | 0.461 | -4331.0 |
| +cancel x=3bp d=1000ms | 1515107 | 97.9 | -0.042 | 0.485 | -10418.0 |
| +cancel x=1bp d=2000ms | 1317380 | 83.0 | 0.037 | 0.405 | 7861.0 |
| +cancel x=2bp d=2000ms | 1435627 | 91.7 | 0.006 | 0.437 | 1424.0 |
| +cancel x=3bp d=2000ms | 1487135 | 95.7 | -0.028 | 0.471 | -6866.0 |
| +stand aside min 8-11 | 1068818 | 68.4 | 0.101 | 0.339 | 17634.0 |
| +cancel 1bp/2s +min 8-11 | 904833 | 56.4 | 0.191 | 0.245 | 27474.0 |

State = BTC moved ≥ x bp against the quote over (t − d, t − 150 ms]. Units: ¢/share at 60 s, USD over 13 days.
