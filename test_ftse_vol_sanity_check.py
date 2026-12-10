import pytest

from ftse_vol_sanity_check import (
    align_by_date,
    daily_returns,
    exclude_outlier_returns,
    max_drawdown_pct,
    vix_jump_pct,
)


class TestDailyReturns:
    def test_simple_returns(self):
        dates = ["2020-01-01", "2020-01-02", "2020-01-03"]
        closes = [100.0, 110.0, 99.0]
        returns = daily_returns(dates, closes)
        assert returns == [
            ("2020-01-02", pytest.approx(0.10)),
            ("2020-01-03", pytest.approx(-0.10)),
        ]


class TestExcludeOutlierReturns:
    def test_splits_outliers_from_ordinary_moves(self):
        returns = [("d1", 0.01), ("d2", -0.99), ("d3", -0.02)]
        kept, excluded = exclude_outlier_returns(returns, threshold=0.30)
        assert kept == [("d1", 0.01), ("d3", -0.02)]
        assert excluded == [("d2", -0.99)]


class TestAlignByDate:
    def test_inner_joins_and_sorts_on_common_dates(self):
        a = {"2020-01-02": 1.0, "2020-01-01": 2.0, "2020-01-05": 3.0}
        b = {"2020-01-01": 10.0, "2020-01-02": 20.0}
        dates, va, vb = align_by_date(a, b)
        assert dates == ["2020-01-01", "2020-01-02"]
        assert va == [2.0, 1.0]
        assert vb == [10.0, 20.0]


class TestMaxDrawdownPct:
    def test_peak_to_trough_within_window(self):
        dates = ["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-04"]
        closes = [100.0, 120.0, 90.0, 110.0]
        # peak 120 on day 2, trough 90 on day 3 -> -25%
        assert max_drawdown_pct(dates, closes, "2020-01-01", "2020-01-04") == pytest.approx(-25.0)

    def test_returns_none_when_window_has_no_data(self):
        dates = ["2020-01-01"]
        closes = [100.0]
        assert max_drawdown_pct(dates, closes, "2021-01-01", "2021-01-02") is None


class TestVixJumpPct:
    def test_jump_vs_pre_window_baseline(self):
        dates = [f"2020-01-0{d}" for d in range(1, 8)]
        vix = [20.0, 20.0, 20.0, 20.0, 20.0, 40.0, 30.0]
        # baseline = avg of first 5 (all 20.0), peak in window (days 6-7) = 40.0 -> +100%
        jump = vix_jump_pct(dates, vix, "2020-01-06", "2020-01-07", pre_days=5)
        assert jump == pytest.approx(100.0)

    def test_returns_none_without_pre_window_data(self):
        dates = ["2020-01-06", "2020-01-07"]
        vix = [40.0, 30.0]
        assert vix_jump_pct(dates, vix, "2020-01-06", "2020-01-07") is None
