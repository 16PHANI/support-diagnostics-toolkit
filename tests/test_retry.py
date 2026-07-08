import pytest

from diagnostics.retry import retry_with_backoff


def test_succeeds_first_try_no_sleep():
    calls = []

    def fn():
        return "ok"

    def fake_sleep(delay):
        calls.append(delay)

    result, attempts, retried = retry_with_backoff(fn, should_retry=lambda e: True, sleep_fn=fake_sleep)
    assert result == "ok"
    assert attempts == 1
    assert retried is False
    assert calls == []


def test_retries_then_succeeds_uses_backoff_delays():
    attempts_made = {"count": 0}
    sleeps = []

    def fn():
        attempts_made["count"] += 1
        if attempts_made["count"] < 3:
            raise ConnectionError("flaky")
        return "recovered"

    result, attempts, retried = retry_with_backoff(
        fn,
        should_retry=lambda e: isinstance(e, ConnectionError),
        max_attempts=5,
        base_delay=0.2,
        sleep_fn=sleeps.append,
    )
    assert result == "recovered"
    assert attempts == 3
    assert retried is True
    assert sleeps == [0.2, 0.4]  # exponential backoff, one sleep per failed attempt before success


def test_exhausts_retries_and_raises_last_exception():
    def fn():
        raise TimeoutError("always times out")

    with pytest.raises(TimeoutError):
        retry_with_backoff(fn, should_retry=lambda e: True, max_attempts=3, sleep_fn=lambda d: None)


def test_non_retryable_exception_raises_immediately_no_sleep():
    calls = []

    def fn():
        raise ValueError("not worth retrying")

    with pytest.raises(ValueError):
        retry_with_backoff(fn, should_retry=lambda e: False, max_attempts=5, sleep_fn=calls.append)
    assert calls == []  # never slept - failed fast on attempt 1
