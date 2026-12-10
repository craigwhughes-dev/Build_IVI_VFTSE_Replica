# Build_IVI_VFTSE_Replica

Attempt to build a free copy of the real **FTSE Implied Volatility Index (IVI)** — formerly known
as VFTSE, the FTSE 100's own fear-index equivalent — using FTSE Russell's own published methodology
(Ground Rules for the Management of the FTSE Implied Volatility Index Series, v2.6), applied to real
FTSE 100 Index Option (ESX) chains pulled live from Interactive Brokers.

This is **not** Cboe's VIX formula. FTSE IVI shares the same variance-swap-replication shape as VIX
(it's FTSE Russell's own index, visibly inspired by Cboe's work), but differs in several specific,
documented ways — see "FTSE IVI vs Cboe VIX" below. A sibling repo,
[Build_VIX_Style_FTSE_Replica](https://github.com/craigwhughes-dev/Build_VIX_Style_FTSE_Replica),
preserves this project's original (incorrect) assumption that FTSE used the Cboe formula verbatim,
for anyone who wants that version instead.

## What's here

- `vftse_calculator.py` — the calculator. Connects to a running IB Gateway/TWS, pulls the near- and
  next-term FTSE 100 Index Option (ICE ticker ESX) chains, and computes a 30-day FTSE IVI number
  using the real FTSE Russell methodology: variance swap replication with Unequal-Interval Simpson's
  Rule integration, the exact log-based correction term, and linear time interpolation to 30 days.
  Run with `py -3 vftse_calculator.py`.
- `test_vftse_calculator.py` — unit tests for the pure math (variance formula, Simpson's Rule
  integration helpers, the correction term, OIS-tenor selection, 30-day expiry bracketing,
  multi-trading-class expiry pooling, time interpolation). Several golden values are taken directly
  from the Ground Rules v2.6 worked example and cross-checked against hand computation. Run with
  `py -3 -m pytest test_vftse_calculator.py -v`.
- `nightly_run.py` / `run_nightly.bat` — unattended run for a Windows Scheduled Task, computes FTSE
  IVI daily and appends a row to `history.csv` (gitignored, local only), building up a daily series
  over time. Logs failures to `nightly_run.log` instead of crashing raw.
- `ftse_vol_sanity_check.py` — a behavioral smoke-test, not a formula validation: checks that a real
  FTSE 100 proxy (ISF.L) and VIX behave the way a price/fear-gauge pair should (anti-correlated daily
  moves, VIX spiking during known crash windows). Self-contained: reads the bundled real-data snapshot
  in `data/` (see `refresh_data.py` for where it came from), no external repo needed. Run with
  `py -3 ftse_vol_sanity_check.py`; its checks are also asserted in `test_ftse_vol_sanity_check.py`.

## FTSE IVI vs Cboe VIX

Per the official Ground Rules v2.6 (August 2026), FTSE IVI differs from Cboe's VIX formula in:

- **Correction term**: the exact `1 + ln(F/K0) - F/K0`, not Cboe's quadratic approximation
  `(F/K0 - 1)^2` (the two agree to second order near the money, diverge further out).
- **Integration**: Unequal-Interval Simpson's Rule (quadratic, tiled over groups of 3 strikes), not
  simple trapezoidal weighting. When the strike count is even, a linear fit covers the lowest two
  strikes and Simpson's Rule covers the rest.
- **No wing truncation**: FTSE IVI just skips zero-price strikes wherever they fall; there's no
  Cboe-style "stop after two consecutive zero-bid strikes" rule.
- **Rate**: a real OIS term-rate curve (nearest-tenor lookup across 1wk–12mo), not a single flat
  risk-free rate. `vftse_calculator.py` currently uses a flat placeholder curve (`PLACEHOLDER_OIS_CURVE`)
  since a live SONIA OIS curve source isn't wired in yet — the formula is spec-correct, the rate input
  is not yet real.
- **Roll cutoff**: near-term options roll at 7 days to expiry, not Cboe's 8.

## Requirements

- Python 3, invoked as `py -3` (not `python`/`python3` on Windows).
- `ib_async==2.1.0` (pinned — the 3.x line needs a newer Gateway server version than older
  installs report).
- A running IB Gateway or TWS instance on `127.0.0.1:4002`, logged in to an account with at least
  delayed market data access. No paid data subscription is required for the FTSE calculator.

## Status

The FTSE calculator implements the real, documented FTSE IVI formula end to end and has produced
real numbers against a live paper account (under the formula's prior, incorrect Cboe-style
assumption — needs re-verification live now that the formula has changed). The OIS rate curve is
still a flat placeholder, not a real SONIA curve. Three of the formula's sub-calculations are
cross-checked against the Ground Rules v2.6 worked example and match to its stated precision.
