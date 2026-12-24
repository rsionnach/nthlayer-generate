"""An opensrm.nthlayer.io/v2 dependency in the dashboard builder (opensrm-ip9r, opensrm-fyo4.2).

opensrm/spec/v2/AUTHORING.md 7.5, "Dependencies lose `critical` and `type`":
"the entity ref kind carries it". nthlayer-common loads a v2 dependency with no
type as ``api``, so the builder reads the kind from the ``service`` ref: a
``resource:`` dependency (a database, cache or queue) is not an API and gets no
service panels. v2 has no key naming its technology, so it gets no technology
panels either, and is reported as skipped. The input is the spec's committed
migration example, found through the corpus's V2_EXAMPLES like every other
spec file these tests read. A typed v2 dependency never reaches the builder:
nthlayer-common refuses it at load, which is pinned here too (opensrm-8jm7).
"""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any

import pytest
import structlog
import yaml
from nthlayer_common.manifest import ManifestLoadError, load_manifest

from nthlayer_generate.dashboards.manifest_builder import ManifestDashboardBuilder

from ._corpus import V2_EXAMPLES

API_FULL_V2 = V2_EXAMPLES / "migration" / "api-full-v2.yaml"


def _dependencies_and_skips(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        manifest = load_manifest(path)
    builder = ManifestDashboardBuilder(manifest=manifest)
    with structlog.testing.capture_logs() as logs:
        resources = builder._manifest_to_resources(builder._manifest_to_context())
    spec = next(r.spec for r in resources if r.kind == "Dependencies")
    return spec, [e for e in logs if e["event"] == "dashboard_dependency_skipped"]


def test_the_example_has_both_ref_kinds_and_no_type() -> None:
    """What the tests below rely on, read from the example itself."""
    assert API_FULL_V2.is_file(), "the spec's migration example moved: this must not skip"
    deps = yaml.safe_load(API_FULL_V2.read_text())["spec"]["dependencies"]
    assert {d["service"] for d in deps} >= {
        "resource:default/postgresql",
        "resource:default/redis",
        "component:default/user-service",
        "component:external/stripe-api",
    }
    assert not any("type" in d for d in deps)


def test_resource_dependencies_are_not_apis() -> None:
    """postgresql and redis are resources: skipped, not listed as services.
    The two component refs, internal and external, stay services."""
    spec, skipped = _dependencies_and_skips(API_FULL_V2)

    assert [d["name"] for d in spec["services"]] == ["user-service", "stripe-api"]
    assert spec["databases"] == spec["caches"] == spec["queues"] == []
    assert {(e["dependency"], e["reason"], e["service_ref"]) for e in skipped} == {
        ("postgresql", "resource_not_an_api", "resource:default/postgresql"),
        ("redis", "resource_not_an_api", "resource:default/redis"),
    }
    assert all(e["hint"] for e in skipped)


def test_a_typed_v2_dependency_is_refused_at_load(tmp_path: Path) -> None:
    """v2 has no dependency ``type`` key (spec/v2 AUTHORING 7.5: the entity ref
    kind carries it). nthlayer-common refuses it since 6.5.1 (opensrm-fyo4.3),
    so generate never sees a typed v2 dependency and the deprecation-period
    branch that honoured one is gone (opensrm-8jm7)."""
    data = yaml.safe_load(API_FULL_V2.read_text())
    (postgres,) = [
        d for d in data["spec"]["dependencies"] if d["service"] == "resource:default/postgresql"
    ]
    untyped = tmp_path / "api-full-v2.yaml"
    untyped.write_text(yaml.safe_dump(data))
    postgres["type"] = "database"
    typed = tmp_path / "api-full-v2-typed.yaml"
    typed.write_text(yaml.safe_dump(data))

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        load_manifest(untyped)  # the control: only the key differs
        with pytest.raises(ManifestLoadError, match="postgresql") as refused:
            load_manifest(typed)
    assert not refused.value.backstop
