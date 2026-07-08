"""
Typed data models for the diagnostics toolkit.

v1 passed plain dicts between every function. That works, but it means
a typo in a key name (`"passed"` vs `"pass"`) only surfaces at runtime,
and nothing documents what shape a "check result" or "case" actually
is except a docstring someone has to keep in sync by hand. Dataclasses
make the shape the single source of truth and let mypy catch mistakes
before the code ever runs.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Category(str, Enum):
    CONFIGURATION_ISSUE = "CONFIGURATION_ISSUE"
    INTEGRATION_FAILURE = "INTEGRATION_FAILURE"
    PERFORMANCE_DEGRADATION = "PERFORMANCE_DEGRADATION"
    OK = "OK"
    UNKNOWN = "UNKNOWN"


class Severity(str, Enum):
    P1 = "P1"  # multiple failures, or a widely-felt one — escalate now
    P2 = "P2"  # single integration/performance failure — escalate, not urgent
    P3 = "P3"  # configuration-only — usually self-serve fixable
    OK = "OK"


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str
    attempts: int = 1
    transient: bool = False


@dataclass
class Classification:
    category: Category
    severity: Severity
    escalate: bool
    failed_checks: list[str] = field(default_factory=list)
    root_cause_check: str | None = None
    confidence: float = 1.0


@dataclass
class SupportCase:
    case_id: str
    summary: str
    hostname: str | None = None
    url: str | None = None
    expected_status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    required_keys: list[str] = field(default_factory=list)
    check_latency: bool = True
    max_latency_ms: int = 2000
    affected_customers: int = 1
    checks_to_run: list[str] | None = None
    resolution: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SupportCase:
        """Build a SupportCase from a raw JSON dict, silently dropping unknown keys
        instead of raising, so older/newer case files stay forward-compatible."""
        known_fields = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in data.items() if k in known_fields}
        return cls(**filtered)
