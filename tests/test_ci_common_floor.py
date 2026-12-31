"""generate's CI tests the nthlayer-common floor tag; the canary tests main.

What core's verbatim tests/test_common_floor_tag.py does not cover, because
this repo's CI differs from core's (opensrm-nzs2.6). Decisions: nthlayer
docs/superpowers/decisions/dependency-pinning-and-release-cadence.md and
canary-alerting-and-floor-script.md.

- Every job in every workflow that syncs runs against the floor tag, not only
  core's two (test, lint): security audits it, self-check runs `nthlayer apply`,
  deployment-gate.yml's gate runs it too (opensrm-c466), and docs.yml's build
  only needs it to sync (opensrm-hzlj). The canary is the one exception: it
  tests common main by design.
- Sources stay on. This repo used to set UV_NO_SOURCES and take common from
  PyPI; with it, the checked-out tag would be ignored and the lock's version
  installed instead.
- The canary is ci.yml's test job with common at main (opensrm-f02ju). What else
  may differ: no floor step, no ruff step (common cannot change either), no uv
  cache settings, no fail-fast, no -v or -x, the floor guard deselected.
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


def test_ci_keeps_uv_sources_on() -> None:
    assert _no_sources_anywhere(_workflow(CI)) == []


# The canary is CI's test job with common at main, less what the docstring lists: a
# -k, an env, a shell or a continue-on-error that CI does not have would leave
# it green on less than the suite [opensrm-f02ju].


def _canary_and_ci_jobs() -> tuple[dict, dict]:
    (canary,) = _workflow(CANARY)["jobs"].values()
    return canary, _workflow(CI)["jobs"]["test"]


def _argv(step: dict) -> list[str]:
    """A step's one command, as bash reads it: a backslash joins two lines."""
    return shlex.split(_runs(step).replace("\\\n", " "))


def _unnamed(step: dict) -> dict:
    return {key: value for key, value in step.items() if key != "name"}


def test_the_canary_runs_daily_or_by_hand_and_never_gates_a_pr() -> None:
    canary, ci = _workflow(CANARY), _workflow(CI)
    assert canary[True] == {"schedule": [{"cron": "17 6 * * *"}], "workflow_dispatch": None}
    assert canary["permissions"] == ci["permissions"] == {"contents": "read"}
    # What either sets for all its jobs (env, defaults) the other must set too.
    assert canary.keys() == ci.keys() == {"name", True, "permissions", "jobs"}


def test_the_canary_is_set_up_as_ci_is_with_common_at_main() -> None:
    canary, ci = _canary_and_ci_jobs()
    # Both Pythons report, where CI stops at the first to fail.
    assert canary == ci | {
        "strategy": ci["strategy"] | {"fail-fast": False},
        "steps": canary["steps"],
    }
    expected = []
    for step in ci["steps"][:-1]:
        if step.get("id") == "floor" or _runs(step) == "uv run ruff check src/ tests/":
            continue
        if step.get("with", {}).get("repository") == COMMON:
            # The one difference that matters: main, not the floor's tag.
            step = step | {"with": step["with"] | {"ref": "main"}}
        if step.get("uses", "").startswith("astral-sh/setup-uv"):
            # Without CI's cache settings, which only save time.
            step = {key: value for key, value in step.items() if key != "with"}
        expected.append(_unnamed(step))
    # Less the floor, ruff, and the suite, which the next test compares.
    assert len(expected) == len(ci["steps"]) - 3
    assert [_unnamed(step) for step in canary["steps"][:-1]] == expected


def test_the_canary_runs_the_whole_suite_but_the_floor_guard() -> None:
    """The canary says "the suite passes on common main": it must run all of it.

    CI's own selection, less the one guard that fails by design against main.
    """
    canary, ci = _canary_and_ci_jobs()
    suite, ci_suite = canary["steps"][-1], ci["steps"][-1]
    assert suite.keys() == ci_suite.keys() == {"name", "run"}
    # -v and -x change what a run prints and where it stops, not what it covers.
    covered = [arg for arg in _argv(ci_suite) if arg not in {"-v", "-x"}]
    assert covered == ["uv", "run", "pytest", "tests/", "--ignore=tests/integration/", "--tb=short"]
    assert _argv(suite) == [*covered, "--deselect", FLOOR_GUARD]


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
# A job that stops syncing would leave the list silently: pin the known ones.
_KNOWN_SYNCING_JOBS = {
    ("ci.yml", "test"),
    ("ci.yml", "lint"),
    ("ci.yml", "security"),
    ("ci.yml", "self-check"),
    ("deployment-gate.yml", "gate"),
    ("docs.yml", "build"),
}
assert len(_SYNCING_JOBS) >= 5, _SYNCING_JOBS
assert _KNOWN_SYNCING_JOBS <= set(_SYNCING_JOBS), _SYNCING_JOBS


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
