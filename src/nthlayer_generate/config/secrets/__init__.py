"""
Secret resolution system with pluggable backend support.

Core backends (always available):
- Environment variables (default)
- Credentials file (~/.nthlayer/credentials.yaml)

Optional backends (loaded on demand):
- HashiCorp Vault (requires hvac)
- AWS Secrets Manager (requires boto3)
- Azure Key Vault (requires azure-identity)
- GCP Secret Manager (requires google-cloud-secret-manager)
- Doppler (requires httpx)
"""

from __future__ import annotations

import copy
import errno
import os
import re
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

import structlog
import yaml

from nthlayer_generate.config.atomic_write import replace_file

logger = structlog.get_logger()

SECRET_REF_PATTERN = re.compile(r"\$\{(\w+):([^}|]+)(?:\|(\w+):([^}]+))?\}")


class SecretBackendUnavailableError(Exception):
    """Raised when a configured secret backend cannot be loaded."""

    def __init__(self, backend: str, reason: str):
        self.backend = backend
        self.reason = reason
        super().__init__(
            f"Secret backend '{backend}' is unavailable: {reason}. "
            f"Install the required dependencies or set strict=False to allow fallback."
        )


def _sanitize_path(path: str) -> str:
    """Sanitize secret path for logging - hide sensitive details."""
    if not path or len(path) < 4:
        return "***"
    # Show first segment only, mask the rest
    parts = path.split("/")
    if len(parts) > 1:
        return f"{parts[0]}/***"
    return f"{path[:2]}***"


class SecretBackend(StrEnum):
    """Supported secret backends."""

    ENV = "env"
    FILE = "file"
    VAULT = "vault"
    AWS = "aws"
    AZURE = "azure"
    GCP = "gcp"
    GITHUB = "github"
    DOPPLER = "doppler"


@dataclass
class SecretConfig:
    """Configuration for secrets resolution.

    Attributes:
        backend: Primary secret backend to use
        fallback: List of fallback backends if primary unavailable
        strict: If True, raise error when primary backend unavailable.
                If False (default), silently fall back to alternatives.
    """

    backend: SecretBackend = SecretBackend.ENV
    fallback: list[SecretBackend] = field(
        default_factory=lambda: [SecretBackend.ENV, SecretBackend.FILE]
    )
    strict: bool = False  # Raise error if primary backend unavailable

    # Vault config
    vault_address: str | None = None
    vault_namespace: str | None = None
    vault_auth_method: str = "token"
    vault_role: str | None = None
    vault_path_prefix: str = "secret/data/nthlayer"

    # AWS config
    aws_region: str = "us-east-1"
    aws_secret_prefix: str = "nthlayer/"

    # Azure config
    azure_vault_url: str | None = None

    # GCP config
    gcp_project_id: str | None = None
    gcp_secret_prefix: str = "nthlayer-"

    # Doppler config
    doppler_project: str | None = None
    doppler_config: str | None = None

    # File config
    credentials_file: Path = field(
        default_factory=lambda: Path.home() / ".nthlayer" / "credentials.yaml"
    )


class BaseSecretBackend(ABC):
    """Base class for secret backends."""

    @abstractmethod
    def get_secret(self, path: str) -> str | None:
        """Get a secret by path."""
        pass

    @abstractmethod
    def set_secret(self, path: str, value: str) -> bool:
        """Set a secret (if supported)."""
        pass

    @abstractmethod
    def list_secrets(self) -> list[str]:
        """List available secrets."""
        pass

    def supports_write(self) -> bool:
        """Whether this backend supports writing secrets."""
        return False


class EnvSecretBackend(BaseSecretBackend):
    """Environment variable secret backend."""

    def __init__(self, prefix: str = "NTHLAYER_"):
        self.prefix = prefix

    def get_secret(self, path: str) -> str | None:
        env_key = self._path_to_env(path)
        return os.environ.get(env_key)

    def set_secret(self, path: str, value: str) -> bool:
        return False

    def list_secrets(self) -> list[str]:
        secrets = []
        for key in os.environ:
            if key.startswith(self.prefix):
                path = self._env_to_path(key)
                secrets.append(path)
        return secrets

    def _path_to_env(self, path: str) -> str:
        """Convert secret path to environment variable name."""
        normalized = path.replace("/", "_").replace("-", "_").upper()
        return f"{self.prefix}{normalized}"

    def _env_to_path(self, env_key: str) -> str:
        """Convert environment variable name to secret path."""
        without_prefix = env_key[len(self.prefix) :]
        return without_prefix.lower().replace("_", "/")


class SecretModeError(PermissionError):
    """The secret was written, but its file is open to more than its owner.

    The file is created 0600, and its filesystem, which keeps no modes, gave it
    another one. Raised after the write, so the caller can say the secret is
    stored rather than that it was not (opensrm-820z).
    """


def _unreadable_reason(e: Exception) -> str:
    """Why credentials.yaml could not be read, in words that quote none of it.

    A YAML error's own message shows the line it is about, which holds a secret.
    An error with no words of its own here is named by its class.
    """
    if isinstance(e, yaml.YAMLError):
        mark = getattr(e, "problem_mark", None)
        return f"not valid YAML at line {mark.line + 1}" if mark else "not valid YAML"
    if isinstance(e, RecursionError):  # PyYAML recurses once per nesting level
        return "nested too deeply"
    if isinstance(e, UnicodeError):
        return "not UTF-8"
    if isinstance(e, OSError) and e.strerror:
        return e.strerror
    return type(e).__name__


class FileSecretBackend(BaseSecretBackend):
    """File-based secret backend using credentials.yaml."""

    def __init__(self, credentials_file: Path):
        self.credentials_file = credentials_file
        self._cache: dict[str, Any] | None = None
        self._unreadable: str | None = None  # why the file could not be read

    def _load_credentials(self) -> dict[str, Any]:
        if self._cache is not None:
            return self._cache

        data: Any = {}
        try:
            if self.credentials_file.exists():
                with open(self.credentials_file, encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
            if not isinstance(data, dict):
                self._unreadable = "not a mapping"
        except Exception as e:
            self._unreadable = _unreadable_reason(e)
        if self._unreadable is not None:
            logger.warning("failed_to_load_credentials", error=self._unreadable)
            data = {}
        # Last: a load that was interrupted must not pass for an empty file,
        # which the next store would write over the real one.
        self._cache = data
        return data

    def get_secret(self, path: str) -> str | None:
        data = self._load_credentials()
        parts = path.split("/")

        current = data
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return None

        return str(current) if current is not None else None

    def set_secret(self, path: str, value: str) -> bool:
        loaded = self._load_credentials()
        if self._unreadable is not None:
            # Writing what was loaded, nothing, would drop every other secret
            # in the file (opensrm-att4).
            raise OSError(
                f"{self.credentials_file} could not be read ({self._unreadable}); "
                "fix or remove it first"
            )
        try:
            # A copy: a secret whose write fails must not go out with the next one.
            data = copy.deepcopy(loaded)
            self._put(data, path, value)
            text = yaml.dump(data, default_flow_style=False)
        except RecursionError as e:  # copying and dumping go deeper than loading did
            raise OSError(
                f"{self.credentials_file} would be nested too deeply to write; "
                "keep its secrets under fewer sections"
            ) from e

        self.credentials_file.parent.mkdir(parents=True, exist_ok=True)
        mode = replace_file(self.credentials_file, text, private=True)
        self._cache = data

        # Read from the file that was written, never set by name: a link put in
        # its place would have another file's mode changed. Windows has no such
        # modes, and reports every file as open to all.
        if sys.platform != "win32" and mode & 0o077:
            raise SecretModeError(
                errno.EPERM, f"its filesystem made it {mode:04o}", str(self.credentials_file)
            )
        return True

    def _put(self, data: dict[str, Any], path: str, value: str) -> None:
        """Set the secret at ``path`` in ``data``, or say why the file has no place for it."""
        *sections, name = path.split("/")

        current = data
        for depth, section in enumerate(sections, start=1):
            if current.get(section) is None:  # absent, or a section left empty
                current[section] = {}
            current = current[section]
            if not isinstance(current, dict):
                holder = "/".join(sections[:depth])
                raise OSError(
                    f"{self.credentials_file} holds a value at {holder}, not a section; "
                    "use another path, or remove the value first"
                )
        if isinstance(current.get(name), dict):
            # Writing here would drop every secret in the section.
            raise OSError(
                f"{self.credentials_file} holds a section at {path}, not a value; "
                "use another path, or remove the section first"
            )
        current[name] = value

    def list_secrets(self) -> list[str]:
        data = self._load_credentials()
        return self._flatten_keys(data)

    def _flatten_keys(self, data: dict, prefix: str = "") -> list[str]:
        keys = []
        for k, v in data.items():
            path = f"{prefix}/{k}" if prefix else k
            if isinstance(v, dict):
                keys.extend(self._flatten_keys(v, path))
            else:
                keys.append(path)
        return keys

    def supports_write(self) -> bool:
        return True


def _load_cloud_backend(
    backend_type: SecretBackend, config: SecretConfig
) -> tuple[BaseSecretBackend | None, str | None]:
    """Lazy-load a cloud backend.

    Returns:
        Tuple of (backend, error_reason). Backend is None if unavailable,
        error_reason explains why (e.g., missing dependency).
    """
    try:
        if backend_type == SecretBackend.VAULT:
            from nthlayer_generate.config.secrets.backends import VaultSecretBackend

            return VaultSecretBackend(config), None
        elif backend_type == SecretBackend.AWS:
            from nthlayer_generate.config.secrets.backends import AWSSecretBackend

            return AWSSecretBackend(config), None
        elif backend_type == SecretBackend.AZURE:
            from nthlayer_generate.config.secrets.backends import AzureSecretBackend

            return AzureSecretBackend(config), None
        elif backend_type == SecretBackend.GCP:
            from nthlayer_generate.config.secrets.backends import GCPSecretBackend

            return GCPSecretBackend(config), None
        elif backend_type == SecretBackend.DOPPLER:
            from nthlayer_generate.config.secrets.backends import DopplerSecretBackend

            return DopplerSecretBackend(config), None
    except ImportError as e:
        reason = str(e)
        logger.debug(f"{backend_type}_backend_unavailable", reason=reason)
        return None, reason
    return None, f"Unknown backend type: {backend_type}"


class SecretResolver:
    """Resolves secrets from multiple backends with fallback support."""

    def __init__(self, config: SecretConfig | None = None):
        self.config = config or SecretConfig()
        self._backends: dict[SecretBackend, BaseSecretBackend] = {}
        self._init_backends()

    def _init_backends(self):
        """Initialize configured backends.

        Raises:
            SecretBackendUnavailableError: If strict=True and primary backend unavailable
        """
        # Core backends - always available
        self._backends[SecretBackend.ENV] = EnvSecretBackend()
        self._backends[SecretBackend.FILE] = FileSecretBackend(self.config.credentials_file)

        # Track errors for primary backend
        primary_backend_error: str | None = None

        # Cloud backends - lazy loaded on demand
        if self.config.vault_address:
            backend, error = _load_cloud_backend(SecretBackend.VAULT, self.config)
            if backend:
                self._backends[SecretBackend.VAULT] = backend
            elif self.config.backend == SecretBackend.VAULT:
                primary_backend_error = error

        if self.config.aws_region and self.config.aws_secret_prefix:
            backend, error = _load_cloud_backend(SecretBackend.AWS, self.config)
            if backend:
                self._backends[SecretBackend.AWS] = backend
            elif self.config.backend == SecretBackend.AWS:
                primary_backend_error = error

        if self.config.azure_vault_url:
            backend, error = _load_cloud_backend(SecretBackend.AZURE, self.config)
            if backend:
                self._backends[SecretBackend.AZURE] = backend
            elif self.config.backend == SecretBackend.AZURE:
                primary_backend_error = error

        if self.config.gcp_project_id:
            backend, error = _load_cloud_backend(SecretBackend.GCP, self.config)
            if backend:
                self._backends[SecretBackend.GCP] = backend
            elif self.config.backend == SecretBackend.GCP:
                primary_backend_error = error

        if os.environ.get("DOPPLER_TOKEN") or self.config.doppler_project:
            backend, error = _load_cloud_backend(SecretBackend.DOPPLER, self.config)
            if backend:
                self._backends[SecretBackend.DOPPLER] = backend
            elif self.config.backend == SecretBackend.DOPPLER:
                primary_backend_error = error

        # Check if primary backend is available
        if self.config.backend not in self._backends:
            error_reason = primary_backend_error or "Backend not configured"
            if self.config.strict:
                raise SecretBackendUnavailableError(self.config.backend, error_reason)
            else:
                logger.warning(
                    "primary_secret_backend_unavailable",
                    backend=self.config.backend,
                    reason=error_reason,
                    fallback=str(self.config.fallback),
                )

    def resolve(self, path: str, backend: SecretBackend | None = None) -> str | None:
        """Resolve a secret by path."""
        if backend:
            if backend in self._backends:
                return self._backends[backend].get_secret(path)
            return None

        # Try primary backend
        if self.config.backend in self._backends:
            value = self._backends[self.config.backend].get_secret(path)
            if value is not None:
                return value

        # Try fallbacks
        for fallback in self.config.fallback:
            if fallback in self._backends and fallback != self.config.backend:
                value = self._backends[fallback].get_secret(path)
                if value is not None:
                    logger.debug("secret_resolved_from_fallback", backend=fallback)
                    return value

        return None

    def resolve_string(self, text: str) -> str:
        """Resolve all secret references in a string."""

        def replace_match(match):
            backend_name = match.group(1)
            path = match.group(2)
            fallback_type = match.group(3)
            fallback_value = match.group(4)

            if backend_name == "secret":
                value = self.resolve(path)
            else:
                try:
                    backend = SecretBackend(backend_name)
                    value = self.resolve(path, backend)
                except ValueError:
                    return match.group(0)

            if value is None and fallback_type:
                if fallback_type == "default":
                    value = fallback_value
                elif fallback_type == "env":
                    value = os.environ.get(fallback_value)

            return value if value is not None else match.group(0)

        return SECRET_REF_PATTERN.sub(replace_match, text)

    def set_secret(self, path: str, value: str, backend: SecretBackend | None = None) -> bool:
        """Set a secret in the specified or default backend."""
        target = backend or self.config.backend

        if target in self._backends:
            b = self._backends[target]
            if b.supports_write():
                return b.set_secret(path, value)

        # Fallback to file backend for writes
        if SecretBackend.FILE in self._backends:
            return self._backends[SecretBackend.FILE].set_secret(path, value)

        return False

    def list_secrets(self) -> dict[str, list[str]]:
        """List all available secrets by backend."""
        result: dict[str, list[str]] = {}
        for name, backend in self._backends.items():
            secrets = backend.list_secrets()
            if secrets:
                result[str(name)] = secrets
        return result

    def verify_secrets(self, paths: list[str]) -> dict[str, tuple[bool, str | None]]:
        """Verify that secrets exist and return their resolution status.

        Returns:
            Dict mapping path to (found, backend_name) tuple
        """
        results = {}
        for path in paths:
            found = False
            backend_name = None

            # Try primary backend first
            if self.config.backend in self._backends:
                value = self._backends[self.config.backend].get_secret(path)
                if value is not None:
                    found = True
                    backend_name = self.config.backend.value

            # Try fallbacks if not found
            if not found:
                for fallback in self.config.fallback:
                    if fallback in self._backends:
                        value = self._backends[fallback].get_secret(path)
                        if value is not None:
                            found = True
                            backend_name = fallback.value
                            break

            results[path] = (found, backend_name)

        return results


_resolver: SecretResolver | None = None


def get_secret_resolver(config: SecretConfig | None = None) -> SecretResolver:
    """Get or create the global secret resolver."""
    global _resolver
    if _resolver is None or config is not None:
        _resolver = SecretResolver(config)
    return _resolver


def resolve_secret(path: str, backend: SecretBackend | None = None) -> str | None:
    """Convenience function to resolve a single secret."""
    return get_secret_resolver().resolve(path, backend)


__all__ = [
    "SecretBackend",
    "SecretBackendUnavailableError",
    "SecretConfig",
    "BaseSecretBackend",
    "EnvSecretBackend",
    "FileSecretBackend",
    "SecretResolver",
    "get_secret_resolver",
    "resolve_secret",
    "SECRET_REF_PATTERN",
]
