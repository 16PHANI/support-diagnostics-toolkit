"""
Diagnostic checks for reproducing customer-reported support cases.

Each check function returns a dict:
    {"name": str, "passed": bool, "detail": str}

Checks are intentionally dependency-free (stdlib only) so the toolkit
can run in locked-down / restricted network environments, which is a
common constraint in real support tooling.
"""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional


def check_dns(hostname: str, timeout: float = 3.0) -> Dict[str, Any]:
    """Resolve a hostname. Flags DNS-layer failures before touching HTTP."""
    original_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(timeout)
    try:
        ip = socket.gethostbyname(hostname)
        return {"name": "dns_resolution", "passed": True, "detail": f"{hostname} -> {ip}"}
    except socket.gaierror as exc:
        return {"name": "dns_resolution", "passed": False, "detail": f"DNS resolution failed: {exc}"}
    finally:
        socket.setdefaulttimeout(original_timeout)


def check_http_status(
    url: str,
    expected_status: int = 200,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 5.0,
) -> Dict[str, Any]:
    """Issue a request and compare the returned status code to what's expected."""
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.status
            passed = status == expected_status
            detail = f"expected {expected_status}, got {status}"
            return {"name": "http_status", "passed": passed, "detail": detail}
    except urllib.error.HTTPError as exc:
        passed = exc.code == expected_status
        return {"name": "http_status", "passed": passed, "detail": f"expected {expected_status}, got {exc.code}"}
    except urllib.error.URLError as exc:
        return {"name": "http_status", "passed": False, "detail": f"request failed: {exc.reason}"}


def check_latency(url: str, max_ms: int = 2000, timeout: float = 5.0) -> Dict[str, Any]:
    """Fail the case if response time exceeds an SLA threshold."""
    start = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=timeout):
            pass
        elapsed_ms = int((time.monotonic() - start) * 1000)
        passed = elapsed_ms <= max_ms
        return {"name": "latency", "passed": passed, "detail": f"{elapsed_ms}ms (limit {max_ms}ms)"}
    except (urllib.error.URLError, urllib.error.HTTPError) as exc:
        return {"name": "latency", "passed": False, "detail": f"request failed before latency could be measured: {exc}"}


def check_auth_header(headers: Dict[str, str], required_key: str = "Authorization") -> Dict[str, Any]:
    """Confirm the request actually carried the auth header the integration needs."""
    present = required_key in headers and bool(headers[required_key])
    detail = f"'{required_key}' header present" if present else f"'{required_key}' header missing or empty"
    return {"name": "auth_header", "passed": present, "detail": detail}


def check_json_schema(payload: Any, required_keys: list[str]) -> Dict[str, Any]:
    """Validate that an API response contains the fields a downstream integration expects."""
    if isinstance(payload, (str, bytes)):
        try:
            payload = json.loads(payload)
        except (json.JSONDecodeError, TypeError) as exc:
            return {"name": "json_schema", "passed": False, "detail": f"response is not valid JSON: {exc}"}

    if not isinstance(payload, dict):
        return {"name": "json_schema", "passed": False, "detail": "response payload is not a JSON object"}

    missing = [key for key in required_keys if key not in payload]
    if missing:
        return {"name": "json_schema", "passed": False, "detail": f"missing keys: {missing}"}
    return {"name": "json_schema", "passed": True, "detail": "all required keys present"}
