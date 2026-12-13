from unittest.mock import patch

import pytest

from retry import retry_with_backoff, retry_with_reconnect


class TestRetryWithBackoff:
    def test_returns_result_on_first_success_without_sleeping(self):
        with patch("retry.time.sleep") as sleep:
            result = retry_with_backoff(lambda: 42, retries=3)
        assert result == 42
        sleep.assert_not_called()

    def test_retries_until_success(self):
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise ConnectionError("down")
            return "ok"

        with patch("retry.time.sleep") as sleep:
            result = retry_with_backoff(flaky, retries=5)
        assert result == "ok"
        assert calls["n"] == 3
        assert sleep.call_count == 2

    def test_backoff_doubles_each_attempt(self):
        def always_fails():
            raise ConnectionError("down")

        with patch("retry.time.sleep") as sleep:
            with pytest.raises(ConnectionError):
                retry_with_backoff(always_fails, retries=4, backoff=0.5)
        waits = [call.args[0] for call in sleep.call_args_list]
        assert waits == [0.5, 1.0, 2.0]

    def test_reraises_the_last_exception_after_exhausting_retries(self):
        def always_fails():
            raise ValueError("boom")

        with patch("retry.time.sleep"):
            with pytest.raises(ValueError, match="boom"):
                retry_with_backoff(always_fails, retries=3)

    def test_only_retries_exceptions_matching_retry_on(self):
        calls = {"n": 0}

        def raises_type_error():
            calls["n"] += 1
            raise TypeError("not retryable here")

        with patch("retry.time.sleep") as sleep:
            with pytest.raises(TypeError):
                retry_with_backoff(raises_type_error, retries=3, retry_on=ConnectionError)
        assert calls["n"] == 1  # failed immediately, no retry attempted
        sleep.assert_not_called()


class TestRetryWithReconnect:
    def test_returns_result_on_first_success_without_reconnecting(self):
        reconnect = lambda: None
        with patch("retry.time.sleep") as sleep:
            result = retry_with_reconnect(lambda: 42, reconnect, retries=3)
        assert result == 42
        sleep.assert_not_called()

    def test_reconnects_before_each_retry_on_connection_error(self):
        calls = {"n": 0}
        reconnects = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise ConnectionError("Not connected")
            return "ok"

        def reconnect():
            reconnects["n"] += 1

        with patch("retry.time.sleep"):
            result = retry_with_reconnect(flaky, reconnect, retries=5)
        assert result == "ok"
        assert calls["n"] == 3
        assert reconnects["n"] == 2  # once before each of the two failed retries

    def test_reraises_last_exception_after_exhausting_retries(self):
        reconnects = {"n": 0}

        def always_fails():
            raise ConnectionError("Not connected")

        def reconnect():
            reconnects["n"] += 1

        with patch("retry.time.sleep"):
            with pytest.raises(ConnectionError, match="Not connected"):
                retry_with_reconnect(always_fails, reconnect, retries=3)
        assert reconnects["n"] == 2  # not called after the final, un-retried attempt

    def test_only_retries_exceptions_matching_retry_on(self):
        calls = {"n": 0}
        reconnects = {"n": 0}

        def raises_type_error():
            calls["n"] += 1
            raise TypeError("not retryable here")

        def reconnect():
            reconnects["n"] += 1

        with patch("retry.time.sleep") as sleep:
            with pytest.raises(TypeError):
                retry_with_reconnect(
                    raises_type_error, reconnect, retries=3, retry_on=ConnectionError
                )
        assert calls["n"] == 1
        assert reconnects["n"] == 0
        sleep.assert_not_called()

    def test_retries_non_connection_errors_without_reconnecting(self):
        """retry_on stays Exception by default, matching retry_with_backoff --
        a transient error that isn't a dead socket (e.g. a slow response
        timing out) should still retry, just without reconnecting."""
        calls = {"n": 0}
        reconnects = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise TimeoutError("slow")
            return "ok"

        def reconnect():
            reconnects["n"] += 1

        with patch("retry.time.sleep"):
            result = retry_with_reconnect(flaky, reconnect, retries=5)
        assert result == "ok"
        assert calls["n"] == 3
        assert reconnects["n"] == 0
