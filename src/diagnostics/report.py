"""
Renders a markdown bug report from a classification and check results,
including any similar past cases pulled from the knowledge base.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .models import CheckResult, Classification


def generate_bug_report(
    case_id: str,
    summary: str,
    check_results: list[CheckResult],
    classification: Classification,
    similar_cases: list[dict[str, Any]] | None = None,
) -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        f"# Bug Report — Case {case_id}",
        f"_Generated {timestamp}_",
        "",
        "## Summary",
        summary,
        "",
        "## Classification",
        f"- **Category:** {classification.category.value}",
        f"- **Severity:** {classification.severity.value}",
        f"- **Escalate to Engineering:** {'Yes' if classification.escalate else 'No'}",
        f"- **Confidence:** {classification.confidence}",
    ]
    if classification.root_cause_check:
        lines.append(f"- **Likely root cause:** `{classification.root_cause_check}`")

    lines += [
        "",
        "## Reproduction Steps / Check Results",
        "| Check | Result | Attempts | Detail |",
        "|---|---|---|---|",
    ]
    for check in check_results:
        status = "PASS" if check.passed else "FAIL"
        lines.append(f"| {check.name} | {status} | {check.attempts} | {check.detail} |")

    if similar_cases:
        lines += ["", "## Similar Past Cases (from knowledge base)"]
        for entry in similar_cases:
            resolution_note = f" — _{entry['resolution']}_" if entry.get("resolution") else ""
            lines.append(f"- `{entry['case_id']}` ({entry['category']}): {entry['summary']}{resolution_note}")

    return "\n".join(lines) + "\n"
