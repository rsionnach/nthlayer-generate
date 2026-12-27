"""
Service definition validation.

Supports the OpenSRM formats (apiVersion: srm/v1 and opensrm.nthlayer.io/v2)
and the legacy NthLayer format, all loaded through nthlayer-common's manifest
model. Legacy files also get resource-level checks on the loaded raw data
(opensrm-wo62.4.19).
"""

from __future__ import annotations

import copy
import json
import re
import warnings as stdlib_warnings
from dataclasses import dataclass, field
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Any

from nthlayer_common.manifest import (
    LegacyFormatWarning,
    ManifestLoadError,
)
from nthlayer_common.manifest.parser import legacy as legacy_parser
from nthlayer_common.manifest.parser.v1 import is_srm_v1_format
from nthlayer_common.manifest.parser.v2 import is_opensrm_v2_format

from nthlayer_generate.specs.contracts import (
    ContractRegistry,
    unloaded_registry_file_warnings,
    validate_dependency_expectations,
    validate_transitive_feasibility,
)
from nthlayer_generate.specs.loading import load_manifest
from nthlayer_generate.specs.models import VALID_RESOURCE_KINDS
from nthlayer_generate.specs.names import is_valid_service_name

# The variables nthlayer-common's legacy substitution knows
# (legacy.substitute_resource_specs; ${env} only with an environment), so
# anything else in a loaded resource spec is still as written. Keep in sync.
_TEMPLATE_VARIABLE = re.compile(r"\$\{(\w+)\}")
_KNOWN_TEMPLATE_VARIABLES = {"service", "team", "tier", "type", "language", "framework", "env"}


@dataclass
class ValidationResult:
    """Result of service file validation."""

    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    service: str | None = None
    resource_count: int = 0

    def __str__(self) -> str:
        """Format validation result as string."""
        lines = []

        if self.valid:
            lines.append(f"✅ Valid service definition: {self.service}")
            lines.append(f"   Resources: {self.resource_count}")
        else:
            lines.append("❌ Invalid service definition")

        if self.errors:
            lines.append("\nErrors:")
            for error in self.errors:
                lines.append(f"  • {error}")

        if self.warnings:
            lines.append("\nWarnings:")
            for warning in self.warnings:
                lines.append(f"  ⚠️  {warning}")

        return "\n".join(lines)


class _MockContext:
    """The service fields validation reads, from an OpenSRM manifest."""

    def __init__(self, m: Any) -> None:
        self.name = m.name
        self.team = m.team
        self.tier = m.tier
        self.type = m.type
        self.template = m.template


def _unknown_template_variables(value: Any) -> list[str]:
    """The unknown ``${var}`` names anywhere in *value*, sorted and unique."""
    unknown: set[str] = set()
    if isinstance(value, str):
        unknown.update(
            m.group(1)
            for m in _TEMPLATE_VARIABLE.finditer(value)
            if m.group(1) not in _KNOWN_TEMPLATE_VARIABLES
        )
    elif isinstance(value, dict):
        for v in value.values():
            unknown.update(_unknown_template_variables(v))
    elif isinstance(value, list):
        for item in value:
            unknown.update(_unknown_template_variables(item))
    return sorted(unknown)


def _legacy_resources(manifest: Any) -> list[dict[str, Any]]:
    """A legacy manifest's resources, as loaded: after the env overlay,
    template expansion and ${var} substitution (opensrm-wo62.4.1)."""
    resources = manifest.raw_data.get("resources") or []
    return [r for r in resources if isinstance(r, dict)]


def _first_incomplete_resource(raw_data: Any) -> tuple[int, str] | None:
    """The first resource in ``raw_data``'s ``resources:`` list (the file
    after its env overlay) with no kind or no name, as (index, reason).

    The legacy parser rejected such a file, indexing the overlaid list
    before template expansion, with its ``Resource`` model's checks in
    order: a falsy kind, then a falsy name.
    """
    if not isinstance(raw_data, dict):
        return None
    resources = raw_data.get("resources")
    if not isinstance(resources, list):
        return None
    for index, resource in enumerate(resources):
        if not isinstance(resource, dict):
            continue
        if not resource.get("kind"):
            return index, "Resource kind is required"
        if not resource.get("name"):
            return index, "Resource name is required"
    return None


def _is_non_numeric(value: Any) -> bool:
    """Whether *value* is a set availability that is not a number."""
    return value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)))


def _non_numeric_availability_error(manifest: Any, registry: ContractRegistry | None) -> str | None:
    """The error for a contract check that hit a non-numeric availability.

    Names the service, contract and value: the manifest's own contracts first,
    then the registry's. None when every availability is a number, so the
    TypeError the caller caught is a bug, not bad input.
    """
    sources = [(manifest.name, manifest.contracts)]
    if registry is not None:
        sources += [(name, registry.get_contracts(name)) for name in registry.services]
    for service, contracts in sources:
        for contract in contracts:
            value = contract.promise.availability
            if _is_non_numeric(value):
                where = "" if service == manifest.name else " (contract registry)"
                return (
                    f"Service '{service}' contract '{contract.name}'{where}: "
                    f"promise.availability must be a number (a ratio such as "
                    f"0.9995), got {value!r}"
                )
    return None


def _false_properties_as_not(schema: Any) -> Any:
    """*schema* with each property set to ``false`` as the equivalent
    ``{"not": {}}``: jsonschema leaves the key out of a ``false`` error's path,
    so it would report the object holding the key, not the key."""
    if isinstance(schema, list):
        return [_false_properties_as_not(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    named = {key: _false_properties_as_not(value) for key, value in schema.items()}
    if isinstance(named.get("properties"), dict):
        named["properties"] = {
            key: {"not": {}} if value is False else value
            for key, value in named["properties"].items()
        }
    return named


@cache
def _v2_schema_validator() -> Any:
    """The opensrm v2 schema's validator; jsonschema loads only when one is needed."""
    import jsonschema

    text = (
        files("nthlayer_generate")
        .joinpath("schemas/opensrm-v2.schema.json")
        .read_text(encoding="utf-8")
    )
    schema = _false_properties_as_not(json.loads(text))
    jsonschema.Draft7Validator.check_schema(schema)
    return jsonschema.Draft7Validator(schema)


def v2_schema_errors(document: dict[str, Any]) -> list[str]:
    """Every way ``document`` breaks the opensrm v2 schema, in document order.

    common never validates schemas itself (its pyproject says so), so this is
    the one place a v2 file meets the spec's own schema (opensrm-t1hm).
    """
    found = sorted(_v2_schema_validator().iter_errors(document), key=_document_order)
    return [_describe(e) for e in found]


def _document_order(error: Any) -> list[tuple[int, int | str]]:
    """A schema error's path as a sort key: list indexes in number order, before keys."""
    return [(0, p) if isinstance(p, int) else (1, str(p)) for p in error.absolute_path]


def _path(parts: Any) -> str:
    return "/".join(str(p) for p in parts)


# The two reference kinds the schema narrows an EntityRef to, by its pattern.
_REF_KINDS = {"^group:": "group", "^(component|resource):": "component or resource"}


def _reason(error: Any) -> str:
    """jsonschema's message, or a plainer one where its own does not say what is
    wrong: a key the schema refuses by name (``{"not": {}}``, whose description,
    if any, says why), and a reference of the wrong kind."""
    if error.validator == "not" and error.validator_value == {}:
        described = error.schema.get("description")
        refused = f"{error.absolute_path[-1]!r} is not allowed here."
        return f"{refused} {described}" if described else refused
    if error.validator == "pattern" and error.validator_value in _REF_KINDS:
        return f"{error.instance!r} is not a reference to a {_REF_KINDS[error.validator_value]}"
    return error.message


def _describe(error: Any) -> str:
    """One schema error as ``Schema: <path>: <message>``.

    A ``oneOf``/``anyOf`` error says only that the value matched no branch,
    and prints the whole value; it names each branch's reason instead, since
    no one branch is the author's intent (an inline SLO missing
    ``apiVersion`` also fails the ``$ref`` branch).
    """
    where = _path(error.absolute_path) or "(document)"
    if not error.context:
        return f"Schema: {where}: {_reason(error)}"
    reasons = sorted(
        {
            f"{_path(c.relative_path)}: {_reason(c)}" if c.relative_path else _reason(c)
            for c in error.context
        }
    )
    return f"Schema: {where}: matches no allowed form: {'; '.join(reasons)}"


def validate_service_file(
    file_path: str | Path,
    environment: str | None = None,
    strict: bool = False,
    validate_filename: bool = True,
    contract_registry: ContractRegistry | None = None,
    ref_root: str | Path | None = None,
) -> ValidationResult:
    """
    Validate service YAML file.

    Checks:
    0. (v2, before the load) The file matches the spec's JSON schema, bundled
       from opensrm spec/v2/schema.json (opensrm-t1hm). That schema does not
       close ``spec`` to unknown keys (AUTHORING 6.6), so a misspelled key
       still passes until the spec does (opensrm-vquh).
    1. File loads through nthlayer-common (which rejects an invalid tier or
       type, so the first such error is the only one reported)
    2. Filename matches service name (optional)
    3. Service name is valid format
    4. (legacy files) Resource names are present and unique
    5. (legacy files) Resource kinds are valid
    6. (legacy files) Resource specs use only known ${var}s (warning)
    7. (srm/v1, v2) Contracts, and the registry's expectations if given
    8. A template, if set, is noted (warning)

    Args:
        file_path: Path to service YAML file
        environment: Optional environment name (dev, staging, prod)
        strict: If True, treat warnings as errors
        validate_filename: Check if filename matches service name
        ref_root: The load root every v2 ``$ref`` must stay inside (AUTHORING
            4.3); None is the manifest's own directory (opensrm-3wy8)

    Returns:
        ValidationResult with errors and warnings
    """
    errors: list[str] = []
    warnings: list[str] = []

    # Try to parse file - supports both OpenSRM and legacy formats
    file_path = Path(file_path)

    # First, detect the format to use appropriate parser
    import yaml

    try:
        with open(file_path, encoding="utf-8") as f:
            raw_data = yaml.safe_load(f)
    except Exception as e:
        return ValidationResult(
            valid=False,
            errors=[f"Failed to parse YAML: {e}"],
        )

    if isinstance(raw_data, dict) and is_opensrm_v2_format(raw_data):
        schema_errors = v2_schema_errors(raw_data)
        if schema_errors:
            return ValidationResult(valid=False, errors=schema_errors)

    # Every format loads through nthlayer-common. srm/v1 and v2 also get the
    # contract checks; legacy files keep their resource-level checks, run on
    # the loaded raw data (opensrm-wo62.4.19).
    use_opensrm = isinstance(raw_data, dict) and (
        is_srm_v1_format(raw_data) or is_opensrm_v2_format(raw_data)
    )

    try:
        if not use_opensrm:
            # Before the load: common loads a kindless or nameless resource
            # (an SLO named '') or crashes on it. The parser checked the list
            # after the env overlay, so the check reads common's own merge.
            overlaid = (
                legacy_parser.apply_environment_overlay(
                    copy.deepcopy(raw_data), file_path, environment
                )
                if isinstance(raw_data, dict)
                else raw_data
            )
            incomplete = _first_incomplete_resource(overlaid)
            if incomplete is not None:
                index, reason = incomplete
                return ValidationResult(
                    valid=False, errors=[f"Invalid resource {index} in {file_path}: {reason}"]
                )

        with stdlib_warnings.catch_warnings():
            stdlib_warnings.simplefilter("ignore", LegacyFormatWarning)
            manifest = load_manifest(
                file_path,
                environment=environment,
                suppress_deprecation_warning=True,
                # "" is the default, as in plan and apply, not Path("") = cwd.
                ref_root=ref_root or None,
            )
    except (ManifestLoadError, OSError, ValueError) as e:
        # OSError: a missing or unreadable file, or an env overlay that is a
        # directory or unreadable.
        return ValidationResult(valid=False, errors=[str(e)])

    service_context = _MockContext(manifest)
    resources: list[dict[str, Any]] = []

    if use_opensrm:
        resource_count = len(manifest.slos) + len(manifest.dependencies)

        # Contract validation (OpenSRM only). TypeError here only: common's
        # srm/v1 parser keeps a quoted ``contract.availability`` ("0.999")
        # as a string and these checks then compare it with a float. (Its
        # v2 parser refuses one at load since 5.12.3, opensrm-f0co, so a v2
        # manifest never gets here with one.) A TypeError anywhere else, or
        # here with every availability a number, is a bug and propagates.
        # The catch and _non_numeric_availability_error stay while srm/v1 is
        # read: a srm/v1 ruling on the value is won't-fix under the srm/v1
        # deprecation (opensrm-ev8r, closed 2026-12-18).
        try:
            warnings.extend(manifest.validate_contracts())
            if contract_registry is not None:
                # Files that did not load, and the one "could not tell" line
                # for files the scan could not classify (opensrm-3435).
                warnings.extend(unloaded_registry_file_warnings(contract_registry))
                warnings.extend(validate_dependency_expectations(manifest, contract_registry))
                warnings.extend(validate_transitive_feasibility(manifest, contract_registry))
        except TypeError:
            message = _non_numeric_availability_error(manifest, contract_registry)
            if message is None:
                raise
            return ValidationResult(valid=False, errors=[message])
    else:
        resources = _legacy_resources(manifest)
        resource_count = len(resources)

    # Validate filename matches service name
    if validate_filename:
        # Accept both .yaml and .reliability.yaml extensions
        expected_filenames = [
            f"{service_context.name}.yaml",
            f"{service_context.name}.reliability.yaml",
        ]
        actual_filename = file_path.name
        if actual_filename not in expected_filenames:
            # Don't error for OpenSRM files with different naming conventions
            # Many OpenSRM files use descriptive names like api-basic.reliability.yaml
            if not actual_filename.endswith(".reliability.yaml"):
                errors.append(
                    f"Filename mismatch: expected '{expected_filenames[0]}' for service '{service_context.name}', "
                    f"got '{actual_filename}'"
                )

    # Validate service name format
    # Shared with cli/init.py's guard via specs/names (opensrm-t4rd). Two
    # copies disagreed, so init exited 0 writing names this rejected.
    if not is_valid_service_name(service_context.name):
        errors.append(
            f"Invalid service name: '{service_context.name}'. "
            "Must start with a lowercase letter, contain only lowercase letters, "
            "numbers and hyphens, and not end with a hyphen."
        )

    # Check for duplicate resource names (legacy resources only)
    resource_names = [str(r["name"]) for r in resources if r.get("name")]
    duplicates = sorted(n for n in set(resource_names) if resource_names.count(n) > 1)
    if duplicates:
        errors.append(f"Duplicate resource names: {', '.join(duplicates)}")

    # Validate each legacy resource
    for resource in resources:
        kind = resource.get("kind")
        name = resource.get("name")
        if not isinstance(kind, str) or kind not in VALID_RESOURCE_KINDS:
            errors.append(
                f"Resource {kind}/{name}: "
                f"Invalid kind '{kind}'. "
                f"Must be one of: {', '.join(sorted(VALID_RESOURCE_KINDS))}"
            )

        invalid_vars = _unknown_template_variables(resource.get("spec"))
        if invalid_vars:
            warnings.append(
                f"Resource '{kind}/{name}': "
                f"Uses unknown template variables: {', '.join(invalid_vars)}"
            )

    # Template warning (can't validate existence without template loader)
    if service_context.template:
        warnings.append(
            f"Service uses template '{service_context.template}'. "
            "Ensure template exists and is valid."
        )

    # Determine if valid
    valid = len(errors) == 0
    if strict and warnings:
        valid = False
        errors.extend(warnings)
        warnings = []

    return ValidationResult(
        valid=valid,
        errors=errors,
        warnings=warnings,
        service=service_context.name,
        resource_count=resource_count,
    )
