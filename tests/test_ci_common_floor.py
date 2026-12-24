"""generate's CI tests the nthlayer-common floor tag; the canary tests main.

What core's verbatim tests/test_common_floor_tag.py does not cover, because
this repo's CI differs from core's (opensrm-nzs2.6). Decisions: nthlayer
docs/superpowers/decisions/dependency-pinning-and-release-cadence.md and
canary-alerting-and-floor-script.md.

- Every job that installs the package runs against the floor tag, not only
  core's two (test, lint): security audits it, self-check runs `nthlayer apply`.
- Sources stay on. This repo used to set UV_NO_SOURCES and take common from
  PyPI; with it, the checked-out tag would be ignored and the lock's version
  installed instead.
- The canary keeps sources on too, and runs mypy, promtool and the opensrm
  sibling as the required test job does.
"""

from __future__ import annotations

import ast
import shlex
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
CANARY = ROOT / ".github" / "workflows" / "common-main-canary.yml"
FLOOR_GUARD = "tests/test_dependency_declarations.py::test_declared_floor_is_the_version_under_test"
COMMON = "rsionnach/nthlayer-common"

# Jobs core's test does not check; test and lint are checked there.
EXTRA_JOBS = ("security", "self-check")


def _workflow(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _runs(step: dict) -> str:
    return step.get("run", "")


def _no_sources_anywhere(workflow: dict) -> list[str]:
    """Every place a workflow could turn uv sources off."""
    hits = [f"workflow env {k}" for k in workflow.get("env", {}) if k == "UV_NO_SOURCES"]
    for name, job in workflow["jobs"].items():
        hits += [f"{name} env {k}" for k in job.get("env", {}) if k == "UV_NO_SOURCES"]
        for step in job["steps"]:
            if "UV_NO_SOURCES" in step.get("env", {}):
                hits.append(f"{name} step env")
            if "--no-sources" in _runs(step) or "UV_NO_SOURCES" in _runs(step):
                hits.append(f"{name} run: {_runs(step).strip()[:60]}")
    return hits


@pytest.mark.parametrize("job_name", EXTRA_JOBS)
def test_every_installing_job_checks_out_common_at_the_floor_tag(job_name: str) -> None:
    steps = _workflow(CI)["jobs"][job_name]["steps"]
    floor = next(i for i, s in enumerate(steps) if s.get("id") == "floor")
    (checkout,) = [i for i, s in enumerate(steps) if s.get("with", {}).get("repository") == COMMON]
    sync = next(i for i, s in enumerate(steps) if "uv sync" in _runs(s))
    assert 'ref="$(python3 scripts/common_floor_tag.py' in _runs(steps[floor])
    assert steps[checkout]["with"]["ref"] == "${{ steps.floor.outputs.ref }}"
    assert floor < checkout < sync


@pytest.mark.parametrize("job_name", ("test", "lint", "security", "self-check"))
def test_the_tag_lands_where_the_uv_source_points_before_the_sync(job_name: str) -> None:
    steps = _workflow(CI)["jobs"][job_name]["steps"]
    (checkout,) = [i for i, s in enumerate(steps) if s.get("with", {}).get("repository") == COMMON]
    path = steps[checkout]["with"]["path"]
    place = next(i for i, s in enumerate(steps) if f"mv {path} ../nthlayer-common" in _runs(s))
    sync = next(i for i, s in enumerate(steps) if "uv sync" in _runs(s))
    assert checkout < place < sync


def test_ci_keeps_uv_sources_on() -> None:
    assert _no_sources_anywhere(_workflow(CI)) == []


def test_the_canary_keeps_sources_on_and_checks_what_ci_checks() -> None:
    canary = _workflow(CANARY)
    assert _no_sources_anywhere(canary) == []
    (job,) = canary["jobs"].values()
    runs = [_runs(s) for s in job["steps"]]
    place = next(i for i, r in enumerate(runs) if "mv nthlayer-common ../nthlayer-common" in r)
    assert "mv opensrm-spec ../opensrm" in runs[place]
    sync = next(i for i, r in enumerate(runs) if "uv sync" in r)
    assert place < sync  # [tool.uv.sources] must resolve when uv syncs
    assert any("mypy src/" in r for r in runs)
    assert any("install_promtool.py" in r for r in runs)


def test_the_canary_runs_the_whole_suite_but_the_floor_guard() -> None:
    """The canary says "the suite passes on common main": it must run all of it.

    The same selection as ci.yml's test job (tests/, integration excluded),
    less the one guard that fails by design against main.
    """
    (job,) = _workflow(CANARY)["jobs"].values()
    (run,) = [_runs(s) for s in job["steps"] if "pytest" in _runs(s)]
    argv = shlex.split(run)
    args = argv[argv.index("pytest") + 1 :]
    targets = [a for a in args if not a.startswith("-")]
    options = [a for a in args if a.startswith("-")]
    assert targets == ["tests/", FLOOR_GUARD]
    assert args[args.index(FLOOR_GUARD) - 1] == "--deselect"
    assert sorted(options) == ["--deselect", "--ignore=tests/integration/", "--tb=short"]


def test_the_floor_guard_still_exists_under_the_id_the_canary_deselects() -> None:
    """A rename would make the canary's --deselect a silent no-op and the canary red."""
    path, name = FLOOR_GUARD.split("::")
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    assert name in {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}


# Every job in every workflow but the canary (which tests main) that syncs:
# a sync with sources on and no ../nthlayer-common fails (opensrm-c466 found
# deployment-gate.yml doing exactly that).
_SYNCING_JOBS = sorted(
    (path.name, name)
    for path in (ROOT / ".github" / "workflows").glob("*.yml")
    if path != CANARY
    for name, job in _workflow(path)["jobs"].items()
    if any("uv sync" in _runs(s) for s in job.get("steps", []))
)
# ci.yml's test, lint, security and self-check, and deployment-gate.yml's gate.
assert len(_SYNCING_JOBS) >= 5, _SYNCING_JOBS
assert ("deployment-gate.yml", "gate") in _SYNCING_JOBS, _SYNCING_JOBS


@pytest.mark.parametrize(("workflow", "job_name"), _SYNCING_JOBS)
def test_every_syncing_job_in_every_workflow_has_common_at_the_floor(
    workflow: str, job_name: str
) -> None:
    steps = _workflow(ROOT / ".github" / "workflows" / workflow)["jobs"][job_name]["steps"]
    floor = next(i for i, s in enumerate(steps) if s.get("id") == "floor")
    (checkout,) = [i for i, s in enumerate(steps) if s.get("with", {}).get("repository") == COMMON]
    path = steps[checkout]["with"]["path"]
    place = next(i for i, s in enumerate(steps) if f"mv {path} ../nthlayer-common" in _runs(s))
    sync = next(i for i, s in enumerate(steps) if "uv sync" in _runs(s))
    assert 'ref="$(python3 scripts/common_floor_tag.py' in _runs(steps[floor])
    assert steps[checkout]["with"]["ref"] == "${{ steps.floor.outputs.ref }}"
    assert floor < checkout < place < sync
