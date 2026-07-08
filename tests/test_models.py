from diagnostics.models import Category, CheckResult, Classification, Severity, SupportCase


def test_check_result_defaults():
    r = CheckResult(name="x", passed=True, detail="ok")
    assert r.attempts == 1
    assert r.transient is False


def test_classification_defaults():
    c = Classification(category=Category.OK, severity=Severity.OK, escalate=False)
    assert c.failed_checks == []
    assert c.root_cause_check is None
    assert c.confidence == 1.0


def test_support_case_defaults():
    case = SupportCase(case_id="C-1", summary="test")
    assert case.expected_status == 200
    assert case.headers == {}
    assert case.required_keys == []
    assert case.check_latency is True
    assert case.affected_customers == 1
    assert case.checks_to_run is None


def test_support_case_from_dict_filters_unknown_keys():
    raw = {
        "case_id": "C-2",
        "summary": "test case",
        "url": "http://example.com",
        "some_future_field_we_dont_know_about_yet": "ignored",
    }
    case = SupportCase.from_dict(raw)
    assert case.case_id == "C-2"
    assert case.url == "http://example.com"
    assert not hasattr(case, "some_future_field_we_dont_know_about_yet")


def test_support_case_from_dict_full_shape():
    raw = {
        "case_id": "C-3",
        "summary": "full case",
        "hostname": "example.com",
        "url": "http://example.com",
        "expected_status": 201,
        "headers": {"Authorization": "Bearer x"},
        "required_keys": ["id"],
        "check_latency": False,
        "max_latency_ms": 500,
        "affected_customers": 12,
        "checks_to_run": ["dns_resolution"],
        "resolution": "restarted the service",
    }
    case = SupportCase.from_dict(raw)
    assert case.expected_status == 201
    assert case.affected_customers == 12
    assert case.checks_to_run == ["dns_resolution"]
    assert case.resolution == "restarted the service"
