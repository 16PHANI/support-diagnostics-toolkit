"""
Support Case Diagnostics CLI.

Subcommands:
    diagnose   — reproduce and triage a single support case
    batch      — run diagnose over every *.json case file in a directory
    kb-search  — search the knowledge base for similar past cases

Checks for a single case are run concurrently: they're independent and
mostly I/O-bound (network calls), so a thread pool cuts wall-clock time
to roughly that of the slowest single check instead of the sum of all
of them.
"""
from __future__ import annotations

import argparse
import glob
import json
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor

from diagnostics import checks  # noqa: F401 - import triggers @register_check side effects
from diagnostics.classifier import classify_failure
from diagnostics.knowledge_base import find_similar, log_entry
from diagnostics.models import CheckResult, Classification, SupportCase
from diagnostics.registry import get_check, resolve_checks_to_run
from diagnostics.report import generate_bug_report

logger = logging.getLogger("supportdiag")


def run_case(case: SupportCase) -> tuple[list[CheckResult], Classification]:
    check_names = resolve_checks_to_run(case)
    logger.debug("Running checks for %s: %s", case.case_id, check_names)

    with ThreadPoolExecutor(max_workers=max(1, len(check_names))) as pool:
        futures = [pool.submit(get_check(name), case) for name in check_names]
        results = [future.result() for future in futures]

    classification = classify_failure(results, affected_customers=case.affected_customers)
    return results, classification


def diagnose_and_write(case: SupportCase, kb_path: str, out_path: str) -> Classification:
    results, classification = run_case(case)
    similar = find_similar(kb_path, case.summary, category=classification.category.value)
    bug_report = generate_bug_report(case.case_id, case.summary, results, classification, similar_cases=similar)

    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(bug_report)

    log_entry(kb_path, case.case_id, case.summary, classification, resolution=case.resolution)
    return classification


def _load_case(path: str) -> SupportCase:
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    return SupportCase.from_dict(raw)


def cmd_diagnose(args: argparse.Namespace) -> int:
    case = _load_case(args.case)
    classification = diagnose_and_write(case, args.kb, args.out)
    print(
        f"Category: {classification.category.value} | Severity: {classification.severity.value} "
        f"| Escalate: {classification.escalate} | Confidence: {classification.confidence}"
    )
    print(f"Bug report written to {args.out}")
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    case_paths = sorted(glob.glob(os.path.join(args.dir, "*.json")))
    if not case_paths:
        print(f"No .json case files found in {args.dir}")
        return 1

    os.makedirs(args.out_dir, exist_ok=True)
    for case_path in case_paths:
        case = _load_case(case_path)
        out_path = os.path.join(args.out_dir, f"{case.case_id}_bug_report.md")
        classification = diagnose_and_write(case, args.kb, out_path)
        print(
            f"[{case.case_id}] {classification.category.value}/{classification.severity.value} "
            f"(escalate={classification.escalate}) -> {out_path}"
        )
    return 0


def cmd_kb_search(args: argparse.Namespace) -> int:
    matches = find_similar(args.kb, args.query, top_n=args.top)
    if not matches:
        print("No similar past cases found.")
        return 0
    for entry in matches:
        print(f"[{entry['case_id']}] ({entry['category']}/{entry['severity']}) {entry['summary']}")
        if entry.get("resolution"):
            print(f"    resolution: {entry['resolution']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    # -v/--verbose is defined on a shared parent so it works whether it's
    # typed before or after the subcommand (`support-diagnose -v diagnose ...`
    # and `support-diagnose diagnose -v ...` both work) - argparse does NOT
    # do this automatically for a flag defined only on the top-level parser.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--verbose", action="store_true", help="enable debug logging")

    parser = argparse.ArgumentParser(
        prog="support-diagnose",
        description="Reproduce, classify, and document customer-submitted support cases.",
        parents=[common],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_diagnose = sub.add_parser("diagnose", help="reproduce and triage a single support case", parents=[common])
    p_diagnose.add_argument("--case", required=True, help="path to a support-case JSON file")
    p_diagnose.add_argument("--kb", default="kb/knowledge_base.json")
    p_diagnose.add_argument("--out", default="bug_report.md")
    p_diagnose.set_defaults(func=cmd_diagnose)

    p_batch = sub.add_parser("batch", help="diagnose every case file in a directory", parents=[common])
    p_batch.add_argument("--dir", required=True, help="directory of *.json case files")
    p_batch.add_argument("--kb", default="kb/knowledge_base.json")
    p_batch.add_argument("--out-dir", default="bug_reports")
    p_batch.set_defaults(func=cmd_batch)

    p_kb = sub.add_parser("kb-search", help="search the knowledge base for similar past cases", parents=[common])
    p_kb.add_argument("query")
    p_kb.add_argument("--kb", default="kb/knowledge_base.json")
    p_kb.add_argument("--top", type=int, default=3)
    p_kb.set_defaults(func=cmd_kb_search)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s: %(message)s")
    result: int = args.func(args)
    return result


if __name__ == "__main__":  # pragma: no cover - exercised by running the script, not by pytest
    sys.exit(main())
