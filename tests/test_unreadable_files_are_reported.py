"""A file that cannot be read is reported, not a traceback or a loss (opensrm-att4)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from nthlayer_generate import demo
from nthlayer_generate.cli import ux
from nthlayer_generate.policies.engine import PolicyEngine
from nthlayer_generate.slos.parser import OpenSLOParserError, parse_slo_file
from nthlayer_generate.validation.conftest import ConftestValidator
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


@pytest.mark.parametrize("unreadable", [_latin_1, _directory])
@pytest.mark.parametrize(
    ("argv", "name"),
    [
        (["migrate-manifest", "bad.yaml"], "bad.yaml"),
        (["validate", "shop.yaml", "--policies", "bad.yaml"], "bad.yaml"),
        (["validate-env", "prod"], "environments/prod.yaml"),
        (["list-environments"], "environments/prod.yaml"),
    ],
)
def test_a_command_names_the_file_it_cannot_read(
    workdir: Path, capsys: pytest.CaptureFixture[str], unreadable: Any, argv: list[str], name: str
) -> None:
    unreadable(workdir / name)
    assert _run(argv) == 1
    out = " ".join(capsys.readouterr().out.split())
    assert Path(name).name in out
    assert "codec can't decode byte 0xe9" in out or "Is a directory" in out


def test_validate_metadata_reports_a_rules_file_it_cannot_read(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _latin_1(workdir / "rules.yaml")
    assert _run(["validate-metadata", "rules.yaml"]) != 0
    assert "Cannot read" in capsys.readouterr().out


@pytest.mark.parametrize(
    "text",
    ["- a\n", "", "rules: 3\n", "rules: [3]\n", "rules: [{type: x}]\n", "a: [\n"],
    ids=["list", "empty", "rules-not-a-list", "rule-not-a-mapping", "no-name", "not-yaml"],
)
def test_a_policies_file_of_the_wrong_shape_is_reported(
    workdir: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    (workdir / "policies.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="policies.yaml"):
        PolicyEngine.from_yaml(workdir / "policies.yaml")
    assert _run(["validate", "shop.yaml", "--policies", "policies.yaml"]) == 1
    assert "policies.yaml" in capsys.readouterr().out


@pytest.mark.parametrize("unreadable", [_latin_1, _directory])
def test_an_slo_file_that_cannot_be_read_is_a_parser_error(tmp_path: Path, unreadable: Any) -> None:
    unreadable(tmp_path / "slo.yaml")
    with pytest.raises(OpenSLOParserError, match="slo.yaml"):
        parse_slo_file(tmp_path / "slo.yaml")


@pytest.mark.parametrize("unreadable", [_latin_1, _directory])
def test_the_native_spec_check_reports_a_file_it_cannot_read(
    tmp_path: Path, unreadable: Any
) -> None:
    unreadable(tmp_path / "service.yaml")
    result = ConftestValidator()._validate_native(tmp_path / "service.yaml")
    assert not result.passed
    assert "Cannot read" in result.issues[0].message


# --- what another program prints is UTF-8, and a stray byte is not a crash ---

# Prints a byte that is not UTF-8, then what each caller looks for.
A_TOOL = f"""#!/bin/sh
printf '\\351\\n'
echo 'tool, version {PROMTOOL_VERSION} (x)'
echo '- hasLabels caf\303\251'
"""


@pytest.mark.parametrize(
    ("tool", "call"),
    [
        ("promtool", lambda path: promtool_version(find_promtool())),
        ("promtool", lambda path: run_rule_tests([], [{"alert_rule_test": [1]}]).version),
        ("pint", lambda path: PintLinter().get_version()),
        ("pint", lambda path: PintLinter().lint_file(path).pint_version),
        ("promruval", lambda path: PromruvalLinter().get_version()),
    ],
    ids=["promtool-version", "promtool-test", "pint-version", "pint-lint", "promruval-version"],
)
def test_a_tool_s_output_with_a_stray_byte_is_still_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: str, call: Any
) -> None:
    rules = _on_path(tmp_path, monkeypatch, tool)
    assert call(rules) == PROMTOOL_VERSION


def test_promruval_and_conftest_output_with_a_stray_byte_is_still_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rules = _on_path(tmp_path, monkeypatch, "promruval")
    assert PromruvalLinter().list_validators() == ["hasLabels"]
    assert PromruvalLinter().validate_file(rules).file_path == rules
    _on_path(tmp_path, monkeypatch, "conftest")
    policies = tmp_path / "policies"
    policies.mkdir()
    result = ConftestValidator(policy_dir=policies)._validate_with_conftest(rules)
    assert result.file_path == rules


def _on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: str) -> Path:
    """Put a fake ``tool`` first on PATH, and return a rules file to give it."""
    path = tmp_path / tool
    path.write_text(A_TOOL, encoding="utf-8")
    path.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    rules = tmp_path / "rules.yaml"
    rules.write_text("groups: []\n", encoding="utf-8")
    return rules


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
