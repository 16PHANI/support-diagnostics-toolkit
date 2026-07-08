# Support Case Diagnostics & Bug-Report CLI

A small Python toolkit that reproduces customer-reported technical support
cases against a live service, classifies the failure, and generates a
structured bug report plus a knowledge-base entry — the core loop behind
"respond to a support case, diagnose it, escalate it, document it."

## Why this exists

Support engineering isn't just "read the error and reply." It's:
1. **Reproduce** the customer's issue in a controlled way (DNS, HTTP status,
   latency, auth headers, response schema).
2. **Classify** the failure so it's routed correctly — a config problem
   doesn't need to go to engineering; an integration failure does.
3. **Document** it — both as a bug report engineering can act on immediately,
   and as a knowledge-base entry so the next occurrence is faster to resolve.

This CLI automates that loop end-to-end.

## How it works

```
sample_case.json ──> checks.py ──> classifier.py ──> report.py ──> bug_report.md
                                                              └──> kb/knowledge_base.json
```

- `checks.py` — DNS resolution, HTTP status match, latency vs. SLA, auth
  header presence, JSON schema validation. Stdlib only (no external
  dependencies), so it runs in locked-down environments.
- `classifier.py` — maps failed checks to a triage category
  (`CONFIGURATION_ISSUE`, `INTEGRATION_FAILURE`, `PERFORMANCE_DEGRADATION`)
  and decides whether the case should escalate to engineering.
- `report.py` — renders a markdown bug report and appends a knowledge-base
  entry.

## Usage

```bash
pip install -r requirements.txt
cd src
python -m cli --case ../sample_case.json --kb ../kb/knowledge_base.json --out ../bug_report.md
```

## Testing

17 unit tests, 99% coverage on the diagnostics package. Network calls are
mocked so the suite runs deterministically without live network access.

```bash
pytest tests/ --cov=src/diagnostics --cov-report=term-missing
```

## Tech

Python 3.12, stdlib `socket`/`urllib` (no external HTTP dependency by
design — mirrors constraints of real internal tooling), pytest, pytest-cov,
GitHub Actions CI.
