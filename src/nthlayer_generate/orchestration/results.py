"""Result types for service orchestration."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

# How a plan or apply error for a manifest that did not load begins; apply's
# summary prints an error that begins so in full.
LOAD_FAILED_PREFIX = "Failed to load service: "


@dataclass
class ApplyResult:
    """Result of applying a service configuration."""

    service_name: str
    resources_created: Dict[str, int] = field(default_factory=dict)
    duration_seconds: float = 0.0
    output_dir: Path = Path(".")
    errors: List[str] = field(default_factory=list)

    @property
    def total_resources(self) -> int:
        """Total number of resources created."""
        return sum(self.resources_created.values())

    @property
    def success(self) -> bool:
        """Whether apply succeeded without errors."""
        return len(self.errors) == 0


@dataclass
class PlanResult:
    """Result of planning (dry-run) a service configuration."""

    service_name: str
    service_yaml: Path
    resources: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def total_resources(self) -> int:
        """Total number of resources that would be created."""
        return sum(len(items) for items in self.resources.values())

    @property
    def success(self) -> bool:
        """Whether plan succeeded without errors."""
        return len(self.errors) == 0


class ResultCollector:
    """Aggregates resource generation results during execution."""

    def __init__(self, service_name: str, output_dir: Path) -> None:
        self._result = ApplyResult(service_name=service_name, output_dir=output_dir)

    def record(self, resource_type: str, count: int) -> None:
        """Record a successful resource generation."""
        self._result.resources_created[resource_type] = count

    def record_error(self, display_name: str, error: Exception) -> None:
        """Record a generation failure."""
        self._result.errors.append(f"{display_name.capitalize()} generation failed: {error}")

    def created(self, resource_type: str) -> bool:
        """Whether a resource of this type was generated in this run."""
        return resource_type in self._result.resources_created

    def record_push_failed(self, error: Exception) -> None:
        """Record a requested push that ran and failed. The error names its
        flag (--push-grafana: ...), so it reads as the push's failure, not as
        a generation failure (opensrm-oahe)."""
        self._result.errors.append(str(error))

    def record_push_not_run(self, flag: str, reason: str) -> None:
        """Record a requested push that never ran."""
        self._result.errors.append(f"{flag}: {reason}, so nothing was pushed")

    def record_only_type_not_produced(self, resource_type: str) -> None:
        """Record a requested resource type that apply did not generate."""
        self._result.errors.append(
            f"--only {resource_type}: apply generates no {resource_type} for this manifest"
        )

    def finalize(self, duration: float) -> ApplyResult:
        """Return the final result with duration set."""
        self._result.duration_seconds = duration
        return self._result
