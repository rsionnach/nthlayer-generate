"""Directory scans report the files they could not classify (opensrm-3435).

``validate --registry-dir`` and ``alerts evaluate --path`` scan a directory for
manifests. Before this, both asked common's ``is_manifest_file``, which reads a
file it cannot read or parse as "not a manifest", so a provider manifest with a
YAML syntax error was skipped without a word and its contracts never checked.
They now ask ``classify_manifest_file`` and report every UNREADABLE file in one
"could not tell: N files" line (Rob's ruling, opensrm-chd5).

Fixture provenance, from what common's classifier requires
(nthlayer_common/manifest/parser/loader.py, ``classify_manifest_file``), not
from what the scans accept:

- UNREADABLE is a file that cannot be read (OSError), or one that does not
  decode as UTF-8 or parse as YAML while its raw bytes contain ``opensrm`` or
  ``srm/``. The marker used below is the v2 apiVersion,
  ``opensrm.nthlayer.io/v2`` (opensrm/spec/v2/schema.json).
- The same broken YAML without a marker is NOT_MANIFEST: another tool's file.
- None of the files is named ``*.reliability.yaml`` or ``service.yaml``: those
  are manifests by name and are loaded (and reported by the loader) instead.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
import yaml
from golden._corpus import V2_EXAMPLES

from nthlayer_generate.cli.alerts import alerts_evaluate_command
from nthlayer_generate.cli.simulate import _load_manifests_from_dir
from nthlayer_generate.cli.validate import validate_command
from nthlayer_generate.specs.contracts import ContractRegistry, unloaded_registry_file_warnings
from nthlayer_generate.specs.scan import could_not_tell_line, split_manifests

V2_EXAMPLE = V2_EXAMPLES / "migration" / "api-full-v2.yaml"
assert V2_EXAMPLE.is_file(), V2_EXAMPLE

MARKER = "apiVersion: opensrm.nthlayer.io/v2\n"
BROKEN_YAML = "kind: Service\nmetadata: [unclosed\n"


def _consumer(directory: Path) -> Path:
    path = directory / "payment-api.yaml"
    path.write_text(V2_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    return path


def _does_not_parse(directory: Path) -> Path:
    path = directory / "a-broken-provider.yaml"
    path.write_text(MARKER + BROKEN_YAML, encoding="utf-8")
    return path


def _not_utf8(directory: Path) -> Path:
    path = directory / "b-latin1-provider.yaml"
    path.write_bytes(MARKER.encode() + "description: caf\xe9\n".encode("latin-1"))
    return path


def _unreadable(directory: Path) -> Path:
    path = directory / "c-locked-provider.yml"
    path.write_text(V2_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    path.chmod(0)
    return path


UNCLASSIFIABLE = [
    pytest.param(_does_not_parse, id="does-not-parse"),
    pytest.param(_not_utf8, id="not-utf8"),
    pytest.param(
        _unreadable,
        id="unreadable",
        marks=pytest.mark.skipif(
            sys.platform == "win32" or os.geteuid() == 0,
            reason="root reads a mode-0 file, and Windows ignores the mode",
        ),
    ),
]
assert UNCLASSIFIABLE


@pytest.fixture
def registry_dir(tmp_path: Path):
    yield tmp_path
    for path in tmp_path.iterdir():
        if path.is_file() and not path.is_symlink():
            path.chmod(0o644)  # so pytest can remove the mode-0 file


# --- validate --registry-dir --------------------------------------------------


@pytest.mark.parametrize("make", UNCLASSIFIABLE)
def test_a_file_the_registry_cannot_classify_is_recorded(registry_dir: Path, make) -> None:
    _consumer(registry_dir)
    path = make(registry_dir)
    registry = ContractRegistry.from_directory(registry_dir)
    assert registry.unclassified == [path]
    assert registry.unloaded == []
    assert registry.services == ["payment-api"]


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="mode 0 is readable")
def test_every_unclassifiable_file_shares_one_warning(registry_dir: Path) -> None:
    _consumer(registry_dir)
    paths = [_does_not_parse(registry_dir), _not_utf8(registry_dir), _unreadable(registry_dir)]
    registry = ContractRegistry.from_directory(registry_dir)
    assert registry.unclassified == paths  # scan order: *.yaml, then *.yml
    line = could_not_tell_line(paths)
    assert line is not None
    assert unloaded_registry_file_warnings(registry) == [f"Contract registry {line}"]


def test_the_same_broken_yaml_without_a_marker_is_not_reported(registry_dir: Path) -> None:
    # Another tool's YAML that does not parse (a Helm template, say) is skipped.
    _consumer(registry_dir)
    (registry_dir / "chart-values.yaml").write_text(BROKEN_YAML, encoding="utf-8")
    registry = ContractRegistry.from_directory(registry_dir)
    assert registry.unclassified == []
    assert unloaded_registry_file_warnings(registry) == []


def test_a_directory_named_like_yaml_is_not_reported(registry_dir: Path) -> None:
    # common answers UNREADABLE for it (reading a directory is an OSError),
    # but it is not a file that could be a manifest.
    consumer = _consumer(registry_dir)
    (registry_dir / "charts.yaml").mkdir()
    registry = ContractRegistry.from_directory(registry_dir)
    assert registry.unclassified == []
    assert validate_command(str(consumer), registry_dir=str(registry_dir), strict=True) == 0


def test_a_dangling_symlink_is_still_reported(registry_dir: Path) -> None:
    _consumer(registry_dir)
    link = registry_dir / "moved-provider.yaml"
    link.symlink_to(registry_dir / "gone.yaml")
    assert ContractRegistry.from_directory(registry_dir).unclassified == [link]


@pytest.mark.parametrize("make", UNCLASSIFIABLE)
def test_validate_warns_about_it_and_strict_fails(registry_dir: Path, make) -> None:
    consumer = _consumer(registry_dir)
    make(registry_dir)
    assert validate_command(str(consumer), registry_dir=str(registry_dir)) == 0
    assert validate_command(str(consumer), registry_dir=str(registry_dir), strict=True) == 1


def test_control_strict_passes_without_one(registry_dir: Path) -> None:
    # Without this, the strict failure above could come from anywhere.
    consumer = _consumer(registry_dir)
    assert validate_command(str(consumer), registry_dir=str(registry_dir), strict=True) == 0


# --- the line itself ------------------------------------------------------------


def test_the_scans_split_what_they_found_in_order(tmp_path: Path) -> None:
    second = _consumer(tmp_path)
    broken, latin_1 = _does_not_parse(tmp_path), _not_utf8(tmp_path)
    other = tmp_path / "values.yaml"
    other.write_text("replicas: 3\n", encoding="utf-8")
    directory, named_like_one = tmp_path / "charts.yaml", tmp_path / "x.reliability.yaml"
    directory.mkdir()
    named_like_one.mkdir()  # a manifest by its name: its load error is the caller's to report
    found = [latin_1, named_like_one, directory, other, broken, second]
    assert split_manifests(iter(found)) == ([named_like_one, second], [latin_1, broken])
    assert split_manifests([]) == ([], [])


def test_no_files_is_no_line() -> None:
    assert could_not_tell_line([]) is None


@pytest.mark.parametrize(("count", "noun"), [(1, "1 file "), (2, "2 files ")])
def test_the_line_counts_and_names_every_file(count: int, noun: str) -> None:
    paths = [Path(f"svc-{i}.yaml") for i in range(count)]
    line = could_not_tell_line(paths)
    assert line is not None
    assert line.startswith(f"could not tell: {noun}")
    assert line.endswith(": " + ", ".join(str(p) for p in paths))


# --- alerts evaluate --path ---------------------------------------------------


def test_alerts_evaluate_reports_them_on_stderr_and_keeps_json_clean(
    registry_dir: Path, capsys
) -> None:
    _consumer(registry_dir)
    paths = [_does_not_parse(registry_dir), _not_utf8(registry_dir)]
    alerts_evaluate_command("", output_format="json", path=str(registry_dir))
    out, err = capsys.readouterr()
    assert [r["service"] for r in json.loads(out)] == ["payment-api"]
    assert err == f"Warning: {could_not_tell_line(paths)}\n"


def test_alerts_evaluate_skips_a_directory_named_like_yaml(registry_dir: Path, capsys) -> None:
    _consumer(registry_dir)
    (registry_dir / "charts.yaml").mkdir()
    alerts_evaluate_command("", output_format="json", path=str(registry_dir))
    assert capsys.readouterr().err == ""


def test_alerts_evaluate_skips_yaml_that_is_not_a_manifest(registry_dir: Path, capsys) -> None:
    # Another tool's YAML, broken or not, is neither evaluated nor reported.
    _consumer(registry_dir)
    (registry_dir / "chart-values.yaml").write_text(BROKEN_YAML, encoding="utf-8")
    (registry_dir / "values.yaml").write_text("replicas: 3\n", encoding="utf-8")
    alerts_evaluate_command("", output_format="json", path=str(registry_dir))
    out, err = capsys.readouterr()
    assert [r["service"] for r in json.loads(out)] == ["payment-api"]
    assert err == ""


def test_alerts_evaluate_says_nothing_when_every_file_is_classified(
    registry_dir: Path, capsys
) -> None:
    _consumer(registry_dir)
    alerts_evaluate_command("", output_format="json", path=str(registry_dir))
    assert capsys.readouterr().err == ""


# --- all three scans ----------------------------------------------------------


def test_each_scan_reads_both_suffixes_in_its_own_order(registry_dir: Path, capsys) -> None:
    """The registry and alerts read *.yaml, then *.yml; simulate goes by name."""
    manifest = yaml.safe_load(V2_EXAMPLE.read_text(encoding="utf-8"))
    for name in ("d.yml", "a.yml", "e.yaml", "b.yaml", "c.yaml"):
        manifest["spec"]["service"]["name"] = f"svc-{name[0]}"
        (registry_dir / name).write_text(yaml.dump(manifest), encoding="utf-8")
        (registry_dir / f"x{name}").write_text(MARKER + BROKEN_YAML, encoding="utf-8")
    (registry_dir / "f.json").write_text(json.dumps(manifest), encoding="utf-8")

    by_suffix = ["b.yaml", "c.yaml", "e.yaml", "a.yml", "d.yml"]
    by_name = ["a.yml", "b.yaml", "c.yaml", "d.yml", "e.yaml"]
    unclassified = [registry_dir / f"x{name}" for name in by_suffix]

    registry = ContractRegistry.from_directory(registry_dir)
    assert registry.unclassified == unclassified
    assert registry.services == [f"svc-{letter}" for letter in "abcde"]

    alerts_evaluate_command("", output_format="json", path=str(registry_dir))
    out, err = capsys.readouterr()
    assert [r["service"] for r in json.loads(out)] == [f"svc-{name[0]}" for name in by_suffix]
    assert err == f"Warning: {could_not_tell_line(unclassified)}\n"

    for exclude in ("", "c.yaml", str(registry_dir / "c.yaml")):
        loaded = _load_manifests_from_dir(str(registry_dir), exclude=exclude)
        kept = [name for name in by_name if not exclude.endswith(name)]
        assert [m.name for m in loaded] == [f"svc-{name[0]}" for name in kept]
        line = could_not_tell_line([registry_dir / f"x{name}" for name in by_name])
        assert capsys.readouterr().err == f"Warning: {line}\n"
