"""CLI command for migrating srm/v1 and opensrm/v1 manifests to opensrm.nthlayer.io/v2.

Usage::

    nthlayer migrate-manifest service.yaml
    nthlayer migrate-manifest service.yaml --output service.v2.yaml
    nthlayer migrate-manifest service.yaml --dry-run
    nthlayer migrate-manifest service.yaml --allow-lossy --service-type api

Acceptance: converts every srm/v1 demo spec (opensrm-b22.2) and every
published opensrm/v1 example (opensrm-pnmv), and the output parses with the v2
parser. An opensrm/v1 field v2 has no place for is listed, and refused unless
``--allow-lossy``.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import os
import sys
from pathlib import Path
from typing import Any, NamedTuple, TextIO

import yaml
from nthlayer_common.manifest.opensrm_v1 import (
    convert_opensrm_v1_to_v2,
    is_opensrm_v1_format,
)
from nthlayer_common.manifest.parser.v2 import OpenSRMV2ParseError, parse_opensrm_v2
from nthlayer_common.manifest.v1_compat import convert_v1_to_v2

from nthlayer_generate.cli.ux import console, error, header, success, warning


def register_migrate_manifest_parser(
    subparsers: argparse._SubParsersAction[Any],
) -> None:
    """Register the migrate-manifest command parser."""
    p = subparsers.add_parser(
        "migrate-manifest",
        help="Migrate an srm/v1 or opensrm/v1 manifest to opensrm.nthlayer.io/v2",
    )
    p.add_argument("manifest", help="Path to srm/v1 or opensrm/v1 manifest YAML")
    p.add_argument(
        "--output",
        "-o",
        help="Output path for the v2 manifest (default: alongside input as *.v2.yaml)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the v2 YAML to stdout without writing a file",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing output file",
    )
    p.add_argument(
        "--allow-lossy",
        action="store_true",
        help=(
            "Write the v2 manifest even though some opensrm/v1 fields have no v2 "
            "equivalent (each one is listed in a warning)"
        ),
    )
    p.add_argument(
        "--service-type",
        help="spec.service.type to use when an opensrm/v1 manifest has no spec.type",
    )


def handle_migrate_manifest_command(args: argparse.Namespace) -> int:
    return migrate_manifest_command(
        manifest_path=args.manifest,
        output_path=getattr(args, "output", None),
        dry_run=getattr(args, "dry_run", False),
        force=getattr(args, "force", False),
        allow_lossy=getattr(args, "allow_lossy", False),
        service_type=getattr(args, "service_type", None),
    )


def migrate_manifest_command(
    manifest_path: str,
    output_path: str | None = None,
    dry_run: bool = False,
    force: bool = False,
    allow_lossy: bool = False,
    service_type: str | None = None,
) -> int:
    """Convert an srm/v1 or opensrm/v1 manifest to opensrm.nthlayer.io/v2 and verify round-trip.

    An opensrm/v1 manifest with fields that have no v2 equivalent is refused
    unless ``allow_lossy``; fields converted under an assumption only warn.

    Returns 0 on success, 1 on error.
    """
    # A dry run's stdout is the manifest, so `> out.yaml` holds nothing else:
    # every other line, the warnings included, goes to stderr (opensrm-8w5q).
    document_out = sys.stdout
    with contextlib.redirect_stdout(sys.stderr) if dry_run else contextlib.nullcontext():
        return _migrate(
            manifest_path,
            output_path=output_path,
            dry_run=dry_run,
            force=force,
            allow_lossy=allow_lossy,
            service_type=service_type,
            document_out=document_out,
        )


def _migrate(
    manifest_path: str,
    *,
    output_path: str | None,
    dry_run: bool,
    force: bool,
    allow_lossy: bool,
    service_type: str | None,
    document_out: TextIO,
) -> int:
    """migrate_manifest_command, writing a dry run's manifest to *document_out*."""
    in_path = Path(manifest_path)
    if not in_path.exists():
        error(f"Manifest not found: {manifest_path}")
        return 1

    try:
        with open(in_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as exc:
        error(f"Invalid YAML in {manifest_path}: {exc}")
        return 1
    except (OSError, ValueError) as exc:  # not UTF-8, or a date such as 2026-13-45
        error(f"Cannot read {manifest_path}: {exc}")
        return 1

    if not isinstance(data, dict):
        error(f"Manifest is not a YAML object: {manifest_path}")
        return 1

    api_version = data.get("apiVersion")
    if api_version == "opensrm.nthlayer.io/v2":
        success(f"{in_path.name} is already opensrm.nthlayer.io/v2 — no migration needed.")
        if dry_run:  # stdout is the v2 manifest, whatever the input was
            print(in_path.read_text(encoding="utf-8"), end="", file=document_out)
        return 0

    if is_opensrm_v1_format(data):
        source = "opensrm/v1"
        converted = _convert_opensrm_v1(data, manifest_path, allow_lossy, service_type)
        if converted is None:
            return 1
        v2_data = converted
    elif api_version == "srm/v1":
        source = "srm/v1"
        if service_type is not None or allow_lossy:
            warning(
                "--service-type and --allow-lossy apply only to opensrm/v1 input; ignored for srm/v1"
            )
        try:
            v2_data = convert_v1_to_v2(data)
        except ValueError as exc:
            error(f"Cannot convert {manifest_path}: {exc}")
            return 1
    else:
        error(
            f"Cannot convert {manifest_path}: apiVersion {api_version!r} is not srm/v1 or opensrm/v1"
        )
        return 1

    # Before the round trip, so the parse below checks the values written.
    v2_data = tidy_floats(v2_data)

    out_path = Path(output_path) if output_path else in_path.with_suffix(".v2.yaml")
    try:
        placed = _place_refs(v2_data, in_path, out_path)
    # Path.resolve: ValueError for a NUL byte; RuntimeError for a symlink
    # loop on Python < 3.13. OSError is defensive: 3.13's non-strict resolve
    # returns a looping path unchanged, and the parse below reports it.
    except (ValueError, RuntimeError, OSError) as exc:
        error(f"Cannot read a file referenced by {manifest_path}: {exc}")
        return 1

    # Round-trip verification: the converted manifest must parse via the
    # v2 parser. If parsing fails, the migration produced bad output —
    # surface that loudly rather than writing a broken file. It reads the
    # refs from the input's directory, where they were written, inside a
    # root wide enough for all of them: whether a ref may climb out of the
    # output's directory is the loader's call, so it warns below instead.
    try:
        parse_opensrm_v2(placed.checked, base_dir=in_path.parent, ref_root=placed.check_root)
    except OpenSRMV2ParseError as exc:
        error(f"Converted manifest fails v2 parse: {exc}")
        return 1
    except (OSError, UnicodeDecodeError) as exc:
        # An openslo path that is a directory, unreadable, or not UTF-8: the
        # v1 schema only requires a string, so this is reachable from real input.
        error(f"Cannot read a file referenced by {manifest_path}: {exc}")
        return 1

    yaml_text = (
        f"# OpenSRM v2 manifest (migrated from {source})\n"
        f"# Source: {in_path.name}\n"
        "# Generated by `nthlayer migrate-manifest`.\n\n"
        + yaml.safe_dump(placed.written, default_flow_style=False, sort_keys=False)
    )

    # Before the dry-run return, so a preview warns as the write would.
    for ref, was in placed.climbing:
        if was is None:
            # Kept as written: only a different v1 path changes what is written.
            advice = "point the v1 openslo path at it, and re-run"
        else:
            # Rewritten from an absolute path, relative to wherever the output goes.
            advice = f"update the v1 path {was!r}, or write the output beside the file"
        advice = f"move the file under {out_path.parent} and {advice}"
        # A kept path may name another file, or none, from the output's
        # directory; no root makes that load.
        if (out_path.parent / ref).resolve() == (in_path.parent / (was or ref)).resolve():
            advice = f"load the output with a --ref-root that holds it and the file, or {advice}"
        warning(
            f"openslo $ref {ref!r} climbs out of {out_path.parent}, which a "
            f"default load refuses; {advice}"
        )
    _warn_relative_refs(placed.kept, in_path, out_path)

    if dry_run:
        header(f"Migration preview: {in_path.name}")
        console.print()
        print(yaml_text, file=document_out)
        return 0

    if out_path.exists() and not force:
        error(f"Output file exists: {out_path} — use --force to overwrite")
        return 1

    # An output directory that exists as a file, or cannot be written, is an
    # ordinary filesystem state, not a crash (opensrm-mnzi).
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(yaml_text, encoding="utf-8")
    except OSError as exc:
        error(f"Could not write {out_path}: {exc}")
        return 1

    success(f"Migrated {in_path.name} → {out_path}")
    return 0


def _convert_opensrm_v1(
    data: dict[str, Any], manifest_path: str, allow_lossy: bool, service_type: str | None
) -> dict[str, Any] | None:
    """Convert an opensrm/v1 document, warning of every field that did not
    carry over exactly. None, with the error reported, when it cannot be
    converted or would drop a field without *allow_lossy*."""
    try:
        result = convert_opensrm_v1_to_v2(data, service_type=service_type)
    except ValueError as exc:
        error(f"Cannot convert {manifest_path}: {exc}")
        return None
    dropped = 0
    for field in result.unmapped:
        if field.kind == "dropped":
            dropped += 1
            warning(f"Not migrated: {field.path} — {field.reason}")
        else:
            warning(f"Converted with an assumption: {field.path} — {field.reason} (check it)")
    if dropped and not allow_lossy:
        error(
            f"{dropped} field(s) in {manifest_path} have no v2 equivalent (listed above); "
            "nothing written. Re-run with --allow-lossy to write the v2 manifest without them."
        )
        return None
    return result.manifest


_TIDY_PLACES = 12
"""Decimal places a migrated float keeps. The converters write ratios in
[0, 1] (``pct / 100``, or ``1 - pct / 100`` for a ceiling), whose binary
noise is near 1e-16 absolute (99.9 gives 0.9990000000000001, a 99.999
ceiling 1.0000000000065512e-05); 12 places remove it and keep any ratio a
manifest plausibly declares. A float copied through from the input is
already the shortest text of its value, and keeps every digit unless it has
more than 12 decimal places: below 5e-13 it becomes 0.0, and a percentage
with 12 or more nines (99.99999999996) becomes a target of 1.0. That edge is
accepted without a warning: no manifest declares such a value."""


def tidy_floats(value: Any) -> Any:
    """Return *value* with every float rounded to ``_TIDY_PLACES`` decimal places (opensrm-18uw).

    The v1 converters divide percentages by 100, which leaves binary noise
    (99.9 becomes 0.9990000000000001) in a file people read and commit.
    Each float is rounded to ``_TIDY_PLACES`` decimal places; ints, bools,
    strings and None are kept, and *value* is not changed.
    """
    if isinstance(value, float):
        return round(value, _TIDY_PLACES)
    if isinstance(value, dict):
        return {key: tidy_floats(item) for key, item in value.items()}
    if isinstance(value, list):
        return [tidy_floats(item) for item in value]
    return value


def _openslo_ref_items(v2_data: dict[str, Any]) -> list[dict[str, Any]]:
    slos = (v2_data.get("spec") or {}).get("slo")
    return [
        item
        for item in (slos if isinstance(slos, list) else [])
        if isinstance(item, dict) and isinstance(item.get("$ref"), str)
    ]


class _RefPlacement(NamedTuple):
    """Where _place_refs put each openslo $ref."""

    written: dict[str, Any]
    """The manifest to write: absolute refs made relative to the output."""
    checked: dict[str, Any]
    """The manifest to verify from the input's directory: absolute refs made
    relative to the input."""
    check_root: Path
    """The deepest directory holding the input and every ref target."""
    kept: list[str]
    """The refs kept as written (relative in the input)."""
    climbing: list[tuple[str, str | None]]
    """Each ref that, as written, climbs out of the output's directory
    (which a default load refuses), with its original when rewritten."""


def _place_refs(v2_data: dict[str, Any], in_path: Path, out_path: Path) -> _RefPlacement:
    """Make every openslo $ref one the v2 rule accepts (opensrm-vwwd).

    A v2 $ref is a relative path (opensrm-a742); opensrm/v1's
    spec.slos.openslo[].path may be absolute. An absolute one names a file
    exactly, so it is rewritten relative to the output manifest's directory
    and names the same file wherever the output is written (Rob,
    2026-12-15). Symlinks are resolved, as the loader resolves them, so a
    path through a linked directory is written to the link's current
    target. A relative one is kept as written, as before. *v2_data* is not
    changed.

    Raises what Path.resolve raises for a path it cannot take: ValueError
    for a NUL byte, RuntimeError (Python < 3.13) for a symlink loop.
    """
    in_dir = in_path.parent.resolve()
    out_dir = out_path.parent.resolve()
    written = copy.deepcopy(v2_data)
    checked = copy.deepcopy(v2_data)
    targets: list[str] = []
    kept: list[str] = []
    climbing: list[tuple[str, str | None]] = []
    for written_item, checked_item in zip(
        _openslo_ref_items(written), _openslo_ref_items(checked), strict=True
    ):
        ref = written_item["$ref"]
        target = (in_dir / ref).resolve()
        targets.append(str(target))
        if Path(ref).is_absolute():
            checked_item["$ref"] = Path(os.path.relpath(target, in_dir)).as_posix()
            written_item["$ref"] = Path(os.path.relpath(target, out_dir)).as_posix()
        else:
            kept.append(ref)
        if not (out_dir / written_item["$ref"]).resolve().is_relative_to(out_dir):
            climbing.append((written_item["$ref"], ref if written_item["$ref"] != ref else None))
    root = Path(os.path.commonpath([str(in_dir), *targets]))
    return _RefPlacement(written, checked, root, kept, climbing)


def _warn_relative_refs(refs: list[str], in_path: Path, out_path: Path) -> None:
    """Warn when a relative openslo $ref will resolve differently from the output.

    The refs were resolved (and verified) against the input's directory; the
    written manifest keeps them verbatim, so a different output directory
    changes what they point at.
    """
    if out_path.parent.resolve() == in_path.parent.resolve():
        return
    for ref in refs:
        warning(
            f"openslo $ref {ref!r} is relative and now resolves against {out_path.parent}, "
            f"not {in_path.parent}; copy the file or fix the path"
        )
