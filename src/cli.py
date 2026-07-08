"""
Support Case Diagnostics CLI

Usage:
    python -m src.cli --case sample_case.json

Reads a support-case definition (JSON), reproduces it against the
target service, classifies any failure, writes a bug report, and logs
the outcome to the local knowledge base.
"""
from __future__ import annotations

import argparse
import json
import sys

from diagnostics import checks, classifier, report


def run_case(case: dict) -> tuple[list[dict], dict]:
    results = []

    if "hostname" in case:
        results.append(checks.check_dns(case["hostname"]))

    if "url" in case:
        results.append(
            checks.check_http_status(
                case["url"], expected_status=case.get("expected_status", 200), headers=case.get("headers", {})
            )
        )
        if case.get("check_latency", True):
            results.append(checks.check_latency(case["url"], max_ms=case.get("max_latency_ms", 2000)))

    if "headers" in case:
        results.append(checks.check_auth_header(case["headers"]))

    classification = classifier.classify_failure(results)
    return results, classification


def main() -> int:
    parser = argparse.ArgumentParser(description="Reproduce and triage a customer-submitted support case.")
    parser.add_argument("--case", required=True, help="Path to a support-case JSON file")
    parser.add_argument("--kb", default="kb/knowledge_base.json", help="Path to the knowledge-base JSON file")
    parser.add_argument("--out", default="bug_report.md", help="Path to write the generated bug report")
    args = parser.parse_args()

    with open(args.case, "r", encoding="utf-8") as f:
        case = json.load(f)

    results, classification = run_case(case)

    bug_report = report.generate_bug_report(
        case_id=case.get("case_id", "UNKNOWN"),
        summary=case.get("summary", ""),
        check_results=results,
        classification=classification,
    )

    with open(args.out, "w", encoding="utf-8") as f:
        f.write(bug_report)

    report.log_to_knowledge_base(
        args.kb, case.get("case_id", "UNKNOWN"), case.get("summary", ""), classification
    )

    print(f"Category: {classification['category']} | Escalate: {classification.get('escalate')}")
    print(f"Bug report written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
