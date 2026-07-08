import json
import os
import socket
import sys
import urllib.error
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from diagnostics import checks, classifier, report  # noqa: E402


# ---------- checks.py ----------

def test_check_dns_success():
    with patch("socket.gethostbyname", return_value="93.184.216.34"):
        result = checks.check_dns("example.com")
    assert result["passed"] is True
    assert "93.184.216.34" in result["detail"]


def test_check_dns_failure():
    with patch("socket.gethostbyname", side_effect=socket.gaierror("Name or service not known")):
        result = checks.check_dns("nonexistent.invalid")
    assert result["passed"] is False
    assert "DNS resolution failed" in result["detail"]


def test_check_http_status_success():
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.__enter__.return_value = mock_resp
    with patch("urllib.request.urlopen", return_value=mock_resp):
        result = checks.check_http_status("https://api.example.com/health", expected_status=200)
    assert result["passed"] is True


def test_check_http_status_mismatch_via_http_error():
    err = urllib.error.HTTPError(url="https://api.example.com", code=503, msg="Service Unavailable", hdrs=None, fp=None)
    with patch("urllib.request.urlopen", side_effect=err):
        result = checks.check_http_status("https://api.example.com", expected_status=200)
    assert result["passed"] is False
    assert "503" in result["detail"]


def test_check_http_status_url_error():
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("connection refused")):
        result = checks.check_http_status("https://api.example.com", expected_status=200)
    assert result["passed"] is False
    assert "request failed" in result["detail"]


def test_check_latency_within_sla():
    mock_resp = MagicMock()
    mock_resp.__enter__.return_value = mock_resp
    with patch("urllib.request.urlopen", return_value=mock_resp):
        result = checks.check_latency("https://api.example.com", max_ms=2000)
    assert result["passed"] is True


def test_check_latency_request_fails():
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timeout")):
        result = checks.check_latency("https://api.example.com")
    assert result["passed"] is False


def test_check_auth_header_present():
    result = checks.check_auth_header({"Authorization": "Bearer token123"})
    assert result["passed"] is True


def test_check_auth_header_missing():
    result = checks.check_auth_header({})
    assert result["passed"] is False


def test_check_json_schema_valid_dict():
    result = checks.check_json_schema({"id": 1, "status": "ok"}, required_keys=["id", "status"])
    assert result["passed"] is True


def test_check_json_schema_missing_keys():
    result = checks.check_json_schema({"id": 1}, required_keys=["id", "status"])
    assert result["passed"] is False
    assert "status" in result["detail"]


def test_check_json_schema_invalid_json_string():
    result = checks.check_json_schema("not-json", required_keys=["id"])
    assert result["passed"] is False


# ---------- classifier.py ----------

def test_classify_all_passed():
    results = [{"name": "dns_resolution", "passed": True, "detail": ""}]
    classification = classifier.classify_failure(results)
    assert classification["category"] == "OK"
    assert classification["escalate"] is False


def test_classify_config_issue_not_escalated():
    results = [
        {"name": "dns_resolution", "passed": False, "detail": "DNS resolution failed"},
        {"name": "http_status", "passed": False, "detail": "expected 200, got 000"},
    ]
    classification = classifier.classify_failure(results)
    assert classification["category"] == "CONFIGURATION_ISSUE"
    assert classification["escalate"] is False
    assert classification["root_cause_check"] == "dns_resolution"


def test_classify_integration_failure_escalated():
    results = [{"name": "http_status", "passed": False, "detail": "expected 200, got 500"}]
    classification = classifier.classify_failure(results)
    assert classification["category"] == "INTEGRATION_FAILURE"
    assert classification["escalate"] is True


# ---------- report.py ----------

def test_generate_bug_report_contains_key_sections():
    results = [{"name": "http_status", "passed": False, "detail": "expected 200, got 500"}]
    classification = {"category": "INTEGRATION_FAILURE", "escalate": True, "root_cause_check": "http_status"}
    md = report.generate_bug_report("CASE-101", "Customer sees 500 on checkout", results, classification)
    assert "CASE-101" in md
    assert "INTEGRATION_FAILURE" in md
    assert "http_status" in md
    assert "FAIL" in md


def test_log_to_knowledge_base_creates_and_appends(tmp_path):
    kb_path = str(tmp_path / "kb.json")
    classification = {"category": "CONFIGURATION_ISSUE", "escalate": False}

    report.log_to_knowledge_base(kb_path, "CASE-1", "Auth header missing", classification)
    report.log_to_knowledge_base(kb_path, "CASE-2", "DNS failure", classification)

    with open(kb_path, "r", encoding="utf-8") as f:
        kb = json.load(f)

    assert len(kb["entries"]) == 2
    assert kb["entries"][0]["case_id"] == "CASE-1"
    assert kb["entries"][1]["case_id"] == "CASE-2"
