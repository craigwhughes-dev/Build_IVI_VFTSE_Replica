"""
FTSE historical sanity backtest: a behavioral smoke-test, not proof.

There's no real historical VFTSE/IVI series available (see
data_sourcing_dead_ends memory) and no FTSE-specific implied-vol history in
the source data either -- only realized price data. So this checks the two
behavioral properties a real fear gauge ought to show, using what *is*
available:

1. Anti-correlation: ISF.L (iShares Core FTSE 100 ETF, LSE-listed, a real
   tradable FTSE proxy) daily returns vs VIX (US vol index, a cross-market
   fear-gauge proxy -- there's no FTSE-specific one in that data) daily
   changes should be negatively correlated (the "leverage effect": vol
   jumps when prices drop).
2. Known vol events: VIX should visibly spike during FTSE drawdowns on
   dates everyone agrees were volatile (2008 GFC, 2010 flash crash, 2011
   eurozone/downgrade, 2015 China deval, 2018 Volmageddon, 2020 COVID,
   2022 UK mini-budget).

This does NOT validate vftse_calculator.py's formula -- that needs a real
option chain (see validate_spx_vix.py). It only checks that "vol should
behave like vol" holds in real market data, as a baseline sanity check
before trusting the FTSE output means anything at all.

Reads real daily closes from data/isf_l_daily.csv and data/vix_daily.csv,
bundled in this repo (trimmed Date,Close snapshots of real IBKR daily data:
ISF.L, the iShares Core FTSE 100 ETF, from 2003-04-29; VIX from 1990-01-02)
so this runs standalone -- no sibling repo needed. See refresh_data.py for
where that snapshot came from and how to update it.
"""

import csv
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
ISFL_CSV = HERE / "data" / "isf_l_daily.csv"
VIX_CSV = HERE / "data" / "vix_daily.csv"

# ISF.L did a 100:1 share consolidation on 2004-04-16 (real corporate
# action, found by scanning for the one >30% single-day move in the
# whole series) -- a raw day-over-day return across that date is a data
# artifact, not a market move, and must not leak into the correlation.
OUTLIER_RETURN_THRESHOLD = 0.30

# Known volatile windows to eyeball VIX's reaction against (start, end, label).
KNOWN_VOL_EVENTS = [
    ("2008-09-01", "2008-11-30", "2008 GFC"),
    ("2010-05-01", "2010-05-10", "2010 flash crash"),
    ("2011-08-01", "2011-08-31", "2011 eurozone/US downgrade"),
    ("2015-08-17", "2015-08-26", "2015 China devaluation"),
    ("2018-02-01", "2018-02-10", "2018 Volmageddon"),
    ("2020-02-15", "2020-03-23", "2020 COVID crash"),
    ("2022-09-20", "2022-10-14", "2022 UK mini-budget/gilt crisis"),
]


def load_daily_closes(path, date_col, close_col):
    """Read a date->close dict from a CSV with a header row.

    Dates are normalized to their first 10 characters (YYYY-MM-DD),
    since ISF.L.csv's dates carry a time+timezone suffix and VIX.csv's
    don't.
    """
    closes = {}
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    for row in rows[1:]:
        if not row or not row[close_col]:
            continue
        closes[row[date_col][:10]] = float(row[close_col])
    return closes


def daily_returns(dates, closes):
    """Simple day-over-day returns for a date-ordered close series."""
    returns = []
    for i in range(1, len(dates)):
        prev, cur = closes[i - 1], closes[i]
        returns.append((dates[i], (cur - prev) / prev if prev else 0.0))
    return returns


def exclude_outlier_returns(returns, threshold=OUTLIER_RETURN_THRESHOLD):
    """Split returns into (kept, excluded) by absolute size.

    A single huge move (a stock split, a bad print) would otherwise
    dominate a correlation computed over thousands of ordinary days.
    """
    kept = [(d, r) for d, r in returns if abs(r) <= threshold]
    excluded = [(d, r) for d, r in returns if abs(r) > threshold]
    return kept, excluded


def align_by_date(series_a, series_b):
    """Inner-join two {date: value} dicts on their common dates, date-ordered."""
    common = sorted(set(series_a) & set(series_b))
    return common, [series_a[d] for d in common], [series_b[d] for d in common]


def max_drawdown_pct(dates, closes, start, end):
    """Peak-to-trough drawdown (%) within [start, end], inclusive."""
    window = [c for d, c in zip(dates, closes) if start <= d <= end]
    if not window:
        return None
    peak = window[0]
    worst = 0.0
    for c in window:
        peak = max(peak, c)
        worst = min(worst, (c - peak) / peak)
    return worst * 100.0


def vix_jump_pct(dates, vix_closes, start, end, pre_days=10):
    """VIX's peak within [start, end] vs its average in the pre_days before start."""
    pre = [v for d, v in zip(dates, vix_closes) if d < start][-pre_days:]
    window = [v for d, v in zip(dates, vix_closes) if start <= d <= end]
    if not pre or not window:
        return None
    baseline = sum(pre) / len(pre)
    peak = max(window)
    return (peak / baseline - 1.0) * 100.0 if baseline else None


# Thresholds for the two checks' pass/fail verdicts -- pulled out as named
# constants so the test suite can assert against the same bar the script
# prints against, instead of a second hand-copied number drifting out of
# sync with it.
ANTI_CORRELATION_THRESHOLD = -0.2
EVENT_DRAWDOWN_THRESHOLD = -3.0
EVENT_VIX_JUMP_THRESHOLD = 20.0


def is_anti_correlated(corr):
    return corr < ANTI_CORRELATION_THRESHOLD


def event_reaction_ok(drawdown_pct, vix_jump_pct_):
    return drawdown_pct < EVENT_DRAWDOWN_THRESHOLD and vix_jump_pct_ > EVENT_VIX_JUMP_THRESHOLD


def load_aligned_returns():
    """Load the bundled snapshot and return everything both main() and the
    tests need: aligned dates/closes, and the outlier-filtered return series
    used for the correlation check.
    """
    isfl = load_daily_closes(ISFL_CSV, date_col=0, close_col=1)
    vix = load_daily_closes(VIX_CSV, date_col=0, close_col=1)
    dates, isfl_closes, vix_closes = align_by_date(isfl, vix)

    isfl_returns = daily_returns(dates, isfl_closes)
    vix_changes = daily_returns(dates, vix_closes)  # % change in VIX level, not a "return" per se

    kept_isfl, excluded = exclude_outlier_returns(isfl_returns)
    kept_dates = {d for d, _ in kept_isfl}
    isfl_series = [r for d, r in kept_isfl]
    vix_series = [r for d, r in vix_changes if d in kept_dates]

    return dates, isfl_closes, vix_closes, isfl_series, vix_series, excluded


def main():
    dates, isfl_closes, vix_closes, isfl_series, vix_series, excluded = load_aligned_returns()
    print(f"Aligned {len(dates)} trading days, {dates[0]} to {dates[-1]}.")

    if excluded:
        print(f"Excluded {len(excluded)} outlier day(s) as data artifacts "
              f"(>|{OUTLIER_RETURN_THRESHOLD:.0%}| move): "
              + ", ".join(f"{d} ({r:+.1%})" for d, r in excluded))

    corr = statistics.correlation(isfl_series, vix_series)
    print(f"\nCorrelation(ISF.L daily return, VIX daily change) = {corr:+.3f} "
          f"over {len(isfl_series)} days")
    print("  Expected: clearly negative (vol jumps when FTSE proxy drops). "
          + ("OK" if is_anti_correlated(corr) else "UNEXPECTED -- investigate before trusting this proxy"))

    print("\nKnown vol events -- ISF.L drawdown vs VIX jump in the same window:")
    for start, end, label in KNOWN_VOL_EVENTS:
        dd = max_drawdown_pct(dates, isfl_closes, start, end)
        jump = vix_jump_pct(dates, vix_closes, start, end)
        if dd is None or jump is None:
            print(f"  {label:35s} no data in range")
            continue
        flag = "OK" if event_reaction_ok(dd, jump) else "WEAK"
        print(f"  {label:35s} ISF.L drawdown {dd:6.1f}%   VIX jump {jump:6.1f}%   {flag}")


if __name__ == "__main__":
    main()
