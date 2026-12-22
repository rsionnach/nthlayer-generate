"""validate/plan/apply on a v2 manifest: the load root, and what they report.

opensrm-3wy8: the spec's own example services/ai-gate.yaml $refs
``../judgment-slos/03-audit-sampling.yaml``, outside its directory. AUTHORING
4.3 lets a $ref reach only inside the load root, which defaults to the
manifest's directory; ``--ref-root`` names a wider one.

opensrm-6sz0: plan's dashboard panel count is the dashboard generate writes;
apply's error list is headed as errors; apply --force has no effect and says so.
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
from typing import Any

import pytest
from golden._corpus import V2_EXAMPLES

from nthlayer_generate.cli import apply as apply_module
from nthlayer_generate.cli.apply import ERRORS_HEADING, apply_command
from nthlayer_generate.cli.plan import plan_command
from nthlayer_generate.demo import build_parser, main
from nthlayer_generate.orchestration.handlers import _visual_panel_count
from nthlayer_generate.orchestrator import ServiceOrchestrator
from nthlayer_generate.specs.validator import validate_service_file

AI_GATE = V2_EXAMPLES / "services" / "ai-gate.yaml"
API = V2_EXAMPLES / "services" / "api.yaml"


@pytest.fixture(autouse=True)
def _spec_examples() -> None:
    # The sibling opensrm checkout (CI places it beside the repo): a missing
    # one is a red test, never a skip.
    assert AI_GATE.is_file() and API.is_file()
    # The case under test: the $ref leaves the manifest's directory.
    assert "../judgment-slos/" in AI_GATE.read_text(encoding="utf-8")


def _quiet(fn: Any, *args: Any, **kwargs: Any) -> Any:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*args, **kwargs)


# --- opensrm-3wy8: the load root ------------------------------------------


def test_validate_refuses_the_ref_by_default_and_loads_it_under_the_examples_root() -> None:
    # The spec example's file name is not its service name (refund-approver),
    # a separate check: off here, so only the load is under test.
    default = validate_service_file(AI_GATE, validate_filename=False)
    rooted = validate_service_file(AI_GATE, validate_filename=False, ref_root=V2_EXAMPLES)

    assert default.valid is False
    assert rooted.valid is True and rooted.errors == []
    assert rooted.service == "refund-approver"


def test_plan_and_apply_load_the_ref_only_under_the_examples_root(tmp_path: Path) -> None:
    default = ServiceOrchestrator(AI_GATE).plan()
    rooted = ServiceOrchestrator(AI_GATE, ref_root=V2_EXAMPLES).plan()
    assert default.success is False
    assert rooted.success is True and rooted.service_name == "refund-approver"

    assert _quiet(plan_command, str(AI_GATE)) == 1
    assert _quiet(plan_command, str(AI_GATE), ref_root=str(V2_EXAMPLES)) == 0
    assert _quiet(apply_command, str(AI_GATE), output_dir=str(tmp_path / "a")) == 1
    assert (
        _quiet(
            apply_command, str(AI_GATE), output_dir=str(tmp_path / "b"), ref_root=str(V2_EXAMPLES)
        )
        == 0
    )


def test_a_ref_root_that_does_not_hold_the_manifest_is_an_error_not_a_crash(
    tmp_path: Path,
) -> None:
    # common: the root must contain the manifest, else ValueError.
    result = validate_service_file(AI_GATE, validate_filename=False, ref_root=tmp_path)
    assert result.valid is False and len(result.errors) == 1

    plan = ServiceOrchestrator(AI_GATE, ref_root=tmp_path).plan()
    assert plan.success is False and len(plan.errors) == 1
    assert (
        _quiet(apply_command, str(AI_GATE), output_dir=str(tmp_path / "o"), ref_root=str(tmp_path))
        == 1
    )


@pytest.mark.parametrize("command", ["validate", "plan", "apply"])
def test_the_cli_passes_ref_root_through(command: str, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def record(*args: Any, **kwargs: Any) -> int:
        seen.update(kwargs)
        return 0

    target = {
        "validate": ("nthlayer_generate.cli.validate", "validate_command"),
        "plan": ("nthlayer_generate.cli.plan", "plan_command"),
        "apply": ("nthlayer_generate.cli.apply", "apply_command"),
    }[command]
    monkeypatch.setattr(f"{target[0]}.{target[1]}", record)

    with pytest.raises(SystemExit) as exit_info:
        main([command, str(AI_GATE), "--ref-root", str(V2_EXAMPLES)])

    assert exit_info.value.code == 0
    assert seen["ref_root"] == str(V2_EXAMPLES)


# --- opensrm-6sz0: what plan and apply report -------------------------------


def test_plan_counts_the_panels_of_the_dashboard_apply_writes(tmp_path: Path) -> None:
    planned = ServiceOrchestrator(API).plan().resources["dashboard"]
    assert _quiet(apply_command, str(API), output_dir=str(tmp_path), only=["dashboard"]) == 0

    written = json.loads((tmp_path / "dashboard.json").read_text(encoding="utf-8"))
    # Independent of the code under test: Grafana's model, rows are headings.
    top = written["dashboard"]["panels"]
    visual = [p for p in top if p["type"] != "row"]
    assert any(p["type"] == "row" for p in top) and visual  # both kinds present
    assert [d["panels"] for d in planned] == [len(visual)]


def test_a_collapsed_row_counts_the_panels_inside_it() -> None:
    # Grafana's JSON model: a collapsed row carries its panels in its own
    # "panels" list; an expanded row has an empty one and its panels follow it.
    built = {
        "dashboard": {
            "panels": [
                {"type": "row", "collapsed": False, "panels": []},
                {"type": "timeseries"},
                {"type": "row", "collapsed": True, "panels": [{"type": "stat"}, {"type": "gauge"}]},
            ]
        }
    }
    assert _visual_panel_count(built) == 3


def test_a_load_error_is_listed_under_the_errors_heading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A load error the spec defines: ai-gate.yaml's $ref leaves the default
    # load root, the manifest's directory (AUTHORING 4.3).
    printed: list[str] = []
    monkeypatch.setattr(apply_module.console, "print", lambda *a, **k: printed.extend(map(str, a)))

    assert apply_command(str(AI_GATE), output_dir=str(tmp_path / "out")) == 1

    headings = [line for line in printed if line.endswith(":[/red]") or line.endswith(":[/yellow]")]
    assert headings == [f"[red]{ERRORS_HEADING}[/red]"]


def test_apply_force_has_no_effect_and_warns(tmp_path: Path) -> None:
    with pytest.warns(FutureWarning):
        forced = _quiet(apply_command, str(API), output_dir=str(tmp_path / "f"), force=True)
    plain = _quiet(apply_command, str(API), output_dir=str(tmp_path / "p"))

    assert forced == plain == 0
    files = sorted(p.name for p in (tmp_path / "p").iterdir())
    assert sorted(p.name for p in (tmp_path / "f").iterdir()) == files


def test_apply_force_is_still_accepted_but_hidden() -> None:
    import argparse

    parser = build_parser()
    assert parser.parse_args(["apply", "x.yaml", "--force"]).force is True
    subparsers = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    apply_parser = subparsers.choices["apply"]
    (force,) = [a for a in apply_parser._actions if "--force" in a.option_strings]
    assert force.help == argparse.SUPPRESS


def test_validate_policies_load_the_manifest_under_the_same_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """--policies loads the manifest a second time; it takes the root too."""
    import shutil

    from nthlayer_generate.cli.validate import validate_command
    from nthlayer_generate.policies.engine import PolicyEngine

    # The spec's examples tree, with ai-gate.yaml named after its service so
    # the filename check passes and validate reaches the policies.
    root = tmp_path / "examples"
    shutil.copytree(V2_EXAMPLES, root)
    manifest = root / "services" / "refund-approver.yaml"
    (root / "services" / "ai-gate.yaml").rename(manifest)

    evaluated: list[tuple[str, int]] = []
    real_evaluate = PolicyEngine.evaluate

    def record(self: PolicyEngine, loaded: Any) -> Any:
        evaluated.append((loaded.name, len(loaded.slos)))
        return real_evaluate(self, loaded)

    monkeypatch.setattr(PolicyEngine, "evaluate", record)
    policies = Path(__file__).resolve().parents[1] / "examples" / "policies.yaml"
    assert policies.is_file()

    _quiet(validate_command, str(manifest), policies=str(policies), ref_root=str(root))

    rooted = ServiceOrchestrator(manifest, ref_root=root)
    rooted.plan()
    assert rooted.manifest is not None
    assert evaluated == [("refund-approver", len(rooted.manifest.slos))]


def test_apply_dry_run_plans_under_the_root() -> None:
    assert _quiet(apply_command, str(AI_GATE), dry_run=True) == 1
    assert _quiet(apply_command, str(AI_GATE), dry_run=True, ref_root=str(V2_EXAMPLES)) == 0


def test_plan_suggests_an_apply_with_the_same_load_root(monkeypatch: pytest.MonkeyPatch) -> None:
    """Running plan's hint loads the manifest plan loaded."""
    from nthlayer_generate.cli import plan as plan_module

    hints: list[list[str]] = []
    real = plan_module.apply_hint_argv

    def record(service_yaml: Any, ref_root: Any = None) -> list[str]:
        argv = real(service_yaml, ref_root)
        hints.append(argv)
        return argv

    monkeypatch.setattr(plan_module, "apply_hint_argv", record)
    assert _quiet(plan_command, str(AI_GATE), ref_root=str(V2_EXAMPLES)) == 0
    assert _quiet(plan_command, str(API)) == 0

    assert hints == [
        ["nthlayer", "apply", str(AI_GATE), "--ref-root", str(V2_EXAMPLES)],
        ["nthlayer", "apply", str(API)],
    ]
    # The suggested argv loads: apply_command with the same arguments plans.
    assert _quiet(apply_command, str(AI_GATE), dry_run=True, ref_root=hints[0][-1]) == 0


@pytest.mark.parametrize("blank", ["", "  "])
@pytest.mark.parametrize("command", ["validate", "plan", "apply"])
def test_the_cli_refuses_a_blank_ref_root(command: str, blank: str) -> None:
    """An unset variable (--ref-root "") is a usage error, not the cwd."""
    with pytest.raises(SystemExit) as exit_info, contextlib.redirect_stderr(io.StringIO()):
        build_parser().parse_args([command, str(AI_GATE), "--ref-root", blank])
    assert exit_info.value.code == 2


def test_an_empty_ref_root_is_the_default_in_validate_plan_and_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Called directly, "" means the manifest's directory in all three: from
    "/" the cwd would hold the out-of-directory $ref and load it."""
    from nthlayer_generate.cli.validate import _evaluate_policies

    monkeypatch.chdir("/")
    result = validate_service_file(AI_GATE, validate_filename=False, ref_root="")
    assert result.valid is False and result.errors and not result.warnings
    assert _quiet(plan_command, str(AI_GATE), ref_root="") == 1
    assert _quiet(apply_command, str(AI_GATE), output_dir=str(tmp_path), ref_root="") == 1

    policies = Path(__file__).resolve().parents[1] / "examples" / "policies.yaml"
    with pytest.raises(Exception, match="outside"):
        _quiet(_evaluate_policies, str(AI_GATE), str(policies), "")


def test_the_orchestrator_still_accepts_force_for_python_callers(tmp_path: Path) -> None:
    """ServiceOrchestrator is public (__all__): force= stays accepted until opensrm-h9jf."""
    orchestrator = ServiceOrchestrator(API)
    orchestrator.output_dir = tmp_path
    with contextlib.redirect_stdout(io.StringIO()):
        result = orchestrator.apply(force=True)
    assert result.success is True
