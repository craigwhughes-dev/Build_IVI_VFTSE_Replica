# Build_IVI_VFTSE_Replica

A free replica of the **FTSE 100 Implied Volatility Index (IVI)** — the FTSE 100's own fear-index
equivalent, formerly branded VFTSE. Implements FTSE Russell's own published methodology (Ground
Rules for the Management of the FTSE Implied Volatility Index Series, v2.6), applied to real FTSE
100 Index Option (ESX) chains pulled live from Interactive Brokers.

## What's here

- `vftse_calculator.py` — the calculator. Connects to a running IB Gateway/TWS, pulls the near- and
  next-term FTSE 100 Index Option (ICE ticker ESX) chains, and computes a 30-day FTSE IVI number:
  variance swap replication with Unequal-Interval Simpson's Rule integration, an exact log-based
  correction term, and linear time interpolation to 30 days. Run with `py -3 vftse_calculator.py`.
- `test_vftse_calculator.py` — unit tests for the pure math (variance formula, Simpson's Rule
  integration helpers, the correction term, OIS-tenor selection, 30-day expiry bracketing,
  multi-trading-class expiry pooling, time interpolation). Several golden values are taken directly
  from the Ground Rules v2.6 worked example and cross-checked against hand computation. Run with
  `py -3 -m pytest test_vftse_calculator.py -v`.
- `nightly_run.py` / `run_nightly.bat` — unattended run for a Windows Scheduled Task, computes FTSE
  IVI daily and appends a row to `history.csv` (gitignored, local only), building up a daily series
  over time. Each run writes its own timestamped step-by-step log under `logs/` (gitignored).
- `logging_setup.py` — shared logging setup for `nightly_run.py`: one logfile per run under `logs/`,
  mirrored to console, with IBKR's own harmless per-strike chain noise filtered out.
- `ois_curve.py` — fetches the real GBP SONIA OIS term-rate curve the Bank of England publishes free,
  daily, no registration (there's no API — this parses the same spreadsheet a human would download).
  Unit tests in `test_ois_curve.py` cover the parsing/selection logic against a synthetic in-memory
  workbook, not the live network fetch.
- `ftse_vol_sanity_check.py` — a behavioral smoke-test, not a formula validation: checks that a real
  FTSE 100 proxy (ISF.L) and VIX behave the way a price/fear-gauge pair should (anti-correlated daily
  moves, VIX spiking during known crash windows). Self-contained: reads the bundled real-data snapshot
  in `data/` (see `refresh_data.py` for where it came from), no external repo needed. Run with
  `py -3 ftse_vol_sanity_check.py`; its checks are also asserted in `test_ftse_vol_sanity_check.py`.

## Methodology

Per the official Ground Rules v2.6 (August 2026):

- **Correction term**: the exact `1 + ln(F/K0) - F/K0`.
- **Integration**: Unequal-Interval Simpson's Rule (quadratic, tiled over groups of 3 strikes). When
  the strike count is even, a linear fit covers the lowest two strikes and Simpson's Rule covers the
  rest.
- **Strike selection**: every strike with a non-zero quoted price is included — zero-price strikes
  are simply skipped wherever they fall.
- **Rate**: a real GBP SONIA OIS term-rate curve (nearest-tenor lookup), fetched live from the Bank
  of England for every run (see `ois_curve.py`). The published curve's shortest point is 1 month, so
  a near-term leg expiring sooner than that falls back to the 1-month rate as the nearest available
  tenor — there's no free published sub-1-month OIS point.
- **Roll cutoff**: near-term options roll at 7 days to expiry.

## Requirements

- Python 3, invoked as `py -3` (not `python`/`python3` on Windows).
- `ib_async==2.1.0` (pinned — the 3.x line needs a newer Gateway server version than older
  installs report).
- `openpyxl==3.1.5` (reads the Bank of England's OIS curve spreadsheet; there's no API for it).
- A running IB Gateway or TWS instance on `127.0.0.1:4002`, logged in to an account with at least
  delayed market data access. No paid data subscription is required for the FTSE calculator.
- Internet access to `bankofengland.co.uk` (fetches the real OIS curve every run — no caching. The
  download retries transient failures 3x with exponential backoff; if all three fail, the whole run
  fails loudly rather than silently falling back to a stale/fake rate).

## Status

The calculator implements the real, documented FTSE IVI formula end to end, with a real daily-fetched
OIS curve, and produces live numbers against a paper account. Three of the formula's sub-calculations
are cross-checked against the Ground Rules v2.6 worked example and match to its stated precision.
There is no free source of FTSE Russell's own published FTSE 100 IVI values to validate the final
number against exactly — see `test_ftse_vol_sanity_check.py` and FTSE Russell's own public factsheet
for its typical historical range instead.
