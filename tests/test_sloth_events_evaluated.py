"""What a generated Sloth SLI's events queries evaluate to (opensrm-2no9).

Sloth's ``events`` SLI is the error ratio ``error_query / total_query``:
``error_query`` counts the BAD events (sloth.dev examples: ``code=~"(5..|429)"``
over all requests). generate built it from a single indicator query by string
surgery that fitted one shape, a ``code!~`` exclusion; any other ratio kept
its numerator, the GOOD events, as ``error_query``, so a healthy service
burned its whole budget. A good/total pair declared on its own reached no
query at all.

These tests hand ``error_query / total_query`` to ``promtool test rules``
with synthetic series and assert the error ratio, so a query that is named
right and counts the wrong events fails. A missing promtool fails them; it
never skips them (as in test_recording_rules_evaluated.py).

Fixture provenance: the manifests are shipped examples, loaded unmodified:
generate's examples/ and the OpenSRM spec's spec/v2/examples/services/worker.yaml.
The one derived fixture is worker.yaml with its ratioMetric's ``good`` source
written as ``bad`` instead: OpenSLO's ratioMetric takes ``good`` or ``bad``
with ``total`` (OpenSLO v1 spec, "Ratio metric"). The input series are
counters and a cumulative histogram as a Prometheus client library exposes
them ("Metric types"); the unit-test shape is the Prometheus "Unit testing for
rules" documentation.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml
from golden._corpus import V2_EXAMPLES
from nthlayer_common.manifest import ReliabilityManifest, load_manifest

from nthlayer_generate.generators.sloth import (
    convert_indicator_to_sli,
    generate_sloth_from_manifest,
)
from nthlayer_generate.validation.promtool import run_rule_tests

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
WORKER = V2_EXAMPLES / "services" / "worker.yaml"
ANALYTICS_STREAM = EXAMPLES / "services" / "analytics-stream.yaml"
SEARCH_API = EXAMPLES / "services" / "search-api.yaml"
BATCH_REPORTS = EXAMPLES / "services" / "batch-reports.yaml"
ADMIN_DASHBOARD = EXAMPLES / "services" / "admin-dashboard-api.yaml"
UAT_PAYMENT_API = EXAMPLES / "uat" / "payment-api.yaml"
API_BASIC = EXAMPLES / "opensrm" / "api-basic.reliability.yaml"
AUTH_API = EXAMPLES / "services" / "auth-api.yaml"
API_FULL_V2 = V2_EXAMPLES / "migration" / "api-full-v2.yaml"

EVAL_TIME = "30m"


def test_the_fixtures_exist() -> None:
    for path in (WORKER, ANALYTICS_STREAM, SEARCH_API, BATCH_REPORTS, ADMIN_DASHBOARD):
        assert path.is_file(), path
    assert UAT_PAYMENT_API.is_file(), UAT_PAYMENT_API
    for path in (API_BASIC, AUTH_API, API_FULL_V2):
        assert path.is_file(), path


def _load(path: Path) -> ReliabilityManifest:
    return load_manifest(path, suppress_deprecation_warning=True)


def _events(manifest: ReliabilityManifest, slo_name: str, out: Path) -> dict[str, str]:
    """The ``sli.events`` of ``slo_name`` in the Sloth spec generate writes."""
    result = generate_sloth_from_manifest(manifest, out)
    assert result.success, result.error
    assert result.output_file is not None
    spec = yaml.safe_load(result.output_file.read_text(encoding="utf-8"))
    (slo,) = [s for s in spec["slos"] if s["name"] == slo_name]
    events: dict[str, str] = slo["sli"]["events"]
    return events


def _counter(series: str, per_minute: int) -> dict[str, str]:
    return {"series": series, "values": f"0+{per_minute}x30"}


def _over_window(events: dict[str, str]) -> str:
    """``error_query / total_query`` as Sloth evaluates it over one window:
    its ``{{.window}}`` variable substituted (5m here; Sloth substitutes each
    SLI window in turn when it builds its rules)."""
    error, total = (events[k].replace("{{.window}}", "5m") for k in ("error_query", "total_query"))
    return f"({error}) / ({total})"


def _assert_error_ratio(
    events: dict[str, str], series: list[dict[str, str]], expected: float
) -> None:
    """``error_query / total_query`` is ``expected`` under ``series``.

    promtool compares samples exactly, and 3/100 computed from two rates is
    0.030000000000000027, so the test does not compare the ratio itself: it
    asks for ``abs(ratio - expected) < bool 1e-9`` and expects that to be 1.
    An absent ratio gives no sample, which fails as well. The queries are
    wrapped in parentheses with no newline added, on purpose: a query that
    leaves a trailing comment open fails here, as in any one-line wrapper.
    """
    ratio = _over_window(events)
    expr = f"abs({ratio} - {expected}) < bool 1e-9"
    result = run_rule_tests(
        [{"name": "none", "rules": []}],
        [
            {
                "interval": "1m",
                "input_series": series,
                "promql_expr_test": [
                    {
                        "expr": expr,
                        "eval_time": EVAL_TIME,
                        "exp_samples": [{"labels": "{}", "value": 1}],
                    }
                ],
            }
        ],
    )
    assert result.passed, f"{result.status.value}: {result.reason}\n{result.output}\n{expr}"


@dataclass(frozen=True)
class Case:
    manifest: Path
    slo: str
    series: tuple[dict[str, str], ...]
    error_ratio: float


CASES = [
    # OpenSLO ratioMetric good/total (v2): 90 of 100 jobs succeed.
    Case(
        WORKER,
        "reconciliation-success-rate",
        (
            _counter('reconciliation_jobs_total{outcome="success"}', 90),
            _counter('reconciliation_jobs_total{outcome="failure"}', 10),
        ),
        0.1,
    ),
    # The same, as a latency SLO: 95 of 100 jobs within 900s.
    Case(
        WORKER,
        "reconciliation-processing-time",
        (
            _counter('reconciliation_job_duration_seconds_bucket{le="900.0"}', 95),
            _counter('reconciliation_job_duration_seconds_bucket{le="+Inf"}', 100),
            _counter("reconciliation_job_duration_seconds_count", 100),
        ),
        0.05,
    ),
    # Legacy indicators[].success_ratio with total_query and good_query.
    Case(
        ANALYTICS_STREAM,
        "processing-availability",
        (
            _counter('events_processed_total{service="analytics-stream",status="success"}', 98),
            _counter('events_processed_total{service="analytics-stream",status="error"}', 2),
        ),
        0.02,
    ),
    # One query, good over total, good selected by a negative status matcher.
    Case(
        SEARCH_API,
        "search-availability",
        (
            _counter('http_requests_total{service="search-api",status="200"}', 97),
            _counter('http_requests_total{service="search-api",status="503"}', 3),
        ),
        0.03,
    ),
    # One query, good over total, good selected by a positive matcher.
    Case(
        BATCH_REPORTS,
        "report-success-rate",
        (
            _counter('reports_generated_total{service="batch-reports",status="success"}', 92),
            _counter('reports_generated_total{service="batch-reports",status="failed"}', 8),
        ),
        0.08,
    ),
    # The same with a status class regex.
    Case(
        UAT_PAYMENT_API,
        "availability",
        (
            _counter('http_requests_total{service="payment-api",status="200"}', 96),
            _counter('http_requests_total{service="payment-api",status="500"}', 4),
        ),
        0.04,
    ),
    # The `code!~` shape the converter already handled: it must keep working.
    Case(
        ADMIN_DASHBOARD,
        "availability",
        (
            _counter('http_requests_total{service="admin-dashboard-api",code="200"}', 99),
            _counter('http_requests_total{service="admin-dashboard-api",code="500"}', 1),
        ),
        0.01,
    ),
    # No query of any kind (opensrm-u8l4): the recording rules' canned
    # series. srm/v1 availability: 5xx responses are bad.
    Case(
        API_BASIC,
        "availability",
        (
            _counter('http_requests_total{service="user-api",status="200"}', 97),
            _counter('http_requests_total{service="user-api",status="503"}', 3),
        ),
        0.03,
    ),
    # Legacy latency with threshold_ms 200: requests over the 0.2s bucket.
    Case(
        AUTH_API,
        "latency-p95",
        (
            _counter('http_request_duration_seconds_bucket{service="auth-api",le="0.2"}', 95),
            _counter('http_request_duration_seconds_bucket{service="auth-api",le="+Inf"}', 100),
            _counter('http_request_duration_seconds_count{service="auth-api"}', 100),
        ),
        0.05,
    ),
    # v2 error_rate (target 99.9, a success percentage): 5xx responses.
    Case(
        API_FULL_V2,
        "payment-api-error-rate",
        (
            _counter('http_requests_total{service="payment-api",status="200"}', 98),
            _counter('http_requests_total{service="payment-api",status="500"}', 2),
        ),
        0.02,
    ),
]
assert CASES


def test_no_5xx_yet_is_a_clean_window_for_canned_events(tmp_path: Path) -> None:
    # A 5xx series has no sample until the first failure: zero bad, not an
    # absent error ratio (the recording rules' _or_zero).
    events = _events(_load(API_BASIC), "availability", tmp_path)
    ok_only = [_counter('http_requests_total{service="user-api",status="200"}', 97)]
    _assert_error_ratio(events, ok_only, 0.0)


def test_no_fast_bucket_is_every_canned_request_slow(tmp_path: Path) -> None:
    # A histogram exposing no 0.2s bucket counts no request as fast, so all
    # are over the bound, as the recording rules' _or_zero reads it.
    events = _events(_load(AUTH_API), "latency-p95", tmp_path)
    count_only = [_counter('http_request_duration_seconds_count{service="auth-api"}', 100)]
    _assert_error_ratio(events, count_only, 1.0)


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c.manifest.stem}-{c.slo}")
def test_error_query_counts_the_bad_events(case: Case, tmp_path: Path) -> None:
    events = _events(_load(case.manifest), case.slo, tmp_path)
    _assert_error_ratio(events, list(case.series), case.error_ratio)


def test_no_good_events_is_every_event_bad(tmp_path: Path) -> None:
    # A good query that matches nothing (a typo, or no success yet) is zero
    # good, as in the recording rules, not an absent error ratio.
    events = _events(_load(WORKER), "reconciliation-success-rate", tmp_path)
    failures_only = [_counter('reconciliation_jobs_total{outcome="failure"}', 10)]
    _assert_error_ratio(events, failures_only, 1.0)


@pytest.mark.parametrize(
    "query",
    [
        'sum(rate(http_requests_total{service="api",status="200"}[5m]))'
        ' / sum(rate(http_requests_total{service="api"}[5m]))  # 2xx over all',
        'sum(rate(http_requests_total{service="api",status="200"}[5m]))  # 2xx\n'
        '/ sum(rate(http_requests_total{service="api"}[5m]))',
    ],
    ids=["comment-on-total", "comment-on-good"],
)
def test_a_trailing_comment_does_not_swallow_the_query(query: str) -> None:
    # PromQL comments run from `#` to the end of the line (Prometheus
    # "Querying basics", Comments). A good/total indicator with one at the
    # end of either side's line (a multi-line `query: |` block, as in
    # examples/services/batch-reports.yaml) must still give an error query
    # that parses and counts the bad.
    sli = convert_indicator_to_sli({"type": "availability", "query": query})
    series = [
        _counter('http_requests_total{service="api",status="200"}', 95),
        _counter('http_requests_total{service="api",status="500"}', 5),
    ]
    _assert_error_ratio(sli["events"], series, 0.05)


def _one_query_events(query: str) -> dict[str, str]:
    events: dict[str, str] = convert_indicator_to_sli({"type": "availability", "query": query})[
        "events"
    ]
    return events


def _assert_no_error_ratio(events: dict[str, str], series: list[dict[str, str]]) -> None:
    """``error_query / total_query`` has no sample under ``series``."""
    ratio = _over_window(events)
    result = run_rule_tests(
        [{"name": "none", "rules": []}],
        [
            {
                "interval": "1m",
                "input_series": series,
                "promql_expr_test": [{"expr": ratio, "eval_time": EVAL_TIME, "exp_samples": []}],
            }
        ],
    )
    assert result.passed, f"{result.status.value}: {result.reason}\n{result.output}\n{ratio}"


API_SERIES = [
    _counter('http_requests_total{service="api",status="200"}', 95),
    _counter('http_requests_total{service="api",status="500"}', 5),
]


@pytest.mark.parametrize(
    "query",
    [
        'sum by (service) (rate(http_requests_total{status="200"}[5m]))'
        " / sum(rate(http_requests_total[5m]))",
        'sum(rate(http_requests_total{status="200"}[5m]))'
        " / sum by (service) (rate(http_requests_total[5m]))",
    ],
    ids=["grouped-good", "grouped-total"],
)
def test_sides_whose_labels_differ_give_no_error_ratio(query: str) -> None:
    # PromQL matches the two sides of `/` and `-` on their labels (Prometheus
    # "Operators", Vector matching): when they differ, the author's ratio has
    # no sample, and neither may the error ratio, rather than read as every
    # event bad. The control: the same series give the author's ratio no
    # sample either.
    _assert_no_error_ratio({"error_query": query, "total_query": "vector(1)"}, API_SERIES)
    _assert_no_error_ratio(_one_query_events(query), API_SERIES)


def test_a_group_with_no_good_events_is_every_event_bad() -> None:
    # Both sides grouped alike: a route failing every request has no good
    # series, and its error ratio is 1, while other routes keep their own.
    # Ratios are compared in thousandths, rounded (promtool is exact).
    query = (
        'sum by (route) (rate(http_requests_total{status="200"}[5m]))'
        " / sum by (route) (rate(http_requests_total[5m]))"
    )
    events = _one_query_events(query)
    ratio = _over_window(events)
    result = run_rule_tests(
        [{"name": "none", "rules": []}],
        [
            {
                "interval": "1m",
                "input_series": [
                    _counter('http_requests_total{route="/a",status="200"}', 95),
                    _counter('http_requests_total{route="/a",status="500"}', 5),
                    _counter('http_requests_total{route="/b",status="500"}', 10),
                ],
                "promql_expr_test": [
                    {
                        "expr": f"round(1000 * {ratio})",
                        "eval_time": EVAL_TIME,
                        "exp_samples": [
                            {"labels": '{route="/a"}', "value": 50},
                            {"labels": '{route="/b"}', "value": 1000},
                        ],
                    }
                ],
            }
        ],
    )
    assert result.passed, f"{result.status.value}: {result.reason}\n{result.output}\n{ratio}"


def test_one_query_with_no_good_events_is_every_event_bad() -> None:
    query = (
        'sum(rate(http_requests_total{service="api",status="200"}[5m]))'
        ' / sum(rate(http_requests_total{service="api"}[5m]))'
    )
    errors_only = [_counter('http_requests_total{service="api",status="500"}', 5)]
    _assert_error_ratio(_one_query_events(query), errors_only, 1.0)


@pytest.mark.parametrize(
    "number",
    [
        "100",
        "1e2",
        "0x64",
        "(100)",
        "scalar(sum(rate(http_requests_total[5m])))",
        "time()",
        "pi()",
        "scalar (sum(rate(http_requests_total[5m])))",
        "100  # per cent",
        "(1) + (2)",
        # Parenthesised arithmetic of numbers has no operator outside its
        # parentheses, so only _is_scalar sends it to the fallback.
        "(1 + 2)",
        "(3 - 4)",
        "(5 * 6)",
        "(7 % 8)",
        "(9 ^ 0.5)",
        "(1e3 * 2E1)",
        "((60) * (5))",
        "Inf",
        "NaN",
        "(0x64)",
        "((0x64))",
        "(scalar(sum(rate(http_requests_total[5m]))))",
    ],
)
@pytest.mark.parametrize("side", ["denominator", "numerator"])
def test_a_number_on_one_side_is_not_a_good_total_ratio(number: str, side: str) -> None:
    # `sum(...) / 100` (or `100 / sum(...)`) scales a series by a number: no
    # total events to take the good from, on either side. Its error query
    # stays the numerator, as before. PromQL number literals include
    # scientific and hexadecimal forms (Prometheus "Querying basics", Float
    # literals); scalar(), time() and pi() return a scalar too (Prometheus
    # "Query functions"), and set operators such as `unless` take no scalar
    # (Prometheus "Operators", Logical/set).
    series = 'sum(rate(http_requests_total{status="200"}[5m]))'
    numerator, denominator = (series, number) if side == "denominator" else (number, series)
    events = _one_query_events(f"{numerator} / {denominator}")
    assert events["error_query"] == numerator.strip()


def _worker_with_a_bad_source(directory: Path) -> Path:
    """worker.yaml with the success SLO's ratioMetric ``good`` source written
    as ``bad``, counting failures. The SLOs are OpenSLO documents listed
    under the ServiceManifest's ``spec.slo``."""
    manifest = yaml.safe_load(WORKER.read_text(encoding="utf-8"))
    changed = 0
    for doc in manifest["spec"]["slo"]:
        if doc["metadata"]["name"] != "reconciliation-success-rate":
            continue
        ratio = doc["spec"]["indicator"]["spec"]["ratioMetric"]
        bad = ratio.pop("good")
        bad["metricSource"]["spec"]["query"] = (
            'sum(rate(reconciliation_jobs_total{outcome="failure"}[5m]))'
        )
        ratio["bad"] = bad
        changed += 1
    assert changed == 1, "worker.yaml no longer has the success SLO this fixture rewrites"
    path = directory / "worker.yaml"
    path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    return path


def test_operator_words_inside_a_metric_name_are_not_operators() -> None:
    # Recording-rule names (Prometheus "Recording rules", naming:
    # level:metric:operations) may hold `_or_` or `_and_`; a bare one is a
    # single operand, so the split applies.
    query = "jobs_or_tasks:good:rate5m / jobs_and_tasks:total:rate5m"
    series = [
        _counter("jobs_or_tasks:good:rate5m", 95),
        _counter("jobs_and_tasks:total:rate5m", 100),
    ]
    _assert_error_ratio(_one_query_events(query), series, 0.05)


def test_a_trailing_comment_in_an_own_query_does_not_swallow_it(tmp_path: Path) -> None:
    # PromQL comments run to the end of the line (Prometheus "Querying
    # basics", Comments). worker.yaml's success SLO with its own good and
    # total queries each ending in one.
    manifest = yaml.safe_load(WORKER.read_text(encoding="utf-8"))
    changed = 0
    for doc in manifest["spec"]["slo"]:
        if doc["metadata"]["name"] != "reconciliation-success-rate":
            continue
        ratio = doc["spec"]["indicator"]["spec"]["ratioMetric"]
        for side in ("good", "total"):
            ratio[side]["metricSource"]["spec"]["query"] += "  # per worker"
        changed += 1
    assert changed == 1, "worker.yaml no longer has the success SLO this fixture rewrites"
    path = tmp_path / "worker.yaml"
    path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    events = _events(_load(path), "reconciliation-success-rate", tmp_path / "out")
    series = [
        _counter('reconciliation_jobs_total{outcome="success"}', 90),
        _counter('reconciliation_jobs_total{outcome="failure"}', 10),
    ]
    _assert_error_ratio(events, series, 0.1)


def test_own_queries_have_their_placeholders_filled(tmp_path: Path) -> None:
    # ${service} in a query is the manifest's name (core/placeholders.py,
    # as the recording rules read it). worker.yaml's success SLO with its
    # good and total queries scoped to `job="${service}"`; another job's
    # failures must not count.
    manifest = yaml.safe_load(WORKER.read_text(encoding="utf-8"))
    changed = 0
    for doc in manifest["spec"]["slo"]:
        if doc["metadata"]["name"] != "reconciliation-success-rate":
            continue
        ratio = doc["spec"]["indicator"]["spec"]["ratioMetric"]
        ratio["good"]["metricSource"]["spec"]["query"] = (
            'sum(rate(reconciliation_jobs_total{job="${service}",outcome="success"}[5m]))'
        )
        ratio["total"]["metricSource"]["spec"]["query"] = (
            'sum(rate(reconciliation_jobs_total{job="${service}"}[5m]))'
        )
        changed += 1
    assert changed == 1, "worker.yaml no longer has the success SLO this fixture rewrites"
    path = tmp_path / "worker.yaml"
    path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    loaded = _load(path)
    events = _events(loaded, "reconciliation-success-rate", tmp_path / "out")
    series = [
        _counter(f'reconciliation_jobs_total{{job="{loaded.name}",outcome="success"}}', 90),
        _counter(f'reconciliation_jobs_total{{job="{loaded.name}",outcome="failure"}}', 10),
        _counter('reconciliation_jobs_total{job="other",outcome="failure"}', 50),
    ]
    _assert_error_ratio(events, series, 0.1)


GOOD = 'sum(rate(http_requests_total{service="api",status="200"}[5m]))'
TOTAL = 'sum(rate(http_requests_total{service="api"}[5m]))'


@pytest.mark.parametrize(
    "query",
    [
        f"{GOOD} / {TOTAL} * 100",
        f"{GOOD} / {TOTAL} + 0",
        f"1 - {GOOD} / {TOTAL}",
        f"{GOOD} / {TOTAL} % 2",
        f"{GOOD} / {TOTAL} ^ 1",
        f"{GOOD} / {TOTAL} > 0",
        f"{GOOD} / {TOTAL} < 2",
        f"{GOOD} / {TOTAL} == 1",
        f"{GOOD} / {TOTAL} or vector(1)",
        f"{GOOD} / {TOTAL} and vector(1)",
        f"{GOOD} / {TOTAL} unless vector(1)",
        f"{GOOD} / {TOTAL} atan2 vector(1)",
        # The operator follows a `#` inside a quoted label value, an
        # escaped quote, or a comment that ended at its newline.
        f'sum(rate(x{{p="#1"}}[5m])) + 0 / {TOTAL}',
        # PromQL strings may also be single-quoted or backtick-quoted
        # (Prometheus "Querying basics", String literals).
        f"sum(rate(x{{p='#1'}}[5m])) + 0 / {TOTAL}",
        f"sum(rate(x{{p=`#1`}}[5m])) + 0 / {TOTAL}",
        f'sum(rate(x{{p="a\\"#"}}[5m])) + 0 / {TOTAL}',
        f"{GOOD}  # good\n* 1 / {TOTAL}",
    ],
)
def test_an_operator_outside_the_division_is_not_a_good_total_split(query: str) -> None:
    # PromQL binds `G / T * 100` as `(G / T) * 100`, `G / T or vector(1)` as
    # `(G / T) or vector(1)` and `1 - G / T` as `1 - (G / T)` (Prometheus
    # "Operators", Binary operator precedence), so splitting at `/` does not
    # give good and total. The error query stays the base numerator fallback.
    assert _one_query_events(query)["error_query"] == query.split("/")[0].strip()


@pytest.mark.parametrize(
    "query",
    [
        # A `-` inside a quoted label value is not an operator.
        'sum(rate(http_requests_total{service="api",region="eu-west",status="200"}[5m]))'
        ' / sum(rate(http_requests_total{service="api",region="eu-west"}[5m]))',
        # Nor is one inside a trailing comment.
        f"{GOOD} / {TOTAL}  # 2xx - all",
    ],
    ids=["dash-in-label", "dash-in-comment"],
)
def test_text_that_is_not_an_operator_keeps_the_good_total_split(query: str) -> None:
    series = [
        _counter('http_requests_total{service="api",region="eu-west",status="200"}', 95),
        _counter('http_requests_total{service="api",region="eu-west",status="500"}', 5),
    ]
    _assert_error_ratio(_one_query_events(query), series, 0.05)


def test_a_slash_in_a_label_value_is_not_a_good_total_split() -> None:
    # A `/` inside a label value (Prometheus's own `handler="/api/v1/query"`)
    # splits the query into more than two parts, so it is not read as
    # good over total: the error query stays the base numerator fallback.
    query = (
        'sum(rate(http_requests_total{handler="/api/v1/query",status="200"}[5m]))'
        ' / sum(rate(http_requests_total{handler="/api/v1/query"}[5m]))'
    )
    assert _one_query_events(query)["error_query"] == query.split("/")[0].strip()


def test_the_bad_source_form_is_the_bad_events(tmp_path: Path) -> None:
    manifest = _load(_worker_with_a_bad_source(tmp_path))
    (slo,) = [s for s in manifest.slos if s.name == "reconciliation-success-rate"]
    assert slo.bad_query and not slo.good_query, "the fixture did not produce a bad source"
    events = _events(manifest, "reconciliation-success-rate", tmp_path / "out")
    series = [
        _counter('reconciliation_jobs_total{outcome="success"}', 90),
        _counter('reconciliation_jobs_total{outcome="failure"}', 10),
    ]
    _assert_error_ratio(events, series, 0.1)


def test_no_bad_events_yet_is_a_clean_window(tmp_path: Path) -> None:
    # A bad counter with no series yet (no failure since the exporter
    # started) is zero bad, not an absent error ratio.
    manifest = _load(_worker_with_a_bad_source(tmp_path))
    events = _events(manifest, "reconciliation-success-rate", tmp_path / "out")
    _assert_error_ratio(events, [_counter('reconciliation_jobs_total{outcome="success"}', 90)], 0.0)
