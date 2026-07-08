from diagnostics.models import Category, CheckResult, Classification, Severity
from diagnostics.report import generate_bug_report


def test_bug_report_contains_key_sections():
    results = [CheckResult(name="http_status", passed=False, detail="expected 200, got 500", attempts=2)]
    classification = Classification(
        category=Category.INTEGRATION_FAILURE,
        severity=Severity.P2,
        escalate=True,
        root_cause_check="http_status",
        confidence=1.0,
    )
    md = generate_bug_report("CASE-101", "Customer sees 500 on checkout", results, classification)
    assert "CASE-101" in md
    assert "INTEGRATION_FAILURE" in md
    assert "P2" in md
    assert "http_status" in md
    assert "FAIL" in md
    assert "2" in md  # attempts column


def test_bug_report_omits_similar_cases_section_when_none_given():
    classification = Classification(category=Category.OK, severity=Severity.OK, escalate=False)
    md = generate_bug_report("CASE-1", "all good", [], classification)
    assert "Similar Past Cases" not in md


def test_bug_report_includes_similar_cases_when_given():
    classification = Classification(category=Category.CONFIGURATION_ISSUE, severity=Severity.P3, escalate=False)
    similar = [
        {
            "case_id": "C-OLD",
            "category": "CONFIGURATION_ISSUE",
            "summary": "old similar case",
            "resolution": "fixed the config",
        }
    ]
    md = generate_bug_report("CASE-2", "new case", [], classification, similar_cases=similar)
    assert "Similar Past Cases" in md
    assert "C-OLD" in md
    assert "fixed the config" in md
