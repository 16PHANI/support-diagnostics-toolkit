"""
Lightweight check registry.

Adding a new check to this toolkit should mean "write a function,
decorate it, done" — not "write the function, then also go edit the
CLI's if/elif chain and the case-schema logic so it knows the new check
exists." The registry is what makes that true: cli.py and batch mode
only ever ask for a check *by name*.
"""
from __future__ import annotations

from collections.abc import Callable

from .models import CheckResult, SupportCase

CheckFn = Callable[..., CheckResult]

_REGISTRY: dict[str, CheckFn] = {}


def register_check(name: str) -> Callable[[CheckFn], CheckFn]:
    def decorator(fn: CheckFn) -> CheckFn:
        _REGISTRY[name] = fn
        return fn

    return decorator


def get_check(name: str) -> CheckFn:
    try:
        return _REGISTRY[name]
    except KeyError as exc:
        raise ValueError(f"No check registered under name {name!r}. Known checks: {sorted(_REGISTRY)}") from exc


def registered_check_names() -> list[str]:
    return sorted(_REGISTRY)


def resolve_checks_to_run(case: SupportCase) -> list[str]:
    """
    Decide which checks apply to a given case:
      - an explicit `checks_to_run` list on the case wins outright
      - otherwise, infer from which fields the case actually populated,
        so a case with no `required_keys` doesn't run a schema check
        against nothing.
    """
    if case.checks_to_run:
        return list(case.checks_to_run)

    applicable: list[str] = []
    if case.hostname:
        applicable.append("dns_resolution")
    if case.url:
        applicable.append("http_status")
        if case.check_latency:
            applicable.append("latency")
    if case.headers:
        applicable.append("auth_header")
    if case.required_keys:
        applicable.append("json_schema")
    return applicable
