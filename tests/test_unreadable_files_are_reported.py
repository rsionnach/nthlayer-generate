"""A file that cannot be read is reported, not a traceback or a loss (opensrm-att4)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from nthlayer_generate import demo
from nthlayer_generate.cli import ux
from nthlayer_generate.policies.engine import PolicyEngine
from nthlayer_generate.slos.parser import OpenSLOParserError, parse_slo_file
from nthlayer_generate.validation.conftest import ConftestValidator
from nthlayer_generate.validation.metadata import MetadataValidator, Severity
from nthlayer_generate.validation.promql import PintLinter
from nthlayer_generate.validation.promruval import PromruvalLinter
from nthlayer_generate.validation.promtool import (
    PROMTOOL_VERSION,
    find_promtool,
    promtool_version,
    run_rule_tests,
)

# "café" in Latin-1: 0xE9 starts a three-byte sequence in UTF-8 and no
# continuation byte follows (RFC 3629, section 3).
LATIN_1 = "name: café\n".encode("latin-1")

A_SERVICE = """\
service: {name: shop, team: t, tier: high, type: api}
resources: []
"""


def _run(argv: list[str]) -> int | str | None:
    with pytest.raises(SystemExit) as exit_info:
        demo.main(argv)
    return exit_info.value.code


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ux, "has_gum", lambda: False)  # it prints past capsys
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    (tmp_path / "shop.yaml").write_text(A_SERVICE, encoding="utf-8")
    (tmp_path / "environments").mkdir()
    return tmp_path


def _latin_1(path: Path) -> None:
    path.write_bytes(LATIN_1)


def _directory(path: Path) -> None:
    path.mkdir()


def _impossible_date(path: Path) -> None:
    """Matches YAML 1.1's timestamp type, so PyYAML builds a date and fails."""
    path.write_text("since: 2026-13-45\n", encoding="utf-8")


# How a file is made unreadable, and what Python says about it.
UNREADABLE = [
    (_latin_1, "codec can't decode byte 0xe9"),
    (_directory, "Is a directory"),
    (_impossible_date, "month must be in 1..12"),
]


@pytest.mark.parametrize(("unreadable", "reason"), UNREADABLE)
@pytest.mark.parametrize(
    ("argv", "name", "message"),
    [
        (["migrate-manifest", "bad.yaml"], "bad.yaml", " Cannot read bad.yaml: "),
        (
            ["validate", "shop.yaml", "--policies", "bad.yaml"],
            "bad.yaml",
            " Cannot read the policies file bad.yaml: ",
        ),
        (["validate-env", "prod"], "environments/prod.yaml", " Error reading prod.yaml: "),
        (["list-environments"], "environments/prod.yaml", " Could not parse prod.yaml: "),
    ],
)
def test_a_command_names_the_file_it_cannot_read(
    workdir: Path,
    capsys: pytest.CaptureFixture[str],
    unreadable: Any,
    reason: str,
    argv: list[str],
    name: str,
    message: str,
) -> None:
    unreadable(workdir / name)
    assert _run(argv) == 1
    out = " ".join(capsys.readouterr().out.split())
    assert message in out
    assert reason in out


def _reason(path: Path) -> str:
    """What Python says about reading ``path``."""
    with pytest.raises((OSError, ValueError)) as raised:
        yaml.safe_load(path.read_text(encoding="utf-8"))
    return str(raised.value)


@pytest.mark.parametrize("unreadable", [_latin_1, _directory, _impossible_date])
def test_the_metadata_check_reports_a_file_it_cannot_read(tmp_path: Path, unreadable: Any) -> None:
    path = tmp_path / "rules.yaml"
    unreadable(path)
    result = MetadataValidator().validate_file(path)
    assert not result.passed
    assert [(i.severity, i.rule_name, i.validator, i.message) for i in result.issues] == [
        (Severity.ERROR, "", "file", f"Cannot read {path}: {_reason(path)}")
    ]


@pytest.mark.parametrize("unreadable", [_latin_1, _directory, _impossible_date])
def test_the_native_spec_check_reports_a_file_it_cannot_read(
    tmp_path: Path, unreadable: Any
) -> None:
    path = tmp_path / "service.yaml"
    unreadable(path)
    result = ConftestValidator()._validate_native(path)
    assert not result.passed
    assert [(i.severity, i.rule_name, i.validator, i.message) for i in result.issues] == [
        (Severity.ERROR, "file", "native", f"Cannot read {path}: {_reason(path)}")
    ]


def test_validate_metadata_exits_with_an_error_on_a_file_it_cannot_read(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _latin_1(workdir / "rules.yaml")
    assert _run(["validate-metadata", "rules.yaml"]) == 2
    assert "Cannot read rules.yaml" in " ".join(capsys.readouterr().out.split())


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("- a\n", "The policies file {} is not a mapping with a rules: list"),
        ("", "The policies file {} is not a mapping with a rules: list"),
        ("rules:\n", "The policies file {} has rules: that are not a list"),
        ("rules: 3\n", "The policies file {} has rules: that are not a list"),
        ("rules: {name: a}\n", "The policies file {} has rules: that are not a list"),
        (
            "rules: [3]\n",
            "The policies file {} has an invalid rule: 'int' object is not subscriptable",
        ),
        ("rules: [{type: x}]\n", "A rule in the policies file {} has no 'name'"),
        (
            "rules: [{name: a, type: x}]\n",
            "The policies file {} has an invalid rule: 'x' is not a valid RuleType",
        ),
        (
            "a: " + "[" * 5000,
            "Cannot read the policies file {}: it is nested too deeply",
        ),
    ],
    ids=[
        "list",
        "empty",
        "rules-empty",
        "rules-a-number",
        "rules-a-mapping",
        "rule-a-number",
        "no-name",
        "unknown-type",
        "nested-too-deeply",
    ],
)
def test_a_policies_file_of_the_wrong_shape_is_reported(
    workdir: Path, capsys: pytest.CaptureFixture[str], text: str, message: str
) -> None:
    (workdir / "policies.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError) as raised:
        PolicyEngine.from_yaml(Path("policies.yaml"))
    assert str(raised.value) == message.format("policies.yaml")
    assert _run(["validate", "shop.yaml", "--policies", "policies.yaml"]) == 1
    assert message.format("policies.yaml") in " ".join(capsys.readouterr().out.split())


@pytest.mark.parametrize("params", ["3", "[fields]", "fields", "0", "[]", "false", "''"])
def test_a_rule_whose_params_are_not_a_mapping_is_reported(
    workdir: Path, capsys: pytest.CaptureFixture[str], params: str
) -> None:
    text = f"rules: [{{name: a, type: required_fields, params: {params}}}]\n"
    (workdir / "policies.yaml").write_text(text, encoding="utf-8")
    assert _run(["validate", "shop.yaml", "--policies", "policies.yaml"]) == 1
    assert (
        "The policies file policies.yaml has an invalid rule: 'a' has params: that are not a mapping"
        in " ".join(capsys.readouterr().out.split())
    )


@pytest.mark.parametrize("text", ["rules: [3]\n", "a: [\n"], ids=["rule-not-a-mapping", "not-yaml"])
def test_any_other_policies_file_error_names_the_file(workdir: Path, text: str) -> None:
    (workdir / "policies.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="the policies file policies.yaml|The policies file"):
        PolicyEngine.from_yaml(Path("policies.yaml"))


@pytest.mark.parametrize("unreadable", [_latin_1, _directory, _impossible_date])
def test_an_slo_file_that_cannot_be_read_is_a_parser_error(tmp_path: Path, unreadable: Any) -> None:
    path = tmp_path / "slo.yaml"
    unreadable(path)
    with pytest.raises(OpenSLOParserError) as raised:
        parse_slo_file(path)
    assert str(raised.value) == f"Cannot read {path}: {_reason(path)}"


# --- what another program prints is UTF-8, and a stray byte is not a crash ---

# One line: a byte that is not UTF-8, then "café" in UTF-8, where each caller
# looks (conftest's text output is read for FAIL). DECODED is that line read as
# UTF-8 with the stray byte replaced.
A_TOOL = """#!/bin/sh
printf -- '- \\351caf\\303\\251 version \\351caf\\303\\251 FAIL\\n'
"""
DECODED = "- \N{REPLACEMENT CHARACTER}café version \N{REPLACEMENT CHARACTER}café FAIL"
WORD = "\N{REPLACEMENT CHARACTER}café"


def _promtool_test_output(rules: Path) -> str:
    """run_rule_tests runs only the pinned version, so that is answered first."""
    answer = f'[ "$1" = --version ] && echo "version {PROMTOOL_VERSION}" && exit\n'
    tool = rules.parent / "promtool"
    tool.write_text(A_TOOL.replace("printf", answer + "printf", 1), encoding="utf-8")
    return run_rule_tests([], [{"alert_rule_test": [1]}]).output


def _conftest_message(rules: Path) -> str:
    policies = rules.parent / "policies"
    policies.mkdir()
    return ConftestValidator(policy_dir=policies)._validate_with_conftest(rules).issues[0].message


@pytest.mark.parametrize(
    ("tool", "call", "text"),
    [
        ("promtool", lambda rules: promtool_version(find_promtool()), WORD),
        ("promtool", _promtool_test_output, DECODED + "\n"),
        ("pint", lambda rules: PintLinter().get_version(), DECODED),
        ("pint", lambda rules: PintLinter().lint_file(rules).raw_output, DECODED + "\n"),
        ("promruval", lambda rules: PromruvalLinter().get_version(), DECODED),
        (
            "promruval",
            lambda rules: PromruvalLinter().validate_file(rules).issues[0].message,
            DECODED,
        ),
        ("promruval", lambda rules: PromruvalLinter().list_validators()[0], WORD),
        ("conftest", _conftest_message, DECODED),
    ],
    ids=[
        "promtool-version",
        "promtool-test",
        "pint-version",
        "pint-lint",
        "promruval-version",
        "promruval-validate",
        "promruval-docs",
        "conftest",
    ],
)
def test_a_tool_s_output_is_read_as_utf_8_and_a_stray_byte_is_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: str, call: Any, text: str
) -> None:
    rules = _on_path(tmp_path, monkeypatch, tool)
    assert call(rules) == text


def _on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: str) -> Path:
    """Put a fake ``tool`` first on PATH, and return a rules file to give it."""
    path = tmp_path / tool
    path.write_text(A_TOOL, encoding="utf-8")
    path.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    rules = tmp_path / "rules.yaml"
    rules.write_text("groups: []\n", encoding="utf-8")
    return rules


def test_gum_prints_a_header_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    """Read and printed again, its border fails on a stdout that is not UTF-8."""
    _on_path(tmp_path, monkeypatch, "gum")
    (tmp_path / "gum").write_text("#!/bin/sh\nprintf '\\351 '; echo \"$*\"\n", encoding="utf-8")
    monkeypatch.setattr(ux, "has_gum", lambda: True)
    ux.header("Validate")
    assert capfdbinary.readouterr().out == (
        b"\xe9 style --border rounded --padding 0 2 --bold Validate\n\n"
    )


def test_a_header_keeps_its_place_when_the_output_is_piped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _on_path(tmp_path, monkeypatch, "gum")
    (tmp_path / "gum").write_text('#!/bin/sh\nfor last; do :; done\necho "$last"\n', "utf-8")
    script = "from nthlayer_generate.cli import ux; ux.header('First'); ux.info('Second')"
    piped = subprocess.run([sys.executable, "-c", script], capture_output=True, check=True)
    assert piped.stdout.decode("utf-8").splitlines() == ["First", "", "ℹ Second"]


@pytest.mark.parametrize(
    ("ask", "answer"),
    [
        (lambda: ux.text_input("Team?"), "café"),
        (lambda: ux.select("Team?", ["café"]), "café"),
        (lambda: ux.multi_select("Teams?", ["café"]), ["café"]),
        (lambda: ux.password_input("Key?"), "café"),
    ],
    ids=["text_input", "select", "multi_select", "password_input"],
)
def test_an_answer_from_gum_is_read_as_utf_8(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ask: Any, answer: Any
) -> None:
    _on_path(tmp_path, monkeypatch, "gum")
    (tmp_path / "gum").write_text("#!/bin/sh\nprintf 'caf\\303\\251\\n'\n", encoding="utf-8")
    monkeypatch.setattr(ux, "has_gum", lambda: True)
    assert ask() == answer
