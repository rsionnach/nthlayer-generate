"""validate checks a v2 file against the opensrm spec's own schema (opensrm-t1hm).

The fixtures are the spec's: spec/v2/examples must validate and every file
under spec/v2/tests/invalid must be refused, which is what the spec's
validate.sh asserts for the schema itself. CI checks opensrm out beside this
repo; the corpus path fails loudly, never skips, when it is missing.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from golden._corpus import OPENSRM

import nthlayer_generate.specs.validator as validator
from nthlayer_generate.specs.validator import validate_service_file

SPEC_V2 = OPENSRM / "spec" / "v2"
BUNDLED = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "nthlayer_generate"
    / "schemas"
    / "opensrm-v2.schema.json"
)


def _first_document(path: Path) -> object:
    return next(yaml.safe_load_all(path.read_text(encoding="utf-8")), None)


def _is_service_manifest(path: Path) -> bool:
    doc = _first_document(path)
    return isinstance(doc, dict) and doc.get("kind") == "ServiceManifest"


# validate takes a service manifest; the spec's examples also hold templates,
# JudgmentSLO documents and the OpenSLO documents a manifest $refs.
EXAMPLES = sorted(
    p.relative_to(SPEC_V2).as_posix()
    for p in (SPEC_V2 / "examples").rglob("*.yaml")
    if _is_service_manifest(p)
)
INVALID = sorted(
    p.relative_to(SPEC_V2).as_posix() for p in (SPEC_V2 / "tests" / "invalid").rglob("*.yaml")
)
assert len(EXAMPLES) >= 10, EXAMPLES
assert len(INVALID) >= 100, INVALID

# Refused only by the schema: common loads each of these (measured before
# this change, when validate passed all three).
SCHEMA_ONLY = (
    "tests/invalid/n8-bare-int-throughput.yaml",
    "tests/invalid/n9-bad-metadata-name.yaml",
    "tests/invalid/n110-inline-slo-missing-apiversion.yaml",
)


def test_the_bundled_schema_is_the_spec_s() -> None:
    assert BUNDLED.read_bytes() == (SPEC_V2 / "schema.json").read_bytes()


def _subschemas(node: object) -> list[dict]:
    """Every object in the schema, itself first."""
    if isinstance(node, list):
        return [found for item in node for found in _subschemas(item)]
    if not isinstance(node, dict):
        return []
    return [node, *(found for value in node.values() for found in _subschemas(value))]


def test_the_schema_says_why_it_refuses_a_key() -> None:
    """validate prints the description. A property set to ``false`` has none, and
    jsonschema leaves its key out of the error's path (opensrm-6ic1l)."""
    subschemas = _subschemas(json.loads(BUNDLED.read_text(encoding="utf-8")))
    properties = [p for s in subschemas if isinstance(p := s.get("properties"), dict)]
    assert [key for p in properties for key, value in p.items() if value is False] == []
    refused = [s for s in subschemas if s.get("not") == {}]
    assert len(refused) >= 17  # as many as opensrm@3df2687 refuses
    assert [s for s in refused if not s.get("description", "").strip()] == []


@pytest.mark.parametrize("name", EXAMPLES)
def test_the_schema_stage_accepts_every_spec_example_manifest(name: str) -> None:
    """Only the schema stage: two examples need a template the load resolves."""
    doc = _first_document(SPEC_V2 / name)
    assert isinstance(doc, dict)
    assert validator.v2_schema_errors(doc) == []


@pytest.mark.parametrize("name", INVALID)
def test_every_spec_invalid_fixture_is_refused(name: str) -> None:
    assert not validate_service_file(SPEC_V2 / name, validate_filename=False).valid


@pytest.mark.parametrize("name", SCHEMA_ONLY)
def test_the_schema_refuses_before_common_loads(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    reached: list[object] = []
    monkeypatch.setattr(validator, "load_manifest", lambda *a, **k: reached.append(a))
    result = validate_service_file(SPEC_V2 / name, validate_filename=False)
    assert not result.valid
    assert reached == []
    assert result.errors == validator.v2_schema_errors(_first_document(SPEC_V2 / name))
    assert result.errors


def test_schema_errors_come_in_document_order() -> None:
    """List indexes sort as numbers: contract 10 comes after contract 9."""
    doc = _first_document(SPEC_V2 / "tests" / "invalid" / "n8-bare-int-throughput.yaml")
    assert isinstance(doc, dict)
    (bad,) = doc["spec"]["contracts"]
    doc["spec"]["contracts"] = [bad] * 11

    errors = validator.v2_schema_errors(doc)

    expected = [
        validator.v2_schema_errors({**doc, "spec": {**doc["spec"], "contracts": [bad]}})[0].replace(
            "contracts/0/", f"contracts/{i}/"
        )
        for i in range(11)
    ]
    assert errors == expected


def test_a_value_that_matches_no_allowed_form_names_each_reason() -> None:
    """n110: an inline SLO with no apiVersion fails both SLO forms; the error
    names each form's reason, not just the whole value."""
    import jsonschema

    doc = _first_document(SPEC_V2 / "tests" / "invalid" / "n110-inline-slo-missing-apiversion.yaml")
    (raw,) = validator._v2_schema_validator().iter_errors(doc)
    assert raw.context
    (error,) = validator.v2_schema_errors(doc)  # type: ignore[arg-type]

    reasons = {c.message for c in raw.context}
    assert all(reason in error for reason in reasons)
    assert jsonschema.exceptions.best_match(raw.context).message in error
    assert str(raw.instance) not in error


def test_an_entry_s_error_comes_before_its_key_s() -> None:
    """n36: the threshold entry may not carry ``service`` (opensrm-l33e), which
    the schema refuses on the entry (additionalProperties) and on the key
    (``not: {}``). jsonschema yields the key's error first; document order
    puts the entry first."""
    doc = _first_document(SPEC_V2 / "tests" / "invalid" / "n36-threshold-service.yaml")
    assert isinstance(doc, dict)

    assert validator.v2_schema_errors(doc) == [
        "Schema: spec/judgment_threshold/0: Additional properties are not allowed "
        "('service' was unexpected)",
        "Schema: spec/judgment_threshold/0/service: 'service' is not allowed here. A judgment "
        "threshold always applies to the manifest's own service, so it does not name one.",
    ]


def test_a_branch_reason_names_where_inside_the_value_it_fails() -> None:
    """n6: a create_case breach action whose priority is not P0-P3. The value
    matches no breach-action form, and the create_case form's reason says
    which key inside it is wrong."""
    doc = _first_document(SPEC_V2 / "tests" / "invalid" / "n6-bad-priority.yaml")
    assert isinstance(doc, dict)

    assert validator.v2_schema_errors(doc) == [
        "Schema: spec/breach_actions/0: matches no allowed form: "
        "'action_request' is a required property; 'notify' is a required property; "
        "'reduce_autonomy' is a required property; "
        "create_case/priority: 'URGENT' is not one of ['P0', 'P1', 'P2', 'P3']",
    ]
