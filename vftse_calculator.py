"""
VFTSE/IVI replica: Cboe VIX-style implied-volatility index for the FTSE 100,
built from real FTSE 100 Index Option (ICE ticker ESX, IBKR trading class ESX
under underlying symbol "Z" on exchange ICEEU) prices pulled live via IBKR.

Requires: ib_async==2.1.0 (newer ib_async 3.x drops support for older
TWS/Gateway server versions; this Gateway reports server version 225).
Connects to a running IB Gateway/TWS on 127.0.0.1:4002 (paper) by default.
"""

import datetime
import math

from ib_async import IB, Index, Option

HOST = "127.0.0.1"
PORT = 4002
CLIENT_ID = 779  # must be unused by any other running IBKR client

# Placeholder risk-free rate. Swap for the current Bank of England SONIA
# rate (free daily series IUDSOIA on the BoE Statistical Interactive
# Database) for precision -- this is a fixed approximation, not fetched.
RISK_FREE_RATE = 0.0375

MINUTES_PER_DAY = 1440.0
MINUTES_PER_YEAR = 365.0 * MINUTES_PER_DAY
TARGET_MINUTES = 30.0 * MINUTES_PER_DAY

# Contract spec for FTSE 100 Index Options, passed to fetch_chain/pick_expiries
# so other underlyings (e.g. SPX, for validating this formula against Cboe's
# published VIX) can reuse the same fetch/calculation code.
FTSE_CONTRACT = {
    "symbol": "Z",
    "exchange": "ICEEU",
    "currency": "GBP",
    "tradingClass": "ESX",
    "multiplier": "1000",
}


def connect(client_id=CLIENT_ID):
    ib = IB()
    ib.connect(HOST, PORT, clientId=client_id, timeout=15)
    ib.reqMarketDataType(3)  # delayed data, no live subscription held
    return ib


def expiry_to_date(e):
    return datetime.date(int(e[:4]), int(e[4:6]), int(e[6:8]))


def bracket_30_days(expirations, today, min_days_out=8):
    """Pick the near/next expiry pair that brackets the 30-day target.

    Near-term must land <30 days out and next-term >=30 days out -- just
    picking "nearest eligible" and "next one after that" doesn't guarantee
    this: right after a rollover both legs can land on the same side of
    30, and the variance interpolation would then silently extrapolate
    instead of failing loudly.
    """
    eligible = sorted(
        e for e in expirations if (expiry_to_date(e) - today).days >= min_days_out
    )
    near_candidates = [e for e in eligible if (expiry_to_date(e) - today).days < 30]
    next_candidates = [e for e in eligible if (expiry_to_date(e) - today).days >= 30]
    if not near_candidates or not next_candidates:
        raise ValueError(
            "no pair of expiries brackets the 30-day target "
            f"(candidates: {eligible})"
        )
    near_exp = near_candidates[-1]  # closest to 30 from below
    next_exp = next_candidates[0]  # closest to 30 from above
    return (
        near_exp,
        next_exp,
        (expiry_to_date(near_exp) - today).days,
        (expiry_to_date(next_exp) - today).days,
    )


def pool_expiries_by_class(expirations_by_class, trading_classes, today):
    """Pick near/next expiries bracketing 30 days, pooled across one or
    more trading classes.

    A single monthly series (e.g. FTSE's ESX, or SPX's own standard
    monthly) is sometimes not enough: standard-monthly expiries alone can
    be ~30+ days apart, landing entirely on one side of the 30-day target
    for weeks at a stretch -- the same failure bracket_30_days was built to
    reject. Cboe's real VIX methodology handles this for SPX by pooling the
    standard monthly series with the SPXW weekly series; pass both trading
    classes here to get the same behaviour. `trading_classes` is priority
    ordered: when two classes share an expiration date, the first one
    listed wins (matches Cboe using the standard series over the weekly
    series on the dates both exist).

    expirations_by_class: {trading_class: [expiration strings]}.
    Returns (near_tc, near_exp, days_near, next_tc, next_exp, days_next).
    """
    expiry_to_class = {}
    for tc in reversed(trading_classes):  # first listed wins -> assign it last
        for e in expirations_by_class[tc]:
            expiry_to_class[e] = tc

    near_exp, next_exp, days_near, days_next = bracket_30_days(
        list(expiry_to_class), today
    )
    return (
        expiry_to_class[near_exp], near_exp, days_near,
        expiry_to_class[next_exp], next_exp, days_next,
    )


def pick_expiries(ib, underlying, trading_classes):
    chains = ib.reqSecDefOptParams(
        underlying.symbol, "", underlying.secType, underlying.conId
    )
    by_class = {tc: next(c for c in chains if c.tradingClass == tc) for tc in trading_classes}
    expirations_by_class = {tc: c.expirations for tc, c in by_class.items()}

    near_tc, near_exp, days_near, next_tc, next_exp, days_next = pool_expiries_by_class(
        expirations_by_class, trading_classes, datetime.date.today()
    )
    return (
        near_tc, sorted(by_class[near_tc].strikes), near_exp, days_near,
        next_tc, sorted(by_class[next_tc].strikes), next_exp, days_next,
    )


def fetch_chain(ib, strikes, expiry, contract_spec, band_lo=None, band_hi=None, chunk_size=150):
    """Fetch calls+puts for strikes in [band_lo, band_hi] at one expiry.

    band_lo/band_hi of None means no filtering (fetch every strike IBKR
    lists for this expiry).
    """
    candidates = [
        k for k in strikes
        if (band_lo is None or k >= band_lo) and (band_hi is None or k <= band_hi)
    ]
    contracts = [
        Option(
            **contract_spec,
            strike=float(k),
            right=r,
            lastTradeDateOrContractMonth=expiry,
        )
        for k in candidates
        for r in ("C", "P")
    ]

    qualified = []
    for i in range(0, len(contracts), chunk_size):
        batch = ib.qualifyContracts(*contracts[i : i + chunk_size])
        qualified.extend(c for c in batch if c is not None and c.conId)

    rows = {}
    for i in range(0, len(qualified), chunk_size):
        batch = qualified[i : i + chunk_size]
        tickers = ib.reqTickers(*batch)
        for t in tickers:
            k = t.contract.strike
            right = t.contract.right
            row = rows.setdefault(
                k, {"strike": k, "call_bid": 0, "call_ask": 0, "call_close": 0,
                    "put_bid": 0, "put_ask": 0, "put_close": 0}
            )
            bid = t.bid if t.bid and t.bid > 0 else 0.0
            ask = t.ask if t.ask and t.ask > 0 else 0.0
            close = t.close if t.close and t.close > 0 else 0.0
            prefix = "call_" if right == "C" else "put_"
            row[prefix + "bid"] = bid
            row[prefix + "ask"] = ask
            row[prefix + "close"] = close

    return sorted(rows.values(), key=lambda r: r["strike"])


def mid_or_fallback(bid, ask, close):
    if bid > 0 and ask > 0:
        return (bid + ask) / 2.0
    return close


def calculate_single_term_variance(rows, T, R):
    for row in rows:
        row["call_price"] = mid_or_fallback(
            row["call_bid"], row["call_ask"], row["call_close"]
        )
        row["put_price"] = mid_or_fallback(
            row["put_bid"], row["put_ask"], row["put_close"]
        )

    both = [r for r in rows if r["call_price"] > 0 and r["put_price"] > 0]
    forward_row = min(both, key=lambda r: abs(r["call_price"] - r["put_price"]))
    K0_forward = forward_row["strike"]
    F = K0_forward + math.exp(R * T) * (
        forward_row["call_price"] - forward_row["put_price"]
    )

    below_F = [r["strike"] for r in rows if r["strike"] <= F]
    K0 = max(below_F) if below_F else min(r["strike"] for r in rows)

    by_strike = {r["strike"]: r for r in rows}
    selected = []

    puts_desc = sorted((r for r in rows if r["strike"] < K0),
                        key=lambda r: -r["strike"])
    zero_count = 0
    for r in puts_desc:
        if r["put_bid"] == 0:
            zero_count += 1
            if zero_count >= 2:
                break
            continue
        zero_count = 0
        selected.append({"strike": r["strike"], "price": r["put_price"]})

    calls_asc = sorted((r for r in rows if r["strike"] > K0),
                        key=lambda r: r["strike"])
    zero_count = 0
    for r in calls_asc:
        if r["call_bid"] == 0:
            zero_count += 1
            if zero_count >= 2:
                break
            continue
        zero_count = 0
        selected.append({"strike": r["strike"], "price": r["call_price"]})

    k0_row = by_strike[K0]
    selected.append({
        "strike": K0,
        "price": (k0_row["call_price"] + k0_row["put_price"]) / 2.0,
    })

    selected.sort(key=lambda r: r["strike"])
    n = len(selected)
    if n < 2:
        raise ValueError(
            f"only {n} strike(s) survived truncation around K0={K0} -- "
            "not enough quoted bid/ask data to compute variance "
            "(check the fetched chain actually has live bids near the money)"
        )
    for i, r in enumerate(selected):
        if i == 0:
            r["delta_k"] = selected[1]["strike"] - selected[0]["strike"]
        elif i == n - 1:
            r["delta_k"] = selected[n - 1]["strike"] - selected[n - 2]["strike"]
        else:
            r["delta_k"] = (selected[i + 1]["strike"] - selected[i - 1]["strike"]) / 2.0

    total = sum(
        (r["delta_k"] / (r["strike"] ** 2)) * math.exp(R * T) * r["price"]
        for r in selected
    )
    variance = (2.0 / T) * total - (1.0 / T) * ((F / K0 - 1.0) ** 2)
    return variance, F, K0, n


def compute_vftse(near_rows, next_rows, days_near, days_next, risk_free_rate):
    T1 = (days_near * MINUTES_PER_DAY) / MINUTES_PER_YEAR
    T2 = (days_next * MINUTES_PER_DAY) / MINUTES_PER_YEAR

    var1, F1, K0_1, n1 = calculate_single_term_variance(near_rows, T1, risk_free_rate)
    var2, F2, K0_2, n2 = calculate_single_term_variance(next_rows, T2, risk_free_rate)

    N_T1 = days_near * MINUTES_PER_DAY
    N_T2 = days_next * MINUTES_PER_DAY
    w1 = (N_T2 - TARGET_MINUTES) / (N_T2 - N_T1)
    w2 = (TARGET_MINUTES - N_T1) / (N_T2 - N_T1)

    variance_30d = (T1 * var1 * w1 + T2 * var2 * w2) * (MINUTES_PER_YEAR / TARGET_MINUTES)
    vftse = 100.0 * math.sqrt(variance_30d)

    return {
        "vftse": round(vftse, 2),
        "near_term": {"days": days_near, "variance": var1, "F": F1, "K0": K0_1, "n_strikes": n1},
        "next_term": {"days": days_next, "variance": var2, "F": F2, "K0": K0_2, "n_strikes": n2},
    }


def fetch_and_compute_ftse(ib):
    """Run the full FTSE pipeline on an already-connected IB session and
    return compute_vftse's result dict. Shared by main() (interactive,
    prints progress) and nightly_run.py (unattended, logs to a file).
    """
    underlying = Index(symbol="Z", exchange="ICEEU", currency="GBP")
    ib.qualifyContracts(underlying)

    near_tc, near_strikes, near_exp, days_near, next_tc, next_strikes, next_exp, days_next = (
        pick_expiries(ib, underlying, trading_classes=["ESX"])
    )

    # Band wide enough to find the two-zero-bid cutoff in both wings;
    # ATM was observed ~10975-11000 in the initial probe.
    band_lo, band_hi = 9000, 13000

    near_contract = {**FTSE_CONTRACT, "tradingClass": near_tc}
    next_contract = {**FTSE_CONTRACT, "tradingClass": next_tc}
    near_rows = fetch_chain(ib, near_strikes, near_exp, near_contract, band_lo, band_hi)
    next_rows = fetch_chain(ib, next_strikes, next_exp, next_contract, band_lo, band_hi)

    return compute_vftse(near_rows, next_rows, days_near, days_next, RISK_FREE_RATE)


def main():
    ib = connect()
    try:
        result = fetch_and_compute_ftse(ib)
        print(f"VFTSE (30-day) = {result['vftse']}")
        print(f"  near-term: {result['near_term']}")
        print(f"  next-term: {result['next_term']}")
    finally:
        ib.disconnect()


if __name__ == "__main__":
    main()
