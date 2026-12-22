"""apply fails when a requested artifact or push did not happen (opensrm-env3).

Decision fail-closed (nthlayer docs/superpowers/decisions/fail-closed.md,
item 2): one rule for every command. Each case here used to report success
with the artifact missing, empty or degraded. The faults are real where they
can be: a path that cannot be written, a template that does not parse, a
port nothing listens on.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from nthlayer_generate.alerts.loader import AlertTemplateLoader
from nthlayer_generate.cli.apply import apply_command
from nthlayer_generate.core.errors import ProviderError
from nthlayer_generate.demo import build_parser
from nthlayer_generate.discovery.client import MetricDiscoveryClient, MetricDiscoveryError
from nthlayer_generate.orchestration.handlers import _push_dashboard_to_grafana
from nthlayer_generate.orchestration.registry import RESOURCE_TYPES, ResourceRegistry
from nthlayer_generate.orchestrator import ServiceOrchestrator, detect_resource_types
from nthlayer_generate.validation.promql import PintLinter

SERVICES = Path(__file__).resolve().parents[1] / "examples" / "services"
# SLOs, PagerDuty, a postgresql dependency and observability: every type.
PAYMENT_API = SERVICES / "payment-api.yaml"
# Two template SLOs and PagerDuty; no dependencies, so no alerts.
API_MINIMAL = SERVICES / "api-minimal.yaml"
# Nothing listens on port 1: a real connection refused.
UNREACHABLE = "http://127.0.0.1:1"


def _apply(service: Path, out: Path, **kwargs):
    orchestrator = ServiceOrchestrator(service)
    orchestrator.output_dir = out
    return orchestrator, orchestrator.apply(**kwargs)


def test_a_sloth_spec_that_cannot_be_written_fails_apply(tmp_path: Path) -> None:
    (tmp_path / "sloth").write_text("a file where the sloth/ directory goes")

    _, result = _apply(PAYMENT_API, tmp_path, only=["slos"])

    assert not result.success
    assert "slos" not in result.resources_created
    assert result.errors[0].startswith("Slos generation failed: Sloth spec not written")


def test_a_backstage_entity_that_cannot_be_written_fails_apply(tmp_path: Path) -> None:
    (tmp_path / "backstage.json").mkdir()

    _, result = _apply(PAYMENT_API, tmp_path, only=["backstage"])

    assert not result.success
    assert "backstage" not in result.resources_created
    assert result.errors[0].startswith("Backstage entity generation failed: backstage.json")


@pytest.mark.parametrize(
    "templates",
    [
        pytest.param({"databases/postgres.yaml": "groups: [\n"}, id="unparseable"),
        pytest.param(None, id="missing-directory"),
    ],
)
def test_an_unloadable_alert_template_fails_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, templates: dict[str, str] | None
) -> None:
    # "missing-directory" is how every wheel before 5.0.17 ran (opensrm-ekx5):
    # the alerts were counted 0 and apply succeeded.
    templates_dir = tmp_path / "templates"
    for name, text in (templates or {}).items():
        (templates_dir / name).parent.mkdir(parents=True, exist_ok=True)
        (templates_dir / name).write_text(text)
    monkeypatch.setattr(
        "nthlayer_generate.generators.alerts.AlertTemplateLoader",
        lambda: AlertTemplateLoader(templates_dir),
    )

    _, result = _apply(PAYMENT_API, tmp_path / "out", only=["alerts"])

    assert not result.success
    assert "alerts" not in result.resources_created
    assert "postgresql: its alert template could not be loaded" in result.errors[0]


def test_only_a_type_this_manifest_does_not_generate_fails(tmp_path: Path) -> None:
    orchestrator, result = _apply(API_MINIMAL, tmp_path, only=["slos", "alerts"])

    assert "alerts" not in detect_resource_types(orchestrator.manifest)
    assert not result.success
    assert result.resources_created == {"slos": 2}
    assert result.errors == ["--only alerts: apply generates no alerts for this manifest"]


def test_a_type_without_a_handler_fails(tmp_path: Path) -> None:
    orchestrator = ServiceOrchestrator(API_MINIMAL)
    orchestrator.output_dir = tmp_path
    orchestrator._registry = ResourceRegistry()  # no handlers registered

    result = orchestrator.apply(only=["slos"])

    assert not result.success
    assert result.errors[0] == "Slos generation failed: no handler for 'slos'"


@pytest.mark.parametrize("flag", ["--only", "--skip"])
def test_a_misspelt_resource_type_is_refused(flag: str) -> None:
    # "alert" was silently ignored: apply ran with nothing filtered, or nothing.
    with pytest.raises(SystemExit) as exit_info:
        build_parser().parse_args(["apply", "service.yaml", flag, "alert"])
    assert exit_info.value.code == 2


def test_every_resource_type_has_a_handler() -> None:
    orchestrator = ServiceOrchestrator(PAYMENT_API)
    assert all(orchestrator._registry.get(rtype) for rtype in RESOURCE_TYPES)


def test_detected_types_are_resource_types() -> None:
    # payment-api has SLOs, PagerDuty, a dependency and observability, so
    # detect_resource_types returns every type it knows; argparse's choices
    # come from RESOURCE_TYPES, so both lists must agree.
    orchestrator = ServiceOrchestrator(PAYMENT_API)
    orchestrator._load_service()
    assert orchestrator.manifest is not None
    assert sorted(detect_resource_types(orchestrator.manifest)) == sorted(RESOURCE_TYPES)


def test_an_unreachable_prometheus_fails_apply(tmp_path: Path) -> None:
    # It used to write a dashboard of query-less "needs instrumentation"
    # panels and exit 0.
    code = apply_command(
        str(PAYMENT_API), output_dir=str(tmp_path), only=["dashboard"], prometheus_url=UNREACHABLE
    )

    assert code == 1
    assert not (tmp_path / "dashboard.json").exists()


def test_push_grafana_without_grafana_fails_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("NTHLAYER_GRAFANA_URL", raising=False)
    monkeypatch.delenv("NTHLAYER_GRAFANA_API_KEY", raising=False)

    code = apply_command(
        str(PAYMENT_API), output_dir=str(tmp_path), only=["dashboard"], push_grafana=True
    )

    assert code == 1
    # The dashboard is still written; only the push failed.
    assert (tmp_path / "dashboard.json").is_file()


def test_push_grafana_to_an_unreachable_grafana_fails_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NTHLAYER_GRAFANA_URL", UNREACHABLE)
    monkeypatch.setenv("NTHLAYER_GRAFANA_API_KEY", "token")

    code = apply_command(
        str(PAYMENT_API), output_dir=str(tmp_path), only=["dashboard"], push_grafana=True
    )

    assert code == 1


@pytest.mark.parametrize(
    "grafana",
    [
        pytest.param({}, id="unconfigured"),
        pytest.param(
            {"NTHLAYER_GRAFANA_URL": UNREACHABLE, "NTHLAYER_GRAFANA_API_KEY": "token"},
            id="unreachable",
        ),
    ],
)
def test_a_failed_push_is_the_pushs_failure_not_the_dashboards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, grafana: dict[str, str]
) -> None:
    # opensrm-oahe: the dashboard was generated and written; only the push
    # failed. It used to read "Dashboard generation failed: --push-grafana: ..."
    # with the dashboard dropped from the count.
    monkeypatch.delenv("NTHLAYER_GRAFANA_URL", raising=False)
    monkeypatch.delenv("NTHLAYER_GRAFANA_API_KEY", raising=False)
    for name, value in grafana.items():
        monkeypatch.setenv(name, value)
    orchestrator = ServiceOrchestrator(PAYMENT_API, push_to_grafana=True)
    orchestrator.output_dir = tmp_path

    result = orchestrator.apply(only=["dashboard"])

    assert not result.success
    assert result.resources_created == {"dashboard": 1}
    assert (tmp_path / "dashboard.json").is_file()
    assert len(result.errors) == 1
    assert result.errors[0].startswith("--push-grafana: ")


def test_a_malformed_grafana_org_id_is_the_pushs_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Raised before the push's own try; it must still be recorded, not crash
    # apply (opensrm-snuh correctness review).
    monkeypatch.setenv("NTHLAYER_GRAFANA_URL", UNREACHABLE)
    monkeypatch.setenv("NTHLAYER_GRAFANA_API_KEY", "token")
    monkeypatch.setenv("NTHLAYER_GRAFANA_ORG_ID", "abc")
    orchestrator = ServiceOrchestrator(PAYMENT_API, push_to_grafana=True)
    orchestrator.output_dir = tmp_path

    result = orchestrator.apply(only=["dashboard"])

    assert result.resources_created == {"dashboard": 1}
    assert len(result.errors) == 1
    assert result.errors[0].startswith("--push-grafana: ")


@pytest.mark.parametrize(
    "content",
    [pytest.param(None, id="missing"), pytest.param("{not json", id="not-json")],
)
def test_an_unreadable_dashboard_file_is_the_pushs_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str | None
) -> None:
    monkeypatch.setenv("NTHLAYER_GRAFANA_URL", UNREACHABLE)
    monkeypatch.setenv("NTHLAYER_GRAFANA_API_KEY", "token")
    dashboard_file = tmp_path / "dashboard.json"
    if content is not None:
        dashboard_file.write_text(content)

    with pytest.raises(ProviderError) as raised:
        _push_dashboard_to_grafana(dashboard_file, "payment-api")

    assert str(raised.value).startswith("--push-grafana: ")


def test_a_dashboard_that_failed_to_generate_is_not_pushed(tmp_path: Path) -> None:
    # Generation fails (metric discovery against nothing), so there is no
    # dashboard from this run to push: two errors, neither a push attempt.
    orchestrator = ServiceOrchestrator(
        PAYMENT_API, push_to_grafana=True, prometheus_url=UNREACHABLE
    )
    orchestrator.output_dir = tmp_path

    result = orchestrator.apply(only=["dashboard"])

    assert "dashboard" not in result.resources_created
    assert [e.split(":", 1)[0] for e in result.errors] == [
        "Dashboard generation failed",
        "--push-grafana",
    ]
    assert result.errors[1].endswith("no dashboard was generated, so nothing was pushed")


def test_push_ruler_with_no_alerts_fails_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MIMIR_RULER_URL", UNREACHABLE)

    code = apply_command(str(API_MINIMAL), output_dir=str(tmp_path), push_ruler=True)

    assert code == 1
    assert not (tmp_path / "alerts.yaml").exists()


@pytest.mark.parametrize(
    ("service", "skip"),
    [
        pytest.param(API_MINIMAL, None, id="manifest-without-a-dashboard"),
        pytest.param(PAYMENT_API, ["dashboard"], id="skip-dashboard"),
    ],
)
def test_push_grafana_with_no_dashboard_fails_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, service: Path, skip: list[str] | None
) -> None:
    # The push rides on the dashboard step; with none run it never happened.
    monkeypatch.setenv("NTHLAYER_GRAFANA_URL", UNREACHABLE)
    monkeypatch.setenv("NTHLAYER_GRAFANA_API_KEY", "token")

    code = apply_command(str(service), output_dir=str(tmp_path), skip=skip, push_grafana=True)

    assert code == 1


class _RecordingRuler:
    """A ruler that accepts every push and records it."""

    pushes: list[str] = []

    def __init__(self, **_: object) -> None:
        pass

    async def push_rules(self, namespace: str, rules_yaml: str) -> SimpleNamespace:
        _RecordingRuler.pushes.append(rules_yaml)
        return SimpleNamespace(success=True, groups_pushed=1, namespace=namespace, message="")


@pytest.mark.parametrize("flag", ["push_ruler", "lint"])
def test_a_stale_alerts_file_is_not_pushed_or_linted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: str
) -> None:
    # alerts.yaml from an earlier run; this run (api-minimal) generates none.
    (tmp_path / "alerts.yaml").write_text("groups: []\n")
    monkeypatch.setenv("MIMIR_RULER_URL", "http://mimir:8080")
    monkeypatch.setattr("nthlayer_generate.providers.mimir.MimirRulerProvider", _RecordingRuler)
    _RecordingRuler.pushes = []
    linted: list[Path] = []
    # A lint that passes, so a missing pint cannot be what fails the run.
    monkeypatch.setattr(
        "nthlayer_generate.cli.apply._lint_generated_alerts",
        lambda output_dir, verbose=False: linted.append(output_dir) or 0,
    )

    code = apply_command(str(API_MINIMAL), output_dir=str(tmp_path), **{flag: True})

    assert linted == []
    if flag == "lint":
        assert code == 1
        assert _RecordingRuler.pushes == []
    else:
        # This run's recording rules are pushed (opensrm-pm33); the stale
        # alerts.yaml is not.
        assert code == 0
        assert _RecordingRuler.pushes == [
            (tmp_path / "recording-rules.yaml").read_text(encoding="utf-8")
        ]


def test_an_invalid_prometheus_url_is_a_discovery_error() -> None:
    # httpx.InvalidURL is not an httpx.HTTPError.
    with pytest.raises(MetricDiscoveryError):
        MetricDiscoveryClient("http://[::1")._get_metric_names('{service="api"}')


@pytest.mark.parametrize(
    "body",
    [[], None, {"status": "success", "data": None}],
    ids=["list", "null", "null-data"],
)
def test_a_malformed_series_answer_is_a_discovery_error(
    monkeypatch: pytest.MonkeyPatch, body: object
) -> None:
    request = httpx.Request("GET", "http://prometheus:9090/api/v1/series")
    monkeypatch.setattr(
        "nthlayer_generate.discovery.client.httpx.get",
        lambda *_, **__: httpx.Response(200, json=body, request=request),
    )
    with pytest.raises(MetricDiscoveryError):
        MetricDiscoveryClient("http://prometheus:9090")._get_metric_names('{service="api"}')


# The alerts step runs (the manifest has a dependency) but produces 0 alerts:
# no technology template exists for the database type, so no alerts.yaml is
# written and the earlier one would be left in place.
NO_TEMPLATE_DEPENDENCY = """\
service:
  name: payment-api
  team: payments
  tier: critical
  type: api
resources:
  - kind: Dependencies
    name: upstream
    spec:
      databases:
        - name: payments-db
          type: frobnicatedb
          criticality: high
"""


@pytest.mark.parametrize("flag", ["push_ruler", "lint"])
def test_zero_alerts_leave_a_stale_file_unpushed_and_unlinted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: str
) -> None:
    manifest = tmp_path / "service.yaml"
    manifest.write_text(NO_TEMPLATE_DEPENDENCY)
    out = tmp_path / "out"
    out.mkdir()
    (out / "alerts.yaml").write_text("groups: []\n")
    monkeypatch.setenv("MIMIR_RULER_URL", "http://mimir:8080")
    monkeypatch.setattr("nthlayer_generate.providers.mimir.MimirRulerProvider", _RecordingRuler)
    _RecordingRuler.pushes = []
    linted: list[Path] = []
    # A lint that passes, so a missing pint cannot be what fails the run.
    monkeypatch.setattr(
        "nthlayer_generate.cli.apply._lint_generated_alerts",
        lambda output_dir, verbose=False: linted.append(output_dir) or 0,
    )

    code = apply_command(str(manifest), output_dir=str(out), only=["alerts"], **{flag: True})

    assert code == 1
    assert _RecordingRuler.pushes == []
    assert linted == []


def test_pint_is_given_a_path_that_resolves_from_its_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # pint runs in the file's directory. A relative path (apply's default
    # generated/<service>/alerts.yaml) passed as given resolved from there to
    # nothing: real pint answered "no matching files" (CI, PR 171).
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "alerts.yaml").write_text("groups: []\n")
    monkeypatch.chdir(tmp_path)
    calls: list[tuple[list[str], Path]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> SimpleNamespace:
        calls.append((cmd, Path(str(kwargs.get("cwd", ".")))))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("nthlayer_generate.validation.promql.subprocess.run", fake_run)
    linter = PintLinter()
    linter._pint_path = "pint"

    linter.lint_file(Path("out/alerts.yaml"))

    lint_cmd, cwd = next((c, d) for c, d in calls if c[1] == "lint")
    assert (cwd / lint_cmd[-1]).is_file()


def test_pint_is_given_a_config_path_that_resolves_from_its_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # nthlayer lint --config takes the path as typed, relative to the caller.
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "alerts.yaml").write_text("groups: []\n")
    (tmp_path / ".pint.hcl").write_text("")
    monkeypatch.chdir(tmp_path)
    calls: list[tuple[list[str], Path]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> SimpleNamespace:
        calls.append((cmd, Path(str(kwargs.get("cwd", ".")))))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("nthlayer_generate.validation.promql.subprocess.run", fake_run)
    linter = PintLinter(config_path=Path(".pint.hcl"))
    linter._pint_path = "pint"

    linter.lint_file(Path("out/alerts.yaml"))

    lint_cmd, cwd = next((c, d) for c, d in calls if c[1] == "lint")
    assert (cwd / lint_cmd[lint_cmd.index("--config") + 1]).is_file()


def test_a_pint_that_fails_without_reporting_a_problem_fails_the_lint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # pint's fatal errors print only as level= log lines, which the output
    # parser skips: CI's "no matching files" (PR 171) came out this way.
    (tmp_path / "alerts.yaml").write_text("groups: []\n")

    def fake_run(cmd: list[str], **_: object) -> SimpleNamespace:
        fatal = 'level=ERROR msg="Fatal error" err="no matching files"\n'
        return SimpleNamespace(returncode=1, stdout="", stderr=fatal)

    monkeypatch.setattr("nthlayer_generate.validation.promql.subprocess.run", fake_run)
    linter = PintLinter()
    linter._pint_path = "pint"

    result = linter.lint_file(tmp_path / "alerts.yaml")

    assert not result.passed
