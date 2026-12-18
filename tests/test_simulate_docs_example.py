"""The example manifest on docs-site/commands/simulate.md simulates as the page says (opensrm-lvli).

The fixture is the page itself, so the docs cannot drift from what the
loader and simulate accept.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from nthlayer_common.manifest import load_manifest

from nthlayer_generate.simulate.graph import build_dependency_models, build_failure_models

PAGE = Path(__file__).resolve().parents[1] / "docs-site" / "commands" / "simulate.md"
HEADING = "### Example Manifest"


def _example_yaml() -> str:
    text = PAGE.read_text(encoding="utf-8")
    assert text.count(HEADING) == 1, f"{PAGE} must have exactly one {HEADING!r} section"
    block = text.split(HEADING, 1)[1].split("```yaml\n", 1)[1]
    return block.split("```", 1)[0]


@pytest.fixture
def example(tmp_path: Path):
    path = tmp_path / "checkout-api.yaml"
    path.write_text(_example_yaml(), encoding="utf-8")
    return load_manifest(str(path))


def test_the_docs_example_is_a_v2_manifest():
    assert "apiVersion: opensrm.nthlayer.io/v2" in _example_yaml()


def test_the_docs_example_simulates_its_availability_target(example):
    models = build_failure_models([example])
    assert [m.name for m in models] == ["checkout-api"]
    assert models[0].availability_target == pytest.approx(0.999)


def test_the_docs_example_criticality_maps_as_the_table_says(example):
    # An invalid criticality also maps to not critical (with a warning), so
    # check the parsed values too, not only the flag a typo would share.
    assert [d.criticality.value if d.criticality else None for d in example.dependencies] == [
        "critical",
        "low",
    ]
    deps = {d.to_service: d.critical for d in build_dependency_models([example])}
    assert deps == {"payment-api": True, "cache-redis": False}
