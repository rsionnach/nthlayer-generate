"""The warning for an error query that is still the numerator (opensrm-7wzp).

generators/sloth.py splits a one-query availability indicator into good and
total only when it is one vector over one vector (opensrm-2no9). Any other
shape keeps the base fallback: the numerator, which for a good-over-total
query is the good events, so Sloth counts every success as an error. These
tests pin that the fallback is reported, as a structured event naming the SLO
and manifest, and that nothing else is.

Fixture provenance: the manifests are shipped examples (generate's
examples/services/search-api.yaml and the OpenSRM spec's worker.yaml). The
fallback shapes are the ones tests/test_sloth_events_evaluated.py derives from
Prometheus's binary-operator precedence, string literals and number literals;
each is written into a shipped SLO with dataclasses.replace.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest
import structlog
from golden._corpus import V2_EXAMPLES
from nthlayer_common.manifest import ReliabilityManifest, load_manifest

from nthlayer_generate.generators.sloth import _extract_error_query, generate_sloth_from_manifest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SEARCH_API = EXAMPLES / "services" / "search-api.yaml"
ADMIN_DASHBOARD = EXAMPLES / "services" / "admin-dashboard-api.yaml"
WORKER = V2_EXAMPLES / "services" / "worker.yaml"
EVENT = "sloth_error_query_is_the_numerator"

ONE_OVER_ONE = (
    "declare good and total queries, or write the indicator as one vector over one vector"
)
MOVE_THE_MATCHER = "declare good and total queries, or put the code!~ matcher in the numerator"

GOOD = 'sum(rate(http_requests_total{service="search-api",status="200"}[5m]))'
TOTAL = 'sum(rate(http_requests_total{service="search-api"}[5m]))'


def test_the_fixtures_exist() -> None:
    for path in (SEARCH_API, ADMIN_DASHBOARD, WORKER):
        assert path.is_file(), path


def _load(path: Path) -> ReliabilityManifest:
    return load_manifest(path, suppress_deprecation_warning=True)


def _with_query(manifest: ReliabilityManifest, slo_name: str, query: str) -> ReliabilityManifest:
    slos = [
        dataclasses.replace(s, indicator_query=query) if s.name == slo_name else s
        for s in manifest.slos
    ]
    assert [s.name for s in slos if s.indicator_query == query] == [slo_name]
    return dataclasses.replace(manifest, slos=slos)


def _fallback_events(manifest: ReliabilityManifest, out: Path) -> list[dict[str, Any]]:
    with structlog.testing.capture_logs() as logs:
        result = generate_sloth_from_manifest(manifest, out)
    assert result.success, result.error
    return [entry for entry in logs if entry["event"] == EVENT]


@pytest.mark.parametrize(
    "query",
    [
        f"{GOOD} / {TOTAL} * 100",
        f"{GOOD} / {TOTAL} or vector(1)",
        f"1 - {GOOD} / {TOTAL}",
        f"{GOOD} / 100",
        f"100 / {TOTAL}",
        f"{GOOD} / (60 * 5)",
        'sum(rate(http_requests_total{handler="/api/v1/query",status="200"}[5m]))'
        ' / sum(rate(http_requests_total{handler="/api/v1/query"}[5m]))',
        "service:availability:ratio_rate5m",
        # The `code!~` conversion rewrites the numerator only, so a `code!~`
        # in the total (or in a comment after it) leaves the good events.
        'sum(rate(http_requests_total{code=~"2.."}[5m]))'
        ' / sum(rate(http_requests_total{code!~"4.."}[5m]))',
        f"{GOOD} / {TOTAL} * 100  # not code!~",
        # Nor is a `code!~` in the numerator's comment or label value a
        # matcher (Prometheus "Querying basics", Comments, String literals).
        f"{GOOD}  # was code!~\n/ {TOTAL}",
        f'sum(rate(http_requests_total{{note="code!~"}}[5m])) / {TOTAL}',
        # A backtick string is raw, so its closing backtick ends it even
        # after a backslash: the `* 100` that follows is outside it.
        f"sum(rate(http_requests_total{{path=`C:\\`}}[5m])) * 100 / {TOTAL}",
    ],
    ids=[
        "times-100",
        "or-vector",
        "one-minus",
        "scalar-denominator",
        "scalar-numerator",
        "arithmetic-denominator",
        "slash-in-label",
        "no-division",
        "code-exclusion-in-total",
        "code-exclusion-in-comment",
        "code-exclusion-in-numerator-comment",
        "code-exclusion-in-numerator-label-value",
        "operator-after-raw-string-backslash",
    ],
)
def test_a_fallback_is_warned_naming_the_slo(query: str, tmp_path: Path) -> None:
    # A `code!~` outside the numerator's code keeps the fallback even when the
    # query is one vector over one vector, so the hint says to move it.
    hint = MOVE_THE_MATCHER if "code!~" in query else ONE_OVER_ONE
    manifest = _with_query(_load(SEARCH_API), "search-availability", query)
    assert _fallback_events(manifest, tmp_path) == [
        {
            "event": EVENT,
            "log_level": "warning",
            "slo": "search-availability",
            "manifest": "search-api",
            "query": query,
            "hint": hint,
        }
    ]


@pytest.mark.parametrize(
    ("query", "error_query"),
    [
        # `code!~` only in the total: the numerator rewrite changes nothing.
        (
            'sum(rate(http_requests_total{code=~"2.."}[5m]))'
            ' / sum(rate(http_requests_total{code!~"4.."}[5m]))',
            'sum(rate(http_requests_total{code=~"2.."}[5m]))',
        ),
        # In the numerator's comment or label value it is rewritten anyway:
        # the warning flags these, and the output stays as it was (the
        # batch's byte-identical rule, opensrm-hqks).
        (f"{GOOD}  # was code!~\n/ {TOTAL}", f"{GOOD}  # was code=~"),
        (
            f'sum(rate(http_requests_total{{note="code!~"}}[5m])) / {TOTAL}',
            'sum(rate(http_requests_total{note="code=~"}[5m]))',
        ),
    ],
    ids=["in-total", "in-numerator-comment", "in-numerator-label-value"],
)
def test_a_code_exclusion_outside_the_numerators_code_keeps_its_error_query(
    query: str, error_query: str
) -> None:
    assert _extract_error_query(query) == error_query


def test_a_good_over_total_split_is_not_warned(tmp_path: Path) -> None:
    manifest = _with_query(_load(SEARCH_API), "search-availability", f"{GOOD} / {TOTAL}")
    assert _fallback_events(manifest, tmp_path) == []


def test_the_shipped_code_exclusion_is_not_warned(tmp_path: Path) -> None:
    # admin-dashboard-api's `code!~` query is converted to its errors.
    manifest = _load(ADMIN_DASHBOARD)
    assert any("code!~" in (s.indicator_query or "") for s in manifest.slos)
    assert _fallback_events(manifest, tmp_path) == []


def test_a_code_exclusion_after_a_raw_string_backslash_is_not_warned(tmp_path: Path) -> None:
    # The backtick string closes after `C:\`, so the `code!~` matcher after
    # it is real and the numerator is converted to its errors.
    query = (
        'sum(rate(http_requests_total{path=`C:\\`, code!~"5.."}[5m]))'
        " / sum(rate(http_requests_total[5m]))"
    )
    manifest = _with_query(_load(SEARCH_API), "search-availability", query)
    assert _fallback_events(manifest, tmp_path) == []


def test_a_code_exclusion_after_a_grouping_clause_is_not_warned(tmp_path: Path) -> None:
    # The `code!~` matcher follows the `by (service)` clause's closing
    # parenthesis; it is still a matcher, so the numerator is converted.
    query = (
        'sum by (service) (rate(http_requests_total{code!~"5.."}[5m]))'
        " / sum by (service) (rate(http_requests_total[5m]))"
    )
    manifest = _with_query(_load(SEARCH_API), "search-availability", query)
    assert _fallback_events(manifest, tmp_path) == []


def test_the_warned_query_has_its_placeholders_substituted(tmp_path: Path) -> None:
    # `${service}` as examples/services/payment-api.yaml writes it: the
    # warning shows the query Sloth is given, with the service filled in.
    query = 'sum(rate(http_requests_total{service="${service}"}[5m])) / 100'
    manifest = _with_query(_load(SEARCH_API), "search-availability", query)
    (event,) = _fallback_events(manifest, tmp_path)
    assert event["query"] == 'sum(rate(http_requests_total{service="search-api"}[5m])) / 100'


def test_an_slo_with_its_own_queries_is_not_warned(tmp_path: Path) -> None:
    # Its good and total queries are what Sloth reads; its indicator query is
    # not taken apart, so its shape does not matter.
    manifest = _with_query(_load(WORKER), "reconciliation-success-rate", f"{GOOD} / 100")
    (slo,) = [s for s in manifest.slos if s.name == "reconciliation-success-rate"]
    assert slo.good_query and slo.total_query
    assert _fallback_events(manifest, tmp_path) == []


def test_a_non_availability_slo_is_not_warned(tmp_path: Path) -> None:
    # search-quality is `custom`: the generic branch, not the numerator split.
    manifest = _with_query(_load(SEARCH_API), "search-quality", f"{GOOD} / 100")
    (slo,) = [s for s in manifest.slos if s.name == "search-quality"]
    assert slo.slo_type == "custom"
    assert _fallback_events(manifest, tmp_path) == []


def test_an_empty_query_is_left_to_its_own_warning(tmp_path: Path) -> None:
    manifest = _with_query(_load(SEARCH_API), "search-availability", "")
    assert _fallback_events(manifest, tmp_path) == []
