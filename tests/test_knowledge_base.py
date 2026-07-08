import json

from diagnostics.knowledge_base import find_similar, log_entry
from diagnostics.models import Category, Classification, Severity


def _classification(category=Category.INTEGRATION_FAILURE, severity=Severity.P2, escalate=True):
    return Classification(category=category, severity=severity, escalate=escalate)


def test_log_entry_creates_file_and_appends(tmp_path):
    kb_path = str(tmp_path / "kb.json")
    log_entry(kb_path, "C-1", "Checkout returns 500 intermittently", _classification())
    log_entry(
        kb_path, "C-2", "DNS lookup fails for api subdomain", _classification(category=Category.CONFIGURATION_ISSUE)
    )

    with open(kb_path) as f:
        kb = json.load(f)
    assert len(kb["entries"]) == 2
    assert kb["entries"][0]["case_id"] == "C-1"
    assert kb["entries"][1]["category"] == "CONFIGURATION_ISSUE"


def test_log_entry_stores_resolution_text(tmp_path):
    kb_path = str(tmp_path / "kb.json")
    log_entry(kb_path, "C-1", "summary", _classification(), resolution="restarted the upstream service")
    with open(kb_path) as f:
        kb = json.load(f)
    assert kb["entries"][0]["resolution"] == "restarted the upstream service"


def test_find_similar_returns_empty_on_missing_kb(tmp_path):
    kb_path = str(tmp_path / "does_not_exist.json")
    assert find_similar(kb_path, "anything") == []


def test_find_similar_ranks_closest_summary_first(tmp_path):
    kb_path = str(tmp_path / "kb.json")
    log_entry(kb_path, "C-1", "Checkout API returns intermittent 500 errors", _classification())
    log_entry(
        kb_path, "C-2", "Login page CSS is misaligned on mobile", _classification(category=Category.CONFIGURATION_ISSUE)
    )

    matches = find_similar(kb_path, "Checkout API is returning 500s intermittently")
    assert len(matches) >= 1
    assert matches[0]["case_id"] == "C-1"


def test_find_similar_category_match_gives_a_boost(tmp_path):
    kb_path = str(tmp_path / "kb.json")
    log_entry(kb_path, "C-1", "some integration broke", _classification(category=Category.INTEGRATION_FAILURE))
    log_entry(kb_path, "C-2", "some integration broke", _classification(category=Category.CONFIGURATION_ISSUE))

    matches = find_similar(kb_path, "some integration broke", category="INTEGRATION_FAILURE")
    assert matches[0]["case_id"] == "C-1"


def test_find_similar_respects_top_n(tmp_path):
    kb_path = str(tmp_path / "kb.json")
    for i in range(5):
        log_entry(kb_path, f"C-{i}", "checkout returns 500 intermittently", _classification())

    matches = find_similar(kb_path, "checkout returns 500 intermittently", top_n=2)
    assert len(matches) == 2
