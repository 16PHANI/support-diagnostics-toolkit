import pytest

from diagnostics.models import CheckResult, SupportCase
from diagnostics.registry import get_check, register_check, registered_check_names, resolve_checks_to_run


def test_register_and_get_check_roundtrip():
    @register_check("_test_only_dummy_check")
    def dummy(case: SupportCase) -> CheckResult:
        return CheckResult(name="_test_only_dummy_check", passed=True, detail="dummy")

    fetched = get_check("_test_only_dummy_check")
    result = fetched(SupportCase(case_id="C", summary="s"))
    assert result.passed is True


def test_get_unknown_check_raises_value_error():
    with pytest.raises(ValueError, match="No check registered"):
        get_check("this_check_does_not_exist")


def test_registered_check_names_includes_the_five_builtins():
    # importing diagnostics.checks (done via conftest/package import chain in
    # other tests) registers these; this test just asserts the contract.
    import diagnostics.checks  # noqa: F401

    names = registered_check_names()
    for expected in ["dns_resolution", "http_status", "latency", "auth_header", "json_schema"]:
        assert expected in names


def test_resolve_checks_to_run_explicit_override_wins():
    case = SupportCase(case_id="C", summary="s", hostname="example.com", checks_to_run=["auth_header"])
    assert resolve_checks_to_run(case) == ["auth_header"]


def test_resolve_checks_to_run_infers_from_fields_hostname_only():
    case = SupportCase(case_id="C", summary="s", hostname="example.com")
    assert resolve_checks_to_run(case) == ["dns_resolution"]


def test_resolve_checks_to_run_infers_url_and_latency():
    case = SupportCase(case_id="C", summary="s", url="http://example.com", check_latency=True)
    assert resolve_checks_to_run(case) == ["http_status", "latency"]


def test_resolve_checks_to_run_skips_latency_when_disabled():
    case = SupportCase(case_id="C", summary="s", url="http://example.com", check_latency=False)
    assert resolve_checks_to_run(case) == ["http_status"]


def test_resolve_checks_to_run_full_case():
    case = SupportCase(
        case_id="C",
        summary="s",
        hostname="example.com",
        url="http://example.com",
        headers={"Authorization": "Bearer x"},
        required_keys=["id"],
    )
    assert resolve_checks_to_run(case) == ["dns_resolution", "http_status", "latency", "auth_header", "json_schema"]


def test_resolve_checks_to_run_empty_case_returns_empty():
    case = SupportCase(case_id="C", summary="s")
    assert resolve_checks_to_run(case) == []
