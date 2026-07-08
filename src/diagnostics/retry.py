"""
Generic retry-with-exponential-backoff.

Real support tooling has to tell "the endpoint is actually broken" apart
from "that one request happened to time out." Retrying a handful of
times with backoff before declaring a hard failure avoids misclassifying
a network blip as an INTEGRATION_FAILURE and escalating for nothing.

`should_retry` is a predicate rather than a fixed exception tuple
because the *same* exception type (e.g. urllib.error.URLError) wraps
both transient causes (connection reset) and permanent ones (bad
hostname) — the decision has to look inside the exception, not just at
its type. See diagnostics/checks.py for the concrete predicates.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def retry_with_backoff(
    fn: Callable[[], T],
    *,
    should_retry: Callable[[BaseException], bool],
    max_attempts: int = 3,
    base_delay: float = 0.2,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[T, int, bool]:
    """
    Call fn() up to max_attempts times if it raises and should_retry(exc)
    says the failure looks transient.

    Returns (result, attempts_used, retried) on success.
    Re-raises immediately if should_retry(exc) is False (fail fast).
    Re-raises the last exception once max_attempts is exhausted.
    """
    last_exc: BaseException | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            result = fn()
            return result, attempt, attempt > 1
        except BaseException as exc:  # noqa: BLE001 - deliberately broad; should_retry decides
            if not should_retry(exc):
                raise
            last_exc = exc
            if attempt == max_attempts:
                break
            sleep_fn(base_delay * (2 ** (attempt - 1)))  # 0.2s, 0.4s, 0.8s, ...
    assert last_exc is not None
    raise last_exc
