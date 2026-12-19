"""
Configuration file loading and merging.

Search order:
1. Explicit path (--config flag)
2. .nthlayer/config.yaml (project root)
3. ~/.nthlayer/config.yaml (user home)
4. Default configuration
"""

from __future__ import annotations

import contextlib
import errno
import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import structlog
import yaml

from nthlayer_generate.config.integrations import IntegrationConfig
from nthlayer_generate.config.secrets import SecretBackend, SecretConfig

logger = structlog.get_logger()

# Valid environment name pattern: alphanumeric, dash, underscore
VALID_ENV_NAME_PATTERN = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]*$")


class ConfigValidationError(ValueError):
    """Raised when configuration validation fails."""

    pass


class ConfigLoadError(Exception):
    """An existing configuration file could not be read as a configuration."""


class PathTraversalError(ValueError):
    """Raised when a path contains traversal sequences."""

    pass


def validate_url(url: str, field_name: str = "url") -> str:
    """Validate that a string is a valid HTTP/HTTPS URL.

    Args:
        url: URL string to validate
        field_name: Name of the field for error messages

    Returns:
        The validated URL

    Raises:
        ConfigValidationError: If URL is invalid
    """
    if not url:
        raise ConfigValidationError(f"{field_name} cannot be empty")

    try:
        result = urlparse(url)
        if result.scheme not in ("http", "https"):
            raise ConfigValidationError(
                f"{field_name} must use http or https scheme, got: {result.scheme!r}"
            )
        if not result.netloc:
            raise ConfigValidationError(f"{field_name} must have a host: {url!r}")
        return url
    except Exception as e:
        if isinstance(e, ConfigValidationError):
            raise
        raise ConfigValidationError(f"{field_name} is not a valid URL: {url!r}") from e


def validate_environment_name(env: str, field_name: str = "environment") -> str:
    """Validate that an environment name is valid.

    Valid names: start with letter, contain only alphanumeric, dash, underscore.

    Args:
        env: Environment name to validate
        field_name: Name of the field for error messages

    Returns:
        The validated environment name

    Raises:
        ConfigValidationError: If environment name is invalid
    """
    if not env:
        raise ConfigValidationError(f"{field_name} cannot be empty")

    if not VALID_ENV_NAME_PATTERN.match(env):
        raise ConfigValidationError(
            f"{field_name} must start with a letter and contain only "
            f"alphanumeric characters, dashes, or underscores: {env!r}"
        )

    # Check max length
    if len(env) > 64:
        raise ConfigValidationError(f"{field_name} must be 64 characters or less")

    return env


def _validate_path_safe(path: Path, allowed_roots: list[Path] | None = None) -> Path:
    """
    Validate a path is safe and doesn't contain traversal attacks.

    Args:
        path: Path to validate
        allowed_roots: Optional list of allowed root directories. If None,
                      only checks for traversal sequences.

    Returns:
        Resolved absolute path

    Raises:
        PathTraversalError: If path contains unsafe sequences or escapes allowed roots
    """
    # Check for explicit traversal sequences in the original path string
    path_str = str(path)
    if ".." in path_str:
        raise PathTraversalError(f"Path contains traversal sequence: {path_str}")

    # Resolve to absolute path
    resolved = path.resolve()

    # If allowed_roots specified, ensure path is within one of them
    if allowed_roots:
        for root in allowed_roots:
            try:
                resolved.relative_to(root.resolve())
                return resolved
            except ValueError:
                continue
        raise PathTraversalError("Path escapes allowed directories")

    return resolved


def get_config_path(explicit_path: str | Path | None = None) -> Path | None:
    """
    Find the configuration file to use.

    Search order:
    1. Explicit path if provided
    2. .nthlayer/config.yaml in current directory
    3. ~/.nthlayer/config.yaml in home directory

    Returns:
        Path to config file or None if not found

    Raises:
        PathTraversalError: If explicit path contains traversal sequences
    """
    if explicit_path:
        path = Path(explicit_path)
        # Validate path doesn't contain traversal sequences
        _validate_path_safe(path)
        if path.exists():
            return path
        return None

    cwd_config = Path.cwd() / ".nthlayer" / "config.yaml"
    if cwd_config.exists():
        return cwd_config

    home_config = Path.home() / ".nthlayer" / "config.yaml"
    if home_config.exists():
        return home_config

    return None


def get_credentials_path() -> Path:
    """Get the credentials file path."""
    return Path.home() / ".nthlayer" / "credentials.yaml"


class _LegacyEnumSafeLoader(yaml.SafeLoader):
    """The safe loader, plus the two tags the old ``save`` wrote.

    Until opensrm-p520, ``save`` wrote each profile's ``type`` as
    ``!!python/object/apply:...PrometheusType [prometheus]``, which the safe
    loader refuses, so every saved config fell back to the defaults on load.
    Those files are still on disk. The two tags below are read as the plain
    string they carry; no object is constructed and every other python tag is
    refused as before.
    """


_LEGACY_ENUM_TAGS = (
    "tag:yaml.org,2002:python/object/apply:nthlayer_generate.config.integrations.PrometheusType",
    "tag:yaml.org,2002:python/object/apply:nthlayer_generate.config.integrations.GrafanaType",
)


def _construct_legacy_enum_value(loader: yaml.SafeLoader, node: yaml.Node) -> str:
    """Return the one string argument of a legacy enum tag."""
    # construct_sequence raises ConstructorError for a scalar or a mapping
    values = loader.construct_sequence(node)  # type: ignore[arg-type]
    if len(values) != 1 or not isinstance(values[0], str):
        raise yaml.constructor.ConstructorError(
            None, None, "expected a one-item sequence under a legacy enum tag", node.start_mark
        )
    return values[0]


for _tag in _LEGACY_ENUM_TAGS:
    _LegacyEnumSafeLoader.add_constructor(_tag, _construct_legacy_enum_value)


def read_config_mapping(path: Path) -> dict[str, Any]:
    """Read ``path`` as a YAML mapping. An empty file is an empty mapping.

    Raises ConfigLoadError if the file cannot be read, is not YAML, or holds
    anything but a mapping at the top level.
    """
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.load(f, Loader=_LegacyEnumSafeLoader)
    except (OSError, UnicodeError, yaml.YAMLError, RecursionError) as e:
        # RecursionError: PyYAML recurses per nesting level, so a file nested
        # a few thousand deep exhausts the stack instead of raising YAMLError
        raise ConfigLoadError(f"{path} could not be read: {e}") from e
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigLoadError(f"{path} must hold a mapping, not a {type(data).__name__}")
    return data


class ConfigLoader:
    """
    Loads and merges configuration from multiple sources.
    """

    def __init__(self, config_path: Path | None = None):
        self.config_path = config_path or get_config_path()
        self.credentials_path = get_credentials_path()

    def load(self) -> IntegrationConfig:
        """Load configuration from file or return defaults.

        An unreadable file is logged and the defaults are returned, so a
        command that only reads the configuration still runs. A caller that
        will save what it loaded must use ``load_strict``.
        """
        try:
            return self.load_strict()
        except ConfigLoadError as e:
            logger.warning("failed_to_load_config", path=str(self.config_path), error=str(e))
            return IntegrationConfig.default()

    def load_strict(self) -> IntegrationConfig:
        """Load configuration, raising ConfigLoadError for an unreadable file.

        No file at all is not an error: the defaults are returned. Falling
        back to them for a file that exists would let ``config set`` save the
        defaults over whatever the file held (opensrm-bkgi).
        """
        if self.config_path and self.config_path.exists():
            return self._load_from_file(self.config_path)
        return IntegrationConfig.default()

    def load_secrets_config(self) -> SecretConfig:
        """Load secrets configuration."""
        if self.config_path and self.config_path.exists():
            try:
                data = read_config_mapping(self.config_path)
                return self._parse_secrets_config(data.get("secrets", {}))
            except Exception as e:
                logger.warning("failed_to_load_secrets_config", error=str(e))

        return SecretConfig()

    def _load_from_file(self, path: Path) -> IntegrationConfig:
        """Load config from YAML file. Raises ConfigLoadError."""
        data = read_config_mapping(path)
        try:
            config = IntegrationConfig.from_dict(data)
        except (AttributeError, ValueError) as e:
            # a section of the wrong shape (`prometheus: null`, a profile that
            # is a string) or a `type` that is not a known backend
            raise ConfigLoadError(f"{path} is not a valid configuration: {e}") from e
        logger.debug("loaded_config", path=str(path))
        return config

    def _parse_secrets_config(self, data: dict[str, Any]) -> SecretConfig:
        """Parse secrets section of config."""
        backend_str = data.get("backend", "env")
        try:
            backend = SecretBackend(backend_str)
        except ValueError:
            backend = SecretBackend.ENV

        fallback = []
        for fb in data.get("fallback", ["env", "file"]):
            try:
                fallback.append(SecretBackend(fb))
            except ValueError:
                logger.warning("unknown_secret_fallback_ignored", backend=fb)

        # Validate credentials_file path if provided
        credentials_file_str = data.get("credentials_file")
        if credentials_file_str:
            credentials_file = Path(credentials_file_str)
            # Validate path - only allow within home directory
            _validate_path_safe(credentials_file, allowed_roots=[Path.home()])
        else:
            credentials_file = self.credentials_path

        return SecretConfig(
            backend=backend,
            fallback=fallback,
            strict=data.get("strict", False),
            vault_address=data.get("vault", {}).get("address"),
            vault_namespace=data.get("vault", {}).get("namespace"),
            vault_auth_method=data.get("vault", {}).get("auth_method", "token"),
            vault_role=data.get("vault", {}).get("role"),
            vault_path_prefix=data.get("vault", {}).get("path_prefix", "secret/data/nthlayer"),
            aws_region=data.get("aws", {}).get("region", "us-east-1"),
            aws_secret_prefix=data.get("aws", {}).get("secret_prefix", "nthlayer/"),
            azure_vault_url=data.get("azure", {}).get("vault_url"),
            gcp_project_id=data.get("gcp", {}).get("project_id"),
            gcp_secret_prefix=data.get("gcp", {}).get("secret_prefix", "nthlayer-"),
            doppler_project=data.get("doppler", {}).get("project"),
            doppler_config=data.get("doppler", {}).get("config"),
            credentials_file=credentials_file,
        )

    def save(self, config: IntegrationConfig, path: Path | None = None):
        """Save configuration to file."""
        target_path = path or self.config_path or (Path.home() / ".nthlayer" / "config.yaml")
        target_path.parent.mkdir(parents=True, exist_ok=True)

        # safe_dump, and before the file is opened: it keeps a new file free of
        # python tags, which load() refuses (apart from the two legacy ones
        # _LegacyEnumSafeLoader reads). A value only the full dumper can write must
        # fail here, loudly and without truncating the existing file
        # (opensrm-p520).
        data = config.to_dict()
        data.update(self._sections_to_keep(target_path, owned=set(data)))
        text = yaml.safe_dump(data, default_flow_style=False, sort_keys=False)
        _replace_file(target_path, text)

        logger.info("saved_config", path=str(target_path))

    @staticmethod
    def _sections_to_keep(target_path: Path, owned: set[str]) -> dict[str, Any]:
        """Top-level sections of the existing file that this save does not write.

        The integration config is not the only thing in the file:
        ``load_secrets_config`` reads its ``secrets:`` section, and a user may
        keep others. Rewriting the file from ``to_dict()`` alone dropped them
        (opensrm-bkgi). A file that is missing or unreadable has nothing to
        keep; ``config set`` refuses an unreadable file before it gets here.
        """
        if not target_path.exists():
            return {}
        try:
            existing = read_config_mapping(target_path)
        except ConfigLoadError as e:
            logger.warning("config_sections_not_kept", path=str(target_path), error=str(e))
            return {}
        return {key: value for key, value in existing.items() if key not in owned}


def save_failure_reason(e: OSError | RecursionError) -> str:
    """Why a config save failed, in words a user can act on (opensrm-1xkb).

    RecursionError comes from a kept section nested too deeply for the YAML
    writer, and its own message says nothing about the file. An exception
    object is always truthy, so the fallback is on its text, not on it.
    """
    if isinstance(e, RecursionError):
        return "a section of the existing file is nested too deeply to write"
    return str(e) or type(e).__name__


def _replace_file(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` whole or not at all (opensrm-qc4c).

    Opening the file for writing truncated it first, so a write that failed
    part-way (a full disk) left it cut short. The text goes to a temporary
    file beside the target, which then replaces it in one rename. A symlink
    is followed, so the link stays and its target is replaced. The file keeps
    its mode; a new one gets the umask's. A read-only file is refused as an
    in-place write was: the rename would succeed where the write did not.

    Every failure is an OSError naming ``path``, which the callers' handlers
    report: a symlink loop makes ``resolve()`` raise RuntimeError, and a
    directory that refuses the temporary file would otherwise be named by the
    temporary file's path.
    """
    try:
        target = path.resolve()
    except RuntimeError:  # how 3.11 and 3.12 report a symlink loop
        raise OSError(errno.ELOOP, os.strerror(errno.ELOOP), str(path)) from None
    if path.is_symlink():
        # 3.13+ resolve() a loop without raising; stat() raises ELOOP on every
        # version. A dangling link is fine: its target is created.
        with contextlib.suppress(FileNotFoundError):
            os.stat(path)
    if target.exists():
        mode = stat.S_IMODE(target.stat().st_mode)
        if not os.access(target, os.W_OK):
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
    else:
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    try:
        fd, tmp_name = tempfile.mkstemp(
            dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
        )
    except OSError as e:
        raise type(e)(e.errno, f"{e.strerror} (writing beside it)", str(path)) from e
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, target)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_name)
        raise


def load_config(path: str | Path | None = None, *, strict: bool = False) -> IntegrationConfig:
    """
    Convenience function to load configuration.

    Args:
        path: Optional explicit config file path
        strict: Raise ConfigLoadError for a file that exists but cannot be
            read, instead of logging it and returning the defaults

    Returns:
        IntegrationConfig instance
    """
    config_path = Path(path) if path else get_config_path()
    loader = ConfigLoader(config_path)
    return loader.load_strict() if strict else loader.load()


def load_secrets_config(path: str | Path | None = None) -> SecretConfig:
    """
    Convenience function to load secrets configuration.

    Args:
        path: Optional explicit config file path

    Returns:
        SecretConfig instance
    """
    config_path = Path(path) if path else get_config_path()
    loader = ConfigLoader(config_path)
    return loader.load_secrets_config()


def save_config(config: IntegrationConfig, path: str | Path | None = None):
    """
    Convenience function to save configuration.

    Args:
        config: Configuration to save
        path: Optional target file path
    """
    loader = ConfigLoader()
    loader.save(config, Path(path) if path else None)
