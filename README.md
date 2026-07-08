# Support Case Diagnostics & Bug-Report CLI

[![CI](https://github.com/16PHANI/support-diagnostics-toolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/16PHANI/support-diagnostics-toolkit/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Tests](https://img.shields.io/badge/tests-71%20passing-brightgreen)
![Coverage](https://img.shields.io/badge/coverage-100%25-brightgreen)
![mypy](https://img.shields.io/badge/mypy-strict-blue)
![ruff](https://img.shields.io/badge/ruff-clean-blue)
![License](https://img.shields.io/badge/license-MIT-blue.svg)

**Author:** Boyinapalli Phani Shankar
**GitHub:** https://github.com/16PHANI/support-diagnostics-toolkit

A Python toolkit that reproduces customer-reported technical support cases
against a live service, classifies the failure by likely root cause and
severity, and generates a structured bug report plus a searchable
knowledge-base entry — the loop behind "respond to a case, diagnose it,
escalate it correctly, document it so the next one is faster."

This is v2 — a structural rebuild of a simpler first version, not a patch.
See [CHANGELOG.md](CHANGELOG.md) for exactly what changed and why.

---

## Why this exists

Support engineering isn't "read the error and reply." It's:

1. **Reproduce** the customer's issue in a controlled way (DNS, HTTP status,
   latency, auth headers, response schema) — and tell a real outage apart
   from a one-off network blip.
2. **Classify** the failure so it's routed correctly and with the right
   urgency — a config problem is not the same severity as an integration
   failure hitting a dozen customers at once.
3. **Document** it — a bug report engineering can act on immediately, and a
   knowledge-base entry that surfaces itself the next time something similar
   comes in, instead of every case starting cold.

## What's in here

```
src/diagnostics/
├── models.py           Typed dataclasses: SupportCase, CheckResult, Classification
├── registry.py         Decorator-based check registry - add a check without editing the CLI
├── retry.py            Predicate-driven retry-with-backoff for transient failures
├── checks.py           DNS, HTTP status, latency, auth header, JSON schema checks
├── classifier.py       Weighted root-cause selection, confidence scoring, severity
├── knowledge_base.py   JSON-backed storage + similarity search over past cases
├── report.py           Renders the markdown bug report
└── cli.py              diagnose / batch / kb-search subcommands, concurrent execution

tests/            71 tests: mocked unit tests + real end-to-end (live local HTTP server)
sample_cases/     Three worked examples: healthy, missing-auth, schema-mismatch
.github/workflows/ci.yml   lint (ruff) -> type-check (mypy --strict) -> test (coverage gate)
```

## Architecture

```
support-case.json ──> checks (concurrent) ──> classifier ──> report ──> bug_report.md
                                                        │             └──> kb/knowledge_base.json
                                                        └──> knowledge_base.find_similar()
```

## Design decisions (and their limits)

**Retry only what's actually transient.** A DNS lookup or an HTTP request can
fail because the service is genuinely broken, or because of a one-off
network blip. Retrying blindly would misclassify a blip as an outage;
never retrying would misclassify a blip as an outage too, just faster. So
each check's retry predicate looks *inside* the exception:
- DNS only retries `socket.gaierror` when its errno is `EAI_AGAIN`
  (temporary resolver failure) — a genuinely bad hostname fails immediately,
  since retrying it wastes time and delays the real diagnosis.
- HTTP retries connection-level failures (timeout, reset, refused) but
  never retries an actual HTTP error response — a real `500` is a signal,
  not a fluke.
- Latency deliberately has **no** retry: retrying a slow request and
  reporting the retry's latency would hide the exact symptom the customer
  is reporting.

**Root cause is weighted, not "whichever failed first."** An earlier version
of this used check order to pick the root cause. That breaks once checks run
concurrently (order stops being meaningful), and it was never causally
correct anyway — if DNS is broken, HTTP will fail too, but DNS is the
explanation, not a coincidence. `classifier.py` assigns each check a
root-cause weight, so a DNS failure outranks an HTTP failure it explains,
and a `confidence` score drops when two failures compete for "root cause"
instead of one clean signal explaining everything.

**Severity considers blast radius, not just category** — for non-config
categories. Integration and performance failures escalate faster when
multiple checks fail together or `affected_customers` crosses a threshold.
Configuration-issue severity currently does **not** scale with customer
count (see Honest Limitations below) — that's a deliberate simplification,
not an oversight, but one worth revisiting.

**Knowledge-base search is honest about what it is.** `find_similar` uses
`difflib.SequenceMatcher` over case summaries — dependency-free, fast, good
enough to catch near-duplicate wording. It is *not* semantic search.

**Checks run concurrently.** They're independent and I/O-bound, so a thread
pool runs them together instead of one after another.

## Installation

No runtime dependencies — stdlib only (`socket`, `urllib`, `concurrent.futures`).

```bash
# Option A: editable install, gives you the `support-diagnose` command
pip install -e ".[dev]"

# Option B: just run it in place, no install
pip install -r requirements-dev.txt   # dev/test tools only
```

## Usage

```bash
# a single case
support-diagnose diagnose --case sample_cases/case_healthy.json --kb kb/knowledge_base.json --out bug_report.md

# every case in a directory (e.g. an exported support queue)
support-diagnose batch --dir sample_cases/ --kb kb/knowledge_base.json --out-dir bug_reports/

# search past cases directly
support-diagnose kb-search "customer sees intermittent 500s on checkout"
```

Without an editable install, run the same commands as a module from `src/`:

```bash
cd src
python -m diagnostics.cli diagnose --case ../sample_cases/case_healthy.json --kb ../kb/knowledge_base.json --out ../bug_report.md
```

### Example output

This is genuine output from running the tool (not hand-typed) against a case
with a dead endpoint and an empty auth header, with one prior similar case
already logged in the knowledge base:

```
Category: CONFIGURATION_ISSUE | Severity: P3 | Escalate: False | Confidence: 0.61
Bug report written to bug_report.md
```

```markdown
# Bug Report — Case CASE-1002
_Generated 2026-07-08 16:48 UTC_

## Summary
Partner integration reports 401s since this morning's config change

## Classification
- **Category:** CONFIGURATION_ISSUE
- **Severity:** P3
- **Escalate to Engineering:** No
- **Confidence:** 0.61
- **Likely root cause:** `auth_header`

## Reproduction Steps / Check Results
| Check | Result | Attempts | Detail |
|---|---|---|---|
| http_status | FAIL | 3 | request failed after 3 attempt(s): [Errno 111] Connection refused |
| auth_header | FAIL | 1 | 'Authorization' header missing or empty |

## Similar Past Cases (from knowledge base)
- `CASE-0871` (CONFIGURATION_ISSUE): Partner integration reporting 401s after a key rotation — _Customer had rotated their API key without updating the integration config_
```

Worth noticing: two checks failed, but `auth_header` (weight 90) outranks
`http_status` (weight 70) as root cause, and confidence drops to 0.61
because the two failures are genuinely competing signals rather than one
explaining the other. Severity stays P3 rather than escalating, since a
missing auth header is normally self-serve fixable even though the HTTP
check also failed as a downstream symptom of it.

A case file is JSON — see `sample_cases/` for three worked examples (a
healthy service, a missing-auth config issue, and a schema-mismatch
integration failure):

```json
{
  "case_id": "CASE-1002",
  "summary": "Partner integration reports 401s since this morning's config change",
  "url": "https://api.example.com",
  "expected_status": 200,
  "headers": {},
  "affected_customers": 14
}
```

## Testing in detail

```bash
pytest tests/ --cov=src/diagnostics --cov-report=term-missing --cov-fail-under=95
mypy --strict src/diagnostics
ruff check src/ tests/
```

71 tests, **100% coverage**, `mypy --strict` clean, `ruff` clean. Network
calls are mocked in `test_checks.py` to exercise every branch (including
transient-vs-permanent retry paths) deterministically; `test_cli_integration.py`
additionally spins up a real local HTTP server and drives the CLI against it
end to end — concurrency, retries, classification, report generation, and
knowledge-base logging all exercised together, not just their mocked pieces
in isolation.

## CI/CD

One workflow, `.github/workflows/ci.yml`, runs on every push and PR:

1. **Lint** (`ruff check`) — style and modernization issues.
2. **Type-check** (`mypy --strict`) — no untyped or loosely-typed code paths.
3. **Test** (`pytest --cov-fail-under=95`) — the full suite, gated on coverage
   so a change that drops coverage below 95% fails CI, not just a human review.

All three run against a fresh `pip install -e ".[dev]"`, the same install
path documented above — nothing in CI is special-cased.

## Honest limitations

Written down on purpose, not glossed over:

- **Knowledge-base search is string similarity, not semantic search.**
  `find_similar` uses `difflib.SequenceMatcher` over case summaries — it
  won't connect "auth token expired" with "credentials rejected" even
  though a human would instantly.
- **Configuration-issue severity doesn't scale with blast radius.** A
  config-root-cause case is always P3, regardless of `affected_customers` —
  reasonable for "this is normally self-serve fixable," less reasonable if
  it's affecting hundreds of customers at once. Worth revisiting.
- **The check-weighting table is fixed, not learned.** `CHECK_WEIGHTS` in
  `classifier.py` is a hand-assigned causal-priority ranking — correct by
  inspection at five checks, would need rethinking if the check set grew
  much larger.
- **The knowledge base is a single JSON file.** Fine for a demo; a real
  deployment would want a real datastore for concurrent-write safety once
  case volume grew.

## Tech

| Layer | Technology |
|---|---|
| Language | Python 3.10+ |
| Runtime dependencies | None — stdlib only (`socket`, `urllib`, `concurrent.futures`, `difflib`, `dataclasses`, `enum`, `argparse`) |
| Testing | pytest, pytest-cov |
| Type checking | mypy (`--strict`) |
| Linting | ruff |
| CI | GitHub Actions (lint → type-check → test, coverage-gated) |
| Packaging | `pyproject.toml`, editable install, `support-diagnose` console-script entry point |

## License

MIT, see [LICENSE](LICENSE).