"""CI tests the nthlayer-common floor; a canary tests common main (opensrm-nzs2.6).

Decision: nthlayer/docs/superpowers/decisions/dependency-pinning-and-release-cadence.md.
Rules 1 and 2: the required jobs install the version pyproject declares as its
floor, and a non-required, scheduled canary runs the suite against common's
main. test_declared_floor_is_the_version_under_test enforces rule 1 only once
CI runs; these tests catch a workflow edit that stops pinning before it merges.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
CANARY = ROOT / ".github" / "workflows" / "common-canary.yml"
SCRIPT = ROOT / "scripts" / "common_floor.py"
FLOOR_GUARD = "tests/test_dependency_declarations.py::test_declared_floor_is_the_version_under_test"

# The jobs that run the package against nthlayer-common: test runs the suite,
# self-check runs `nthlayer apply`. lint and security install it but never
# import it at runtime.
PINNED_JOBS = ("test", "self-check")


def _load_script():
    spec = importlib.util.spec_from_file_location("common_floor", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _steps(workflow: Path, job: str) -> list[dict]:
    return yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"][job]["steps"]


def _runs(step: dict) -> str:
    return step.get("run", "")


def _triggers(workflow: Path) -> dict:
    data = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    # PyYAML (YAML 1.1) reads the bare key `on` as the boolean True.
    return data.get("on", data.get(True))


def test_the_script_prints_the_floor_pyproject_declares(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        '[project]\ndependencies = ["PyYAML>=6", "nthlayer_common>=6.3.0,<7.0.0"]\n',
        encoding="utf-8",
    )
    assert _load_script().declared_floor(pyproject) == "6.3.0"


@pytest.mark.parametrize(
    "deps",
    [
        '["PyYAML>=6"]',
        '["nthlayer-common>=6.3.0,<7", "nthlayer-common>=6.4.0,<7"]',
        '["nthlayer-common<7.0.0"]',
        '["nthlayer-common>=6.3.0,>=6.4.0,<7"]',
    ],
)
def test_the_script_refuses_a_declaration_with_no_single_floor(tmp_path: Path, deps: str) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(f"[project]\ndependencies = {deps}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        _load_script().declared_floor(pyproject)


def test_the_script_reads_this_repos_pyproject() -> None:
    import tomllib

    from packaging.requirements import Requirement

    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    (req,) = [Requirement(d) for d in deps if Requirement(d).name == "nthlayer-common"]
    (floor,) = [s.version for s in req.specifier if s.operator == ">="]
    assert _load_script().declared_floor() == floor


@pytest.mark.parametrize("job", PINNED_JOBS)
def test_required_jobs_install_the_floor_before_anything_runs(job: str) -> None:
    steps = _steps(CI, job)
    sync = next(i for i, s in enumerate(steps) if "uv sync" in _runs(s))
    pin = next(i for i, s in enumerate(steps) if "scripts/common_floor.py" in _runs(s))
    assert 'uv pip install "nthlayer-common==${floor}"' in _runs(steps[pin])
    assert 'echo "UV_NO_SYNC=1" >> "$GITHUB_ENV"' in _runs(steps[pin])
    # After the sync (which would install the lock's version) and before the
    # first step that runs anything else under uv.
    assert sync < pin
    assert all("uv run" not in _runs(s) for s in steps[sync + 1 : pin])


def test_the_canary_tests_common_main_and_is_not_a_pr_check() -> None:
    triggers = _triggers(CANARY)
    assert set(triggers) == {"schedule", "workflow_dispatch"}
    steps = _steps(CANARY, "canary")
    (common,) = [
        s for s in steps if s.get("with", {}).get("repository") == "rsionnach/nthlayer-common"
    ]
    assert "ref" not in common["with"]  # the default branch, main
    assert any("../nthlayer-common" in _runs(s) for s in steps)
    workflow = yaml.safe_load(CANARY.read_text(encoding="utf-8"))
    env = {**workflow.get("env", {}), **workflow["jobs"]["canary"].get("env", {})}
    assert "UV_NO_SOURCES" not in env  # sources on: the sibling at main
    pytest_runs = [_runs(s) for s in steps if "pytest" in _runs(s)]
    assert len(pytest_runs) == 1
    assert f"--deselect {FLOOR_GUARD}" in pytest_runs[0]
    assert pytest_runs[0].count("--deselect") == 1


def test_the_floor_guard_still_exists_under_the_id_the_canary_deselects() -> None:
    """A rename would make the canary's --deselect a silent no-op and the canary red."""
    import ast

    path, name = FLOOR_GUARD.split("::")
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    assert name in {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
