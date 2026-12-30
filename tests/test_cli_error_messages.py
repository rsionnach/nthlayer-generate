"""What the CLI prints when something is refused (batch opensrm-e6sl).

Fixtures are the opensrm spec's own: ``services/ai-gate.yaml``, whose
``$ref`` climbs out of its directory, and the invalid manifests of
``spec/v2/tests/invalid``.
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import re
import shlex
import shutil
from pathlib import Path

import pytest
import yaml
from golden._corpus import OPENSRM
from nthlayer_common.manifest import LegacyFormatWarning, ManifestLoadError

import nthlayer_generate
from nthlayer_generate.cli import ux
from nthlayer_generate.cli.plan import print_plan_summary
from nthlayer_generate.demo import build_parser, main
from nthlayer_generate.orchestrator import PlanResult
from nthlayer_generate.specs.loading import load_manifest
from nthlayer_generate.specs.validator import v2_schema_errors

SPEC_V2 = OPENSRM / "spec" / "v2"
EXAMPLES = SPEC_V2 / "examples"
AI_GATE = EXAMPLES / "services" / "ai-gate.yaml"
API = EXAMPLES / "services" / "api.yaml"
INVALID = SPEC_V2 / "tests" / "invalid"
REF_HINT = "pass --ref-root a directory that holds both the manifest and that file"


def _run(argv: list[str]) -> int | str | None:
    try:
        main(argv)
    except SystemExit as exit_info:
        return exit_info.code
    return 0


# ``gum style ... <message>`` prints its message, the last argument.
ECHO_LAST_ARGUMENT = 'for last; do :; done\necho "$last"'


def _fake_gum(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    """Put a ``gum`` that runs *script* first on PATH."""
    gum = tmp_path / "gum"
    gum.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    gum.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)


# --- a refused $ref (opensrm-monp) --------------------------------------------


def test_a_ref_outside_the_load_root_names_the_option() -> None:
    with pytest.raises(ManifestLoadError) as refused:
        load_manifest(AI_GATE)
    assert str(refused.value) == (
        "$ref '../judgment-slos/03-audit-sampling.yaml' resolves outside manifest "
        f"directory; {REF_HINT}"
    )
    assert load_manifest(AI_GATE, ref_root=EXAMPLES).name


def test_a_root_that_does_not_hold_the_manifest_is_named_as_the_option(tmp_path: Path) -> None:
    with pytest.raises(ManifestLoadError) as refused:
        load_manifest(API, ref_root=tmp_path)
    assert str(refused.value) == f"--ref-root {tmp_path} does not hold the manifest {API}"


def test_other_load_errors_are_left_as_they_are(tmp_path: Path) -> None:
    broken = tmp_path / "svc.yaml"
    broken.write_text("a: [", encoding="utf-8")
    with pytest.raises(ManifestLoadError) as refused:
        load_manifest(broken, ref_root=tmp_path)
    assert str(refused.value).startswith("Invalid YAML in ")
    assert "--ref-root" not in str(refused.value)
    with pytest.raises(FileNotFoundError):
        load_manifest(tmp_path / "missing.yaml")


def test_apply_prints_the_hint(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its summary cut each error to 80 characters, and the hint with it."""
    monkeypatch.setattr(ux, "has_gum", lambda: False)
    assert _run(["apply", str(AI_GATE)]) == 1
    assert REF_HINT in " ".join(capsys.readouterr().out.split())


def test_apply_prints_a_load_error_s_path_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`[team]` read as markup is dropped, and `[/x]` crashes the command."""
    monkeypatch.setattr(ux, "has_gum", lambda: False)
    manifest = tmp_path / "[team]" / "a[" / "x]" / "svc.yaml"
    manifest.parent.mkdir(parents=True)
    shutil.copy(API, manifest)
    (tmp_path / "root").mkdir()
    assert _run(["apply", str(manifest), "--ref-root", str(tmp_path / "root")]) == 1
    printed = "".join(capsys.readouterr().out.split())  # wrapped anywhere
    assert f"doesnotholdthemanifest{manifest}" in printed


def test_the_wrapper_passes_common_s_own_options(recwarn: pytest.WarningsRecorder) -> None:
    legacy = Path(__file__).parent.parent / "examples" / "services" / "payment-api.yaml"
    # Suppressed first: Python shows a repeated warning only once.
    load_manifest(legacy, suppress_deprecation_warning=True)
    assert not [w for w in recwarn if w.category is LegacyFormatWarning]
    load_manifest(legacy)
    assert recwarn.pop(LegacyFormatWarning)


def test_every_command_loads_through_the_wrapper() -> None:
    """An import of common's own load_manifest would lose the hint."""
    package = Path(nthlayer_generate.__file__).parent
    direct = {
        source.relative_to(package).as_posix()
        for source in package.rglob("*.py")
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom)
        and (node.module or "").startswith("nthlayer_common")
        and "load_manifest" in {alias.name for alias in node.names}
    }
    # init loads the legacy file it has just written; legacy has no $ref.
    assert direct == {"cli/init.py"}


# docs and backstage load in the command on a dry run, else in their generator.
GENERATE_COMMANDS = [
    ["generate-alerts", "--dry-run"],
    ["generate-dashboard", "--dry-run"],
    ["generate-docs", "--dry-run"],
    ["generate-docs"],
    ["generate-loki-alerts", "--dry-run"],
    ["generate-recording-rules", "--dry-run"],
    ["generate-backstage", "--dry-run"],
    ["generate-backstage"],
]


@pytest.mark.parametrize("command", GENERATE_COMMANDS, ids=" ".join)
def test_a_load_error_is_one_line_not_a_traceback(
    command: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The traceback was a log record (``exc_info``), which goes to stderr."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ux, "has_gum", lambda: False)  # it prints past capsys
    (tmp_path / "directory.yaml").mkdir()
    (tmp_path / "latin-1.yaml").write_bytes(API.read_bytes() + b"# caf\xe9\n")
    for manifest, reason in (
        (AI_GATE, REF_HINT),
        (tmp_path / "missing.yaml", "not found"),
        (tmp_path / "directory.yaml", "Is a directory"),
        (tmp_path / "latin-1.yaml", "'utf-8' codec can't decode byte 0xe9"),
    ):
        assert _run([*command, str(manifest)]) == 1
        assert reason in " ".join(capsys.readouterr().out.split())
        assert caplog.records == []


# --- a key the schema refuses by name (opensrm-kv5y) ---------------------------


def _invalid(name: str) -> dict:
    (path,) = INVALID.glob(f"{name}-*.yaml")
    return next(d for d in yaml.safe_load_all(path.read_text(encoding="utf-8")) if d)


@pytest.mark.parametrize(
    ("fixture", "where", "key"),
    [
        ("n114", "spec/dependencies/0/type", "type"),
        ("n115", "spec/dependencies/0/criticality", "criticality"),
        ("n116", "spec/observability", "observability"),
    ],
)
def test_a_key_refused_by_name_says_what_replaces_it(fixture: str, where: str, key: str) -> None:
    schema = json.loads((SPEC_V2 / "schema.json").read_text(encoding="utf-8"))
    dependency = schema["definitions"]["Dependency"]["properties"]
    described = {
        "type": dependency["type"],
        "criticality": dependency["criticality"],
        "observability": schema["definitions"]["ServiceManifest"]["properties"]["spec"][
            "properties"
        ]["observability"],
    }[key]["description"]
    assert f"Schema: {where}: {key!r} is not allowed here. {described}" in v2_schema_errors(
        _invalid(fixture)
    )


def test_a_key_a_template_may_not_declare_says_who_sets_it() -> None:
    """n118: a template may not declare service.name."""
    assert v2_schema_errors(_invalid("n118")) == [
        "Schema: spec/service/name: 'name' is not allowed here. A template cannot name the "
        "service: each manifest that extends it sets its own `spec.service.name`."
    ]


def test_a_key_refused_inside_an_inline_judgment_slo_is_named() -> None:
    """n23's spec, inline in the spec's own ai-gate: the error is one of the
    reasons the item matches no allowed form."""
    manifest = yaml.safe_load(AI_GATE.read_text(encoding="utf-8"))
    judgment_slo = _invalid("n23")["spec"]
    del judgment_slo["service"]  # an inline item takes the manifest's
    manifest["spec"]["judgment_slo"] = [judgment_slo]
    (error,) = v2_schema_errors(manifest)
    assert "matches no allowed form: " in error
    key = "audit_backlog_maximum_age"
    assert f"target/{key}: {key!r} is not allowed here. Declare it in the manifest's " in error
    assert "under {}" not in error


def test_no_invalid_fixture_s_error_is_the_schema_s_own_words() -> None:
    """Over every key the spec's negative fixtures show the schema refusing."""
    refused = 0
    for path in sorted(INVALID.glob("*.yaml")):
        for document in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            for error in v2_schema_errors(document) if isinstance(document, dict) else []:
                assert "under {}" not in error and "False schema" not in error
                place, _, message = error.removeprefix("Schema: ").partition(": ")
                if "is not allowed here." in message:
                    refused += 1
                    assert message.startswith(f"{place.rsplit('/', 1)[-1]!r} ")
    assert refused >= 19


@pytest.mark.parametrize(
    ("fixture", "kinds"),
    [("n111", "group"), ("n112", "group"), ("n113", "component or resource")],
)
def test_a_reference_of_the_wrong_kind_names_the_kinds_it_may_be(fixture: str, kinds: str) -> None:
    (error,) = v2_schema_errors(_invalid(fixture))
    assert error.endswith(f"is not a reference to a {kinds}")


# --- simulate's directory (opensrm-e2rd) ---------------------------------------


def test_simulate_names_a_directory_manifest_it_leaves_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    services = tmp_path / "services"
    shutil.copytree(EXAMPLES / "services" / "slos", services / "slos")
    for source in (API, AI_GATE):
        shutil.copy(source, services / source.name)
    (services / "values.yaml").write_text("replicas: 2\n", encoding="utf-8")
    argv = ["simulate", str(services / "api.yaml"), "--manifests-dir", str(services)]
    argv += ["--runs", "10", "--seed", "1", "--format", "json"]

    _run(argv)

    captured = capsys.readouterr()
    json.loads(captured.out)
    (line,) = captured.err.splitlines()
    assert line.startswith(
        "Warning: left out of the simulation, where a missing dependency counts as never "
        f"failing: {services / 'ai-gate.yaml'}: "
    )
    assert line.endswith(REF_HINT)


def test_simulate_says_what_it_could_not_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Not a manifest: no word. YAML that does not parse though it names an
    OpenSRM format: one line. A directory that is not there: one line."""
    services = tmp_path / "services"
    services.mkdir()
    (services / "values.yaml").write_text("replicas: 2\n", encoding="utf-8")
    broken = services / "broken.yaml"
    broken.write_text("apiVersion: opensrm.nthlayer.io/v2\na: [\n", encoding="utf-8")
    (services / "nested.yaml").mkdir()

    for directory, expected in (
        (services, f"Warning: could not tell: 1 file (unreadable, .*: {broken}"),
        (tmp_path / "missing", f"Warning: --manifests-dir {tmp_path / 'missing'} is not a .*"),
    ):
        _run(["simulate", str(API), "--manifests-dir", str(directory), "--runs", "10"])
        (line,) = capsys.readouterr().err.splitlines()
        assert re.fullmatch(expected.replace("(", r"\("), line)


@pytest.mark.parametrize(
    "command", [["slo", "list"], ["alerts", "evaluate", "--path", "services"]], ids=" ".join
)
def test_a_root_that_holds_no_scanned_manifest_is_reported(
    command: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    shutil.copytree(EXAMPLES / "services", tmp_path / "services")
    (tmp_path / "elsewhere").mkdir()

    _run([*command, "--ref-root", "elsewhere"])
    assert capsys.readouterr().err == (
        "Warning: --ref-root elsewhere holds none of the manifests scanned, so it has no effect\n"
    )
    # A root that holds some of them is in use: slo list scans both of these.
    shutil.copytree(EXAMPLES / "services", tmp_path / "examples" / "services")
    _run([*command, "--ref-root", "services"])
    assert capsys.readouterr().err == ""
    # Nothing scanned: what the root holds is not the question.
    shutil.rmtree(tmp_path / "services")
    shutil.rmtree(tmp_path / "examples")
    (tmp_path / "services").mkdir()
    _run([*command, "--ref-root", "elsewhere"])
    assert capsys.readouterr().err == ""


# --- migrate-manifest --dry-run (opensrm-8w5q) ----------------------------------


@pytest.mark.parametrize("with_gum", [False, True])
def test_a_dry_run_s_stdout_is_only_the_manifest(
    with_gum: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """ai-gate-full.yaml is a published opensrm/v1 example with fields v2 has
    no place for, so converting it warns. ``gum``, where installed, prints the
    warnings itself, to its own stdout."""
    if with_gum:
        _fake_gum(tmp_path, monkeypatch, ECHO_LAST_ARGUMENT)
    else:
        monkeypatch.setattr(ux, "has_gum", lambda: False)
    source = OPENSRM / "examples" / "ai-gate-full.yaml"

    assert _run(["migrate-manifest", str(source), "--dry-run", "--allow-lossy"]) == 0

    captured = capfd.readouterr()
    assert captured.out.startswith("# OpenSRM v2 manifest (migrated from opensrm/v1)\n")
    assert yaml.safe_load(captured.out)["apiVersion"] == "opensrm.nthlayer.io/v2"
    assert "Not migrated: " in captured.err


def test_a_dry_run_on_a_v2_manifest_prints_it_unchanged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(ux, "has_gum", lambda: False)
    assert _run(["migrate-manifest", str(API), "--dry-run"]) == 0
    captured = capsys.readouterr()
    assert captured.out == API.read_text(encoding="utf-8")
    assert "no migration needed" in captured.err


def test_a_written_migration_s_messages_stay_on_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(ux, "has_gum", lambda: False)
    source = OPENSRM / "examples" / "ai-gate-full.yaml"
    output = tmp_path / "out.yaml"
    assert _run(["migrate-manifest", str(source), "-o", str(output), "--allow-lossy"]) == 0
    captured = capsys.readouterr()
    assert "Not migrated: " in captured.out
    assert captured.err == ""


def test_a_message_prints_when_stdout_has_no_descriptor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """A StringIO raises on fileno(): gum then prints to the process's stdout."""
    _fake_gum(tmp_path, monkeypatch, ECHO_LAST_ARGUMENT)
    with contextlib.redirect_stdout(io.StringIO()):
        ux.warning("careful")
    assert "careful" in capfd.readouterr().out


def test_a_prompt_s_answer_is_still_captured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """subprocess refuses ``stdout`` together with ``capture_output``."""
    _fake_gum(tmp_path, monkeypatch, "echo answer")
    assert ux.text_input("Name?") == "answer"
    assert capfd.readouterr().out == ""


# --- plan's suggested command (opensrm-nv2k) ------------------------------------


def test_the_apply_command_plan_prints_runs_when_pasted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One line at any console width, and `[team]` and `:smile:` are a path,
    not markup."""
    root = tmp_path / "[team]" / ":smile:" / ("long-directory-name-" * 5)
    manifest = root / "svc.yaml"
    plan = PlanResult(
        service_name="svc",
        service_yaml=manifest,
        resources={"slos": [{"name": "availability", "objective": 99.9}]},
    )

    print_plan_summary(plan, ref_root=str(root))

    (hint,) = [
        line for line in capsys.readouterr().out.splitlines() if line.startswith("  nthlayer apply")
    ]
    args = build_parser().parse_args(shlex.split(hint)[1:])
    assert (args.command, args.service_yaml, args.ref_root) == ("apply", str(manifest), str(root))
