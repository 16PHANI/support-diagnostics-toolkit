from diagnostics.classifier import classify_failure
from diagnostics.models import Category, CheckResult, Severity


def _passed(name):
    return CheckResult(name=name, passed=True, detail="ok")


def _failed(name):
    return CheckResult(name=name, passed=False, detail="failed")


def test_all_passed_is_ok():
    classification = classify_failure([_passed("dns_resolution"), _passed("http_status")])
    assert classification.category == Category.OK
    assert classification.severity == Severity.OK
    assert classification.escalate is False
    assert classification.confidence == 1.0


def test_single_dns_failure_is_config_issue_p3_not_escalated():
    classification = classify_failure([_failed("dns_resolution")])
    assert classification.category == Category.CONFIGURATION_ISSUE
    assert classification.severity == Severity.P3
    assert classification.escalate is False
    assert classification.root_cause_check == "dns_resolution"
    assert classification.confidence == 1.0


def test_single_http_failure_is_integration_failure_escalated():
    classification = classify_failure([_failed("http_status")])
    assert classification.category == Category.INTEGRATION_FAILURE
    assert classification.escalate is True
    assert classification.severity == Severity.P2


def test_single_latency_failure_is_performance_degradation_p2():
    classification = classify_failure([_failed("latency")])
    assert classification.category == Category.PERFORMANCE_DEGRADATION
    assert classification.severity == Severity.P2
    assert classification.escalate is True


def test_dns_outranks_http_as_root_cause_when_both_fail():
    # DNS failing explains the HTTP failure that follows it - DNS should win.
    classification = classify_failure([_failed("http_status"), _failed("dns_resolution")])
    assert classification.root_cause_check == "dns_resolution"
    assert classification.category == Category.CONFIGURATION_ISSUE


def test_dns_plus_http_failure_stays_p3_since_dns_explains_the_cascade():
    # DNS being broken is *why* HTTP also fails - one root cause, not two
    # independent problems - so this should stay a self-serve P3, not jump
    # to P1 just because two checks happened to fail.
    classification = classify_failure([_failed("dns_resolution"), _failed("http_status")])
    assert classification.severity == Severity.P3
    assert classification.category == Category.CONFIGURATION_ISSUE


def test_two_independent_non_config_failures_bump_to_p1():
    # http_status and latency failing together are NOT explained by a
    # single root cause the way DNS->HTTP is - two independent signals,
    # so this should escalate harder than either alone.
    classification = classify_failure([_failed("http_status"), _failed("latency")])
    assert classification.severity == Severity.P1


def test_high_affected_customers_bumps_to_p1_even_for_single_failure():
    classification = classify_failure([_failed("latency")], affected_customers=25)
    assert classification.severity == Severity.P1


def test_confidence_drops_with_a_close_runner_up():
    single = classify_failure([_failed("dns_resolution")])
    competing = classify_failure([_failed("dns_resolution"), _failed("auth_header")])
    assert competing.confidence < single.confidence


def test_unknown_check_name_maps_to_unknown_category():
    classification = classify_failure([_failed("some_new_check_not_in_weights_table")])
    assert classification.category == Category.UNKNOWN


def test_two_unweighted_checks_competing_does_not_crash_confidence_math():
    # Both failures have an unrecognized name (weight 0 in CHECK_WEIGHTS),
    # so top_weight is 0 - confidence must fall back safely instead of
    # dividing by zero.
    classification = classify_failure([_failed("brand_new_check_a"), _failed("brand_new_check_b")])
    assert classification.confidence == 0.5
