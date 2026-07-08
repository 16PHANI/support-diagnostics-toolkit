"""
These tests spin up a real `http.server.ThreadingHTTPServer` on localhost
and drive the CLI against it - no mocking of urllib/socket at all. This is
deliberately separate from test_checks.py (which mocks the network to test
each check's branches in isolation): here the goal is proving the full
pipeline - concurrent checks, retry logic, classification, report
rendering, and knowledge-base logging - actually works together end to end,
the same way it would on a real machine.
"""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from diagnostics.cli import main


class _JSONHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - stdlib method name
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"id": 1, "status": "ok"}')

    def log_message(self, format, *args):  # noqa: A002 - stdlib signature
        pass  # silence request logging during tests


@pytest.fixture()
def live_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _JSONHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    yield port
    server.shutdown()
    server.server_close()


def _write_case(tmp_path, filename, case_dict):
    path = tmp_path / filename
    path.write_text(json.dumps(case_dict))
    return str(path)


def test_diagnose_end_to_end_all_checks_pass(tmp_path, live_server, capsys):
    case = {
        "case_id": "E2E-OK-1",
        "summary": "Smoke test against a healthy local service",
        "hostname": "127.0.0.1",
        "url": f"http://127.0.0.1:{live_server}",
        "expected_status": 200,
        "headers": {"Authorization": "Bearer test-token"},
        "required_keys": ["id", "status"],
        "max_latency_ms": 5000,
    }
    case_path = _write_case(tmp_path, "case_ok.json", case)
    kb_path = str(tmp_path / "kb.json")
    out_path = str(tmp_path / "report.md")

    exit_code = main(["diagnose", "--case", case_path, "--kb", kb_path, "--out", out_path])

    assert exit_code == 0
    printed = capsys.readouterr().out
    assert "Category: OK" in printed

    report_text = open(out_path).read()
    assert "PASS" in report_text
    assert "FAIL" not in report_text

    with open(kb_path) as f:
        kb = json.load(f)
    assert kb["entries"][0]["case_id"] == "E2E-OK-1"
    assert kb["entries"][0]["category"] == "OK"


def test_diagnose_end_to_end_dead_endpoint_classified_as_integration_failure(tmp_path, capsys):
    case = {
        "case_id": "E2E-FAIL-1",
        "summary": "Customer integration hitting a dead endpoint",
        "url": "http://127.0.0.1:9",  # port 9 (discard) - nothing listens, connection refused fast
        "expected_status": 200,
        "check_latency": False,
    }
    case_path = _write_case(tmp_path, "case_fail.json", case)
    kb_path = str(tmp_path / "kb.json")
    out_path = str(tmp_path / "report.md")

    exit_code = main(["diagnose", "--case", case_path, "--kb", kb_path, "--out", out_path])

    assert exit_code == 0  # the CLI ran successfully even though the *case* failed
    printed = capsys.readouterr().out
    assert "INTEGRATION_FAILURE" in printed
    assert "Escalate: True" in printed


def test_batch_processes_every_case_in_directory(tmp_path, live_server, capsys):
    cases_dir = tmp_path / "cases"
    cases_dir.mkdir()
    out_dir = tmp_path / "reports"
    kb_path = str(tmp_path / "kb.json")

    for i in range(2):
        case = {
            "case_id": f"BATCH-{i}",
            "summary": f"batch case {i}",
            "url": f"http://127.0.0.1:{live_server}",
            "expected_status": 200,
        }
        (cases_dir / f"case_{i}.json").write_text(json.dumps(case))

    exit_code = main(["batch", "--dir", str(cases_dir), "--kb", kb_path, "--out-dir", str(out_dir)])

    assert exit_code == 0
    assert os.path.exists(out_dir / "BATCH-0_bug_report.md")
    assert os.path.exists(out_dir / "BATCH-1_bug_report.md")
    printed = capsys.readouterr().out
    assert "BATCH-0" in printed
    assert "BATCH-1" in printed


def test_verbose_flag_works_before_subcommand(tmp_path, live_server):
    case = {"case_id": "V-1", "summary": "verbose flag before subcommand", "url": f"http://127.0.0.1:{live_server}"}
    case_path = _write_case(tmp_path, "case.json", case)
    argv = ["-v", "diagnose", "--case", case_path, "--kb", str(tmp_path / "kb.json"), "--out", str(tmp_path / "r.md")]
    exit_code = main(argv)
    assert exit_code == 0


def test_verbose_flag_works_after_subcommand(tmp_path, live_server):
    # Regression test: argparse does NOT automatically let a parent-parser-only
    # flag appear after a subcommand - this silently failed with "unrecognized
    # arguments: -v" until -v was added via a shared `parents=[common]` parser.
    case = {"case_id": "V-2", "summary": "verbose flag after subcommand", "url": f"http://127.0.0.1:{live_server}"}
    case_path = _write_case(tmp_path, "case.json", case)
    argv = ["diagnose", "--case", case_path, "--kb", str(tmp_path / "kb.json"), "--out", str(tmp_path / "r.md"), "-v"]
    exit_code = main(argv)
    assert exit_code == 0


def test_batch_empty_directory_returns_error_code(tmp_path):
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    exit_code = main(["batch", "--dir", str(empty_dir)])
    assert exit_code == 1


def test_kb_search_surfaces_similar_past_case(tmp_path, live_server, capsys):
    kb_path = str(tmp_path / "kb.json")
    case = {
        "case_id": "KB-SOURCE-1",
        "summary": "Checkout integration returns intermittent 500 errors",
        "url": f"http://127.0.0.1:{live_server}",
    }
    case_path = _write_case(tmp_path, "case.json", case)
    main(["diagnose", "--case", case_path, "--kb", kb_path, "--out", str(tmp_path / "r.md")])
    capsys.readouterr()  # discard the diagnose output

    exit_code = main(["kb-search", "Checkout returns 500s intermittently", "--kb", kb_path])
    assert exit_code == 0
    printed = capsys.readouterr().out
    assert "KB-SOURCE-1" in printed


def test_kb_search_no_matches_prints_friendly_message(tmp_path, capsys):
    kb_path = str(tmp_path / "empty_kb.json")
    exit_code = main(["kb-search", "anything at all", "--kb", kb_path])
    assert exit_code == 0
    assert "No similar past cases found." in capsys.readouterr().out


def test_kb_search_prints_resolution_when_present(tmp_path, live_server, capsys):
    kb_path = str(tmp_path / "kb.json")
    case = {
        "case_id": "KB-RES-1",
        "summary": "Auth header missing for partner integration",
        "url": f"http://127.0.0.1:{live_server}",
        "resolution": "Customer had rotated their API key without updating the integration config",
    }
    case_path = _write_case(tmp_path, "case.json", case)
    main(["diagnose", "--case", case_path, "--kb", kb_path, "--out", str(tmp_path / "r.md")])
    capsys.readouterr()

    exit_code = main(["kb-search", "Auth header missing for partner integration", "--kb", kb_path])
    assert exit_code == 0
    printed = capsys.readouterr().out
    assert "resolution:" in printed
    assert "rotated their API key" in printed
