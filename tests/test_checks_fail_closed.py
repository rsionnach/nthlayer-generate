"""Check commands report success only when they checked something (batch opensrm-qcoj).

Decision fail-closed (nthlayer docs/superpowers/decisions/fail-closed.md,
item 2): "could not decide" and "did not happen" are their own outcomes,
never folded into success. Each case here used to exit 0 having checked
nothing. Inputs are shipped files where one exists: generate's examples/ and
the OpenSRM spec's v2 examples in the sibling opensrm checkout.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from golden._corpus import V2_EXAMPLES

from nthlayer_generate.cli.alerts import alerts_evaluate_command
from nthlayer_generate.cli.lint import lint_command
from nthlayer_generate.cli.slo import slo_collect_command, slo_list_command
from nthlayer_generate.cli.validate_slo import validate_slo_command
from nthlayer_generate.cli.validate_spec import validate_spec_command
from nthlayer_generate.demo import load_demo_data
from nthlayer_generate.validation.conftest import ConftestValidator
from nthlayer_generate.validation.promql import LintResult, PintLinter

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples" / "services"
# A legacy service: / resources: spec, the shape validate-spec's policies read.
LEGACY_SPEC = EXAMPLES / "payment-api.yaml"

# --- opensrm-p7in: package data, not the current directory -------------------


def test_the_default_policies_ship_in_the_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    policy_dir = ConftestValidator().policy_dir

    assert sorted(p.name for p in policy_dir.glob("*.rego")) == [
        "dependencies.rego",
        "service.rego",
        "slo.rego",
    ]
    assert tmp_path not in policy_dir.parents


def test_the_demo_data_loads_outside_a_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    data = load_demo_data()

    assert {"services", "teams"} <= set(data)


# --- opensrm-0rnn: validate-spec checks the legacy shape only ----------------


def test_a_v2_directory_is_not_a_pass() -> None:
    services = V2_EXAMPLES / "services"
    assert sorted(services.glob("*.yaml")), "the sibling opensrm checkout has the v2 examples"

    assert validate_spec_command(str(services)) == 2


def test_a_v2_manifest_is_not_a_pass() -> None:
    manifest = V2_EXAMPLES / "services" / "api.yaml"
    assert manifest.is_file(), "the sibling opensrm checkout has the v2 examples"

    assert validate_spec_command(str(manifest)) == 2


def test_nested_service_and_resources_keys_are_not_a_legacy_spec(tmp_path: Path) -> None:
    """Only top-level keys make a legacy spec: a file that nests them is
    outside what the policies read, so it is not checked beside a real one."""
    (tmp_path / "payment-api.yaml").write_text(LEGACY_SPEC.read_text(encoding="utf-8"))
    (tmp_path / "chart.yaml").write_text("kind: Chart\nvalues:\n  service: {}\n  resources: []\n")

    assert validate_spec_command(str(tmp_path)) == 0


@pytest.mark.parametrize(
    "broken",
    [
        pytest.param("service:\n  name: {unclosed\nresources: []\n", id="syntax-error"),
        pytest.param(
            "service:\n  name: a\nresources: []\n---\nservice:\n  name: b\nresources: []\n",
            id="two-documents",
        ),
    ],
)
def test_a_legacy_spec_that_does_not_parse_fails_its_directory(tmp_path: Path, broken: str) -> None:
    (tmp_path / "payment-api.yaml").write_text(LEGACY_SPEC.read_text(encoding="utf-8"))
    (tmp_path / "broken.yaml").write_text(broken)

    assert validate_spec_command(str(tmp_path)) == 2


def test_a_legacy_spec_with_quoted_keys_that_does_not_parse_is_kept(tmp_path: Path) -> None:
    (tmp_path / "payment-api.yaml").write_text(LEGACY_SPEC.read_text(encoding="utf-8"))
    (tmp_path / "broken.yaml").write_text('{"service": {"name": a}, "resources": [\n')

    assert validate_spec_command(str(tmp_path)) == 2


def test_a_conftest_failure_without_a_rule_failure_is_not_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """conftest exits nonzero with nothing on stdout when it cannot parse a
    file; that used to read as no issues, so the file passed."""
    import subprocess

    def conftest(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="parse error")

    monkeypatch.setattr("nthlayer_generate.validation.conftest.shutil.which", lambda _: "conftest")
    monkeypatch.setattr("nthlayer_generate.validation.conftest.subprocess.run", conftest)

    assert validate_spec_command(str(LEGACY_SPEC)) == 2


def test_a_legacy_spec_is_still_checked() -> None:
    # The shipped payment-api example passes the shipped policies.
    assert validate_spec_command(str(LEGACY_SPEC)) == 0


# --- opensrm-zpc2: validate-slo -------------------------------------------
# payment-api.yaml: availability and latency-p95 carry a query, latency-p99
# has none (tests/test_cli_legacy_switch_wo62_4_4.py).


def _validate_slo(capsys: pytest.CaptureFixture[str], **kwargs: object) -> tuple[int, dict]:
    capsys.readouterr()
    code = validate_slo_command(str(LEGACY_SPEC), output_format="json", **kwargs)  # type: ignore[arg-type]
    out = capsys.readouterr().out
    return code, (json.loads(out) if out.strip().startswith("{") else {})


def test_validate_slo_without_prometheus_checks_nothing(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PROMETHEUS_URL", raising=False)

    code, doc = _validate_slo(capsys)

    assert code == 2
    assert doc == {}


def test_validate_slo_with_prometheus_unreachable_is_not_found(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def unreachable(_url: str, _metric: str) -> None:
        return None

    monkeypatch.setattr("nthlayer_generate.cli.validate_slo.validate_metric_exists", unreachable)

    code, doc = _validate_slo(capsys, prometheus_url="http://prometheus.invalid")

    assert code == 2
    assert doc["all_valid"] is False
    assert [r["found_metrics"] for r in doc["results"]] == [[], [], []]
    assert [r["all_found"] for r in doc["results"]] == [False, False, False]


def test_validate_metric_exists_reports_an_unreachable_server_as_unknown() -> None:
    import asyncio

    from nthlayer_generate.cli.validate_slo import validate_metric_exists

    # Port 9 on loopback (discard) refuses the connection.
    assert asyncio.run(validate_metric_exists("http://127.0.0.1:9", "up")) is None


def test_an_slo_without_a_query_is_checked_against_its_canned_series(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """latency-p99 carries no query: since opensrm-ay7d it is checked against
    the series generate's recording rules count for a latency SLO."""

    async def exists(_url: str, _metric: str) -> bool:
        return True

    monkeypatch.setattr("nthlayer_generate.cli.validate_slo.validate_metric_exists", exists)

    code, doc = _validate_slo(capsys, prometheus_url="http://prometheus.invalid")

    by_name = {r["slo_name"]: r for r in doc["results"]}
    canned = by_name["payment-api-latency-p99"]
    assert canned["source"] == "canned"
    assert canned["error"] is None
    assert canned["all_found"] is True
    assert set(canned["metrics"]) == {
        "http_request_duration_seconds_bucket",
        "http_request_duration_seconds_count",
    }
    assert by_name["payment-api-availability"]["source"] == "own"
    assert code == 0
    assert doc["all_valid"] is True


def test_a_missing_canned_series_counts_as_missing(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The canned series are really checked: one absent gives exit 1."""

    async def exists(_url: str, query: str) -> bool:
        # A canned series is asked with this service's matcher.
        return query != 'http_request_duration_seconds_count{service="payment-api"}'

    monkeypatch.setattr("nthlayer_generate.cli.validate_slo.validate_metric_exists", exists)

    code, doc = _validate_slo(capsys, prometheus_url="http://prometheus.invalid")

    by_name = {r["slo_name"]: r for r in doc["results"]}
    assert by_name["payment-api-latency-p99"]["missing_metrics"] == [
        "http_request_duration_seconds_count"
    ]
    assert code == 1


def test_a_canned_series_counts_only_for_this_service(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """One Prometheus, many services: the canned series exist only for
    another service, so this one's canned SLO is missing them, while its own
    queries are asked as written (opensrm-ay7d)."""
    asked: list[str] = []

    async def other_service_only(_url: str, query: str) -> bool:
        asked.append(query)
        return 'service="payment-api"' not in query

    monkeypatch.setattr(
        "nthlayer_generate.cli.validate_slo.validate_metric_exists", other_service_only
    )

    code, doc = _validate_slo(capsys, prometheus_url="http://prometheus.invalid")

    by_name = {r["slo_name"]: r for r in doc["results"]}
    canned = by_name["payment-api-latency-p99"]
    assert canned["found_metrics"] == []
    assert canned["missing_metrics"] == canned["metrics"]
    assert canned["metrics"]
    assert by_name["payment-api-availability"]["missing_metrics"] == []
    assert {f'{m}{{service="payment-api"}}' for m in canned["metrics"]} <= set(asked)
    assert code == 1


def test_a_judgment_slo_is_still_not_counted_found(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The spec's full manifest: its judgment SLOs carry no query and get no
    canned series here, so they have nothing to check (opensrm-zpc2); its
    classical SLOs are still checked."""

    async def exists(_url: str, _metric: str) -> bool:
        return True

    monkeypatch.setattr("nthlayer_generate.cli.validate_slo.validate_metric_exists", exists)
    capsys.readouterr()
    code = validate_slo_command(
        str(V2_EXAMPLES / "service-manifest-full.yaml"),
        output_format="json",
        prometheus_url="http://prometheus.invalid",
    )
    doc = json.loads(capsys.readouterr().out)

    unchecked = [r for r in doc["results"] if r["source"] is None]
    assert {r["slo_name"] for r in unchecked} >= {
        "payment-service-payment-service-reversal_rate",
        "payment-service-payment-service-hcf",
    }
    assert all(r["error"] == "No query to check" for r in unchecked)
    assert all(r["all_found"] is False for r in unchecked)
    assert [r for r in doc["results"] if r["source"] is not None]
    assert code == 0


# --- opensrm-zpc2: alerts evaluate --------------------------------------------


def test_a_query_that_names_no_metric_is_not_checked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def exists(_url: str, _metric: str) -> bool:
        return True

    monkeypatch.setattr("nthlayer_generate.cli.validate_slo.validate_metric_exists", exists)
    text = LEGACY_SPEC.read_text(encoding="utf-8")
    availability = text[
        text.index("          sum(rate(http_requests{") : text.index("  \n  # Latency SLO - p95")
    ]
    service_file = tmp_path / "payment-api.yaml"
    service_file.write_text(text.replace(availability, "          vector(1)\n"))

    capsys.readouterr()
    code = validate_slo_command(
        str(service_file), output_format="json", prometheus_url="http://prometheus.invalid"
    )
    doc = json.loads(capsys.readouterr().out)

    by_name = {r["slo_name"]: r for r in doc["results"]}
    assert by_name["payment-api-availability"]["query"].strip() == "vector(1)"
    # Not checked, so never found (opensrm-zpc2: it used to be all_found).
    assert by_name["payment-api-availability"]["all_found"] is False
    assert code == 2


def test_alerts_evaluate_without_measurements_is_not_healthy(
    capsys: pytest.CaptureFixture[str],
) -> None:
    capsys.readouterr()
    code = alerts_evaluate_command(str(LEGACY_SPEC), output_format="json")
    (result,) = json.loads(capsys.readouterr().out)

    assert code == 2
    assert result["errors"]
    assert result["budgets"] == []


def test_alerts_evaluate_of_a_missing_directory_is_not_healthy(tmp_path: Path) -> None:
    assert alerts_evaluate_command("", path=str(tmp_path / "missing")) == 2


# --- opensrm-zpc2: slo collect and slo list -----------------------------------


class _NoDataProvider:
    """A Prometheus that answers every query with no series."""

    def __init__(self, url: str, username: object = None, password: object = None) -> None:
        pass

    async def get_sli_value(self, query: str) -> None:
        return None


def test_slo_collect_with_no_data_is_not_a_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "nthlayer_generate.providers.prometheus.PrometheusProvider", _NoDataProvider
    )

    code = slo_collect_command(
        "payment-api", prometheus_url="http://prometheus.invalid", service_file=str(LEGACY_SPEC)
    )

    assert code == 1


class _AvailabilityOnlyProvider:
    """A Prometheus with data for payment-api's availability query only."""

    def __init__(self, url: str, username: object = None, password: object = None) -> None:
        pass

    async def get_sli_value(self, query: str) -> float | None:
        return 0.9999 if "http_requests{" in query else None


def test_slo_collect_with_one_slo_unanswered_is_not_a_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    """One SLO measured does not make up for another that got no data."""
    monkeypatch.setattr(
        "nthlayer_generate.providers.prometheus.PrometheusProvider", _AvailabilityOnlyProvider
    )

    code = slo_collect_command(
        "payment-api", prometheus_url="http://prometheus.invalid", service_file=str(LEGACY_SPEC)
    )

    assert code == 1


def test_slo_list_fails_when_no_manifest_loads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    services = tmp_path / "services"
    services.mkdir()
    (services / "broken.yaml").write_text("service: [unclosed\n")
    monkeypatch.chdir(tmp_path)

    assert slo_list_command() == 1


def test_slo_list_names_and_fails_on_a_manifest_it_cannot_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    services = tmp_path / "services"
    services.mkdir()
    (services / "payment-api.yaml").write_text(LEGACY_SPEC.read_text(encoding="utf-8"))
    (services / "broken.yaml").write_text("service: [unclosed\n")
    monkeypatch.chdir(tmp_path)

    assert slo_list_command() == 1


def test_slo_list_of_loadable_manifests_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    services = tmp_path / "services"
    services.mkdir()
    (services / "payment-api.yaml").write_text(LEGACY_SPEC.read_text(encoding="utf-8"))
    monkeypatch.chdir(tmp_path)

    assert slo_list_command() == 0


# --- opensrm-zpc2: lint --------------------------------------------------------
# pint itself is not run here: its presence is stubbed and each file it would
# lint is recorded, which is what the directory walk and the refusals decide.


@pytest.fixture
def linted(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    seen: list[Path] = []

    def lint_file(self: PintLinter, file_path: Path) -> LintResult:
        seen.append(file_path)
        return LintResult(file_path=file_path)

    monkeypatch.setattr("nthlayer_generate.cli.lint.is_pint_available", lambda: True)
    monkeypatch.setattr(PintLinter, "lint_file", lint_file)
    return seen


def test_lint_walks_subdirectories_and_both_suffixes(tmp_path: Path, linted: list[Path]) -> None:
    (tmp_path / "a.yaml").write_text("groups: []\n")
    (tmp_path / "team").mkdir()
    (tmp_path / "team" / "b.yml").write_text("groups: []\n")
    (tmp_path / "notes.txt").write_text("not rules\n")

    (tmp_path / "z.yaml").write_text("groups: []\n")

    assert lint_command(str(tmp_path)) == 0
    # Path order, a subdirectory's files between the top level's.
    assert linted == [tmp_path / "a.yaml", tmp_path / "team" / "b.yml", tmp_path / "z.yaml"]


def test_lint_of_a_directory_with_no_rules_is_not_a_pass(
    tmp_path: Path, linted: list[Path]
) -> None:
    assert lint_command(str(tmp_path)) == 1
    assert linted == []


def test_lint_refuses_a_missing_config(tmp_path: Path, linted: list[Path]) -> None:
    rules = tmp_path / "a.yaml"
    rules.write_text("groups: []\n")

    assert lint_command(str(rules), config=str(tmp_path / "missing.hcl")) == 1
    assert linted == []
