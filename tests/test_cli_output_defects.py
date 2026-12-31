"""CLI commands that printed the wrong thing (opensrm-pjs8, opensrm-0khv).

Fixtures are the spec's v2 examples (opensrm/spec/v2/examples), copied where a
command's $ref root needs the referenced files inside the manifest directory.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml
from golden._corpus import V2_EXAMPLES
from nthlayer_common.manifest import load_manifest

import nthlayer_generate.cli.environments as environments
import nthlayer_generate.cli.generate_alerts as generate_alerts
import nthlayer_generate.cli.recommend_metrics as recommend_metrics
import nthlayer_generate.cli.simulate as simulate_cli
from nthlayer_generate.cli.alerts import alerts_show_command
from nthlayer_generate.cli.slo import _indicator_label, slo_list_command
from nthlayer_generate.config.cli import _resolve_set_key, config_set_command
from nthlayer_generate.demo import build_parser
from nthlayer_generate.simulate import output as simulate_output
from nthlayer_generate.simulate.engine import run_simulation
from nthlayer_generate.simulate.models import (
    DependencyModel,
    PercentileResult,
    ServiceFailureModel,
)
from nthlayer_generate.simulate.output import _budget_left, _percent
from nthlayer_generate.slos.pipeline import AlertPipeline

AI_GATE = V2_EXAMPLES / "services" / "ai-gate.yaml"
MINIMAL = V2_EXAMPLES / "minimal.yaml"
API_FULL_V2 = V2_EXAMPLES / "migration" / "api-full-v2.yaml"


@pytest.fixture
def ai_gate(tmp_path: Path) -> Path:
    """The spec's ai-gate example with the files its $refs name beside it."""
    assert AI_GATE.is_file(), "the spec's ai-gate example moved: this must not skip"
    for sub in ("judgment-slos", "slos", "judgment-thresholds"):
        if (V2_EXAMPLES / sub).is_dir():
            shutil.copytree(V2_EXAMPLES / sub, tmp_path / sub)
    copy = tmp_path / "ai-gate.yaml"
    copy.write_text(AI_GATE.read_text(encoding="utf-8").replace("../", "./"), encoding="utf-8")
    return copy


# simulate --------------------------------------------------------------------


def test_simulate_targets_the_named_service_not_the_most_downstream() -> None:
    upstream = ServiceFailureModel("db", 0.9995, mtbf_hours=500.0, mttr_hours=1.0)
    downstream = ServiceFailureModel("api", 0.99, mtbf_hours=200.0, mttr_hours=1.0)
    deps = [DependencyModel(from_service="api", to_service="db", critical=True)]

    result = run_simulation([downstream, upstream], deps, num_runs=20, seed=1, target="db")

    assert (result.target_service, result.target_sla) == ("db", 0.9995)
    default = run_simulation([downstream, upstream], deps, num_runs=20, seed=1)
    assert default.target_service == "api"


def test_simulate_cli_passes_the_manifest_on_the_command_line(
    ai_gate: Path, tmp_path: Path
) -> None:
    assert API_FULL_V2.is_file()
    others = tmp_path / "others"
    others.mkdir()
    shutil.copy(API_FULL_V2, others / "payment-api.yaml")
    seen: list[str | None] = []
    real = simulate_cli.run_simulation

    def spy(**kwargs):
        seen.append(kwargs.get("target"))
        return real(**kwargs)

    with patch.object(simulate_cli, "run_simulation", side_effect=spy):
        simulate_cli.simulate_command(
            str(ai_gate), manifests_dir=str(others), num_runs=10, seed=1, output_format="json"
        )

    assert seen == [load_manifest(ai_gate).name]


def test_simulate_unknown_target_falls_back_to_the_most_downstream() -> None:
    upstream = ServiceFailureModel("db", 0.9995, mtbf_hours=500.0, mttr_hours=1.0)
    downstream = ServiceFailureModel("api", 0.99, mtbf_hours=200.0, mttr_hours=1.0)
    deps = [DependencyModel(from_service="api", to_service="db", critical=True)]
    result = run_simulation([upstream, downstream], deps, num_runs=10, seed=1, target="nope")
    assert result.target_service == "api"


def test_what_if_runs_simulate_the_named_manifest_too(ai_gate: Path, tmp_path: Path) -> None:
    assert API_FULL_V2.is_file()
    others = tmp_path / "others"
    others.mkdir()
    shutil.copy(API_FULL_V2, others / "payment-api.yaml")
    targets: list[str | None] = []
    real = simulate_cli.run_simulation

    def spy(**kwargs):
        targets.append(kwargs.get("target"))
        return real(**kwargs)

    with patch.object(simulate_cli, "run_simulation", side_effect=spy):
        simulate_cli.simulate_command(
            str(ai_gate),
            manifests_dir=str(others),
            num_runs=10,
            seed=1,
            what_if=[f"redundant:{load_manifest(API_FULL_V2).name}"],
            output_format="json",
        )

    assert len(targets) == 2 and set(targets) == {load_manifest(ai_gate).name}


def test_the_table_prints_the_target_and_forecast_it_was_given() -> None:
    """print_simulation_table, through a console that records each print."""
    svc = ServiceFailureModel("api", 0.99995, mtbf_hours=500.0, mttr_hours=1.0)
    result = run_simulation([svc], [], num_runs=10, seed=1)
    result.error_budget_forecast = PercentileResult(p50=0.28, p75=0.5, p95=0.9)
    printed: list[object] = []
    recorder = MagicMock()
    recorder.print.side_effect = lambda *args, **kw: printed.extend(args)

    with patch.object(simulate_output, "console", recorder):
        simulate_output.print_simulation_table(result)

    lines = [p for p in printed if isinstance(p, str)]
    assert any(line.endswith("99.995% availability") for line in lines)
    assert any(line.endswith(f"Median run:             {_budget_left(0.28)}") for line in lines)
    assert any(line.endswith(f"{_budget_left(0.5)} / {_budget_left(0.9)}") for line in lines)
    (table,) = [p for p in printed if hasattr(p, "columns")]
    target_column = next(c for c in table.columns if c.header == "Target")
    assert list(target_column._cells) == ["99.995%"]


def test_target_percent_keeps_its_digits() -> None:
    assert [_percent(t) for t in (0.9995, 0.999, 0.99, 0.99995, 0.999999)] == [
        "99.95",
        "99.9",
        "99",
        "99.995",
        "99.9999",
    ]


def test_budget_left_marks_an_overspent_budget() -> None:
    assert _budget_left(0.28) == "28%"
    assert _budget_left(-0.5).endswith("(overspent)")
    assert not _budget_left(0.0).endswith("(overspent)")
    assert _budget_left(-0.004).startswith("-1%")
    assert _budget_left(-1.0).startswith("-100% or more")


def test_a_same_named_manifest_in_the_directory_does_not_replace_the_target(
    ai_gate: Path, tmp_path: Path
) -> None:
    """The named manifest's SLA is simulated, not a directory copy's."""
    named = load_manifest(ai_gate)
    others = tmp_path / "others"
    others.mkdir()
    data = yaml.safe_load(ai_gate.read_text(encoding="utf-8"))
    data["spec"]["slo"][0]["spec"]["objectives"][0]["target"] = 0.9
    for sub in ("judgment-slos", "slos", "judgment-thresholds"):
        if (tmp_path / sub).is_dir():
            shutil.copytree(tmp_path / sub, others / sub)
    (others / "copy.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    assert load_manifest(others / "copy.yaml").name == named.name

    seen = []
    real = simulate_cli.run_simulation

    def spy(**kwargs):
        seen.append([s for s in kwargs["services"] if s.name == named.name])
        return real(**kwargs)

    with patch.object(simulate_cli, "run_simulation", side_effect=spy):
        simulate_cli.simulate_command(
            str(ai_gate), manifests_dir=str(others), num_runs=10, seed=1, output_format="json"
        )

    (models,) = seen
    assert len(models) == 1 and models[0].availability_target > 0.9


# recommend-metrics -----------------------------------------------------------


@pytest.mark.parametrize("fmt", ["json", "yaml"])
def test_recommend_metrics_machine_output_is_the_whole_stdout(
    fmt: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert API_FULL_V2.is_file()
    assert recommend_metrics.recommend_metrics_command(str(API_FULL_V2), output_format=fmt) == 0
    out = capsys.readouterr().out
    parsed = json.loads(out) if fmt == "json" else yaml.safe_load(out)
    assert isinstance(parsed, dict) and parsed["service"] == load_manifest(API_FULL_V2).name


def test_show_code_without_check_does_not_report_metrics_present() -> None:
    assert API_FULL_V2.is_file()
    shown: list[str] = []
    real = recommend_metrics._generate_python_snippet

    def spy(defn):
        shown.append(defn.name)
        return real(defn)

    with (
        patch.object(recommend_metrics, "success") as success,
        patch.object(recommend_metrics, "_generate_python_snippet", side_effect=spy),
    ):
        recommend_metrics.recommend_metrics_command(str(API_FULL_V2), show_code=True)
    assert success.call_count == 0
    # the required metrics' examples, at most three (unchecked: none known present)
    manifest = load_manifest(API_FULL_V2)
    required = [
        m.definition.name
        for m in recommend_metrics.recommend_metrics_from_manifest(manifest, None).required
    ]
    assert required and shown == required[:3]


# alerts show -----------------------------------------------------------------


def test_alerts_show_lists_the_rules_evaluate_runs(
    ai_gate: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = load_manifest(ai_gate)
    judgment = {s.name for s in manifest.slos if s.is_judgment_slo()}
    assert judgment, "the fixture must carry judgment SLOs"

    assert alerts_show_command(str(ai_gate), output_format="json") == 0
    shown = json.loads(capsys.readouterr().out)

    assert len(shown) == AlertPipeline().evaluate_service(manifest).rules_evaluated
    assert {r["slo"] for r in shown}.isdisjoint(judgment)


# slo show / slo list ---------------------------------------------------------


def test_a_judgment_slo_is_labelled_by_its_judgment_type(ai_gate: Path) -> None:
    labels = {s.name: _indicator_label(s) for s in load_manifest(ai_gate).slos}
    judgment = [s for s in load_manifest(ai_gate).slos if s.is_judgment_slo()]
    assert judgment
    for slo in judgment:
        assert slo.judgment_type in labels[slo.name]
        assert labels[slo.name] != slo.slo_type


def test_slo_list_hint_is_a_v2_slo_the_parser_loads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert MINIMAL.is_file()
    monkeypatch.chdir(tmp_path)
    assert slo_list_command() == 0
    lines = capsys.readouterr().out.splitlines()
    hint = "\n".join(line[2:] for line in lines[lines.index("  spec:") :])
    slo_block = yaml.safe_load(hint.replace("<service name>", "checkout-api"))["spec"]["slo"]

    manifest = yaml.safe_load(MINIMAL.read_text(encoding="utf-8"))
    manifest["spec"]["slo"] = slo_block
    path = tmp_path / "with-slo.yaml"
    path.write_text(yaml.safe_dump(manifest), encoding="utf-8")

    (slo,) = load_manifest(path).slos
    assert (slo.name, slo.target) == ("availability", 99.95)


# config set --secret ---------------------------------------------------------


def test_config_set_secret_stores_the_value_and_keeps_its_path(tmp_path: Path) -> None:
    resolver = MagicMock()
    resolver.set_secret.return_value = True
    with (
        patch.object(Path, "home", return_value=tmp_path),
        patch("nthlayer_generate.config.cli.get_secret_resolver", return_value=resolver),
    ):
        assert config_set_command("grafana.profiles.prod.api_key", "s3cr3t-value", secret=True) == 0

    resolver.set_secret.assert_called_once_with("grafana/prod/api_key", "s3cr3t-value")
    saved = yaml.safe_load((tmp_path / ".nthlayer" / "config.yaml").read_text(encoding="utf-8"))
    assert saved["grafana"]["profiles"]["prod"]["api_key_secret"] == "grafana/prod/api_key"


def test_config_set_secret_reports_a_backend_that_cannot_write(tmp_path: Path) -> None:
    resolver = MagicMock()
    resolver.set_secret.return_value = False
    with (
        patch.object(Path, "home", return_value=tmp_path),
        patch("nthlayer_generate.config.cli.get_secret_resolver", return_value=resolver),
    ):
        assert config_set_command("alerting.pagerduty.api_key", "k", secret=True) == 1
    assert not (tmp_path / ".nthlayer" / "config.yaml").exists()


def test_config_set_secret_refuses_an_empty_secret(tmp_path: Path) -> None:
    resolver = MagicMock()
    with (
        patch.object(Path, "home", return_value=tmp_path),
        patch("nthlayer_generate.config.cli.get_secret_resolver", return_value=resolver),
        patch("nthlayer_generate.config.cli.getpass.getpass", return_value=""),
    ):
        assert config_set_command("alerting.pagerduty.api_key", None, secret=True) == 1
    resolver.set_secret.assert_not_called()
    assert not (tmp_path / ".nthlayer" / "config.yaml").exists()


def test_config_set_secret_refuses_a_key_that_holds_no_secret(tmp_path: Path) -> None:
    resolver = MagicMock()
    with (
        patch.object(Path, "home", return_value=tmp_path),
        patch("nthlayer_generate.config.cli.get_secret_resolver", return_value=resolver),
    ):
        assert config_set_command("grafana.profiles.prod.url", "http://g", secret=True) == 1
    resolver.set_secret.assert_not_called()
    assert not (tmp_path / ".nthlayer" / "config.yaml").exists()


@pytest.mark.parametrize("raised", [PermissionError(13, "Permission denied"), OSError(28, "full")])
def test_config_set_secret_reports_a_store_that_fails(tmp_path: Path, raised: OSError) -> None:
    resolver = MagicMock()
    resolver.set_secret.side_effect = raised
    with (
        patch.object(Path, "home", return_value=tmp_path),
        patch("nthlayer_generate.config.cli.get_secret_resolver", return_value=resolver),
    ):
        assert config_set_command("alerting.pagerduty.api_key", "k", secret=True) == 1
    assert not (tmp_path / ".nthlayer" / "config.yaml").exists()


def test_config_set_secret_keeps_a_secret_stored_without_its_mode(tmp_path: Path) -> None:
    """SecretModeError: written, only its mode is not 0600; the key gets its path."""
    from nthlayer_generate.config.secrets import SecretModeError

    resolver = MagicMock()
    resolver.set_secret.side_effect = SecretModeError(1, "Operation not permitted", "creds")
    with (
        patch.object(Path, "home", return_value=tmp_path),
        patch("nthlayer_generate.config.cli.get_secret_resolver", return_value=resolver),
    ):
        assert config_set_command("alerting.pagerduty.api_key", "k", secret=True) == 0
    saved = yaml.safe_load((tmp_path / ".nthlayer" / "config.yaml").read_text(encoding="utf-8"))
    assert saved["alerting"]["pagerduty"]["api_key_secret"] == "pagerduty/api_key"


def test_config_set_help_example_is_a_settable_key() -> None:
    parser = build_parser()
    sub = next(a for a in parser._actions if a.dest == "command").choices["config"]
    config_set = next(a for a in sub._actions if a.dest == "config_command").choices["set"]
    help_text = next(a for a in config_set._actions if a.dest == "key").help
    example = help_text.split("e.g., ")[1].rstrip(")")
    # the real resolver: it raises for a key nothing sets (grafana.url did)
    assert callable(_resolve_set_key(example))


# environments ----------------------------------------------------------------


@pytest.mark.parametrize(
    "call",
    [
        lambda: environments.list_environments_command(directory="."),
        lambda: environments.diff_envs_command(str(MINIMAL), "dev", "prod"),
        lambda: environments.validate_env_command("dev", service_file=str(MINIMAL)),
    ],
    ids=["list-environments", "diff-envs", "validate-env"],
)
def test_each_environment_command_prints_one_banner(call) -> None:
    assert MINIMAL.is_file()
    with patch.object(environments, "header") as header:
        call()
    assert header.call_count == 1


def test_environment_banners_name_their_command() -> None:
    titles = []
    with patch.object(environments, "header", side_effect=titles.append):
        environments.list_environments_command(directory=".")
        environments.diff_envs_command(str(MINIMAL), "dev", "prod")
        environments.validate_env_command("dev", service_file=str(MINIMAL))
    assert len(set(titles)) == 3


def test_generate_alerts_prints_one_banner() -> None:
    """generate-alerts called header() twice, as pjs8's commands did (opensrm-ql8y)."""
    api = V2_EXAMPLES / "services" / "api.yaml"  # has dependencies, so exits 0
    assert api.is_file()
    with patch.object(generate_alerts, "header") as header:
        assert generate_alerts.generate_alerts_command(str(api), dry_run=True) == 0
    header.assert_called_once_with("Generate Alerts")


# generate-slo ----------------------------------------------------------------


def test_generate_slo_offers_only_the_format_it_writes() -> None:
    parser = build_parser()
    sub = next(a for a in parser._actions if a.dest == "command").choices["generate-slo"]
    fmt = next(a for a in sub._actions if a.dest == "format")
    assert fmt.choices == ["sloth"]
