"""
Turns a set of check results into a priority-ranked classification.

v1 picked "whichever check failed first" as the root cause. That broke
down for two reasons: (1) checks now run concurrently, so "first" isn't
meaningful any more, and (2) real cases often fail more than one check
at once, and the *causally upstream* failure is rarely the one that
happened to run first anyway (DNS failing explains an HTTP failure that
follows it, not the other way round).

This version assigns each check a root-cause weight based on causal
likelihood, picks the highest-weighted failure as the root cause, and
derives an overall severity from how many things failed and how many
customers are affected — not just which single check tripped.
"""
from __future__ import annotations

from .models import Category, CheckResult, Classification, Severity

# Higher weight = more likely to be the actual root cause of everything
# else that failed downstream of it.
CHECK_WEIGHTS = {
    "dns_resolution": 100,
    "auth_header": 90,
    "http_status": 70,
    "json_schema": 60,
    "latency": 40,
}

CATEGORY_BY_CHECK = {
    "dns_resolution": Category.CONFIGURATION_ISSUE,
    "auth_header": Category.CONFIGURATION_ISSUE,
    "http_status": Category.INTEGRATION_FAILURE,
    "json_schema": Category.INTEGRATION_FAILURE,
    "latency": Category.PERFORMANCE_DEGRADATION,
}

ESCALATE_CATEGORIES = {Category.INTEGRATION_FAILURE, Category.PERFORMANCE_DEGRADATION}


def classify_failure(check_results: list[CheckResult], affected_customers: int = 1) -> Classification:
    failed = [c for c in check_results if not c.passed]

    if not failed:
        return Classification(category=Category.OK, severity=Severity.OK, escalate=False)

    ranked = sorted(failed, key=lambda c: CHECK_WEIGHTS.get(c.name, 0), reverse=True)
    root_cause = ranked[0]
    category = CATEGORY_BY_CHECK.get(root_cause.name, Category.UNKNOWN)

    confidence = _confidence(ranked)
    severity = _severity_for(category, failure_count=len(failed), affected_customers=affected_customers)

    return Classification(
        category=category,
        severity=severity,
        escalate=category in ESCALATE_CATEGORIES,
        failed_checks=[c.name for c in failed],
        root_cause_check=root_cause.name,
        confidence=confidence,
    )


def _confidence(ranked_failures: list[CheckResult]) -> float:
    """1.0 when only one thing failed (a clean signal). Drops toward 0.5
    as a close runner-up competes for "root cause" — e.g. DNS and latency
    both failing at once is a messier case than DNS failing alone."""
    if len(ranked_failures) == 1:
        return 1.0
    top_weight = CHECK_WEIGHTS.get(ranked_failures[0].name, 0)
    runner_up_weight = CHECK_WEIGHTS.get(ranked_failures[1].name, 0)
    if top_weight == 0:
        return 0.5
    return round(max(0.5, 1 - (runner_up_weight / top_weight) * 0.5), 2)


def _severity_for(category: Category, failure_count: int, affected_customers: int) -> Severity:
    if category == Category.CONFIGURATION_ISSUE:
        return Severity.P3
    if failure_count >= 2 or affected_customers >= 10:
        return Severity.P1
    if category == Category.PERFORMANCE_DEGRADATION:
        return Severity.P2
    return Severity.P2
