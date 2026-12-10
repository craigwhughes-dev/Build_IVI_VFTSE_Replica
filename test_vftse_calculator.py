import datetime
import math

import pytest

from vftse_calculator import (
    bracket_30_days,
    calculate_single_term_variance,
    compute_vftse,
    mid_or_fallback,
    pool_expiries_by_class,
)


def _row(strike, call_bid=0, call_ask=0, call_close=0, put_bid=0, put_ask=0, put_close=0):
    return {
        "strike": strike,
        "call_bid": call_bid, "call_ask": call_ask, "call_close": call_close,
        "put_bid": put_bid, "put_ask": put_ask, "put_close": put_close,
    }


def symmetric_chain():
    """Hand-verifiable chain: flat ATM straddle at 100, symmetric wings."""
    return [
        _row(90, put_bid=1.5, put_ask=1.5),
        _row(95, put_bid=3, put_ask=3),
        _row(100, call_bid=5, call_ask=5, put_bid=5, put_ask=5),
        _row(105, call_bid=3, call_ask=3),
        _row(110, call_bid=1.5, call_ask=1.5),
    ]


class TestMidOrFallback:
    def test_uses_mid_when_bid_and_ask_positive(self):
        assert mid_or_fallback(bid=10, ask=12, close=0) == 11

    def test_falls_back_to_close_when_bid_zero(self):
        assert mid_or_fallback(bid=0, ask=12, close=9) == 9

    def test_falls_back_to_close_when_ask_zero(self):
        assert mid_or_fallback(bid=10, ask=0, close=9) == 9

    def test_returns_zero_when_everything_zero(self):
        assert mid_or_fallback(bid=0, ask=0, close=0) == 0


class TestCalculateSingleTermVariance:
    def test_matches_hand_calculated_value(self):
        # Hand-derived expected variance for the symmetric chain above,
        # at T=1, R=0: variance = 2 * sum(deltaK/K^2 * price) - (F/K0 - 1)^2.
        rows = symmetric_chain()
        variance, F, K0, n = calculate_single_term_variance(rows, T=1.0, R=0.0)

        assert F == pytest.approx(100.0)
        assert K0 == pytest.approx(100.0)
        assert n == 5
        assert variance == pytest.approx(0.0141367094, rel=1e-6)

    def test_two_consecutive_zero_bids_truncate_the_wing(self):
        # Puts below K0=100: 95,90,85,80 have real bids; 75 and 70 are
        # zero-bid (consecutive) and must stop inclusion before 65,60.
        rows = [
            _row(60, put_bid=120, put_ask=130),
            _row(65, put_bid=80, put_ask=90),
            _row(70, put_bid=0, put_ask=0),
            _row(75, put_bid=0, put_ask=0),
            _row(80, put_bid=35, put_ask=40),
            _row(85, put_bid=20, put_ask=25),
            _row(90, put_bid=10, put_ask=12),
            _row(95, put_bid=5, put_ask=6),
            _row(100, call_bid=5, call_ask=5, put_bid=5, put_ask=5),
        ]
        variance, F, K0, n = calculate_single_term_variance(rows, T=1.0, R=0.0)

        # Only 80, 85, 90, 95, 100 should survive the cutoff -> 5 strikes.
        assert n == 5
        assert K0 == pytest.approx(100.0)
        assert math.isfinite(variance)
        assert variance > 0

    def test_single_zero_bid_does_not_truncate(self):
        # A lone zero-bid strike should be skipped but not stop the scan.
        rows = [
            _row(85, put_bid=20, put_ask=25),
            _row(90, put_bid=0, put_ask=0),
            _row(95, put_bid=5, put_ask=6),
            _row(100, call_bid=5, call_ask=5, put_bid=5, put_ask=5),
        ]
        _, _, _, n = calculate_single_term_variance(rows, T=1.0, R=0.0)
        # 85, 95, 100 included (90 skipped but didn't break the scan) -> 3.
        assert n == 3


def scaled_chain(factor):
    """symmetric_chain() with every option price scaled by `factor`.

    The 100-strike straddle has call==put==5, so the call/put diff (and
    therefore F and K0) is exactly 0 and stays at strike 100 regardless
    of scale -- scaling only moves the variance's price terms.
    """
    rows = symmetric_chain()
    for r in rows:
        for key in ("call_bid", "call_ask", "put_bid", "put_ask"):
            r[key] *= factor
    return rows


class TestBracket30Days:
    TODAY = datetime.date(2026, 12, 10)

    def _exp(self, days_out):
        d = self.TODAY + datetime.timedelta(days=days_out)
        return d.strftime("%Y%m%d")

    def test_picks_nearest_below_and_nearest_above_30(self):
        expirations = [self._exp(d) for d in (8, 15, 36, 71)]
        near, next_, days_near, days_next = bracket_30_days(expirations, self.TODAY)
        assert days_near == 15
        assert days_next == 36

    def test_raises_when_both_legs_land_on_the_same_side_of_30(self):
        # Right after a rollover: nearest two eligible expiries are both
        # past 30 days out -- no valid near-term leg exists. Must fail
        # loudly, not silently extrapolate.
        expirations = [self._exp(d) for d in (35, 63)]
        with pytest.raises(ValueError):
            bracket_30_days(expirations, self.TODAY)

    def test_excludes_expiries_closer_than_min_days_out(self):
        # A 3-day expiry is too close to settlement (pricing noise) and
        # must be skipped even though it's technically <30 days.
        expirations = [self._exp(d) for d in (3, 22, 40)]
        near, next_, days_near, days_next = bracket_30_days(
            expirations, self.TODAY, min_days_out=8
        )
        assert days_near == 22
        assert days_next == 40


class TestPoolExpiriesByClass:
    TODAY = datetime.date(2026, 12, 10)

    def _exp(self, days_out):
        d = self.TODAY + datetime.timedelta(days=days_out)
        return d.strftime("%Y%m%d")

    def test_single_class_behaves_like_bracket_30_days(self):
        expirations_by_class = {"ESX": [self._exp(d) for d in (8, 15, 36, 71)]}
        near_tc, near_exp, days_near, next_tc, next_exp, days_next = pool_expiries_by_class(
            expirations_by_class, ["ESX"], self.TODAY
        )
        assert (near_tc, days_near) == ("ESX", 15)
        assert (next_tc, days_next) == ("ESX", 36)

    def test_pooling_finds_a_bracket_monthly_alone_cannot(self):
        # Standard SPX monthlies land on the same side of 30 days right
        # after a rollover (the real bug this session hit live); SPXW
        # weeklies fill the near-term gap.
        expirations_by_class = {
            "SPX": [self._exp(d) for d in (35, 63)],
            "SPXW": [self._exp(d) for d in (4, 11, 18, 25)],
        }
        near_tc, near_exp, days_near, next_tc, next_exp, days_next = pool_expiries_by_class(
            expirations_by_class, ["SPX", "SPXW"], self.TODAY
        )
        assert (near_tc, days_near) == ("SPXW", 25)
        assert (next_tc, days_next) == ("SPX", 35)

    def test_standard_series_wins_on_a_shared_expiration_date(self):
        # SPX monthly and SPXW weekly can both list the same third-Friday
        # date; the standard series (listed first) must take it, matching
        # Cboe's own rule.
        shared = self._exp(35)
        expirations_by_class = {
            "SPX": [shared],
            "SPXW": [self._exp(20), shared],
        }
        near_tc, near_exp, days_near, next_tc, next_exp, days_next = pool_expiries_by_class(
            expirations_by_class, ["SPX", "SPXW"], self.TODAY
        )
        assert next_exp == shared
        assert next_tc == "SPX"


class TestComputeVftse:
    def test_flat_term_structure_interpolates_to_itself(self):
        # calculate_single_term_variance annualizes by dividing by T, so
        # two expiries only share the same *annualized* variance if their
        # raw option prices scale by T2/T1 (longer-dated options cost
        # more for the same implied vol). Build near/next chains that
        # satisfy that, and confirm the 30-day interpolation (bracketing
        # both expiries) reproduces that shared variance exactly -- a
        # no-arbitrage check on the interpolation arithmetic itself.
        days_near, days_next = 15, 45
        T1 = (days_near * 1440.0) / (365.0 * 1440.0)
        T2 = (days_next * 1440.0) / (365.0 * 1440.0)

        near_rows = scaled_chain(1.0)
        next_rows = scaled_chain(T2 / T1)

        expected_variance, _, _, _ = calculate_single_term_variance(
            list(near_rows), T=T1, R=0.0
        )
        # Sanity: the next-term chain really does annualize to the same value.
        next_variance, _, _, _ = calculate_single_term_variance(
            list(next_rows), T=T2, R=0.0
        )
        assert next_variance == pytest.approx(expected_variance, rel=1e-9)

        result = compute_vftse(
            near_rows=near_rows,
            next_rows=next_rows,
            days_near=days_near,
            days_next=days_next,
            risk_free_rate=0.0,
        )

        expected_vftse = round(100.0 * math.sqrt(expected_variance), 2)
        assert result["vftse"] == pytest.approx(expected_vftse, abs=0.01)

    def test_output_has_both_term_diagnostics(self):
        result = compute_vftse(
            near_rows=symmetric_chain(),
            next_rows=symmetric_chain(),
            days_near=10,
            days_next=40,
            risk_free_rate=0.0375,
        )
        assert result["near_term"]["days"] == 10
        assert result["next_term"]["days"] == 40
        assert result["vftse"] > 0
