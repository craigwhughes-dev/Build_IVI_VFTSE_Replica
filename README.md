# Build_IVI_VFTSE_Replica

Attempt to build a free copy of IVI (formerly VFTSE) (the FTSE Vix Equivalent fear index), using the
same Cboe VIX methodology Cboe/ICE use, applied to real FTSE 100 Index Option (ESX) chains pulled
live from Interactive Brokers.

## What's here

- `vftse_calculator.py` — the calculator. Connects to a running IB Gateway/TWS, pulls the near- and
  next-term FTSE 100 Index Option (ICE ticker ESX) chains, and computes a 30-day VFTSE-equivalent
  number using the Cboe VIX formula (variance swap replication + linear time interpolation to 30
  days). Run with `py -3 vftse_calculator.py`.
- `validate_spx_vix.py` — a validation script, not a FTSE tool. Runs the same calculator code against
  a live SPX option chain and prints the result to compare by hand against Cboe's own published VIX
  close. SPX/VIX is a much better check of "is the formula implemented correctly" than anything
  involving FTSE historical data, since Cboe publishes the real VIX value for free every trading day.
  Run with `py -3 validate_spx_vix.py`.
- `test_vftse_calculator.py` — unit tests for the pure math (variance formula, wing-truncation rule,
  30-day expiry bracketing, multi-trading-class expiry pooling, time interpolation). Run with
  `py -3 -m pytest test_vftse_calculator.py -v`.

## Requirements

- Python 3, invoked as `py -3` (not `python`/`python3` on Windows).
- `ib_async==2.1.0` (pinned — the 3.x line needs a newer Gateway server version than older
  installs report).
- A running IB Gateway or TWS instance on `127.0.0.1:4002`, logged in to an account with at least
  delayed market data access. No paid data subscription is required for the FTSE calculator.

## Status

The FTSE calculator works end to end and has produced real VFTSE numbers against a live paper
account. The SPX/VIX validation script is written and resolves the right contracts, but hasn't yet
produced a comparable number — IBKR throttles/quotas snapshot market-data requests for SPX options
on accounts without a real OPRA subscription, which starved the ATM strikes of bid/ask data during
testing. Not a bug in the formula; retrying on a fresh day/session (or with a real OPRA subscription)
is the next step.
