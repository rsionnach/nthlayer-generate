"""``--ref-root`` on every command that loads a manifest (opensrm-8znm).

AUTHORING 4.3 lets a v2 ``$ref`` reach only inside the load root, which defaults
to the manifest's directory. The spec's own examples/services/ai-gate.yaml
``$ref``s ``../judgment-slos/03-audit-sampling.yaml``, so it loads only under a
wider root. validate, plan and apply took one (opensrm-vuxm); every other
command refused the spec's example with no way round it.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import io
import shlex
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from golden._corpus import V2_EXAMPLES
from nthlayer_common.manifest.parser import loader

import nthlayer_generate
from nthlayer_generate.cli.slo import _collect_hint, slo_show_command
from nthlayer_generate.demo import build_parser, main
from nthlayer_generate.specs.contracts import ContractRegistry

AI_GATE = V2_EXAMPLES / "services" / "ai-gate.yaml"
API = V2_EXAMPLES / "services" / "api.yaml"
# metadata.name in each file, read from the spec examples.
AI_GATE_NAME = "refund-approver"
API_NAME = "checkout-api"

# Nothing listens here: a command that goes on to Prometheus fails fast.
NO_SERVER = "http://127.0.0.1:1"


@pytest.fixture(autouse=True)
def _spec_examples(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # CI checks opensrm out beside the repo: a missing one is a red test, not a skip.
    assert yaml.safe_load(AI_GATE.read_text(encoding="utf-8"))["metadata"]["name"] == AI_GATE_NAME
    assert yaml.safe_load(API.read_text(encoding="utf-8"))["metadata"]["name"] == API_NAME
    assert "../judgment-slos/" in AI_GATE.read_text(encoding="utf-8")
    # Commands default their output to ./generated, and read these variables.
    monkeypatch.chdir(tmp_path)
    for name in (
        "NTHLAYER_PROMETHEUS_URL",
        "PROMETHEUS_URL",
        "NTHLAYER_BACKSTAGE_URL",
        "NTHLAYER_K8S_NAMESPACE",
        "PAGERDUTY_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def loads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What each v2 parse came to: the manifest's name, or ``refused``.

    Spied where nthlayer-common's loader calls it, the one point every
    ``load_manifest`` goes through however a command imported it.
    """
    seen: list[str] = []
    parse = loader.parse_opensrm_v2

    def record(*args: Any, **kwargs: Any) -> Any:
        try:
            manifest = parse(*args, **kwargs)
        except Exception:
            seen.append("refused")
            raise
        seen.append(manifest.name)
        return manifest

    monkeypatch.setattr(loader, "parse_opensrm_v2", record)
    return seen


def _run(argv: list[str]) -> int | str | None:
    """Run the CLI for its exit code. A load error must be reported, not raised."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            main(argv)
        except SystemExit as exit_info:
            return exit_info.code
    return 0


@pytest.fixture
def examples(tmp_path: Path) -> Path:
    """A copy of the spec's examples/, with an environment beside services/,
    where validate-env looks for one."""
    copy = Path(shutil.copytree(V2_EXAMPLES, tmp_path / "examples"))
    (copy / "services" / "environments").mkdir()
    (copy / "services" / "environments" / "prod.yaml").write_text(
        "environment: prod\n", encoding="utf-8"
    )
    return copy


def _services_checkout(root: Path) -> Path:
    """*root* laid out as ``slo list`` scans it: services/ beside judgment-slos/."""
    shutil.copytree(V2_EXAMPLES / "judgment-slos", root / "judgment-slos")
    (root / "services").mkdir()
    shutil.copy(AI_GATE, root / "services" / "ai-gate.yaml")
    return root


# Every command that loads the manifest it is given, and the arguments that
# take it past the load without a network or a written default.
NAMED_MANIFEST: dict[str, list[str]] = {
    "validate": [],
    "plan": [],
    "apply": ["--dry-run"],
    "generate-slo": ["--output", "out"],
    "generate-alerts": ["--dry-run"],
    "generate-backstage": ["--output", "out"],
    "generate-backstage --dry-run": [],
    "generate-docs": ["--output", "out"],
    "generate-docs --dry-run": [],
    "generate-dashboard": ["--dry-run"],
    "generate-recording-rules": ["--dry-run"],
    "generate-loki-alerts": ["--dry-run"],
    "setup-pagerduty": ["--api-key", "unused", "--dry-run"],
    "diff-envs": ["dev", "prod"],
    "validate-env": [],
    "slo show": [],
    "slo collect": ["--prometheus-url", NO_SERVER],
    "topology export": [],
    "ownership": [],
    "validate-slo": ["--prometheus-url", NO_SERVER],
    "recommend-metrics": [],
    "alerts evaluate": [],
    "alerts show": [],
    "alerts test": [],
    "migrate": ["--dry-run"],
    "simulate": ["--runs", "10", "--seed", "1"],
}
COMMANDS = sorted(NAMED_MANIFEST)
assert COMMANDS, "no command to test"

# Those that end well once the example loads. The rest go on to something this
# test does not give them (a Prometheus, a PagerDuty block, a budget reading).
SUCCEEDS = {
    "plan",
    "apply",
    "generate-slo",
    "generate-alerts",
    "generate-backstage",
    "generate-backstage --dry-run",
    "generate-docs",
    "generate-docs --dry-run",
    "generate-dashboard",
    "generate-recording-rules",
    "generate-loki-alerts",
    "diff-envs",
    "validate-env",
    "slo show",
    "ownership",
    "recommend-metrics",
    "alerts show",
    "migrate",
}


def _argv(command: str, manifest: Path) -> list[str]:
    words, extra = command.split(), NAMED_MANIFEST[command]
    if command in ("slo show", "slo collect"):
        return [*words, "any-name", "--file", str(manifest), *extra]
    if command == "validate-env":
        return [*words, "prod", "--service", str(manifest)]
    return [*words, str(manifest), *extra]


@pytest.mark.parametrize("command", COMMANDS)
def test_the_command_loads_the_ref_only_under_the_wider_root(
    command: str, loads: list[str], examples: Path
) -> None:
    argv = _argv(command, examples / "services" / "ai-gate.yaml")

    assert _run(argv) != 0
    assert loads and set(loads) == {"refused"}

    loads.clear()
    code = _run([*argv, "--ref-root", str(examples)])
    assert loads and set(loads) == {AI_GATE_NAME}
    if command in SUCCEEDS:
        assert code == 0


@pytest.mark.parametrize("command", COMMANDS)
def test_a_named_manifest_outside_the_root_is_refused(
    command: str, loads: list[str], examples: Path, tmp_path: Path
) -> None:
    """The user named both, and they contradict each other: never the default."""
    argv = _argv(command, examples / "services" / "api.yaml")
    _run(argv)
    assert loads and set(loads) == {API_NAME}

    loads.clear()
    (tmp_path / "other").mkdir()
    assert _run([*argv, "--ref-root", str(tmp_path / "other")]) != 0
    assert loads == []


# --- the flag is on every such command, and on nothing else ------------------


def _commands(
    parser: argparse.ArgumentParser, path: tuple[str, ...] = ()
) -> Iterator[tuple[str, argparse.ArgumentParser]]:
    nested = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    if not nested:
        yield " ".join(path), parser
    for action in nested:
        for name, child in action.choices.items():
            yield from _commands(child, (*path, name))


def _takes_ref_root(parser: argparse.ArgumentParser) -> bool:
    return any("--ref-root" in a.option_strings for a in parser._actions)


def test_every_command_that_loads_a_manifest_takes_the_flag() -> None:
    commands = dict(_commands(build_parser()))
    # NAMED_MANIFEST has a second entry, "X --dry-run", where X loads twice; and
    # slo list scans, so it names no manifest.
    expected = {name.removesuffix(" --dry-run") for name in NAMED_MANIFEST} | {"slo list"}
    assert {name for name, parser in commands.items() if _takes_ref_root(parser)} == expected


def test_a_blank_root_is_refused_by_every_command() -> None:
    checked = 0
    for name, parser in _commands(build_parser()):
        for action in parser._actions:
            if "--ref-root" in action.option_strings:
                assert callable(action.type), name
                for blank in ("", " "):
                    with pytest.raises(argparse.ArgumentTypeError):
                        action.type(blank)
                checked += 1
    assert checked > 0


@pytest.mark.parametrize("command", [*COMMANDS, "slo list", "validate --registry-dir"])
def test_a_root_that_is_not_a_directory_is_refused_by_every_command(
    command: str, examples: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A typo is refused by name. A scan loads what its root does not hold by
    the default rule, so there it looked like the option not working."""
    services = examples / "services"
    if command == "slo list":
        argv = ["slo", "list"]
    elif command == "validate --registry-dir":
        argv = ["validate", str(API), "--registry-dir", str(services)]
    else:
        argv = _argv(command, services / "ai-gate.yaml")
    (tmp_path / "file").touch()
    (tmp_path / "loop").symlink_to(tmp_path / "loop")

    for wrong in (tmp_path / "typo", tmp_path / "file", tmp_path / "loop"):
        with pytest.raises(SystemExit) as exit_info:
            main([*argv, "--ref-root", str(wrong)])
        assert exit_info.value.code == 2
        last = capsys.readouterr().err.strip().splitlines()[-1]
        assert last.endswith(f"error: argument --ref-root: not a directory: {wrong}")


@pytest.mark.parametrize("command", ["alerts evaluate", "alerts show", "alerts test"])
def test_alerts_reports_a_manifest_it_cannot_load_as_not_evaluated(
    command: str, examples: Path
) -> None:
    """2, "critical or not evaluated" (docs-site commands/alerts.md): 1 would
    say that warnings fired. It was a traceback, which exits 1."""
    assert _run(_argv(command, examples / "services" / "ai-gate.yaml")) == 2
    assert _run(_argv(command, examples / "services" / "missing.yaml")) == 2


def test_every_load_in_the_package_passes_a_ref_root() -> None:
    """A new load_manifest call without one would bring opensrm-8znm back."""
    package = Path(nthlayer_generate.__file__).parent
    without: list[str] = []
    calls = 0
    for source in sorted(package.rglob("*.py")):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", getattr(node.func, "attr", None))
            if name != "load_manifest":
                continue
            calls += 1
            if "ref_root" not in {k.arg for k in node.keywords}:
                without.append(source.relative_to(package).as_posix())
    assert calls > 1
    # init loads the legacy file it has just written; legacy has no $ref.
    assert without == ["cli/init.py"]


def test_the_collect_command_slo_show_prints_loads_the_same_manifest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Read back from the output, on one line: the console wraps at its width,
    and a command broken across lines does not run when pasted. It also reads
    `[team]` as markup, and drops it from the path."""
    examples = Path(shutil.copytree(V2_EXAMPLES, tmp_path / "[team]" / ":smile:" / "examples"))
    manifest = examples / "services" / "ai-gate.yaml"
    code = slo_show_command("a b", str(manifest), ref_root=str(examples))
    assert code == 0

    (hint,) = [
        line for line in capsys.readouterr().out.splitlines() if "nthlayer slo collect" in line
    ]
    args = build_parser().parse_args(shlex.split(hint)[1:])
    assert (args.command, args.slo_command, args.service) == ("slo", "collect", "a b")
    assert (args.file, args.ref_root) == (str(manifest), str(examples))


def test_the_collect_hint_is_unchanged_without_a_root() -> None:
    assert _collect_hint("svc", str(API), None) == "nthlayer slo collect svc"


# --- directory scans ---------------------------------------------------------


def test_slo_list_loads_the_ref_only_under_the_wider_root(loads: list[str], tmp_path: Path) -> None:
    _services_checkout(tmp_path)

    assert _run(["slo", "list"]) == 1
    assert loads == ["refused"]

    # `.` is how docs-site/reference/cli.md writes it.
    for root in (str(tmp_path), "."):
        loads.clear()
        assert _run(["slo", "list", "--ref-root", root]) == 0
        assert loads == [AI_GATE_NAME]


def test_simulate_loads_the_directory_under_the_root(loads: list[str], tmp_path: Path) -> None:
    services = _services_checkout(tmp_path) / "services"
    argv = ["simulate", str(API), "--manifests-dir", str(services), "--runs", "10", "--seed", "1"]

    _run(argv)
    assert loads == [API_NAME, "refused"]

    loads.clear()
    # The root must hold the named manifest too, so a common parent.
    shutil.copytree(V2_EXAMPLES / "services" / "slos", services / "slos")
    named = shutil.copy(API, services / "api.yaml")
    argv[1] = str(named)
    _run([*argv, "--ref-root", str(tmp_path)])
    assert loads == [API_NAME, AI_GATE_NAME]


def test_alerts_evaluate_loads_the_directory_under_the_root(
    loads: list[str], tmp_path: Path
) -> None:
    services = _services_checkout(tmp_path) / "services"
    _run(["alerts", "evaluate", "--path", str(services)])
    assert loads == ["refused"]

    loads.clear()
    _run(["alerts", "evaluate", "--path", str(services), "--ref-root", str(tmp_path)])
    assert loads == [AI_GATE_NAME]


def test_validate_passes_the_root_to_the_contract_registry(tmp_path: Path) -> None:
    services = _services_checkout(tmp_path) / "services"
    default = ContractRegistry.from_directory(services)
    rooted = ContractRegistry.from_directory(services, ref_root=tmp_path)
    assert [u.path.name for u in default.unloaded] == ["ai-gate.yaml"]
    assert rooted.unloaded == []


def test_validate_strict_passes_with_a_registry_that_needs_the_root(tmp_path: Path) -> None:
    """An unloaded registry file is a warning, so --strict shows the wiring."""
    services = _services_checkout(tmp_path) / "services"
    manifest = services / f"{AI_GATE_NAME}.yaml"
    (services / "ai-gate.yaml").rename(manifest)
    argv = ["validate", str(manifest), "--strict", "--registry-dir", str(services)]
    assert _run(argv) == 1
    assert _run([*argv, "--ref-root", str(tmp_path)]) == 0


def test_a_scan_loads_a_file_outside_the_root_by_the_default_rule(
    loads: list[str], tmp_path: Path
) -> None:
    """The root widens what a file inside it may reach. A file outside it was
    not named by the user, and keeps loading as it does without the flag."""
    outside = tmp_path / "outside"
    shutil.copytree(V2_EXAMPLES / "services" / "slos", outside / "slos")
    shutil.copy(API, outside / "api.yaml")
    shutil.copy(AI_GATE, outside / "ai-gate.yaml")
    root = tmp_path / "root"
    root.mkdir()

    _run(["alerts", "evaluate", "--path", str(outside), "--ref-root", str(root)])
    # api's $ref is in its own directory; ai-gate's climbs, so it is refused.
    assert loads == ["refused", API_NAME]
