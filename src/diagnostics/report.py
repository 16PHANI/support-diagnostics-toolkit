"""
Turns diagnostic output into (1) a clear bug report for engineering
escalation and (2) a knowledge-base entry so the next case with the
same signature can be resolved without a full re-run.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List


def generate_bug_report(
    case_id: str,
    summary: str,
    check_results: List[Dict[str, Any]],
    classification: Dict[str, Any],
) -> str:
    """Render a markdown bug report ready to hand to engineering."""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        f"# Bug Report — Case {case_id}",
        f"_Generated {timestamp}_",
        "",
        "## Summary",
        summary,
        "",
        "## Classification",
        f"- **Category:** {classification['category']}",
        f"- **Escalate to Engineering:** {'Yes' if classification.get('escalate') else 'No'}",
    ]
    if classification.get("root_cause_check"):
        lines.append(f"- **Likely root cause:** `{classification['root_cause_check']}`")

    lines += ["", "## Reproduction Steps / Check Results", "| Check | Result | Detail |", "|---|---|---|"]
    for check in check_results:
        status = "PASS" if check["passed"] else "FAIL"
        lines.append(f"| {check['name']} | {status} | {check['detail']} |")

    return "\n".join(lines) + "\n"


def log_to_knowledge_base(kb_path: str, case_id: str, summary: str, classification: Dict[str, Any]) -> None:
    """
    Append (or update) an entry in a local JSON knowledge base keyed by
    failure category, so recurring issues surface a known fix instead
    of a fresh investigation every time.
    """
    if os.path.exists(kb_path):
        with open(kb_path, "r", encoding="utf-8") as f:
            kb = json.load(f)
    else:
        kb = {"entries": []}

    kb["entries"].append(
        {
            "case_id": case_id,
            "summary": summary,
            "category": classification["category"],
            "escalated": classification.get("escalate", False),
            "logged_at": datetime.now(timezone.utc).isoformat(),
        }
    )

    with open(kb_path, "w", encoding="utf-8") as f:
        json.dump(kb, f, indent=2)
