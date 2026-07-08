"""
Concrete diagnostic checks.

Stdlib-only (socket / urllib) on purpose — no requests, no external
HTTP client — so the toolkit runs unmodified in the kind of locked-down,
no-extra-dependencies environment real internal support tooling often
has to live in.

Each network-facing check distinguishes a *transient* failure (worth
retrying) from a *permanent* one (retrying just wastes time and delays
the real diagnosis):
  - DNS: only retries `socket.gaierror` whose errno is EAI_AGAIN
    (resolver hiccup); a genuinely bad hostname fails immediately.
  - HTTP: retries connection-level failures (timeout, reset, refused);
    an HTTP error response (e.g. a real 500) is not retried — that's a
    signal in its own right, not a fluke.
"""
from __future__ import annotations

import socket
import time
import urllib.error
import urllib.request
from typing import Any

from .models import CheckResult, SupportCase
from .registry import register_check
from .retry import retry_with_backoff

TRANSIENT_URL_REASONS = (
    TimeoutError,
    ConnectionRefusedError,
    ConnectionResetError,
    ConnectionAbortedError,
    BrokenPipeError,
)


def _is_transient_urlerror(exc: BaseException) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return False  # a real response with a status code is a signal, not a fluke
    if isinstance(exc, urllib.error.URLError):
        return isinstance(exc.reason, TRANSIENT_URL_REASONS)
    return isinstance(exc, TRANSIENT_URL_REASONS)


def _is_transient_dns_error(exc: socket.gaierror) -> bool:
    return getattr(exc, "errno", None) == socket.EAI_AGAIN


def validate_json_schema(payload: Any, required_keys: list[str]) -> tuple[bool, str]:
    """Pure validation logic, split out from the network call so it's testable
    without mocking urllib at all."""
    import json

    if isinstance(payload, (str, bytes)):
        try:
            payload = json.loads(payload)
        except (json.JSONDecodeError, TypeError) as exc:
            return False, f"response is not valid JSON: {exc}"
    if not isinstance(payload, dict):
        return False, "response payload is not a JSON object"
    missing = [key for key in required_keys if key not in payload]
    if missing:
        return False, f"missing keys: {missing}"
    return True, "all required keys present"


@register_check("dns_resolution")
def check_dns(case: SupportCase, timeout: float = 3.0, max_attempts: int = 3) -> CheckResult:
    hostname = case.hostname
    if not hostname:
        return CheckResult(name="dns_resolution", passed=False, detail="no hostname configured for this case")

    def _resolve() -> str:
        original = socket.getdefaulttimeout()
        socket.setdefaulttimeout(timeout)
        try:
            return socket.gethostbyname(hostname)
        finally:
            socket.setdefaulttimeout(original)

    try:
        ip, attempts, _ = retry_with_backoff(
            _resolve,
            should_retry=lambda e: isinstance(e, socket.gaierror) and _is_transient_dns_error(e),
            max_attempts=max_attempts,
        )
        return CheckResult(name="dns_resolution", passed=True, detail=f"{hostname} -> {ip}", attempts=attempts)
    except socket.gaierror as exc:
        transient = _is_transient_dns_error(exc)
        return CheckResult(
            name="dns_resolution",
            passed=False,
            detail=f"DNS resolution failed: {exc}",
            attempts=max_attempts if transient else 1,
            transient=transient,
        )


@register_check("http_status")
def check_http_status(case: SupportCase, timeout: float = 5.0, max_attempts: int = 3) -> CheckResult:
    url = case.url
    if not url:
        return CheckResult(name="http_status", passed=False, detail="no url configured for this case")

    def _request() -> int:
        req = urllib.request.Request(url, headers=case.headers or {})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status: int = resp.status
            return status

    try:
        status, attempts, _ = retry_with_backoff(
            _request, should_retry=_is_transient_urlerror, max_attempts=max_attempts
        )
        passed = status == case.expected_status
        detail = f"expected {case.expected_status}, got {status}"
        return CheckResult(name="http_status", passed=passed, detail=detail, attempts=attempts)
    except urllib.error.HTTPError as exc:
        passed = exc.code == case.expected_status
        detail = f"expected {case.expected_status}, got {exc.code}"
        return CheckResult(name="http_status", passed=passed, detail=detail, attempts=1)
    except urllib.error.URLError as exc:
        return CheckResult(
            name="http_status",
            passed=False,
            detail=f"request failed after {max_attempts} attempt(s): {exc.reason}",
            attempts=max_attempts,
            transient=True,
        )


@register_check("latency")
def check_latency(case: SupportCase, timeout: float = 5.0) -> CheckResult:
    """Deliberately single-attempt, no retry: retrying a slow request and
    reporting the retry's latency would hide the exact symptom the customer
    is reporting."""
    url = case.url
    if not url:
        return CheckResult(name="latency", passed=False, detail="no url configured for this case")

    start = time.monotonic()
    try:
        req = urllib.request.Request(url, headers=case.headers or {})
        with urllib.request.urlopen(req, timeout=timeout):
            pass
        elapsed_ms = int((time.monotonic() - start) * 1000)
        passed = elapsed_ms <= case.max_latency_ms
        return CheckResult(name="latency", passed=passed, detail=f"{elapsed_ms}ms (limit {case.max_latency_ms}ms)")
    except (urllib.error.URLError, urllib.error.HTTPError) as exc:
        detail = f"request failed before latency could be measured: {exc}"
        return CheckResult(name="latency", passed=False, detail=detail)


@register_check("auth_header")
def check_auth_header(case: SupportCase, required_key: str = "Authorization") -> CheckResult:
    present = required_key in case.headers and bool(case.headers[required_key])
    detail = f"{required_key!r} header present" if present else f"{required_key!r} header missing or empty"
    return CheckResult(name="auth_header", passed=present, detail=detail)


@register_check("json_schema")
def check_json_schema(case: SupportCase, timeout: float = 5.0) -> CheckResult:
    url = case.url
    if not url:
        return CheckResult(name="json_schema", passed=False, detail="no url configured for this case")

    try:
        req = urllib.request.Request(url, headers=case.headers or {})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except (urllib.error.URLError, urllib.error.HTTPError) as exc:
        return CheckResult(name="json_schema", passed=False, detail=f"could not fetch response to validate: {exc}")

    passed, detail = validate_json_schema(body, case.required_keys)
    return CheckResult(name="json_schema", passed=passed, detail=detail)
