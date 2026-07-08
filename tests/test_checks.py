import socket
import urllib.error
from unittest.mock import MagicMock, patch

from diagnostics import checks
from diagnostics.models import SupportCase


def _case(**overrides):
    defaults = dict(case_id="C-1", summary="test case")
    defaults.update(overrides)
    return SupportCase(**defaults)


# ---------- validate_json_schema (pure, no mocking needed) ----------

def test_validate_json_schema_valid_dict():
    passed, detail = checks.validate_json_schema({"id": 1, "status": "ok"}, ["id", "status"])
    assert passed is True


def test_validate_json_schema_missing_keys():
    passed, detail = checks.validate_json_schema({"id": 1}, ["id", "status"])
    assert passed is False
    assert "status" in detail


def test_validate_json_schema_invalid_json_bytes():
    passed, detail = checks.validate_json_schema(b"not-json", ["id"])
    assert passed is False


def test_validate_json_schema_non_dict_payload():
    passed, detail = checks.validate_json_schema([1, 2, 3], ["id"])
    assert passed is False
    assert "not a JSON object" in detail


# ---------- _is_transient_urlerror (direct, no mocking needed) ----------

def test_is_transient_urlerror_raw_timeout_not_wrapped_in_urlerror():
    # urlopen usually wraps connection issues in URLError, but the predicate
    # should also recognize a raw TimeoutError/ConnectionError if one ever
    # surfaces unwrapped (e.g. from a future stdlib change or a caller
    # reusing this predicate directly).
    assert checks._is_transient_urlerror(TimeoutError("timed out")) is True


def test_is_transient_urlerror_raw_value_error_is_not_transient():
    assert checks._is_transient_urlerror(ValueError("not network related")) is False


# ---------- check_dns ----------

def test_check_dns_success_no_retry_needed():
    with patch("socket.gethostbyname", return_value="93.184.216.34"):
        result = checks.check_dns(_case(hostname="example.com"))
    assert result.passed is True
    assert result.attempts == 1
    assert "93.184.216.34" in result.detail


def test_check_dns_permanent_failure_no_retry():
    err = socket.gaierror(socket.EAI_NONAME, "Name or service not known")
    with patch("socket.gethostbyname", side_effect=err):
        result = checks.check_dns(_case(hostname="nonexistent.invalid"))
    assert result.passed is False
    assert result.attempts == 1
    assert result.transient is False


def test_check_dns_transient_failure_retries_then_succeeds():
    transient_err = socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution")
    call_count = {"n": 0}

    def flaky_resolve(hostname):
        call_count["n"] += 1
        if call_count["n"] < 2:
            raise transient_err
        return "10.0.0.1"

    with patch("socket.gethostbyname", side_effect=flaky_resolve):
        result = checks.check_dns(_case(hostname="example.com"), max_attempts=3)
    assert result.passed is True
    assert result.attempts == 2


def test_check_dns_no_hostname_configured():
    result = checks.check_dns(_case(hostname=None))
    assert result.passed is False
    assert "no hostname" in result.detail


# ---------- check_http_status ----------

def test_check_http_status_success():
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.__enter__.return_value = mock_resp
    with patch("urllib.request.urlopen", return_value=mock_resp):
        result = checks.check_http_status(_case(url="https://api.example.com/health"))
    assert result.passed is True
    assert result.attempts == 1


def test_check_http_status_real_error_response_not_retried():
    err = urllib.error.HTTPError(url="https://api.example.com", code=503, msg="Service Unavailable", hdrs=None, fp=None)
    with patch("urllib.request.urlopen", side_effect=err):
        result = checks.check_http_status(_case(url="https://api.example.com"))
    assert result.passed is False
    assert result.attempts == 1
    assert "503" in result.detail


def test_check_http_status_transient_connection_error_exhausts_retries():
    err = urllib.error.URLError(ConnectionRefusedError("refused"))
    with patch("urllib.request.urlopen", side_effect=err):
        result = checks.check_http_status(_case(url="https://api.example.com"), max_attempts=2)
    assert result.passed is False
    assert result.attempts == 2
    assert result.transient is True


def test_check_http_status_transient_error_recovers():
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.__enter__.return_value = mock_resp
    call_count = {"n": 0}

    def flaky_urlopen(req, timeout=None):
        call_count["n"] += 1
        if call_count["n"] < 2:
            raise urllib.error.URLError(TimeoutError("timed out"))
        return mock_resp

    with patch("urllib.request.urlopen", side_effect=flaky_urlopen):
        result = checks.check_http_status(_case(url="https://api.example.com", expected_status=200), max_attempts=3)
    assert result.passed is True
    assert result.attempts == 2


def test_check_http_status_no_url_configured():
    result = checks.check_http_status(_case(url=None))
    assert result.passed is False


# ---------- check_latency ----------

def test_check_latency_within_sla():
    mock_resp = MagicMock()
    mock_resp.__enter__.return_value = mock_resp
    with patch("urllib.request.urlopen", return_value=mock_resp):
        result = checks.check_latency(_case(url="https://api.example.com", max_latency_ms=2000))
    assert result.passed is True


def test_check_latency_request_fails():
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timeout")):
        result = checks.check_latency(_case(url="https://api.example.com"))
    assert result.passed is False


def test_check_latency_no_url_configured():
    result = checks.check_latency(_case(url=None))
    assert result.passed is False
    assert "no url" in result.detail


# ---------- check_auth_header ----------

def test_check_auth_header_present():
    result = checks.check_auth_header(_case(headers={"Authorization": "Bearer token123"}))
    assert result.passed is True


def test_check_auth_header_missing():
    result = checks.check_auth_header(_case(headers={}))
    assert result.passed is False


def test_check_auth_header_empty_string_counts_as_missing():
    result = checks.check_auth_header(_case(headers={"Authorization": ""}))
    assert result.passed is False


# ---------- check_json_schema ----------

def test_check_json_schema_valid_response():
    mock_resp = MagicMock()
    mock_resp.read.return_value = b'{"id": 1, "status": "ok"}'
    mock_resp.__enter__.return_value = mock_resp
    with patch("urllib.request.urlopen", return_value=mock_resp):
        result = checks.check_json_schema(_case(url="https://api.example.com", required_keys=["id", "status"]))
    assert result.passed is True


def test_check_json_schema_fetch_fails():
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")):
        result = checks.check_json_schema(_case(url="https://api.example.com", required_keys=["id"]))
    assert result.passed is False
    assert "could not fetch" in result.detail


def test_check_json_schema_no_url_configured():
    result = checks.check_json_schema(_case(url=None))
    assert result.passed is False
