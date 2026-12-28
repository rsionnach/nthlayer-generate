"""The alert-template sync: scripts/sync_awesome_alerts.py [opensrm-yaos].

Fixture provenance: ``upstream`` writes the layout and rule shape of
awesome-prometheus-alerts' ``dist/rules/<technology>/<exporter>.yml`` files,
which are Prometheus rule files. ``git_upstream`` commits it to a real local
repository, so the fetch runs git rather than a stand-in for it.
"""

from __future__ import annotations

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import sync_awesome_alerts as sync_script  # noqa: E402
from sync_awesome_alerts import PATCHES, SOURCES, SyncError, sync  # noqa: E402

TEMPLATES = Path("src/nthlayer_generate/alerts/templates")
COMMIT = "0123456789abcdef0123456789abcdef01234567"
RULES = """groups:

- name: PostgresExporter


  rules:

    - alert: PostgresqlDown
      expr: 'pg_up == 0'
      for: 0m
      labels:
        severity: critical
      annotations:
        summary: Postgresql down (instance {{ $labels.instance }})
        description: "Größe n/a\\n  VALUE = {{ $value }}"
    - alert: PostgresqlRestarted
      expr: 'time() - pg_postmaster_start_time_seconds < 60'
"""
README = "badge/Alert_Rules-1-red\n| Copy-paste alerts | 1 alert rules, auto-selected |\n"


@pytest.fixture
def small_map(monkeypatch: pytest.MonkeyPatch) -> None:
    """Three templates, two of them copies of one source; one patched rule."""
    sources = {
        "databases/postgres": "postgresql/postgres-exporter",
        "databases/sql-server": "sql-server/mssql-exporter",
        "databases/sqlserver": "sql-server/mssql-exporter",
    }
    monkeypatch.setattr(sync_script, "SOURCES", sources)
    monkeypatch.setattr(
        sync_script, "PATCHES", {"databases/postgres": [("pg_up == 0", "pg_up < 1")]}
    )


@pytest.fixture
def upstream(tmp_path: Path) -> Path:
    root = tmp_path / "upstream"
    for source in ("postgresql/postgres-exporter", "sql-server/mssql-exporter"):
        path = root / "dist" / "rules" / f"{source}.yml"
        path.parent.mkdir(parents=True)
        path.write_text(RULES, encoding="utf-8")
    return root


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / TEMPLATES).mkdir(parents=True)
    (root / "README.md").write_text(README, encoding="utf-8")
    return root


def _files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.usefixtures("small_map")
class TestSync:
    def test_copies_each_source_with_its_patch(self, upstream: Path, repo: Path) -> None:
        assert sync(upstream, COMMIT, repo) == 4

        written = _files(repo / TEMPLATES)
        assert written == {
            "databases/postgres.yaml": RULES.replace("pg_up == 0", "pg_up < 1").encode(),
            "databases/sql-server.yaml": RULES.encode(),
            "databases/sqlserver.yaml": RULES.encode(),
        }

    def test_records_the_count_and_the_commit(self, upstream: Path, repo: Path) -> None:
        sync(upstream, COMMIT, repo)

        # Four: the source two templates copy is counted once.
        assert json.loads((repo / "alert_stats.json").read_text()) == {
            "total_alerts": 4,
            "templates": 3,
            "upstream_url": "https://github.com/samber/awesome-prometheus-alerts",
            "upstream_commit": COMMIT,
            # Of upstream's text, so before the Postgres patch.
            "sources_sha256": {
                "postgresql/postgres-exporter": sha256(RULES.encode()).hexdigest(),
                "sql-server/mssql-exporter": sha256(RULES.encode()).hexdigest(),
            },
        }
        assert (repo / "README.md").read_text() == (
            "badge/Alert_Rules-4-red\n| Copy-paste alerts | 4 alert rules, auto-selected |\n"
        )

    def test_a_second_run_changes_nothing(
        self, upstream: Path, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        sync(upstream, COMMIT, repo)
        before = _files(repo)
        capsys.readouterr()

        sync(upstream, COMMIT, repo)
        assert _files(repo) == before
        assert capsys.readouterr().out == f"4 alerts in 3 templates, 0 changed, from {COMMIT}\n"

    def test_a_commit_that_changes_no_template_is_not_recorded(
        self, upstream: Path, repo: Path
    ) -> None:
        """Or the monthly workflow opens a pull request with nothing in it."""
        sync(upstream, COMMIT, repo)
        before = _files(repo)
        sync(upstream, "f" * 40, repo)
        assert _files(repo) == before

    @pytest.mark.parametrize(
        ("name", "text"),
        [
            ("README.md", README.replace("1", "5")),
            ("alert_stats.json", json.dumps({"total_alerts": 5, "upstream_commit": COMMIT})),
            ("alert_stats.json", ""),
            ("alert_stats.json", "<<<<<<< HEAD\n{}"),
        ],
        ids=["readme count", "stats count", "empty stats", "conflicted stats"],
    )
    def test_a_wrong_count_is_corrected_when_no_template_changed(
        self, upstream: Path, repo: Path, name: str, text: str
    ) -> None:
        sync(upstream, COMMIT, repo)
        before = _files(repo)
        (repo / name).write_text(text)
        sync(upstream, COMMIT, repo)
        assert _files(repo) == before

    def test_a_template_that_differs_is_replaced(
        self, upstream: Path, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        sync(upstream, COMMIT, repo)
        (repo / TEMPLATES / "databases/sqlserver.yaml").write_text("groups: []\n")
        capsys.readouterr()

        sync(upstream, "f" * 40, repo)
        assert (repo / TEMPLATES / "databases/sqlserver.yaml").read_bytes() == RULES.encode()
        assert "wrote databases/sqlserver.yaml\n4 alerts in 3 templates, 1 changed" in (
            capsys.readouterr().out
        )
        stats = json.loads((repo / "alert_stats.json").read_text())
        assert stats["upstream_commit"] == "f" * 40

    def test_a_dry_run_names_the_changes_and_writes_nothing(
        self, upstream: Path, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        before = _files(repo)
        sync(upstream, COMMIT, repo, dry_run=True)
        assert _files(repo) == before
        assert not (repo / TEMPLATES / "databases").exists()
        assert "would write databases/postgres.yaml" in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            (None, "upstream has no dist/rules/sql-server/mssql-exporter.yml"),
            ("", "upstream has no alerts in it"),
            ("groups:\n", "upstream has no alerts in it"),
            # Upstream's own placeholder for an exporter it has no rules for.
            ("groups:\n\n- name: X\n\n\n  rules:\n", "upstream has no alerts in it"),
            (
                "groups:\n- name: X\n  rules:\n  - record: a:b\n    expr: up\n",
                "upstream has no alerts in it",
            ),
            ("<!DOCTYPE html>", "not a rules file"),
            ("groups: [", "not a rules file"),
            ("groups: 3", "not a rules file"),
        ],
    )
    def test_a_bad_source_stops_the_sync_before_any_write(
        self, upstream: Path, repo: Path, text: str | None, message: str
    ) -> None:
        source = upstream / "dist/rules/sql-server/mssql-exporter.yml"
        if text is None:
            source.unlink()
        else:
            source.write_text(text, encoding="utf-8")
        before = _files(repo)

        with pytest.raises(SyncError, match=message):
            sync(upstream, COMMIT, repo)
        assert _files(repo) == before

    @pytest.mark.parametrize("times", [0, 2])
    def test_a_patch_that_no_longer_applies_stops_the_sync(
        self, upstream: Path, repo: Path, times: int
    ) -> None:
        source = upstream / "dist/rules/postgresql/postgres-exporter.yml"
        source.write_text(RULES.replace("pg_up == 0", " or ".join(["pg_up == 0"] * times) or "x"))
        before = _files(repo)

        with pytest.raises(SyncError, match=f"patch text found {times} times"):
            sync(upstream, COMMIT, repo)
        assert _files(repo) == before

    @pytest.mark.parametrize("readme", ["", README + README, README.splitlines()[0]])
    def test_a_readme_without_the_two_counts_stops_the_sync(
        self, upstream: Path, repo: Path, readme: str
    ) -> None:
        (repo / "README.md").write_text(readme, encoding="utf-8")
        before = _files(repo)
        with pytest.raises(SyncError, match="README.md: .* found"):
            sync(upstream, COMMIT, repo)
        assert _files(repo) == before

    def test_a_moved_templates_directory_is_an_error(self, upstream: Path, repo: Path) -> None:
        """The old script wrote to a directory that was gone, and passed."""
        (repo / TEMPLATES).rmdir()
        with pytest.raises(SyncError, match="no templates directory"):
            sync(upstream, COMMIT, repo)
        assert not (repo / TEMPLATES).exists()


@pytest.fixture
def git_upstream(upstream: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """``upstream`` as a repository the script fetches from: its two commits,
    the earlier one on branch ``older``."""

    def git(*args: str) -> str:
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        return subprocess.run(
            ["git", "-C", str(upstream), *identity, *args],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    git("init", "--quiet", "--initial-branch=master")
    git("add", ".")
    commit = ("-c", "commit.gpgsign=false", "commit", "--quiet", "--allow-empty")
    git(*commit, "-m", "rules")
    git("branch", "older")
    git(*commit, "-m", "later")
    monkeypatch.setattr(sync_script, "UPSTREAM_URL", str(upstream))
    return {ref: git("rev-parse", ref) for ref in ("older", "master")}


@pytest.mark.usefixtures("small_map")
class TestMain:
    @pytest.fixture(autouse=True)
    def _into_the_test_repo(self, repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        real = sync_script.sync

        def into_test_repo(upstream: Path, commit: str, dry_run: bool) -> int:
            return real(upstream, commit, repo, dry_run)

        monkeypatch.setattr(sync_script, "sync", into_test_repo)

    @pytest.mark.parametrize(
        ("argv", "ref"), [([], "master"), (["--ref", "older"], "older")], ids=["default", "ref"]
    )
    def test_syncs_from_the_ref(
        self, git_upstream: dict[str, str], repo: Path, argv: list[str], ref: str
    ) -> None:
        assert sync_script.main(argv) == 0
        stats = json.loads((repo / "alert_stats.json").read_text())
        assert stats["upstream_commit"] == git_upstream[ref]
        assert (repo / TEMPLATES / "databases/postgres.yaml").is_file()

    @pytest.mark.usefixtures("git_upstream")
    def test_dry_run_writes_nothing(self, repo: Path) -> None:
        before = _files(repo)
        assert sync_script.main(["--dry-run"]) == 0
        assert _files(repo) == before

    @pytest.mark.usefixtures("git_upstream")
    def test_an_unknown_ref_fails_and_writes_nothing(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        before = _files(repo)
        assert sync_script.main(["--ref", "no-such-branch"]) == 1
        assert capsys.readouterr().err.startswith("Error: git fetch failed: ")
        assert _files(repo) == before


class TestShippedFiles:
    """What the last sync left in the repository."""

    def test_every_template_has_a_source_and_every_source_a_template(self) -> None:
        root = REPO / TEMPLATES
        shipped = {str(p.relative_to(root).with_suffix("")) for p in root.rglob("*.yaml")}
        assert shipped == set(SOURCES)

    def test_each_template_comes_from_its_own_technology(self) -> None:
        """Said here a second time: a swapped source would sync without a word."""
        renamed = {
            "docker": "docker-containers",
            "host": "host-and-hardware",
            "postgres": "postgresql",
            "prometheus": "prometheus-self-monitoring",
            "sqlserver": "sql-server",
            "vault": "hashicorp-vault",
            "windows": "windows-server",
        }
        for template, source in SOURCES.items():
            technology = template.split("/")[1]
            assert source.split("/")[0] == renamed.get(technology, technology)

    def test_each_template_is_its_source_and_the_patches(self) -> None:
        """Undo the patches, and the file is upstream's byte for byte."""
        stats = json.loads((REPO / "alert_stats.json").read_text(encoding="utf-8"))
        assert set(stats["sources_sha256"]) == set(SOURCES.values())
        for template, source in SOURCES.items():
            text = (REPO / TEMPLATES / f"{template}.yaml").read_text(encoding="utf-8")
            for old, new in PATCHES.get(template, []):
                assert text.count(new) == 1, (template, new)
                text = text.replace(new, old)
            digest = sha256(text.encode()).hexdigest()
            assert digest == stats["sources_sha256"][source], template

    def test_the_counts_are_the_templates_own(self) -> None:
        by_source = {}
        for template, source in SOURCES.items():
            groups = yaml.safe_load((REPO / TEMPLATES / f"{template}.yaml").read_text("utf-8"))
            by_source[source] = sum(len(g["rules"]) for g in groups["groups"])
        total = sum(by_source.values())

        stats = json.loads((REPO / "alert_stats.json").read_text(encoding="utf-8"))
        assert (stats["total_alerts"], stats["templates"]) == (total, len(SOURCES))
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        assert sync_script.updated_readme(readme, total) == readme
