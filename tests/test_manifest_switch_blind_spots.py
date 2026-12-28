"""What the goldens cannot see across the manifest-model switch (opensrm-wo62.1).

Spec §6.3 ("Undetectable by goldens") and the Checkpoint B kill checks name
divergences no golden pins: D6 (``${type}``), D3 (``alerting``), D4
(contracts beyond the single srm/v1 one), G5 at ``validate`` and G1 in the
sloth and dashboard SLI. These tests are the only check on them.

They were first written against the pre-switch consumers (generate's own
manifest stack) and passed unchanged once plan Task 11 moved every consumer
onto nthlayer-common's model. The switch is done, so the pre-switch branches
are gone; the post-switch expectations remain, and where they differ from the
old behaviour it is because the spec sanctions the change (spec §5.2 for
docs/backstage, §6.3 G1 and G5), noted at each test.

Expected values come from shipped examples, the OpenSRM schema and spec, and
documented formats — never from running the code under test. Every fixture
is a shipped file, or a shipped file with a stated edit (source path, the
commit it was last changed in, and what was edited).
"""

from __future__ import annotations

import copy
import importlib.util
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import structlog
import yaml

# The spec repo is a sibling checkout; its location is declared once, in the
# golden corpus.
from golden._corpus import OPENSRM

from nthlayer_generate.alerts.loader import AlertTemplateLoader
from nthlayer_generate.alerts.models import AlertRule
from nthlayer_generate.alerts.validator import SHORT_LIVED_ALERTS
from nthlayer_generate.cli.alerts import (
    alerts_evaluate_command,
    alerts_show_command,
    alerts_test_command,
)
from nthlayer_generate.dashboards.manifest_builder import build_dashboard_from_manifest
from nthlayer_generate.generators.alerts import generate_alerts_from_manifest
from nthlayer_generate.generators.backstage import generate_backstage_entity
from nthlayer_generate.generators.docs import generate_service_docs
from nthlayer_generate.generators.slo_not_evaluable_alerts import (
    ALERT_NAME as SLO_NOT_EVALUABLE,
)
from nthlayer_generate.generators.sloth import generate_sloth_from_manifest
from nthlayer_generate.slos.pipeline import AlertPipeline
from nthlayer_generate.specs.alerting import (
    AlertChannels,
    AlertingConfig,
    ForDuration,
    SpecAlertRule,
    resolve_effective_rules,
)
from nthlayer_generate.specs.contracts import (
    ContractRegistry,
    validate_dependency_expectations,
    validate_transitive_feasibility,
)
from nthlayer_generate.specs.validator import validate_service_file

REPO = Path(__file__).resolve().parents[1]
EX = REPO / "examples"

# Shipped inputs. Commits are each file's last change at the time of writing.
UAT_SRM = EX / "uat" / "payment-api.reliability.yaml"  # 9e3b2aa
UAT_LEGACY = EX / "uat" / "payment-api.yaml"  # 6e71305 — the one `kind: Alerts` example
API_BASIC = EX / "opensrm" / "api-basic.reliability.yaml"  # f252974
API_CRITICAL = EX / "opensrm" / "api-critical.reliability.yaml"  # f252974
LEGACY_WITH_DEPS = EX / "services" / "payment-api-with-deps.yaml"  # 0331eff
V2_API_FULL = OPENSRM / "spec" / "v2" / "examples" / "migration" / "api-full-v2.yaml"  # 0530688


def load(path: Path) -> Any:
    """Load *path* with nthlayer-common's loader, which every consumer now uses."""
    from nthlayer_common.manifest import load_manifest

    return load_manifest(path, suppress_deprecation_warning=True)


def parsed_alerting(manifest: Any) -> AlertingConfig | None:
    """The manifest's parsed alerting block, parsed at use rather than at load (D3)."""
    from nthlayer_generate.specs.alerting import manifest_alerting

    return manifest_alerting(manifest)


def test_retired_manifest_stack_is_absent() -> None:
    retired = [
        m
        for m in ("manifest", "loader", "opensrm_parser")
        if importlib.util.find_spec(f"nthlayer_generate.specs.{m}") is not None
    ]
    assert retired == []


def _read(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _write(directory: Path, name: str, data: Any) -> Path:
    path = directory / name
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def _with_both_query_forms(slo: dict[str, Any], query: str) -> None:
    """Put *query* in both srm/v1 query forms.

    generate's former parser read only a top-level ``query`` (the deleted
    specs/opensrm_parser.py, historical); common's reads only
    ``indicator.query`` (nthlayer_common parser/v1.py, opensrm-0i5h). The
    switch commit moved the shipped UAT example to the nested form (spec
    §4.2); the fixtures still carry the identical text in both places, so
    the query never differs from the shipped one.
    """
    slo["query"] = query
    slo["indicator"] = {"query": query}


# =============================================================================
# D6 — `${type}` substitutes the AUTHORED spelling (spec §4.1, §6.3)
# =============================================================================

# nthlayer-common's documented input aliases (SERVICE_TYPE_ALIASES,
# nthlayer_common/manifest/models.py; spec §7 "common's SERVICE_TYPE_ALIASES,
# the documented input conveniences"), and the spelling each resolves to.
ALIAS_RESOLVES_TO = {
    "background-job": "worker",
    "pipeline": "batch",
    "web": "x-web",
}


def _type_templated_manifest(directory: Path, authored: str) -> Path:
    """examples/uat/payment-api.reliability.yaml @9e3b2aa, edited.

    Edits: ``spec.type`` -> *authored*; every ``service="payment-api"``
    selector in both SLO queries gains ``,svc_type="${type}"`` (the README's
    documented example, "If you author `type: web` and query
    `svc_type="${type}"`, you still get `svc_type="web"`"); each query is
    carried in both srm/v1 query forms (see _with_both_query_forms).
    """
    data = _read(UAT_SRM)
    data["spec"]["type"] = authored
    for slo in data["spec"]["slos"].values():
        # The shipped example moved query under indicator in a705e5a (spec §4.2, opensrm-0i5h).
        query = slo["indicator"]["query"].replace(
            'service="payment-api"', 'service="payment-api",svc_type="${type}"'
        )
        _with_both_query_forms(slo, query)
    return _write(directory, "payment-api.reliability.yaml", data)


# A collection-time list that came out empty would skip its tests, not fail them.
assert sorted(ALIAS_RESOLVES_TO)


@pytest.mark.parametrize("authored", sorted(ALIAS_RESOLVES_TO))
def test_sloth_sli_query_gets_the_authored_type_and_labels_get_the_resolved(
    authored: str, tmp_path: Path
) -> None:
    resolved = ALIAS_RESOLVES_TO[authored]
    manifest = load(_type_templated_manifest(tmp_path, authored))

    result = generate_sloth_from_manifest(manifest, tmp_path / "out")
    assert result.success and result.output_file, result.error
    spec = _read(result.output_file)

    # The emitted label carries the canonical spelling (README "Upgrading":
    # "the `type` label on generated Sloth rules" becomes x-web).
    assert spec["labels"]["type"] == resolved

    # Every SLI query matches existing series with the authored spelling.
    queries = [q for slo in spec["slos"] for q in slo["sli"]["events"].values() if q]
    assert queries, "no SLI query rendered; the check below would be vacuous"
    for query in queries:
        assert "${type}" not in query
        assert f'svc_type="{authored}"' in query
        assert f'svc_type="{resolved}"' not in query


# =============================================================================
# D3 — the `alerting` block: valid, missing, malformed (spec §5.2)
# =============================================================================

# The documented alerting format: the `kind: Alerts` resource of
# examples/uat/payment-api.yaml @6e71305 (the shipped example of the block),
# plus `for_duration` from docs/plans/2026-03-10-alert-for-budget-policy.md
# @f5cd744 Task 2 (`for_duration: {page: 1m, ticket: 10m}`; defaults 2m/15m
# when absent).
FOR_DURATION = {"page": "1m", "ticket": "10m"}


def _documented_alerts_block() -> dict[str, Any]:
    resources = _read(UAT_LEGACY)["resources"]
    (block,) = [r["spec"] for r in resources if r["kind"] == "Alerts"]
    return copy.deepcopy(block)  # type: ignore[no-any-return]


def _documented_rules() -> list[SpecAlertRule]:
    # The three rules of examples/uat/payment-api.yaml's Alerts resource.
    return [
        SpecAlertRule("budget-warning", "budget_threshold", "availability", 0.75, "warning"),
        SpecAlertRule("budget-critical", "budget_threshold", "availability", 0.90, "critical"),
        SpecAlertRule("high-burn", "burn_rate", "*", 3.0, "warning"),
    ]


def _srm_with_alerting(directory: Path, block: Any) -> Path:
    """examples/opensrm/api-critical.reliability.yaml @f252974, plus
    ``spec.alerting: <block>`` (srm/v1 reads it there: common parser/v1.py:124;
    generate's former parser, since deleted, did the same)."""
    data = _read(API_CRITICAL)
    data["spec"]["alerting"] = block
    return _write(directory, "payment-api.reliability.yaml", data)


def _srm_valid(directory: Path) -> Path:
    block = _documented_alerts_block()
    block["for_duration"] = dict(FOR_DURATION)
    return _srm_with_alerting(directory, block)


def _srm_missing(directory: Path) -> Path:
    # examples/opensrm/api-critical.reliability.yaml @f252974, unedited (it has
    # no alerting block), copied so it sits where _srm_valid writes.
    return _write(directory, "payment-api.reliability.yaml", _read(API_CRITICAL))


def _srm_malformed(directory: Path) -> Path:
    # Review Focus 6's malformed block: a list where a mapping belongs.
    return _srm_with_alerting(directory, [1])


def _legacy_valid(directory: Path) -> Path:
    return UAT_LEGACY  # shipped, with its `kind: Alerts` resource


# SLO names each fixture declares (from the files), and its tier.
API_CRITICAL_SLOS = ["availability", "latency", "error_rate"]
UAT_LEGACY_SLOS = ["availability", "latency-p95"]

# case id -> (fixture, tier, slo names, expected parsed config or None)
ALERTING_CASES: dict[str, tuple[Any, str, list[str], AlertingConfig | None]] = {
    "srm-valid": (
        _srm_valid,
        "critical",
        API_CRITICAL_SLOS,
        AlertingConfig(
            channels=AlertChannels(slack_webhook="${NTHLAYER_SLACK_WEBHOOK_ALERT}"),
            rules=_documented_rules(),
            auto_rules=False,
            for_duration=ForDuration(**FOR_DURATION),
        ),
    ),
    "legacy-valid": (
        _legacy_valid,
        "critical",
        UAT_LEGACY_SLOS,
        AlertingConfig(
            channels=AlertChannels(slack_webhook="${NTHLAYER_SLACK_WEBHOOK_ALERT}"),
            rules=_documented_rules(),
            auto_rules=False,
            for_duration=ForDuration(page="2m", ticket="15m"),  # documented defaults
        ),
    ),
    "srm-missing": (_srm_missing, "critical", API_CRITICAL_SLOS, None),
}


ALERTS_PAGE = REPO / "docs-site" / "commands" / "alerts.md"
TIER_TABLE_HEADING = "#### Tier default rules"
TIER_TABLE_HEADER = "| Tier | Rule | Type | Threshold | Severity |"


def _documented_tier_defaults() -> dict[str, list[tuple[str, str, float, str]]]:
    """The "Tier default rules" table of docs-site/commands/alerts.md, by tier:
    (rule name, type, threshold, severity) in the table's order."""
    text = ALERTS_PAGE.read_text(encoding="utf-8")
    assert text.count(TIER_TABLE_HEADING) == 1, f"{ALERTS_PAGE}: no single {TIER_TABLE_HEADING!r}"
    section = text.split(TIER_TABLE_HEADING, 1)[1]
    lines = section[section.index(TIER_TABLE_HEADER) :].splitlines()
    table: dict[str, list[tuple[str, str, float, str]]] = {}
    for line in lines[2:]:  # past the header and its |---| separator
        if not line.startswith("|"):
            break
        tier, rule, rule_type, threshold, severity = (
            cell.strip() for cell in line.strip("|").split("|")
        )
        table.setdefault(tier, []).append(
            (rule.strip("`"), rule_type.strip("`"), float(threshold), severity)
        )
    return table


DOCUMENTED_TIER_DEFAULTS = _documented_tier_defaults()
# An empty or partial parse would make the missing-block expectation vacuous.
assert set(DOCUMENTED_TIER_DEFAULTS) == {"critical", "high", "standard", "low"}


DOCUMENTED_TIERS = sorted(DOCUMENTED_TIER_DEFAULTS)
assert DOCUMENTED_TIERS


@pytest.mark.parametrize("tier", DOCUMENTED_TIERS)
def test_each_tier_gets_the_documented_default_rules(tier: str) -> None:
    # The alerting cases below cover only the critical tier; this pins every
    # row of the documented table against what generate puts in force.
    rules = resolve_effective_rules(AlertingConfig(), tier, ["availability"])
    assert [(r.name, r.type, r.threshold, r.severity) for r in rules] == DOCUMENTED_TIER_DEFAULTS[
        tier
    ]
    assert {r.slo for r in rules} == {"availability"}


def _expected_effective_rules(case: str) -> Counter[tuple[str, str, float, str]]:
    """(name, slo, threshold, severity) of the rules that should be in force.

    Valid blocks: the explicit rules, a ``slo: "*"`` rule once per SLO
    (SpecAlertRule: "SLO name or '*' for all"), and nothing auto-generated
    because the block sets ``auto_rules: false``. Missing block: the tier's
    default rules for every SLO, read from the "Tier default rules" table of
    docs-site/commands/alerts.md (opensrm-njrn), so a change to the defaults
    that the docs do not make fails here.
    """
    _fixture, tier, slos, config = ALERTING_CASES[case]
    if config is None:
        return Counter(
            (name, slo, threshold, severity)
            for name, _type, threshold, severity in DOCUMENTED_TIER_DEFAULTS[tier]
            for slo in slos
        )
    out: Counter[tuple[str, str, float, str]] = Counter()
    for rule in config.rules:
        for slo in slos if rule.slo == "*" else [rule.slo]:
            out[(rule.name, slo, rule.threshold, rule.severity)] += 1
    return out


@pytest.fixture(autouse=True)
def _no_webhook_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # The documented block references ${NTHLAYER_SLACK_WEBHOOK_ALERT}; keep it
    # unresolved so no run depends on (or reaches) a real webhook.
    monkeypatch.delenv("NTHLAYER_SLACK_WEBHOOK_ALERT", raising=False)


# A collection-time list that came out empty would skip its tests, not fail them.
assert sorted(ALERTING_CASES)


@pytest.mark.parametrize("case", sorted(ALERTING_CASES))
def test_alerting_block_parses_to_the_documented_config(case: str, tmp_path: Path) -> None:
    fixture, _tier, _slos, expected = ALERTING_CASES[case]
    assert parsed_alerting(load(fixture(tmp_path))) == expected


@pytest.mark.parametrize("case", sorted(ALERTING_CASES))
def test_pipeline_evaluates_the_rules_the_block_puts_in_force(case: str, tmp_path: Path) -> None:
    fixture = ALERTING_CASES[case][0]
    result = AlertPipeline().evaluate_service(load(fixture(tmp_path)), simulate_burn_pct=50.0)
    assert result.rules_evaluated == sum(_expected_effective_rules(case).values())


@pytest.mark.parametrize("case", sorted(ALERTING_CASES))
def test_alerts_show_lists_the_rules_the_block_puts_in_force(
    case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = ALERTING_CASES[case][0](tmp_path)
    capsys.readouterr()
    assert alerts_show_command(str(path), output_format="json") == 0
    shown = json.loads(capsys.readouterr().out)
    assert Counter(
        (r["name"], r["slo"], r["threshold"], r["severity"]) for r in shown
    ) == _expected_effective_rules(case)


@pytest.mark.parametrize("case", sorted(ALERTING_CASES))
def test_alerts_evaluate_counts_the_rules_the_block_puts_in_force(
    case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = ALERTING_CASES[case][0](tmp_path)
    capsys.readouterr()
    alerts_evaluate_command(str(path), output_format="json")
    (result,) = json.loads(capsys.readouterr().out)
    assert result["rules_evaluated"] == sum(_expected_effective_rules(case).values())


# Exit codes (docs-site/commands/alerts.md): 0 healthy, 1 warning, 2 critical.
# At 80% of the budget consumed:
#   valid blocks  budget-warning (0.75, warning) fires, budget-critical (0.90)
#                 does not, and high-burn (burn rate 3.0) does not, because the
#                 simulated burn rate is 80/50 = 1.6 (slos/pipeline.py
#                 _calculate_budget, ">50% -> >1x"). Worst is warning, so 1.
#   missing block the critical tier's defaults include a critical
#                 budget_threshold at 0.75 (alerts.md, Tier default rules), which fires,
#                 so 2.
# Matches the Checkpoint B goldens cli_alerts_test uat__payment-api (1) and
# opensrm__api-critical.reliability (2).
ALERTS_TEST_EXIT = {"srm-valid": 1, "legacy-valid": 1, "srm-missing": 2}


@pytest.mark.parametrize("case", sorted(ALERTING_CASES))
def test_alerts_test_exit_code_follows_the_block(case: str, tmp_path: Path) -> None:
    path = ALERTING_CASES[case][0](tmp_path)
    exit_code = alerts_test_command(str(path), simulate_burn=80.0)
    assert exit_code == ALERTS_TEST_EXIT[case]


GENERATE_ALERTS_PAGE = REPO / "docs-site" / "commands" / "generate-alerts.md"
DURATIONS_HEADING = "## Alert durations (`for`)"
RAISE_SENTENCE = "Either way, a `for` of "
EMPTY_FOR_CLAUSE = "or a template's empty `for`"


def _documented_durations() -> tuple[dict[str, str], list[str], str]:
    """From generate-alerts.md's "Alert durations (for)" section: the
    for_duration defaults by key, the durations raised to a minimum, and
    that minimum (opensrm-njrn)."""
    text = GENERATE_ALERTS_PAGE.read_text(encoding="utf-8")
    assert text.count(DURATIONS_HEADING) == 1, (
        f"{GENERATE_ALERTS_PAGE}: no single {DURATIONS_HEADING!r}"
    )
    section = text.split(DURATIONS_HEADING, 1)[1].split("\n## ", 1)[0]
    defaults: dict[str, str] = {}
    for line in section.splitlines():
        cells = (
            [c.strip().strip("`") for c in line.strip("|").split("|")]
            if line.startswith("| `")
            else []
        )
        if cells and cells[0].startswith("for_duration."):
            defaults[cells[0].removeprefix("for_duration.")] = cells[2]
    assert section.count(RAISE_SENTENCE) == 1, "the raise rule sentence is missing or repeated"
    rule = section.split(RAISE_SENTENCE, 1)[1].split("\n", 1)[0]
    raised_from = rule.split(" (from", 1)[0].replace("`", "").split(" or ")
    if EMPTY_FOR_CLAUSE in rule:
        raised_from.append("")
    minimum = rule.split("is raised to `", 1)[1].split("`", 1)[0]
    return defaults, raised_from, minimum


DOCUMENTED_FOR_DEFAULTS, DOCUMENTED_RAISED_FROM, DOCUMENTED_MINIMUM_FOR = _documented_durations()
# A parse that came out empty would make the checks below vacuous.
assert set(DOCUMENTED_FOR_DEFAULTS) == {"page", "ticket"}
assert DOCUMENTED_RAISED_FROM and DOCUMENTED_MINIMUM_FOR


def test_for_duration_defaults_are_the_documented_ones() -> None:
    fd = ForDuration()
    assert {"page": fd.page, "ticket": fd.ticket} == DOCUMENTED_FOR_DEFAULTS


# Fixed candidates, checked both ways: each is raised exactly when the page
# lists it, so the page can neither claim a value the code leaves alone nor
# leave out one the code raises. "5m" stands for an ordinary duration.
FOR_CANDIDATES = ["0m", "0s", "0h", "0", "", "5m"]
assert set(DOCUMENTED_RAISED_FROM) <= set(FOR_CANDIDATES), DOCUMENTED_RAISED_FROM


@pytest.mark.parametrize("duration", FOR_CANDIDATES)
def test_a_for_is_raised_exactly_when_the_page_says(duration: str) -> None:
    alert = AlertRule(name="ZeroFor", expr="up == 0", duration=duration, severity="critical")
    fixed, _result = alert.validate_and_fix()
    raised = fixed.duration == DOCUMENTED_MINIMUM_FOR and duration != DOCUMENTED_MINIMUM_FOR
    assert raised == (duration in DOCUMENTED_RAISED_FROM), (duration, fixed.duration)


@pytest.mark.parametrize("case", sorted(ALERTING_CASES))
def test_generated_alert_for_durations_follow_the_block(case: str, tmp_path: Path) -> None:
    """for_duration overrides each alert's ``for`` by severity: page for
    critical, ticket otherwise (docs/plans/2026-03-10-alert-for-budget-policy.md:
    "overrides AlertRule.duration by severity"). With no block, each alert
    keeps its template's own duration — except a zero or empty template
    ``for``, which is raised to the 1m minimum unless the alert's condition
    lasts a minute or less.

    Both rules, and the page/ticket defaults, are documented in
    docs-site/commands/generate-alerts.md, "Alert durations (for)"
    (opensrm-njrn), and read from there (_documented_durations). The
    no-block case reads each template's own duration from
    AlertTemplateLoader, as that section says it is kept."""
    config = ALERTING_CASES[case][3]
    generated = generate_alerts_from_manifest(load(ALERTING_CASES[case][0](tmp_path)), quiet=True)
    # SLONotEvaluable is not a template alert: for_duration never applies to
    # it (design D4, as for the judgment-threshold alerts; opensrm-r0bx
    # ruling 2 fixes it at info, for 1h), with or without a block.
    not_evaluable = [a for a in generated if a.name == SLO_NOT_EVALUABLE]
    assert not_evaluable, "the manifest's SLOs should each have one"
    assert {(a.severity, a.duration) for a in not_evaluable} == {("info", "1h")}
    alerts = [a for a in generated if a.name != SLO_NOT_EVALUABLE]
    assert alerts, "no alerts generated; the check below would be vacuous"

    if config is not None:
        fd = config.for_duration
        for alert in alerts:
            expected = fd.page if alert.severity == "critical" else fd.ticket
            assert alert.duration == expected, alert.name
    else:
        loader = AlertTemplateLoader()
        template = {
            (a.technology, a.name): a.duration
            for tech in {a.technology for a in alerts}
            for a in loader.load_technology(tech)
        }
        assert {a.duration for a in alerts} - set(DOCUMENTED_FOR_DEFAULTS.values()), (
            "every template duration equals a for_duration default, so this case "
            "cannot tell 'no block' from 'block without for_duration'"
        )
        for alert in alerts:
            own = template[(alert.technology, alert.name)]
            raised = own in DOCUMENTED_RAISED_FROM and alert.name not in SHORT_LIVED_ALERTS
            assert alert.duration == (DOCUMENTED_MINIMUM_FOR if raised else own), alert.name


# --- malformed: fails where it is used, at every use site --------------------
#
# Before the switch generate parses `alerting` at load, so the load raises.
# After it, load succeeds and the use site's parse raises. The observable is
# the same either way: using the manifest at an alerting site raises
# parse_alerting_config's AttributeError on a non-mapping block. (That a
# crash, not a ValueError, is today's behaviour is pinned here, not endorsed.)


def _pipeline(path: Path) -> None:
    AlertPipeline().evaluate_service(load(path), simulate_burn_pct=50.0)


def _generate_alerts(path: Path) -> None:
    generate_alerts_from_manifest(load(path), quiet=True)


def _show(path: Path) -> None:
    alerts_show_command(str(path), output_format="json")


def _evaluate(path: Path) -> None:
    alerts_evaluate_command(str(path), output_format="json")


def _test(path: Path) -> None:
    alerts_test_command(str(path))


@pytest.mark.parametrize(
    "use", [_pipeline, _generate_alerts, _show, _evaluate, _test], ids=lambda f: f.__name__
)
def test_malformed_block_fails_at_every_alerting_use_site(use: Any, tmp_path: Path) -> None:
    with pytest.raises(AttributeError):
        use(_srm_malformed(tmp_path))


# --- docs and backstage: the one sanctioned difference (spec §5.2, RF 6) ------


def _strip(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        return {k: _strip(v, key) for k, v in value.items() if k != key}
    if isinstance(value, list):
        return [_strip(v, key) for v in value]
    return value


def test_docs_and_backstage_ignore_a_valid_alerting_block(tmp_path: Path) -> None:
    """``alerting`` is not an input to docs or backstage: a valid block and no
    block produce the same documents, on both sides of the switch. Both
    fixtures are written to the same path in turn, so the entity's
    ``serviceManifest`` link is equal too."""
    outputs = []
    for name, fixture in (("valid", _srm_valid), ("missing", _srm_missing)):
        path = fixture(tmp_path)
        docs = generate_service_docs(
            path, tmp_path / name / "docs", include_adr=True, include_api=True
        )
        stage = generate_backstage_entity(path, tmp_path / name / "backstage")
        assert docs.success, docs.error
        assert stage.success and stage.output_file, stage.error
        readme = (tmp_path / name / "docs" / "README.md").read_text(encoding="utf-8")
        entity = _strip(json.loads(stage.output_file.read_text(encoding="utf-8")), "generatedAt")
        outputs.append((readme, entity))
    assert outputs[0] == outputs[1]


def test_malformed_block_at_docs_and_backstage(tmp_path: Path) -> None:
    """Accepted, because load no longer parses ``alerting`` and neither generator
    reads it (spec §5.2, Review Focus 6). The former loader rejected it at load."""
    path = _srm_malformed(tmp_path)
    docs = generate_service_docs(path, tmp_path / "docs")
    stage = generate_backstage_entity(path, tmp_path / "backstage")
    assert docs.success, docs.error
    assert stage.success, stage.error


# =============================================================================
# D4 — contracts (OpenSRM v1 §6.2-6.3, §11.3; v2 `spec.contracts`)
# =============================================================================
#
# srm/v1 declares ONE contract: opensrm/spec/v1/schema.json @d39818b,
# #/definitions/Spec/properties/contract -> #/definitions/Contract
# (availability is a Ratio, 0-1). v2 declares a LIST:
# opensrm/spec/v2/schema.json @d114d3d,
# #/definitions/ServiceManifest/properties/spec/properties/contracts/items ->
# #/definitions/Contract (name, promise.availability Ratio). Spec v1 §11.3:
# "Dependency expectation check — Warn if expects > provider promises".
#
# Dependency expectations use the shipped examples' form (`name`, `critical`,
# `slo.availability` in percent; examples/opensrm/api-critical.reliability.yaml),
# because both loaders read that form. NOTE: the v1 schema's own
# Dependency shape (`service`, `expects.availability`) is read by neither
# loader — a schema-valid dependency is dropped (reported with this task).


def _consumer(directory: Path, deps: list[dict[str, Any]], name: str = "consumer.yaml") -> Path:
    """examples/opensrm/api-basic.reliability.yaml @f252974 (service user-api),
    plus ``spec.dependencies: <deps>``."""
    data = _read(API_BASIC)
    data["spec"]["dependencies"] = deps
    return _write(directory, name, data)


def _dep(name: str, availability_pct: float | None = None) -> dict[str, Any]:
    dep: dict[str, Any] = {"name": name, "type": "api", "critical": True}
    if availability_pct is not None:
        dep["slo"] = {"availability": availability_pct}
    return dep


# PROVENANCE LIMIT: warnings are plain strings, so the two predicates below
# match substrings of contracts.py's messages. They detect a warning appearing
# or disappearing across the switch; a reworded message turns them red, which
# is a signal to re-check, not a behaviour change.
def _exceeds(warnings: list[str], dep: str) -> list[str]:
    return [w for w in warnings if f"'{dep}'" in w and "exceeds provider contract" in w]


def _no_contract(warnings: list[str], dep: str) -> list[str]:
    return [w for w in warnings if f"'{dep}'" in w and "has no contract" in w]


def test_srm_v1_contract_is_registered_under_its_service() -> None:
    # api-critical's `contract: {availability: 0.999, ...}`, service payment-api.
    registry = ContractRegistry.from_manifests([load(API_CRITICAL)])
    assert registry.services == ["payment-api"]
    assert registry.has_contract("payment-api")


def test_srm_v1_contract_bounds_a_dependency_expectation(tmp_path: Path) -> None:
    # Promise 0.999 = 99.9%. Expecting 99.95% exceeds it; expecting 99.9% does
    # not (spec §11.3: warn if expects > promises). A critical dependency with
    # no registered contract is warned about separately.
    registry = ContractRegistry.from_manifests([load(API_CRITICAL)])

    over = load(_consumer(tmp_path, [_dep("payment-api", 99.95), _dep("ledger-api")]))
    warnings = validate_dependency_expectations(over, registry)
    assert len(_exceeds(warnings, "payment-api")) == 1
    assert len(_no_contract(warnings, "ledger-api")) == 1
    assert len(warnings) == 2

    at = load(_consumer(tmp_path, [_dep("payment-api", 99.9)], name="at.yaml"))
    assert validate_dependency_expectations(at, registry) == []


def test_srm_v1_contract_transitive_feasibility_names_the_unknown_dependency() -> None:
    # api-critical promises 0.999 and has two critical dependencies:
    # postgres-primary (slo.availability 99.99 -> 0.9999) and stripe-api (no
    # expectation, not in the registry). The serial chain is 0.9999 >= 0.999,
    # so the promise is feasible; stripe-api is unknown (spec §11.3, MAY).
    manifest = load(API_CRITICAL)
    registry = ContractRegistry.from_manifests([manifest])
    warnings = validate_transitive_feasibility(manifest, registry)
    assert len(warnings) == 1
    assert "'stripe-api'" in warnings[0]
    assert "unknown availability" in warnings[0]


def _two_contract_provider(directory: Path) -> Path:
    """opensrm/spec/v2/examples/migration/api-full-v2.yaml @0530688 (service
    payment-api, one contract at availability 0.9995), plus a SECOND contract:
    a copy of the first renamed ``payment-api-bulk`` with availability 0.99.
    No spec example declares two contracts; the example's own comment says
    why the list exists: "a service may promise different things on
    different APIs"."""
    data = _read(V2_API_FULL)
    second = copy.deepcopy(data["spec"]["contracts"][0])
    second["name"] = "payment-api-bulk"
    second["promise"]["availability"] = 0.99
    data["spec"]["contracts"].append(second)
    return _write(directory, "payment-api.yaml", data)


def test_multi_contract_provider_is_bounded_by_its_weakest_promise(tmp_path: Path) -> None:
    """Spec §5.2: provider availability is the minimum promise over the
    service's contracts. Promises 0.9995 and 0.99: expecting 99.5% exceeds the
    weaker one (99.0%) though not the stronger (99.95%), so it warns.
    """
    from nthlayer_common.manifest import load_manifest

    provider = load_manifest(_two_contract_provider(tmp_path))
    assert [c.promise.availability for c in provider.contracts] == [0.9995, 0.99]
    registry = ContractRegistry.from_manifests([provider])
    assert registry.has_contract("payment-api")

    consumer = load_manifest(_consumer(tmp_path, [_dep("payment-api", 99.5)]))
    warnings = validate_dependency_expectations(consumer, registry)
    assert len(_exceeds(warnings, "payment-api")) == 1
    assert len(warnings) == 1


# =============================================================================
# G5 — legacy dependencies and the critical-dependency-without-contract check
# =============================================================================
#
# examples/services/payment-api-with-deps.yaml @0331eff (shipped) declares, in
# the legacy Dependencies format (documentation/SCHEMA.md, "Dependencies"):
#   databases: postgres-main (criticality high), redis-cache (medium)
#   services:  auth-service (criticality high)
# Both loaders map criticality critical/high to a critical dependency.
# Spec §6.3 G5: before the switch generate's legacy loader does not read
# `services`; after it, common's does.


def test_legacy_critical_dependencies_without_contract_are_warned() -> None:
    manifest = load(LEGACY_WITH_DEPS)
    warnings = validate_dependency_expectations(manifest, ContractRegistry())

    expected = {"postgres-main", "auth-service"}
    warned = {
        d for d in ("postgres-main", "redis-cache", "auth-service") if _no_contract(warnings, d)
    }
    assert warned == expected
    assert len(warnings) == len(expected)


def test_validate_never_runs_contract_checks_on_a_legacy_file() -> None:
    """``validate`` routes only srm/v1 (and, after the switch, v2) to the
    manifest path (specs/validator.py:107-118; spec §5.2 "validator"). A
    legacy file loads through nthlayer-common (opensrm-wo62.4.19) but keeps
    only its resource-level checks, so it gets no dependency or contract
    check on either side of the switch — so G5's "validate
    ('critical dependency has no contract')" entry in spec §6.3 cannot show
    at ``validate``; it shows only where the check runs (test above)."""
    result = validate_service_file(
        LEGACY_WITH_DEPS, contract_registry=ContractRegistry(), validate_filename=False
    )
    # validate really parsed the file. Without this, an early failure would
    # trivially satisfy "no contract warning".
    assert result.valid, result.errors
    assert result.service == "payment-api"
    # At least the file's own resources; its `template: critical-api` adds
    # the template's resources on top.
    assert result.resource_count >= len(_read(LEGACY_WITH_DEPS)["resources"])
    assert not [w for w in result.warnings + result.errors if "contract" in w]


# =============================================================================
# G1 — explicit vs absent SLO `type` in the sloth and dashboard SLI
# =============================================================================
#
# examples/uat/payment-api.reliability.yaml @9e3b2aa declares
# `availability` (type: availability) and `latency-p95` (type: latency).
# Spec §6.3 G1: before the switch an absent type stays None; after it,
# common infers it — and the sloth SLI branch changes "where the name was not
# an exact type (e.g. latency-p95 -> latency branch)". `availability` is an
# exact type name, so it must not change.


def _uat(directory: Path, *, explicit_type: bool) -> Path:
    """examples/uat/payment-api.reliability.yaml @9e3b2aa; queries carried in
    both srm/v1 forms (_with_both_query_forms); with ``explicit_type=False``
    each SLO's ``type:`` line removed."""
    data = _read(UAT_SRM)
    for slo in data["spec"]["slos"].values():
        _with_both_query_forms(slo, slo["indicator"]["query"])
        if not explicit_type:
            del slo["type"]
    name = "explicit" if explicit_type else "absent"
    target = directory / name
    target.mkdir()
    return _write(target, "payment-api.reliability.yaml", data)


def _sloth_slis(path: Path, out: Path) -> dict[str, dict[str, str]]:
    result = generate_sloth_from_manifest(load(path), out)
    assert result.success and result.output_file, result.error
    return {s["name"]: s["sli"]["events"] for s in _read(result.output_file)["slos"]}


def test_sloth_availability_sli_does_not_depend_on_an_explicit_type(tmp_path: Path) -> None:
    explicit = _sloth_slis(_uat(tmp_path, explicit_type=True), tmp_path / "e")
    absent = _sloth_slis(_uat(tmp_path, explicit_type=False), tmp_path / "a")
    assert absent["availability"] == explicit["availability"]

    # Documented availability form (docs-site/commands/generate-slo.md): an
    # events SLI whose total_query is the ratio's denominator.
    query = _read(UAT_SRM)["spec"]["slos"]["availability"]["indicator"]["query"]
    # Its range is Sloth's per-window variable (opensrm-t6rb).
    denominator = query.split("/")[1].strip().replace("[5m]", "[{{.window}}]")
    assert explicit["availability"]["total_query"].strip() == denominator


def test_sloth_latency_slo_with_and_without_an_explicit_type(tmp_path: Path) -> None:
    # latency-p95 declares no threshold_ms, so the recording rules give it no
    # budget and Sloth leaves it out (opensrm-h66s).
    # G1: `latency-p95` is inferred `latency` -- the declared form -- so it is
    # left out for the same reason either way.
    reasons = {}
    for explicit_type in (True, False):
        name = "e" if explicit_type else "a"
        with structlog.testing.capture_logs() as logs:
            slis = _sloth_slis(_uat(tmp_path, explicit_type=explicit_type), tmp_path / name)
        assert "latency-p95" not in slis
        reasons[explicit_type] = [
            e["reason"]
            for e in logs
            if e["event"] == "sloth_slo_skipped" and e["slo"] == "latency-p95"
        ]
    assert reasons[True] == reasons[False] == ["latency_bound_not_declared"]


def test_dashboard_slo_panels_do_not_depend_on_an_explicit_type(tmp_path: Path) -> None:
    """The SLO's type reaches the dashboard only as a field the panel builder
    never reads: a panel plots the SLO's declared query
    (documentation/OBSERVABILITY.md, "SLO Panels — auto-generated from SLO
    resources"). So spec §6.3 G1's "dashboard indicator type" change has no
    observable effect, on either side of the switch."""
    explicit = build_dashboard_from_manifest(load(_uat(tmp_path, explicit_type=True)))
    absent = build_dashboard_from_manifest(load(_uat(tmp_path, explicit_type=False)))
    assert absent == explicit

    slos = _read(UAT_SRM)["spec"]["slos"]
    panels = {p.get("title"): p for p in explicit["dashboard"]["panels"]}
    for name, slo in slos.items():
        assert [t["expr"] for t in panels[name]["targets"]] == [slo["indicator"]["query"]]
