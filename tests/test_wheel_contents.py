"""The built wheel holds every file of the package, data included (opensrm-ekx5).

No published wheel up to 5.0.16 held any of the package's YAML: setuptools
packs only modules unless package data is declared, so every installed
``nthlayer`` had no built-in templates and no technology alert templates.
The expected set is read from the source tree, not from ``pyproject.toml``,
so a file added later without a matching package-data pattern fails here.

The wheel is built from a copy of the repo's files, as a fresh CI checkout
has them: a local ``src/*.egg-info/SOURCES.txt`` left by an earlier build
lists the data files, and setuptools packs what it lists, so a build in the
working tree passes without the package-data declaration.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _package_files(checkout: Path) -> set[str]:
    """Every file under the copy's package, as the wheel names them.

    Read from the same copy the wheel is built from, so a gitignored file in
    the working tree (an editor swap file) is on neither side.
    """
    src = checkout / "src"
    return {
        path.relative_to(src).as_posix()
        for path in (src / "nthlayer_generate").rglob("*")
        if path.is_file()
    }


def _checkout_copy(dest: Path) -> Path:
    """The repo's tracked and unignored files, nothing a build left behind."""
    listed = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8")
    for name in filter(None, listed.split("\0")):
        source = REPO / name
        if source.is_file():
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    return dest


def test_the_wheel_holds_every_file_in_the_package(tmp_path: Path) -> None:
    uv = shutil.which("uv")
    assert uv, "uv builds the wheel here, as release.yml does"
    checkout = _checkout_copy(tmp_path / "checkout")
    assert not list((checkout / "src").glob("*.egg-info"))
    out = tmp_path / "dist"
    # Build isolation fetches the build backend (setuptools>=69) from the
    # index, as release.yml does: offline, with no uv cache, this fails.
    subprocess.run(
        [uv, "build", "--wheel", "--quiet", "--out-dir", str(out), str(checkout)],
        check=True,
    )
    (wheel,) = out.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        packed = set(archive.namelist())

    expected = _package_files(checkout)
    # Guard the comparison: an empty source set would pass vacuously.
    assert any(name.endswith(".yaml") for name in expected)
    assert sorted(expected - packed) == []
