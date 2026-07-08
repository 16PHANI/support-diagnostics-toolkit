"""
Classifies a set of check results into a support-triage category so a
case can be routed correctly (self-serve fix vs. engineering escalation).
"""
from __future__ import annotations

from typing import Any, Dict, List

CATEGORY_BY_CHECK = {
    "dns_resolution": "CONFIGURATION_ISSUE",
    "http_status": "INTEGRATION_FAILURE",
    "latency": "PERFORMANCE_DEGRADATION",
    "auth_header": "CONFIGURATION_ISSUE",
    "json_schema": "INTEGRATION_FAILURE",
}

ESCALATE_TO_ENGINEERING = {"INTEGRATION_FAILURE", "PERFORMANCE_DEGRADATION"}


def classify_failure(check_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Given a list of check results (see checks.py), return the primary
    failure category plus a routing recommendation.

    If every check passed, category is "OK" and no escalation is needed.
    """
    failed = [c for c in check_results if not c["passed"]]

    if not failed:
        return {"category": "OK", "escalate": False, "failed_checks": []}

    # Prioritize the first failure in check order — checks run
    # DNS -> auth -> status -> schema -> latency, so the earliest
    # failure is usually the root cause; later failures are often
    # downstream symptoms of it.
    primary = failed[0]
    category = CATEGORY_BY_CHECK.get(primary["name"], "UNKNOWN")

    return {
        "category": category,
        "escalate": category in ESCALATE_TO_ENGINEERING,
        "failed_checks": [c["name"] for c in failed],
        "root_cause_check": primary["name"],
    }
