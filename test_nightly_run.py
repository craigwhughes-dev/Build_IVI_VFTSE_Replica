import datetime
from unittest.mock import MagicMock, patch

import nightly_run


class TestWeekendGuard:
    def test_saturday_skips_without_connecting(self):
        saturday = datetime.date(2026, 12, 12)
        with patch("nightly_run.datetime.date") as fake_date, \
             patch("nightly_run.connect") as fake_connect, \
             patch("nightly_run.append_history") as fake_append:
            fake_date.today.return_value = saturday
            nightly_run.main()

        fake_connect.assert_not_called()
        fake_append.assert_not_called()

    def test_sunday_skips_without_connecting(self):
        sunday = datetime.date(2026, 12, 13)
        with patch("nightly_run.datetime.date") as fake_date, \
             patch("nightly_run.connect") as fake_connect, \
             patch("nightly_run.append_history") as fake_append:
            fake_date.today.return_value = sunday
            nightly_run.main()

        fake_connect.assert_not_called()
        fake_append.assert_not_called()

    def test_weekday_runs_as_normal(self):
        monday = datetime.date(2026, 12, 14)
        fake_ib = MagicMock()
        fake_result = {
            "vftse": 14.0,
            "near_term": {"days": 10, "F": 11000.0, "K0": 11000.0, "n_strikes": 100},
            "next_term": {"days": 40, "F": 11050.0, "K0": 11050.0, "n_strikes": 100},
        }
        with patch("nightly_run.datetime.date") as fake_date, \
             patch("nightly_run.connect", return_value=fake_ib), \
             patch("nightly_run.fetch_and_compute_ftse", return_value=fake_result), \
             patch("nightly_run.append_history") as fake_append:
            fake_date.today.return_value = monday
            nightly_run.main()

        fake_append.assert_called_once()
        assert fake_append.call_args[0][0]["vftse"] == 14.0
