"""What a panel coloured by its own limits evaluates to (opensrm-ehc9y).

The generated queries run in ``promtool test rules`` on synthetic series, so a
limit written for a number the query never gives fails here. A missing promtool
fails these tests; it never skips them (Rob, 2026-11-25).

Fixture provenance: kube-state-metrics' docs/metrics/workload/pod-metrics.md for
the restart counter and the reason gauge, with their labels (``uid`` among
them); ``instance`` is the scrape's own. prometheus-community's
elasticsearch_exporter for ``elasticsearch_cluster_health_status``: a series per
``color``, 1 for the state the cluster is in, as the bundled alerts read it.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_dashboard_units import _build, _legacy

from nthlayer_generate.validation.promtool import run_rule_tests

RESTARTS = "kube_pod_container_status_restarts_total"
REASON = "kube_pod_container_status_last_terminated_reason"
HEALTH = "elasticsearch_cluster_health_status"


def _pod(name: str, pod: str, values: str, **labels: str) -> dict[str, str]:
    labels = {
        "service": "kubernetes",
        "namespace": "shop",
        "container": "app",
        "uid": f"{pod}-1",
        "instance": "ksm-1",
        "pod": pod,
        **labels,
    }
    inside = ",".join(f'{key}="{value}"' for key, value in labels.items())
    return {"series": f"{name}{{{inside}}}", "values": values}


def _health(instance: str, state: str, service: str = "elasticsearch") -> list[dict[str, str]]:
    return [
        {
            "series": f'{HEALTH}{{service="{service}",instance="{instance}",color="{color}"}}',
            "values": f"{int(color == state)}x60",
        }
        for color in ("green", "yellow", "red")
    ]


def _evaluate(
    tmp_path: Path,
    technology: str,
    title: str,
    series: list[dict[str, str]],
    expected: dict[str, float],
    at: str = "1h",
) -> None:
    """``expected`` is the value of each label set at that time, to a tenth."""
    (target,) = _build(tmp_path, _legacy(technology))[title]["targets"]
    samples = [{"labels": labels, "value": value} for labels, value in expected.items()]
    check = {"expr": f"round({target['expr']}, 0.1)", "eval_time": at, "exp_samples": samples}
    # The expression needs no rule, but promtool wants a file of them.
    groups = [{"name": "unused", "rules": [{"record": "unused:one", "expr": "vector(1)"}]}]
    result = run_rule_tests(
        groups, [{"interval": "1m", "input_series": series, "promql_expr_test": [check]}]
    )
    assert result.passed, f"{result.status.value}: {result.reason}\n{result.output}"


# A container that ran for 55 minutes and restarted once, and why it had ended.
ONCE, ENDED = "0x55 1x10", "_x55 1x10"


@pytest.mark.parametrize(
    ("series", "kills"),
    [
        pytest.param([_pod(RESTARTS, "a", "0x60")], 0, id="no container ever ended"),
        pytest.param(
            [_pod(RESTARTS, "a", ONCE), _pod(REASON, "a", ENDED, reason="OOMKilled")],
            1,
            id="one kill",
        ),
        pytest.param(
            [
                _pod(RESTARTS, "a", "0x20 3x20 5x20"),
                _pod(REASON, "a", "_x20 1x40", reason="OOMKilled"),
            ],
            5,
            id="more kills than scrapes saw",
        ),
        pytest.param(
            [_pod(RESTARTS, "a", ONCE), _pod(REASON, "a", ENDED, reason="Error")],
            0,
            id="a restart for another reason",
        ),
        pytest.param(
            [
                _pod(RESTARTS, "a", ONCE),
                _pod(RESTARTS, "b", ONCE),
                _pod(RESTARTS, "c", ONCE),
                _pod(REASON, "a", ENDED, reason="OOMKilled"),
                _pod(REASON, "b", ENDED, reason="OOMKilled"),
                _pod(REASON, "c", ENDED, reason="Error"),
            ],
            2,
            id="two pods killed and one not",
        ),
        pytest.param(
            [_pod(RESTARTS, "a", "1x60"), _pod(REASON, "a", "1x60", reason="OOMKilled")],
            0,
            id="killed before the hour",
        ),
        pytest.param(
            [
                _pod(RESTARTS, "a", "0x20 1x10 _x30"),
                _pod(RESTARTS, "a", "_x32 1x30", instance="ksm-2"),
                _pod(REASON, "a", "_x32 1x30", instance="ksm-2", reason="OOMKilled"),
            ],
            1,
            id="kube-state-metrics restarted after the kill",
        ),
        pytest.param(
            [
                _pod(RESTARTS, "a", "0x20 _x40"),
                _pod(RESTARTS, "a", "_x25 0x30 1x10", uid="a-2"),
                _pod(REASON, "a", ENDED, uid="a-2", reason="OOMKilled"),
            ],
            1,
            id="the pod was made again before the kill",
        ),
        pytest.param(
            [
                _pod(RESTARTS, "a", "0x20 1x10 _x30"),
                _pod(RESTARTS, "a", "_x32 0x18 1x9", uid="a-2"),
                _pod(REASON, "a", "_x51 1x9", uid="a-2", reason="OOMKilled"),
            ],
            2,
            id="killed before and after the pod was made again",
        ),
        pytest.param(
            [
                _pod(RESTARTS, "a", ONCE),
                _pod(REASON, "a", ENDED, reason="OOMKilled"),
                _pod(REASON, "a", "_x58 1x2", instance="ksm-2", reason="OOMKilled"),
            ],
            1,
            id="two kube-state-metrics tell of one kill",
        ),
        pytest.param(
            [
                _pod(RESTARTS, "a", ONCE),
                _pod(RESTARTS, "a", ONCE, namespace="bank"),
                _pod(REASON, "a", ENDED, reason="OOMKilled"),
                _pod(REASON, "a", ENDED, namespace="bank", reason="Error"),
            ],
            1,
            id="a pod of the same name in another namespace",
        ),
        pytest.param(
            [
                _pod(RESTARTS, "a", ONCE),
                _pod(RESTARTS, "a", ONCE, container="proxy"),
                _pod(REASON, "a", ENDED, reason="OOMKilled"),
                _pod(REASON, "a", ENDED, container="proxy", reason="Error"),
            ],
            1,
            id="another container of the pod",
        ),
        # The two the panel's description leaves out.
        pytest.param(
            [_pod(RESTARTS, "a", "0x60"), _pod(REASON, "a", ENDED, reason="OOMKilled")],
            0,
            id="killed and never restarted",
        ),
        pytest.param(
            [
                _pod(RESTARTS, "a", "0x20 1x10 _x30"),
                _pod(REASON, "a", "_x20 1x10 _x30", reason="OOMKilled"),
                _pod(RESTARTS, "b", "_x31 0x30"),
            ],
            0,
            id="the killed pod was replaced by another",
        ),
    ],
)
def test_oom_kills_are_counted(tmp_path: Path, series: list[dict[str, str]], kills: float) -> None:
    _evaluate(tmp_path, "kubernetes", "OOM Kills", series, {"{}": kills})


def test_oom_kills_are_those_of_the_last_hour(tmp_path: Path) -> None:
    """a's was 60 minutes ago, b's 58."""
    series = [
        _pod(RESTARTS, "a", "0x59 1x70"),
        _pod(REASON, "a", "_x59 1x70", reason="OOMKilled"),
        _pod(RESTARTS, "b", "0x61 1x70"),
        _pod(REASON, "b", "_x61 1x70", reason="OOMKilled"),
    ]
    _evaluate(tmp_path, "kubernetes", "OOM Kills", series, {"{}": 1}, at="2h")


def test_restarts_are_counted_per_pod(tmp_path: Path) -> None:
    """Those of the last 15 minutes: a's was 13 minutes ago, c's 15."""
    series = [
        _pod(RESTARTS, "a", "0x46 1x20"),
        _pod(RESTARTS, "b", "0x60"),
        _pod(RESTARTS, "c", "0x44 1x20"),
        _pod(RESTARTS, "two-containers", "0x46 1x20"),
        _pod(RESTARTS, "two-containers", "0x50 1x20", container="proxy"),
        _pod(RESTARTS, "crash-loop", "0x46 3x4 5x20"),  # some between two scrapes
    ]
    expected = {
        '{pod="a"}': 1,
        '{pod="b"}': 0,
        '{pod="c"}': 0,
        '{pod="two-containers"}': 2,
        '{pod="crash-loop"}': 5,
    }
    _evaluate(tmp_path, "kubernetes", "Container Restarts", series, expected)


@pytest.mark.parametrize(("state", "number"), [("green", 0), ("yellow", 1), ("red", 2)])
def test_cluster_health_is_the_number_its_limits_name(
    tmp_path: Path, state: str, number: int
) -> None:
    """Two exporters report one cluster, and it is no worse for that, nor for
    the clusters of another service."""
    series = _health("es-1", state) + _health("es-2", state)
    series += _health("es-3", "yellow", "search") + _health("es-4", "red", "search")
    expected = {"{}": number}
    _evaluate(tmp_path, "elasticsearch", "Cluster Health Status", series, expected)


@pytest.mark.parametrize(
    ("technology", "title"),
    [
        ("kubernetes", "OOM Kills"),
        ("kubernetes", "Container Restarts"),
        ("elasticsearch", "Cluster Health Status"),
    ],
)
def test_a_metric_that_is_not_scraped_is_no_value(
    tmp_path: Path, technology: str, title: str
) -> None:
    """Not a 0, which would be green. Another service's metric does not count."""
    others = [_pod(RESTARTS, "a", ONCE, service="other"), *_health("es-1", "red", "other")]
    _evaluate(tmp_path, technology, title, others, {})
