"""What the CLI prints from a path, an error or a rule is printed as it is
(batch opensrm-3lqj): Rich reads ``[name]`` in a string as a style and drops
it, raises MarkupError on ``[/x]``, and turns ``:smile:`` into an emoji.
"""

from __future__ import annotations

import itertools
import string
from collections.abc import Callable
from pathlib import Path

import pytest
from golden._corpus import V2_EXAMPLES
from rich.markup import render

from nthlayer_generate.cli import (
    alerts,
    environments,
    lint,
    plan,
    setup,
    ux,
    validate_metadata,
    validate_spec,
)
from nthlayer_generate.cli import apply as apply_module
from nthlayer_generate.cli.validate import _evaluate_policies
from nthlayer_generate.demo import main
from nthlayer_generate.orchestrator import PlanResult
from nthlayer_generate.slos.pipeline import PipelineResult
from nthlayer_generate.validation import conftest
from nthlayer_generate.validation.metadata import ValidationIssue, ValidationResult
from nthlayer_generate.validation.promql import LintIssue, LintResult, Severity

TEXT = "a[team] b[/x] :smile:"
FILE = Path("a[team] :smile:.yaml")


@pytest.fixture(autouse=True)
def _rich_not_gum(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ux, "has_gum", lambda: False)


def _lint_result() -> LintResult:
    issue = LintIssue(severity=Severity.ERROR, rule_name=TEXT, check="promql/syntax", message=TEXT)
    return LintResult(file_path=FILE, issues=[issue])


def _metadata_result() -> ValidationResult:
    issue = ValidationIssue(
        severity=Severity.ERROR, rule_name=TEXT, validator="labels", message=TEXT, suggestion=TEXT
    )
    return ValidationResult(file_path=FILE, issues=[issue])


def _spec_result() -> conftest.ValidationResult:
    issue = conftest.ValidationIssue(
        severity=Severity.ERROR, validator=TEXT, rule_name=TEXT, message=TEXT, suggestion=TEXT
    )
    return conftest.ValidationResult(file_path=FILE, issues=[issue])


# The printer, and every piece of text its output must hold.
PRINTERS: dict[str, tuple[Callable[[], object], list[str]]] = {
    "success": (lambda: ux.success(TEXT), [f"✓ {TEXT}"]),
    "error": (lambda: ux.error(TEXT), [f"✗ {TEXT}"]),
    "warning": (lambda: ux.warning(TEXT), [f"⚠ {TEXT}"]),
    "info": (lambda: ux.info(TEXT), [f"ℹ {TEXT}"]),
    "header": (lambda: ux.header(TEXT), [TEXT]),
    "key-value title": (lambda: ux.print_key_value({}, title=TEXT), [TEXT]),
    "plan errors": (
        lambda: plan.print_plan_summary(
            PlanResult(service_name="svc", service_yaml=Path("svc.yaml"), errors=[TEXT])
        ),
        [f"• {TEXT}"],
    ),
    "alerts evaluate errors": (
        lambda: alerts._print_evaluate_table([PipelineResult(service="svc", errors=[TEXT])]),
        [f"svc: {TEXT}"],
    ),
    "ruler push failure": (
        lambda: apply_module._report_push_failure(
            apply_module.RulerPushFailure(TEXT, TEXT, (TEXT,), (TEXT,))
        ),
        [f"✗ {TEXT}: {TEXT} ({TEXT} not pushed)", f"Refused groups: {TEXT}"],
    ),
    "lint": (
        lambda: lint._print_result(_lint_result(), verbose=False),
        [f"✗ {FILE}", f"✗ [promql/syntax] ({TEXT}) {TEXT}"],
    ),
    "validate-metadata": (
        lambda: validate_metadata._print_validation_result(_metadata_result(), verbose=True),
        [f"✗ {FILE}", f"✗ [labels] ({TEXT}) {TEXT}", f"→ {TEXT}"],
    ),
    "validate-spec": (
        lambda: validate_spec._print_result(_spec_result(), verbose=True),
        [f"✗ {FILE}", f"✗ ({TEXT}) {TEXT}", f"→ {TEXT}"],
    ),
}
assert PRINTERS


@pytest.mark.parametrize("name", PRINTERS)
def test_text_is_printed_as_it_is(name: str, capsys: pytest.CaptureFixture[str]) -> None:
    show, expected = PRINTERS[name]
    show()
    printed = " ".join(capsys.readouterr().out.split())
    for text in expected:
        assert text in printed


@pytest.mark.parametrize(
    "printer", [validate_metadata._print_validation_result, validate_spec._print_result]
)
def test_a_file_that_passed_is_named_as_it_is(
    printer: Callable[..., None], capsys: pytest.CaptureFixture[str]
) -> None:
    warned = ValidationIssue(
        severity=Severity.WARNING, rule_name="r", validator="labels", message="m"
    )
    for issues, icon in ([], "✓"), ([warned], "⚠"):
        printer(ValidationResult(file_path=FILE, issues=issues), verbose=False)
        assert capsys.readouterr().out.startswith(f"{icon} {FILE}\n")


def test_lint_prints_a_passed_file_and_pints_own_output_as_they_are(
    capsys: pytest.CaptureFixture[str],
) -> None:
    lint._print_result(LintResult(file_path=FILE, raw_output=TEXT), verbose=True)
    out = capsys.readouterr().out
    assert out.startswith(f"✓ {FILE}\n")
    assert out.endswith(f"  {TEXT}\n")


def test_validate_env_prints_names_as_they_are(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "[team]" / "a[" / "x]"
    env_dir = root / "environments"
    env_dir.mkdir(parents=True)

    def printed(*argv: str) -> str:
        with pytest.raises(SystemExit):
            main(["validate-env", *argv])
        return "".join(capsys.readouterr().out.split())

    out = printed("[nope]", "--directory", str(root))
    assert "Environment:[nope]" in out
    assert f"Directory:{root}" in out
    assert "•[nope].yaml" in out

    monkeypatch.chdir(root)
    assert f"Directory:{root}" in printed("[nope]")

    (env_dir / "warns.yaml").write_text(
        "environment: warns\nservice: {'[odd]': 1}\n", encoding="utf-8"
    )
    assert "•Unknownservicefield:'[odd]'" in printed("warns", "--directory", str(root))


def test_validate_env_prints_a_merge_error_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise ValueError(TEXT)

    (tmp_path / "environments").mkdir()
    (tmp_path / "environments" / "prod.yaml").write_text("environment: prod\n", encoding="utf-8")
    monkeypatch.setattr(environments, "load_manifest", refuse)
    assert (
        environments.validate_env_command(
            "prod", directory=str(tmp_path), service_file=str(tmp_path / "svc.yaml")
        )
        == 1
    )
    assert f"• Failed to merge with service: {TEXT}\n" in capsys.readouterr().out


def test_a_rule_group_in_two_files_is_named_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MIMIR_RULER_URL", "http://ruler.invalid")
    names = ["recording-rules.yaml", "alerts.yaml"]
    for name in names:
        (tmp_path / name).write_text("groups: [{name: '[dup]', rules: []}]\n", encoding="utf-8")
    assert apply_module._push_to_mimir_ruler(tmp_path, "svc", names) == 1
    assert "rule group '[dup]' is in both" in capsys.readouterr().out


def test_slo_show_names_the_missing_service_as_it_is(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["slo", "show", "[nope]"])
    assert "No service file found for: [nope]" in capsys.readouterr().out


def test_literal_prints_any_text_as_it_is() -> None:
    """Every string of up to six of the characters Rich's markup is made of,
    alone and between the text and tags a caller puts around it."""
    texts = ["".join(c) for n in range(7) for c in itertools.product("\\[]/a ", repeat=n)]
    assert len(texts) == sum(6**n for n in range(7))
    # Which characters can start a tag is Rich's choice: try each one.
    texts += [f"\\[{c}1]" for c in string.ascii_letters + string.digits + string.punctuation]
    wrong = [
        text
        for text in texts
        if render(f"({ux.literal(text)}) [bold]{ux.literal(text)}[/bold]]", emoji=False).plain
        != f"({text}) {text}]"
    ]
    assert wrong == []


def test_validate_metadata_reports_a_rule_named_by_a_number(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rules = tmp_path / "rules.yaml"
    rules.write_text(
        "groups: [{name: g, rules: [{alert: 503, expr: up == 0}]}]\n", encoding="utf-8"
    )
    with pytest.raises(SystemExit) as stop:
        main(["validate-metadata", str(rules)])
    assert stop.value.code == 2  # rule errors, not a crash
    assert "(503) Missing required label: severity" in capsys.readouterr().out


def test_validate_spec_names_an_unreadable_file_as_it_is(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "[team]" / "b[prod].yaml"
    broken.parent.mkdir()
    broken.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(SystemExit):
        main(["validate-spec", str(broken.parent)])
    assert f"Skipping{broken}:cannotreadit" in "".join(capsys.readouterr().out.split())


def test_validate_names_the_policy_rule(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    policies = tmp_path / "policies.yaml"
    policies.write_text(
        "rules:\n"
        "  - {name: e, type: required_fields, severity: error, params: {fields: [nope]}}\n"
        "  - {name: w, type: required_fields, severity: warning, params: {fields: [nope]}}\n",
        encoding="utf-8",
    )
    assert _evaluate_policies(str(V2_EXAMPLES / "services" / "api.yaml"), str(policies)) == 1
    printed = capsys.readouterr().out
    assert "[e] " in printed
    assert "[w] " in printed


def test_apply_lint_names_the_pint_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "alerts.yaml").write_text("groups: []\n", encoding="utf-8")
    monkeypatch.setattr(
        "nthlayer_generate.validation.PintLinter.lint_file", lambda *a: _lint_result()
    )
    monkeypatch.setattr("nthlayer_generate.validation.is_pint_available", lambda: True)
    assert apply_module._lint_generated_alerts(tmp_path) == 1
    assert f"[promql/syntax] {TEXT}" in " ".join(capsys.readouterr().out.split())


def test_setup_prints_each_connection_result_as_it_is(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for ok in (False, True):
        for probe in ("_test_prometheus", "_test_grafana", "_test_pagerduty"):
            monkeypatch.setattr(setup, probe, lambda *a, ok=ok: (ok, TEXT))
        config = setup.load_config()
        config.alerting.pagerduty.enabled = True
        monkeypatch.setattr(setup, "load_config", lambda config=config: config)
        setup._test_connections()
        assert " ".join(capsys.readouterr().out.split()).count(TEXT) == 3


def test_a_command_prints_a_bracketed_path_in_its_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "[team]" / "a[" / "x]"
    root.mkdir(parents=True)
    broken = root / "svc.reliability.yaml"  # a manifest by name, so a scan reports it
    broken.write_text("a: [", encoding="utf-8")
    for argv in (
        ["slo", "show", "svc", "--file", str(broken)],
        ["validate-env", "prod", "--service", str(broken)],
        ["ownership", str(broken)],
        ["alerts", "evaluate", "--path", str(root)],
        ["alerts", "evaluate", "--path", str(root / "missing")],
    ):
        with pytest.raises(SystemExit):
            main(argv)
        assert str(root) in "".join(capsys.readouterr().out.split()), argv
