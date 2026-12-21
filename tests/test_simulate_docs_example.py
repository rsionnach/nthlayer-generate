"""The example manifest on docs-site/commands/simulate.md simulates as the page says (opensrm-lvli).

The fixture is the page itself, so the docs cannot drift from what the
loader and simulate accept.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from nthlayer_common.manifest import ManifestLoadError, load_manifest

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


def test_the_docs_example_dependencies_are_not_critical_as_the_table_says(example):
    # OpenSRM v2 has no criticality key (spec/v2/AUTHORING.md 4.7) and
    # nthlayer-common refuses one since 6.1.0 (opensrm-ely6), so the example
    # declares fallbacks, and the table says every v2 dependency simulates as
    # non-critical.
    assert [(d.criticality, d.fallback.kind) for d in example.dependencies] == [
        (None, "fail_closed"),
        (None, "graceful_degradation"),
    ]
    deps = {d.to_service: d.critical for d in build_dependency_models([example])}
    assert deps == {"payment-api": False, "cache-redis": False}


def _table_row(field: str) -> list[str]:
    """The cells of the Manifest Requirements table row named *field*."""
    rows = [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in PAGE.read_text(encoding="utf-8").splitlines()
        if line.startswith(f"| {field} |")
    ]
    assert len(rows) == 1, f"{PAGE} must have exactly one {field!r} table row"
    return rows[0]


def test_the_criticality_row_names_no_criticality_source():
    # The row the example and the tests above stand behind: v2 has no
    # criticality key, so the row must not offer one as a source, and its
    # default is the only value v2 dependencies get.
    field, source, fallback = _table_row("Criticality")
    assert "criticality`" not in source
    assert "refused" in source and "fallback" in source
    assert fallback.startswith("Not critical")


def test_the_docs_example_refuses_a_criticality_key(tmp_path: Path):
    # What the table says happens to a manifest that still sets one.
    yaml_text = _example_yaml().replace(
        "      fallback:\n        type: fail_closed\n",
        "      criticality: critical\n      fallback:\n        type: fail_closed\n",
        1,
    )
    assert "criticality: critical" in yaml_text
    path = tmp_path / "checkout-api.yaml"
    path.write_text(yaml_text, encoding="utf-8")
    with pytest.raises(ManifestLoadError, match="no 'criticality' key") as refused:
        load_manifest(str(path))
    assert not refused.value.backstop
