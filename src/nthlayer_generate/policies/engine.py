"""PolicyEngine: loads and evaluates policy rules against service manifests.

Central policies are loaded from a YAML file. Per-service overrides are
loaded from PolicyRules resources in the service YAML. Both are merged
and evaluated together.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from nthlayer_common.manifest import ReliabilityManifest

from nthlayer_generate.policies.models import PolicyReport, PolicyRule, PolicySeverity, RuleType
from nthlayer_generate.policies.rules import RULE_EVALUATORS


class PolicyEngine:
    """Loads and evaluates policy rules against a service manifest."""

    def __init__(self, rules: list[PolicyRule] | None = None) -> None:
        self._rules: list[PolicyRule] = rules or []

    @classmethod
    def from_yaml(cls, path: Path) -> PolicyEngine:
        """Load policy rules from a YAML file.

        Raises:
            ValueError: If the file cannot be read, or does not hold policy
                rules. The message names the file.
        """
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f)
        except (OSError, ValueError, yaml.YAMLError) as e:  # ValueError: not UTF-8, or a bad date
            raise ValueError(f"Cannot read the policies file {path}: {e}") from e
        except RecursionError as e:  # PyYAML recurses once per nesting level
            raise ValueError(
                f"Cannot read the policies file {path}: it is nested too deeply"
            ) from e
        if not isinstance(data, dict):
            raise ValueError(f"The policies file {path} is not a mapping with a rules: list")
        if not isinstance(data.get("rules", []), list):
            raise ValueError(f"The policies file {path} has rules: that are not a list")
        try:
            return cls.from_dict(data)
        except KeyError as e:
            raise ValueError(f"A rule in the policies file {path} has no {e}") from e
        except (TypeError, ValueError) as e:
            raise ValueError(f"The policies file {path} has an invalid rule: {e}") from e

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PolicyEngine:
        """Load policy rules from a dict (for per-service PolicyRules resources)."""
        rules = _parse_rules(data.get("rules", []))
        return cls(rules=rules)

    def add_rules(self, rules: list[PolicyRule]) -> None:
        """Merge additional rules (e.g., per-service overrides)."""
        self._rules.extend(rules)

    def evaluate(self, manifest: ReliabilityManifest) -> PolicyReport:
        """Evaluate all rules against the manifest."""
        report = PolicyReport(service=manifest.name)
        for rule in self._rules:
            evaluator = RULE_EVALUATORS.get(rule.type)
            if evaluator is None:
                continue
            violations = evaluator(manifest, rule)
            report.violations.extend(violations)
            report.rules_evaluated += 1
        return report


def _parse_rules(raw_rules: list[dict[str, Any]]) -> list[PolicyRule]:
    """Parse raw YAML rule dicts into PolicyRule objects."""
    rules = []
    for raw in raw_rules:
        name, params = raw["name"], raw.get("params")
        if params is not None and not isinstance(params, dict):
            raise ValueError(f"{name!r} has params: that are not a mapping")
        rules.append(
            PolicyRule(
                name=name,
                type=RuleType(raw["type"]),
                severity=PolicySeverity(raw.get("severity", "error")),
                params=params or {},
                description=raw.get("description"),
            )
        )
    return rules
