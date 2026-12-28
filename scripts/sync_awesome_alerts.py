#!/usr/bin/env python3
"""Refresh the shipped alert templates from awesome-prometheus-alerts.

    python scripts/sync_awesome_alerts.py [--ref REF] [--dry-run]

Each template under src/nthlayer_generate/alerts/templates/ is a copy of one
upstream exporter file, named in SOURCES; PATCHES holds the few rules that are
changed on the way. Nothing is written unless every source is there and has
alerts, and every patch still applies. The upstream commit, the number of alerts
and each source's digest go to alert_stats.json, and the number to README.md.
A template edited by hand no longer matches its source's digest, and a test says
so: change PATCHES instead.

A refresh changes the alerts generate writes, so it also needs the goldens
re-pinned (NTHLAYER_UPDATE_GOLDENS=1 pytest tests/golden) and their diff read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
UPSTREAM_URL = "https://github.com/samber/awesome-prometheus-alerts"

# Shipped template -> upstream file under dist/rules/, both without extension.
# The template's name is the technology a manifest names, so renaming one is a
# breaking change.
SOURCES = {
    "brokers/kafka": "kafka/danielqsj-kafka-exporter",
    "brokers/nats": "nats/nats-exporter",
    "brokers/pulsar": "pulsar/embedded-exporter",
    "brokers/rabbitmq": "rabbitmq/rabbitmq-exporter",
    "cicd/argocd": "argocd/embedded-exporter",
    "cicd/fluxcd": "fluxcd/embedded-exporter",
    "cicd/jenkins": "jenkins/metric-plugin",
    "databases/cassandra": "cassandra/criteo-cassandra-exporter",
    "databases/clickhouse": "clickhouse/embedded-exporter",
    "databases/couchdb": "couchdb/gesellix-couchdb-prometheus-exporter",
    "databases/elasticsearch": "elasticsearch/prometheus-community-elasticsearch-exporter",
    "databases/memcached": "memcached/memcached-exporter",
    "databases/mongodb": "mongodb/percona-mongodb-exporter",
    "databases/mysql": "mysql/mysqld-exporter",
    "databases/postgres": "postgresql/postgres-exporter",
    "databases/redis": "redis/oliver006-redis-exporter",
    "databases/sql-server": "sql-server/ozarklake-mssql-exporter",
    "databases/sqlserver": "sql-server/ozarklake-mssql-exporter",
    "infrastructure/consul": "consul/consul-exporter",
    "infrastructure/coredns": "coredns/embedded-exporter",
    "infrastructure/etcd": "etcd/embedded-exporter",
    "infrastructure/vault": "hashicorp-vault/embedded-exporter",
    "infrastructure/zookeeper": "zookeeper/dabealu-zookeeper-exporter",
    "observability/cortex": "cortex/embedded-exporter",
    "observability/loki": "loki/embedded-exporter",
    "observability/prometheus": "prometheus-self-monitoring/embedded-exporter",
    "observability/promtail": "promtail/embedded-exporter",
    "observability/thanos": "thanos/thanos-bucket-replicate",
    "orchestrators/istio": "istio/embedded-exporter",
    "orchestrators/kubernetes": "kubernetes/kubestate-exporter",
    "orchestrators/linkerd": "linkerd/embedded-exporter",
    "orchestrators/nomad": "nomad/embedded-exporter",
    "proxies/apache": "apache/lusitaniae-apache-exporter",
    "proxies/caddy": "caddy/embedded-exporter",
    "proxies/haproxy": "haproxy/haproxy-exporter-v1",
    "proxies/nginx": "nginx/knyar-nginx-exporter",
    "proxies/traefik": "traefik/embedded-exporter-v1",
    "runtimes/jvm": "jvm/jvm-exporter",
    "runtimes/php-fpm": "php-fpm/bakins-fpm-exporter",
    "runtimes/sidekiq": "sidekiq/strech-sidekiq-exporter",
    "security/blackbox": "blackbox/blackbox-exporter",
    "storage/ceph": "ceph/embedded-exporter",
    "storage/minio": "minio/embedded-exporter",
    "storage/zfs": "zfs/node-exporter",
    "systems/docker": "docker-containers/google-cadvisor",
    "systems/host": "host-and-hardware/node-exporter",
    "systems/windows": "windows-server/windows-exporter",
}

# Shipped template -> (upstream text, replacement). Each must match exactly
# once: when upstream changes the text, the sync stops and the patch is due a
# second look. ATTRIBUTION.md lists them for users, and templates/LICENSE names
# the files: change those by hand with this.
#
# These are alerts that cannot fire as upstream writes them:
# - Postgres locks, slots and autovacuum: the two sides of a comparison carry
#   different labels, so none match.
#   Locks and slots now match on instance and job alone, because whether a series
#   has a "server" label depends on the metric and the postgres_exporter version.
#   So an exporter that serves several servers as one instance mixes them up.
#   Autovacuum drops the comparison with the threshold: the counters only grow,
#   so nearly every table would pass it. "> 0" leaves out a table never vacuumed.
# - Postgres role change: true for one minute, while generate raises "for: 0m"
#   to 1m.
# - CouchDB: only one side of the ratio has a "code" label.
_LOCK_SLOTS = "(pg_settings_max_locks_per_transaction * pg_settings_max_connections)"
PATCHES = {
    "databases/couchdb": [
        (
            """'rate(couchdb_httpd_status_codes{code=~"5.."}[5m]) /""",
            """'sum without (code) (rate(couchdb_httpd_status_codes{code=~"5.."}[5m])) /""",
        ),
    ],
    "databases/postgres": [
        *(
            (
                "((pg_stat_user_tables_n_tup_del + pg_stat_user_tables_n_tup_upd"
                " + pg_stat_user_tables_n_tup_hot_upd)"
                f" > pg_settings_autovacuum_{action}_threshold)",
                f"(pg_stat_user_tables_last_auto{action} > 0)",
            )
            for action in ("vacuum", "analyze")
        ),
        (
            f"((sum by (instance) (pg_locks_count)) / {_LOCK_SLOTS}) > 0.20 and {_LOCK_SLOTS} > 0",
            f"((sum by (instance, job) (pg_locks_count)) / max by (instance, job) {_LOCK_SLOTS})"
            f" > 0.20 and max by (instance, job) {_LOCK_SLOTS} > 0",
        ),
        (
            "(pg_replication_slots_active == 0) and (pg_replication_is_replica == 0)",
            "(pg_replication_slots_active == 0) and on (instance, job)"
            " (pg_replication_is_replica == 0)",
        ),
        ("changes(pg_replication_is_replica[1m])", "changes(pg_replication_is_replica[5m])"),
    ],
}


class SyncError(Exception):
    """The refresh cannot be done as asked; nothing was written."""


def fetch_upstream(ref: str, into: Path) -> str:
    """Check ``ref`` (a branch, tag or commit) out in ``into``; its commit."""

    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", "-C", str(into), *args], capture_output=True, encoding="utf-8", check=False
        )
        if done.returncode != 0:
            raise SyncError(f"git {args[0]} failed: {done.stderr.strip()}")
        return done.stdout.strip()

    git("init", "--quiet")
    git("fetch", "--quiet", "--depth", "1", UPSTREAM_URL, ref)
    git("checkout", "--quiet", "FETCH_HEAD")
    return git("rev-parse", "HEAD")


def count_alerts(name: str, text: str) -> int:
    """The number of alerts in a rules file; SyncError when it has none."""
    try:
        groups = (yaml.safe_load(text) or {}).get("groups") or []
        count = sum("alert" in rule for group in groups for rule in group.get("rules") or [])
    except (yaml.YAMLError, AttributeError, TypeError) as e:
        raise SyncError(f"{name}: not a rules file: {e}") from e
    if not count:
        raise SyncError(f"{name}: upstream has no alerts in it")
    return count


def read_templates(upstream: Path) -> tuple[dict[str, str], int, dict[str, str]]:
    """Each template's new text, the alerts in them (a source copied to two
    templates counts once), and each source's SHA-256 before its patches."""
    texts: dict[str, str] = {}
    counts: dict[str, int] = {}
    digests: dict[str, str] = {}
    for template, source in SOURCES.items():
        path = upstream / "dist" / "rules" / f"{source}.yml"
        if not path.is_file():
            raise SyncError(f"{template}: upstream has no dist/rules/{source}.yml")
        text = path.read_text(encoding="utf-8")
        digests[source] = hashlib.sha256(text.encode()).hexdigest()
        for old, new in PATCHES.get(template, []):
            if text.count(old) != 1:
                raise SyncError(f"{template}: patch text found {text.count(old)} times: {old!r}")
            text = text.replace(old, new)
        texts[template] = text
        counts[source] = count_alerts(template, text)
    return texts, sum(counts.values()), digests


def updated_readme(readme: str, total: int) -> str:
    """README.md with the number of alerts in its badge and comparison table."""
    for pattern, new in (
        (r"Alert_Rules-\d+-", f"Alert_Rules-{total}-"),
        (r"\b\d+ alert rules, auto-selected", f"{total} alert rules, auto-selected"),
    ):
        readme, found = re.subn(pattern, new, readme)
        if found != 1:
            raise SyncError(f"README.md: {pattern!r} found {found} times")
    return readme


def sync(upstream: Path, commit: str, repo: Path = REPO, dry_run: bool = False) -> int:
    """Refresh every template in ``repo`` from the checkout; the alert count."""
    texts, total, digests = read_templates(upstream)
    readme = updated_readme((repo / "README.md").read_text(encoding="utf-8"), total)
    stats = (
        json.dumps(
            {
                "total_alerts": total,
                "templates": len(texts),
                "upstream_url": UPSTREAM_URL,
                "upstream_commit": commit,
                "sources_sha256": digests,
            },
            indent=2,
        )
        + "\n"
    )
    templates = repo / "src" / "nthlayer_generate" / "alerts" / "templates"
    if not templates.is_dir():
        raise SyncError(f"no templates directory at {templates}")

    paths = {template: templates / f"{template}.yaml" for template in texts}
    stale = [
        template
        for template, path in paths.items()
        if not path.is_file() or path.read_text(encoding="utf-8") != texts[template]
    ]
    for template in stale:
        print(f"  {'would write' if dry_run else 'wrote'} {template}.yaml")
    if not dry_run:
        # The templates go last: after an interrupted run one still differs, so
        # the next run finishes the job.
        (repo / "README.md").write_text(readme, encoding="utf-8")
        stats_file = repo / "alert_stats.json"
        recorded = stats_file.read_text(encoding="utf-8") if stats_file.is_file() else ""
        # An upstream commit that changes no template is not a change here.
        with_new_commit = re.sub(r'(?<="upstream_commit": ")\w+', commit, recorded)
        if stale or with_new_commit != stats:
            stats_file.write_text(stats, encoding="utf-8")
        for template in stale:
            paths[template].parent.mkdir(exist_ok=True)
            paths[template].write_text(texts[template], encoding="utf-8")
    print(f"{total} alerts in {len(texts)} templates, {len(stale)} changed, from {commit}")
    return total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Refresh the shipped alert templates")
    parser.add_argument("--ref", default="master", help="upstream branch, tag or commit")
    parser.add_argument("--dry-run", action="store_true", help="report changes, write nothing")
    args = parser.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory() as checkout:
            commit = fetch_upstream(args.ref, Path(checkout))
            sync(Path(checkout), commit, dry_run=args.dry_run)
    except SyncError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
