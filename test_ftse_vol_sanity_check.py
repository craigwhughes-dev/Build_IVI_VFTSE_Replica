import statistics

import pytest

from ftse_vol_sanity_check import (
    KNOWN_VOL_EVENTS,
    align_by_date,
    daily_returns,
    event_reaction_ok,
    exclude_outlier_returns,
    is_anti_correlated,
    load_aligned_returns,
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


@pytest.fixture(scope="module")
def real_data():
    return load_aligned_returns()


class TestRealDataSanityCheck:
    """Runs the actual sanity check against the bundled real-data snapshot
    (data/isf_l_daily.csv, data/vix_daily.csv -- see refresh_data.py), so a
    change that breaks the check's own logic fails here instead of only
    being noticed by someone reading the script's printed output by eye.
    """

    def test_covers_the_full_real_history_both_series_have(self, real_data):
        dates, *_ = real_data
        # ISF.L (from 2003-04-29) is the shorter series, so it bounds the
        # overlap; this is a floor, not an exact count, so it doesn't need
        # updating every time refresh_data.py pulls in a few more days.
        assert len(dates) > 5000
        assert dates[0] <= "2003-05-01"

    def test_excludes_the_known_2004_consolidation_artifact(self, real_data):
        *_, excluded = real_data
        excluded_dates = {d for d, _ in excluded}
        assert "2004-04-16" in excluded_dates

    def test_isfl_and_vix_are_anti_correlated(self, real_data):
        *_, isfl_series, vix_series, _ = real_data
        corr = statistics.correlation(isfl_series, vix_series)
        assert is_anti_correlated(corr)
        # A real regression bar, not just "negative": this dataset measured
        # -0.394 when the check was built. A big drift either means the
        # snapshot changed a lot or the calculation broke -- either way,
        # worth a human looking rather than silently accepting any negative.
        assert corr < -0.3

    @pytest.mark.parametrize("start,end,label", KNOWN_VOL_EVENTS)
    def test_known_vol_event_shows_drawdown_and_vix_spike(self, real_data, start, end, label):
        dates, isfl_closes, vix_closes, *_ = real_data
        dd = max_drawdown_pct(dates, isfl_closes, start, end)
        jump = vix_jump_pct(dates, vix_closes, start, end)
        assert dd is not None and jump is not None, f"{label}: no data in range"
        assert event_reaction_ok(dd, jump), f"{label}: drawdown={dd:.1f}% jump={jump:.1f}%"
