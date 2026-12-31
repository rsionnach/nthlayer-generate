"""What the CLI prints from a path, an error or a rule is printed as it is
(batch opensrm-3lqj): Rich reads ``[name]`` in a string as a style and drops
it, raises MarkupError on ``[/x]``, and turns ``:smile:`` into an emoji.
"""

from __future__ import annotations

import ast
import itertools
import string
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from golden._corpus import V2_EXAMPLES
from rich.errors import MissingStyle
from rich.markup import RE_TAGS, render
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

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


NAMES = ["[team]", "a[/x]", "[/]", "[code]", "[i]", "[y/N]", "[/team] [/]", "[@x]", "[#1]"]


@pytest.mark.parametrize("name", NAMES)
def test_a_value_in_brackets_is_printed_as_it_is(
    name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """In a line, a table's title, header and cell, and a panel, with no literal()."""
    ux.console.print(f"{name} [bold]in {name}[/bold] [cyan]x[/cyan] {name}")
    ux.print_table(title=name, columns=[name], rows=[[name]])
    ux.wizard_intro(name, name)
    out = capsys.readouterr().out
    assert out.startswith(f"{name} in {name} x {name}\n")
    assert out.count(name) == 8


def test_a_progress_description_is_printed_as_it_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rich's columns read markup themselves, not through the console."""
    shown: list[tuple[str, str]] = []
    others: list[list[type]] = []

    class Shown(Progress):
        def add_task(self, *args: Any, **options: Any) -> Any:
            added = super().add_task(*args, **options)
            (column,) = [c for c in self.columns if type(c) is TextColumn and c.style != "none"]
            text = column.render(self.tasks[-1])
            shown.append((text.plain, str(text.style)))
            others.append([type(c) for c in self.columns if c is not column])
            return added

    monkeypatch.setattr(ux, "Progress", Shown)
    with ux.spinner(TEXT):
        pass
    assert list(ux.progress_bar(["a", "b"], TEXT)) == ["a", "b"]
    assert shown == [(TEXT, "progress.description"), (TEXT, "cyan")]
    bar = [type(column) for column in Progress.get_default_columns()[1:]]
    assert others == [[SpinnerColumn], bar]


@pytest.mark.parametrize(
    ("markup", "expected"),
    [
        # Rich halves the backslashes before a tag, so a pair is one.
        ("C:\\\\[team]", "C:\\\\\\\\\\[team]"),
        ("\\[team]", "\\[team]"),  # escaped already, as literal() leaves it
        ("[bold][red]a[/bold] b[/red] c[/red]", "[bold][red]a[/bold] b[/red] c\\[/red]"),
        ("[bold]a[/]", "[bold]a\\[/]"),
        ("[red][red]a[/red][/red][/red]", "[red][red]a[/red][/red]\\[/red]"),
        ("[bold #B48EAD]a[/bold #B48EAD]", "[bold #B48EAD]a[/bold #B48EAD]"),
        ("[bold team]a", "\\[bold team]a"),
        ("[team bold]a", "\\[team bold]a"),
        ("[none]a[/]", "[none]a\\[/]"),  # Rich normalizes an empty name to "none"
        ("[none]a[/ ]", "[none]a\\[/ ]"),
        ("m[0] and m[A-Z]", "m[0] and m[A-Z]"),  # Rich reads neither as a tag
    ],
)
def test_only_the_clis_escape_foreign_tags_stay_tags(markup: str, expected: str) -> None:
    assert ux.escape_foreign_tags(markup) == expected
    render(expected)  # raises MarkupError on a tag that closes nothing


def test_a_rule_of_a_severity_without_a_colour_is_listed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """ "info" got the tags [] and [/], and the second raised MarkupError."""
    rule = SimpleNamespace(
        name="r1",
        type="budget_threshold",
        slo="latency",
        threshold=0.5,
        severity="info",
        enabled=True,
    )
    alerts._print_rules_table("shop", "high", [rule])
    (row,) = [line for line in capsys.readouterr().out.splitlines() if "r1" in line]
    assert [cell.strip() for cell in row.split("│")[1:-1]] == [
        "r1",
        "budget_threshold",
        "latency",
        "0.5",
        "info",
        "yes",
    ]


@pytest.mark.parametrize(
    ("severity", "style"), [("info", "dim"), ("warning", "yellow"), ("critical", "red")]
)
def test_a_rules_severity_has_its_colour(
    severity: str, style: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    tables: list[Table] = []
    monkeypatch.setattr(ux.console, "print", lambda *shown: tables.extend(shown))
    rule = SimpleNamespace(
        name="r1", type="t", slo="s", threshold=0.5, severity=severity, enabled=True
    )
    alerts._print_rules_table("shop", "high", [rule])
    (table,) = [shown for shown in tables if isinstance(shown, Table)]
    (column,) = [column for column in table.columns if column.header == "Severity"]
    assert list(column.cells) == [f"[{style}]{severity}[/{style}]"]


def test_text_printed_without_markup_is_left_alone(capsys: pytest.CaptureFixture[str]) -> None:
    ux.console.print("[team] [bold]", markup=False)
    assert capsys.readouterr().out == "[team] [bold]\n"


def _printing_modules() -> dict[str, ast.Module]:
    root = Path(ux.__file__).parents[1]
    files = [*(root / "cli").glob("*.py"), *(root / "simulate").glob("*.py"), root / "demo.py"]
    return {path.name: ast.parse(path.read_text(encoding="utf-8")) for path in files}


def _strings(value: ast.expr) -> set[str]:
    """The strings ``value`` may be: not a dict's keys, nor what a condition tests."""
    if isinstance(value, ast.Constant):
        return {value.value} if isinstance(value.value, str) else set()
    if isinstance(value, ast.IfExp):
        return _strings(value.body) | _strings(value.orelse)
    if isinstance(value, ast.Dict):
        return set().union(*map(_strings, value.values))
    if isinstance(value, ast.Call) and isinstance(
        value.func, ast.Attribute
    ):  # {...}.get(key, default)
        return _strings(value.func.value) | set().union(*map(_strings, value.args))
    return set()


def _given(name: str, function: ast.FunctionDef, module: ast.Module) -> set[str]:
    """The strings ``function`` assigns to ``name``, or is called with for it."""
    values = [
        node.value
        for node in ast.walk(function)
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
    ]
    parameters = [argument.arg for argument in function.args.args]
    if name in parameters:
        values += [
            node.args[parameters.index(name)]
            for node in ast.walk(module)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == function.name
        ]
    return set().union(*map(_strings, values))


def _opens_a_tag(before: ast.expr) -> bool:
    text = before.value if isinstance(before, ast.Constant) else ""
    return str(text).endswith(("[", "[/")) and not str(text).endswith("\\[")


def _tags_from_a_variable() -> dict[tuple[str, str, str], set[str]]:
    """Each f"[{name}..." in those modules, by module, function and name, with the
    strings the name may be. f"[{issue.check}]", of an attribute, is text."""
    found: dict[tuple[str, str, str], set[str]] = {}
    for file, module in _printing_modules().items():
        for function in (node for node in ast.walk(module) if isinstance(node, ast.FunctionDef)):
            for text in (node for node in ast.walk(function) if isinstance(node, ast.JoinedStr)):
                for before, part in itertools.pairwise(text.values):
                    if (
                        isinstance(part, ast.FormattedValue)
                        and isinstance(part.value, ast.Name)
                        and _opens_a_tag(before)
                    ):
                        name = part.value.id
                        found[file, function.name, name] = _given(name, function, module)
    return found


def test_every_style_in_a_variable_is_listed() -> None:
    """A new one belongs in this list, with every style it can be."""
    assert _tags_from_a_variable() == {
        ("alerts.py", "alerts_test_command", "sev_style"): {"yellow", "red bold", "dim"},
        ("alerts.py", "_print_evaluate_table", "status_style"): {
            "green",
            "yellow",
            "red bold",
            "dim",
        },
        ("alerts.py", "_print_rules_table", "sev_style"): {"yellow", "red", "dim"},
        ("identity.py", "_print_identity_list", "source_style"): {"green", "yellow"},
        ("output.py", "print_simulation_table", "p_color"): {"green", "yellow", "red"},
        ("validate.py", "_bullet", "style"): {"warning", "error"},
    }


def _pieces(text: ast.AST) -> list[ast.expr]:
    """What an f-string, a sum or a repeated string is made of."""
    if isinstance(text, ast.JoinedStr):
        return text.values
    if isinstance(text, ast.BinOp) and isinstance(text.op, ast.Add):
        return [text.left, text.right]
    if isinstance(text, ast.BinOp) and isinstance(text.op, ast.Mult):
        return [text.left]
    return []


def _leaves(text: ast.expr) -> list[ast.expr]:
    pieces = _pieces(text)
    return [leaf for piece in pieces for leaf in _leaves(piece)] if pieces else [text]


def _written(leaf: ast.expr, styles: dict[str, set[str]]) -> set[str]:
    if isinstance(leaf, ast.Constant):
        return {str(leaf.value)}
    value = leaf.value if isinstance(leaf, ast.FormattedValue) else leaf
    return styles.get(value.id, {"word"}) if isinstance(value, ast.Name) else {"word"}


def _texts() -> set[str]:
    """Each string of those modules, whole: a variable that holds a style as each
    one it can be, and any other value as a word."""
    found = set()
    variables = _tags_from_a_variable()
    for file, module in _printing_modules().items():
        styles: dict[str, set[str]] = {}
        for (of, _, name), given in variables.items():
            if of == file:
                styles.setdefault(name, set()).update(given)
        nodes = list(ast.walk(module))
        within = {id(piece) for node in nodes for piece in _pieces(node)}
        within |= {id(node.value) for node in nodes if isinstance(node, ast.Expr)}  # docstrings
        for node in nodes:
            if id(node) in within or not isinstance(node, ast.JoinedStr | ast.BinOp | ast.Constant):
                continue
            written = [_written(leaf, styles) for leaf in _leaves(node)]
            # The same style throughout: a string ends the tag it opened.
            for style in set().union(*(one for one in written if len(one) > 1)) or {""}:
                found.add("".join(style if style in one else min(one) for one in written))
    return found


def _is_live(tag: str) -> bool:
    if tag.startswith("/"):
        return True
    try:
        ux.console.get_style(tag)
    except MissingStyle:
        return False
    return True


def _live_tags(text: str) -> list[str]:
    """The tags in ``text`` that Rich reads as a style, or as the end of one."""
    found = RE_TAGS.findall(text)
    return [tag for _, backslashes, tag in found if not len(backslashes) % 2 and _is_live(tag)]


def test_every_tag_the_cli_writes_is_one_it_reads() -> None:
    """A style word new to the CLI must join ux's list, and each tag that ends a
    style must name the one its own string opened, or it is printed. Not seen: a
    misspelled tag that nothing closes, which is like any other bracket."""
    texts = _texts()
    tags = {tag for text in texts for tag in _live_tags(text)}
    assert {"bold", "muted", "/muted", "#88C0D0", "yellow bold", "/red bold"} <= tags
    for text in texts:
        assert _live_tags(ux.escape_foreign_tags(text)) == _live_tags(text), text
