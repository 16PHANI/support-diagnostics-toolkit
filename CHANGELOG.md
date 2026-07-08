# Changelog

## v2.0.0

A structural rebuild, not a patch — the goal was to fix places where v1 was
correct but shallow.

**Added**
- Typed dataclasses (`models.py`) replacing raw dicts for check results, cases,
  and classifications.
- A decorator-based check registry (`registry.py`) — new checks register
  themselves; nothing else has to change to pick them up.
- Retry-with-exponential-backoff (`retry.py`) for transient network failures,
  with a predicate-driven design because the same exception type can wrap
  both a transient cause and a permanent one.
- DNS retry logic that specifically distinguishes a temporary resolver hiccup
  (`EAI_AGAIN`) from a genuinely bad hostname, instead of treating all DNS
  failures the same.
- A weighted, multi-signal classifier (`classifier.py`) replacing "first
  failed check wins" with a root-cause weighting scheme, a confidence score,
  and a severity model that considers failure count and blast radius
  (`affected_customers`), not just category.
- Knowledge-base similarity search (`knowledge_base.py`) — new cases surface
  relevant prior entries instead of starting every investigation cold.
- CLI subcommands: `diagnose` (single case), `batch` (a directory of cases),
  `kb-search` (query past entries directly).
- Concurrent check execution (checks are independent and I/O-bound, so a
  thread pool runs them in parallel).
- Proper packaging (`pyproject.toml`) with a `support-diagnose` console-script
  entry point.
- `mypy --strict` and `ruff` in CI alongside pytest, with a coverage gate.

**Changed**
- Package internals reorganized: `checks.py`, `classifier.py`, `report.py`
  now operate on dataclasses instead of dicts.
- Bug reports now include severity, confidence, retry-attempt counts per
  check, and a "Similar Past Cases" section when the knowledge base has one.

**Known limitations (documented on purpose, not hidden)**
- Knowledge-base similarity search is `difflib` string similarity on short
  summaries, not semantic search — it won't catch two differently-worded
  descriptions of the same root cause.
- The check-weighting table in `classifier.py` is a fixed, hand-assigned
  ranking, not a learned model — reasonable for five checks, would need
  rethinking if the check set grew much larger.

## v1.0.0

Initial version: five checks (DNS, HTTP status, latency, auth header, JSON
schema) as plain functions returning dicts, "first failed check" as the
classification rule, single-case CLI, markdown bug report, flat JSON
knowledge-base log (write-only, no search).
