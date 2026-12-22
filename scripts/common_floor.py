"""Print the nthlayer-common floor this package declares (opensrm-nzs2.6).

CI's required jobs install exactly this version, so they test the
nthlayer-common the published range admits at its lowest, not whatever the
lock or PyPI happens to resolve. Decision:
nthlayer/docs/superpowers/decisions/dependency-pinning-and-release-cadence.md.

Exits 1, with the reason on stderr, unless project.dependencies names
nthlayer-common exactly once with exactly one ``>=`` bound.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
NAME = "nthlayer-common"


def declared_floor(pyproject: Path | None = None) -> str:
    pyproject = pyproject or PYPROJECT
    deps = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["dependencies"]
    reqs = [r for r in map(Requirement, deps) if canonicalize_name(r.name) == NAME]
    if len(reqs) != 1:
        raise ValueError(f"{pyproject} declares {NAME} {len(reqs)} times, not once")
    floors = [s.version for s in reqs[0].specifier if s.operator == ">="]
    if len(floors) != 1:
        raise ValueError(f"'{reqs[0]}' has {len(floors)} '>=' bounds, not one")
    return floors[0]


def main() -> int:
    try:
        print(declared_floor())
    except (KeyError, ValueError) as exc:
        print(f"common_floor: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
