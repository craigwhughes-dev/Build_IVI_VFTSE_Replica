"""
Validate the Cboe VIX-methodology implementation in vftse_calculator.py by
running it against a live SPX option chain and comparing the result to
Cboe's own published VIX close for the same day.

Cboe publishes the real VIX value for free every trading day; SPX option
chains are liquid and available via IBKR right now. That makes SPX/VIX a
much better test of "did we implement the formula correctly" than anything
involving FTSE historical data, which may not exist in a trustworthy form
at all (see data_sourcing_dead_ends memory). This script doesn't fetch the
Cboe close itself -- it prints the computed value and leaves the compare-by-
eye step to whoever runs it, against e.g. cboe.com/tradable_products/vix or
any quote source.

Run with IB Gateway already up on 127.0.0.1:4002 (see vftse_calculator.py
for the same environment notes -- py -3, ib_async==2.1.0, etc).
"""

from ib_async import Index

from vftse_calculator import (
    CLIENT_ID,
    compute_vftse,
    connect,
    fetch_chain,
    pick_expiries,
)

CLIENT_ID_SPX = CLIENT_ID + 1  # distinct from vftse_calculator's own client id

# Base contract spec shared by both legs; tradingClass is filled in per leg
# below since the near/next expiry can each come from a different series
# (see pick_expiries' SPX+SPXW pooling note).
SPX_BASE_CONTRACT = {
    "symbol": "SPX",
    "exchange": "CBOE",
    "currency": "USD",
    "multiplier": "100",
}

# Standard monthly (SPX) takes priority over weekly (SPXW) on shared dates,
# matching Cboe's own rule; SPXW fills the gaps monthlies alone would leave
# on one side of the 30-day bracket.
SPX_TRADING_CLASSES = ["SPX", "SPXW"]

# Placeholder risk-free rate (approx SOFR). Not wired to a live rate source,
# same caveat as vftse_calculator.RISK_FREE_RATE.
RISK_FREE_RATE_USD = 0.045


def estimate_spot(ib, underlying):
    """Best-effort underlying level, to narrow the strike band we fetch.

    A direct index snapshot (reqMktData) is unreliable here -- same as
    FTSE's "Z" index (Error 10197/354, no live subscription) -- but a
    delayed historical daily bar works fine and gives yesterday's close,
    close enough to bound the band. Chain.strikes is a union across every
    expiry in the trading class, so an unfiltered band on a weekly series
    (SPXW) pulls in strikes that don't exist for this specific expiry and
    floods qualifyContracts with "no security definition" errors -- a
    reasonably tight band avoids that, not just saves time.
    """
    bars = ib.reqHistoricalData(
        underlying, endDateTime="", durationStr="2 D", barSizeSetting="1 day",
        whatToShow="TRADES", useRTH=True,
    )
    if bars:
        return bars[-1].close
    return None


def main():
    ib = connect(client_id=CLIENT_ID_SPX)
    try:
        underlying = Index(symbol="SPX", exchange="CBOE", currency="USD")
        ib.qualifyContracts(underlying)

        near_tc, near_strikes, near_exp, days_near, next_tc, next_strikes, next_exp, days_next = (
            pick_expiries(ib, underlying, trading_classes=SPX_TRADING_CLASSES)
        )
        print(f"near expiry {near_exp} ({days_near}d, {near_tc}), "
              f"next expiry {next_exp} ({days_next}d, {next_tc})")

        spot = estimate_spot(ib, underlying)
        if spot:
            band_lo, band_hi = spot * 0.7, spot * 1.3
            print(f"SPX spot ~{spot:.2f}, using band [{band_lo:.0f}, {band_hi:.0f}]")
        else:
            band_lo, band_hi = None, None
            print("SPX spot snapshot unavailable, fetching full chain (no band)")

        near_contract = {**SPX_BASE_CONTRACT, "tradingClass": near_tc}
        next_contract = {**SPX_BASE_CONTRACT, "tradingClass": next_tc}
        near_rows = fetch_chain(ib, near_strikes, near_exp, near_contract, band_lo, band_hi)
        next_rows = fetch_chain(ib, next_strikes, next_exp, next_contract, band_lo, band_hi)
        print(f"near chain: {len(near_rows)} strikes, next chain: {len(next_rows)} strikes")

        result = compute_vftse(near_rows, next_rows, days_near, days_next, RISK_FREE_RATE_USD)

        print(f"\nComputed VIX-equivalent (30-day) = {result['vftse']}")
        print(f"  near-term: {result['near_term']}")
        print(f"  next-term: {result['next_term']}")
        print("\nCompare against today's actual VIX close (e.g. cboe.com) to validate the formula.")
    finally:
        ib.disconnect()


if __name__ == "__main__":
    main()
