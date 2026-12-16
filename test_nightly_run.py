import datetime
from unittest.mock import MagicMock, call, patch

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


class _FakeNow(datetime.datetime):
    """A datetime.datetime subclass whose now() returns a class-level clock,
    advanced in lockstep with mocked time.sleep() calls so retry/cutoff math
    runs instantly in tests instead of actually sleeping for hours."""
    _clock = None

    @classmethod
    def now(cls, tz=None):
        return cls._clock

    @classmethod
    def advance(cls, seconds):
        cls._clock += datetime.timedelta(seconds=seconds)


class TestOvernightRetry:
    """main()'s retry loop: doubling backoff (10/20/40/80... min) around the
    whole run(), up to the next 07:00 cutoff, replacing the old single-attempt
    give-up that let an 18:00 Gateway outage fail the whole night."""

    def test_retries_with_doubling_backoff_then_succeeds(self):
        monday = datetime.date(2026, 12, 14)
        _FakeNow._clock = datetime.datetime(2026, 12, 14, 18, 0, 0)
        fake_ib = MagicMock()
        fake_result = {
            "vftse": 14.0,
            "near_term": {"days": 10, "F": 11000.0, "K0": 11000.0, "n_strikes": 100},
            "next_term": {"days": 40, "F": 11050.0, "K0": 11050.0, "n_strikes": 100},
        }
        run_calls = [ConnectionError("refused"), ConnectionError("refused"), fake_result]

        def fake_run():
            result = run_calls.pop(0)
            if isinstance(result, Exception):
                raise result
            return {
                "timestamp": "x", "vftse": result["vftse"],
                "near_days": 10, "near_F": 0.0, "near_K0": 0.0, "near_n": 0,
                "next_days": 40, "next_F": 0.0, "next_K0": 0.0, "next_n": 0, "error": "",
            }

        def fake_sleep(seconds):
            _FakeNow.advance(seconds)

        with patch("nightly_run.datetime.date") as fake_date, \
             patch("nightly_run.datetime.datetime", _FakeNow), \
             patch("nightly_run.run", side_effect=fake_run), \
             patch("nightly_run.time.sleep", side_effect=fake_sleep) as fake_sleep_mock, \
             patch("nightly_run.append_history") as fake_append:
            fake_date.today.return_value = monday
            nightly_run.main()

        assert fake_sleep_mock.call_args_list == [call(600), call(1200)]
        fake_append.assert_called_once()
        assert fake_append.call_args[0][0]["vftse"] == 14.0

    def test_gives_up_at_cutoff_and_writes_error_row(self):
        monday = datetime.date(2026, 12, 14)
        _FakeNow._clock = datetime.datetime(2026, 12, 14, 18, 0, 0)

        def fake_run():
            raise ConnectionError("still refused")

        def fake_sleep(seconds):
            _FakeNow.advance(seconds)

        with patch("nightly_run.datetime.date") as fake_date, \
             patch("nightly_run.datetime.datetime", _FakeNow), \
             patch("nightly_run.run", side_effect=fake_run), \
             patch("nightly_run.time.sleep", side_effect=fake_sleep), \
             patch("nightly_run.append_history") as fake_append, \
             patch("nightly_run.sys.exit", side_effect=SystemExit) as fake_exit:
            fake_date.today.return_value = monday
            try:
                nightly_run.main()
            except SystemExit:
                pass

        fake_exit.assert_called_once_with(1)
        fake_append.assert_called_once()
        assert "still refused" in fake_append.call_args[0][0]["error"]
        assert _FakeNow._clock >= datetime.datetime(2026, 12, 15, 7, 0, 0)
