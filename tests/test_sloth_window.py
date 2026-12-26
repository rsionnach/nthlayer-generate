"""Sloth's ``{{.window}}`` in every events query (opensrm-t6rb).

Sloth refuses an events query without the ``{{ .window }}`` template
variable: sloth pkg/common/validation/slo.go, ``isValidSLIQueryTemplate``,
matching ``conventions.TplSLIQueryWindowVarRegex`` = ``{{ *\\.window *}}``
(slok/sloth @dfab41f). It substitutes each SLI window for it when it builds
its multi-window, multi-burn-rate rules. generate wrote ``[5m]``, so every
Sloth spec it wrote failed ``sloth validate``. Every range-vector duration in
an events query is now the window, and an SLO left with a query that has
none is left out with ``sloth_slo_skipped``, reason ``no_window_range``
(Rob, 2026-12-01).

Fixture provenance: the templating cases follow PromQL's grammar (Prometheus
"Querying basics": range vector selectors, time durations, string literals
in all three quote styles, comments; "Subquery"). The manifests are shipped
examples: the golden corpus for the Sloth validation check, and the OpenSRM
spec's v2 stream.yaml, whose throughput SLO reaches Sloth with an empty error
query. search-api's availability SLO is rewritten to a recording-rule ratio
with no range, the shape a recording rule's output takes (Prometheus
"Recording rules" naming, level:metric:operations).
"""

from __future__ import annotations

import dataclasses
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import structlog
import yaml
from nthlayer_common.manifest import ReliabilityManifest, load_manifest
from test_sloth_kept_slos import LOADABLE

from nthlayer_generate.generators.sloth import _window_templated, generate_sloth_from_manifest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SEARCH_API = EXAMPLES / "services" / "search-api.yaml"

# Sloth's own check, conventions.TplSLIQueryWindowVarRegex.
SLOTH_WINDOW = re.compile(r"{{ *\.window *}}")
W = "{{.window}}"


def test_the_fixtures_exist() -> None:
    assert SEARCH_API.is_file(), SEARCH_API


def _load(path: Path) -> ReliabilityManifest:
    return load_manifest(path, suppress_deprecation_warning=True)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("rate(x[5m])", f"rate(x[{W}])"),
        ("rate(x[1h30m])", f"rate(x[{W}])"),
        ("rate(x[500ms])", f"rate(x[{W}])"),
        ("rate(x[ 5m ])", f"rate(x[{W}])"),
        ("rate(x[2d]) / rate(y[1w])", f"rate(x[{W}]) / rate(y[{W}])"),
        ("rate(x[1y])", f"rate(x[{W}])"),
        ("rate(x[30s])", f"rate(x[{W}])"),
        # The offset modifier follows the range; only the range changes.
        ("rate(x[5m] offset 1h)", f"rate(x[{W}] offset 1h)"),
        # Already the window: unchanged.
        (f"rate(x[{W}])", f"rate(x[{W}])"),
        # Brackets in a label value are a regex character class, not a range.
        ('rate(x{status=~"[45].."}[5m])', f'rate(x{{status=~"[45].."}}[{W}])'),
        ("rate(x{status=~'[45]..'}[5m])", f"rate(x{{status=~'[45]..'}}[{W}])"),
        ("rate(x{status=~`[45]..`}[5m])", f"rate(x{{status=~`[45]..`}}[{W}])"),
        ('rate(x{p="a\\"[5m]"}[5m])', f'rate(x{{p="a\\"[5m]"}}[{W}])'),
        # A duration inside a string of each quote style is text.
        ('rate(x{p="[5m]"}[5m])', f'rate(x{{p="[5m]"}}[{W}])'),
        ("rate(x{p='[5m]'}[5m])", f"rate(x{{p='[5m]'}}[{W}])"),
        ("rate(x{p=`[5m]`}[5m])", f"rate(x{{p=`[5m]`}}[{W}])"),
        # A backtick string is raw: its backslash escapes nothing.
        ("rate(x{p=`C:\\`}[5m])", f"rate(x{{p=`C:\\`}}[{W}])"),
        # A comment runs to the end of its line.
        ("rate(x[5m])  # was [1h]\n", f"rate(x[{W}])  # was [1h]\n"),
        # ...and no further: the next line's range is a range.
        ("# per job\nrate(x[5m])", f"# per job\nrate(x[{W}])"),
        # A subquery's range is not a range-vector duration.
        ("max_over_time(x[1h:5m])", "max_over_time(x[1h:5m])"),
        ("max_over_time(x[1h:])", "max_over_time(x[1h:])"),
        # No duration: not a range selector this can template.
        ("x[5]", "x[5]"),
        ("x[m]", "x[m]"),
        ("x[]", "x[]"),
    ],
)
def test_every_range_duration_becomes_the_window(query: str, expected: str) -> None:
    assert _window_templated(query) == expected


@pytest.mark.parametrize("query", ["x[5m", "x[5m)", "x[5m "])
def test_an_unclosed_bracket_is_left_as_written(query: str) -> None:
    # No closing bracket: no range. Run in a child process, so a scan that
    # never ends fails here and is killed at the timeout. A thread could not
    # be stopped: under such a mutant it kept growing its output until the
    # machine ran out of memory (opensrm-d243).
    code = (
        "import sys\n"
        "from nthlayer_generate.generators.sloth import _window_templated\n"
        "sys.stdout.write(_window_templated(sys.argv[1]))\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, query],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    assert done.stdout == query


def _generate(
    manifest: ReliabilityManifest, out: Path
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with structlog.testing.capture_logs() as logs:
        result = generate_sloth_from_manifest(manifest, out)
    assert result.success, result.error
    slos: dict[str, Any] = {}
    if result.output_file is not None:
        spec = yaml.safe_load(result.output_file.read_text(encoding="utf-8"))
        slos = {s["name"]: s["sli"]["events"] for s in spec["slos"]}
    skips = [e for e in logs if e["event"] == "sloth_slo_skipped"]
    return slos, skips


# Every loadable corpus manifest that declares an SLO (generate refuses one
# with none: "No SLOs found in manifest").
WITH_SLOS = [(case_id, path) for case_id, path in LOADABLE if _load(path).slos]
# The zero-collect guard: an empty list would parametrize no test, and pass.
assert len(WITH_SLOS) > 30


@pytest.mark.parametrize(("case_id", "path"), WITH_SLOS, ids=[i for i, _ in WITH_SLOS])
def test_every_generated_events_query_passes_sloths_window_check(
    case_id: str, path: Path, tmp_path: Path
) -> None:
    # (A manifest whose every SLO is left out writes no spec at all.)
    slos, _ = _generate(_load(path), tmp_path)
    for name, events in slos.items():
        for key in ("error_query", "total_query"):
            assert SLOTH_WINDOW.search(events[key]), (name, key, events[key])


# A legacy SLO resource as documentation/SCHEMA.md documents it (objective,
# window, indicator.query), its type inferred from its name ("error" ->
# error_rate), as common's legacy loader does when indicator.type is absent.
_LEGACY_ERROR_RATE = """\
apiVersion: nthlayer.dev/v1
kind: Service
service:
  name: query-service
  team: platform
  tier: critical
  type: api
resources:
  - kind: SLO
    name: error-rate
    spec:
      objective: 99.5
      window: 30d
      indicator:
        query: sum(rate(http_requests_total{service="query-service",code=~"5.."}[5m])) / sum(rate(http_requests_total{service="query-service"}[5m]))
"""


def _with_query(manifest: ReliabilityManifest, slo_name: str, query: str) -> ReliabilityManifest:
    """``manifest`` with one SLO's indicator query rewritten."""
    slos = [
        dataclasses.replace(s, indicator_query=query) if s.name == slo_name else s
        for s in manifest.slos
    ]
    assert [s.name for s in slos if s.indicator_query == query] == [slo_name]
    return dataclasses.replace(manifest, slos=slos)


def test_an_slo_with_an_empty_error_query_is_left_out(tmp_path: Path) -> None:
    # A budgeted error_rate SLO with an indicator query reaches the generic
    # branch, which writes an empty error query: no window, so Sloth would
    # refuse it. The recording rules budget it; keeping it in Sloth is
    # won't-fix (opensrm-8th0, Rob 2026-12-21: srm/v2 never sets
    # indicator_query), and this test is the record of the skip.
    path = tmp_path / "query-service.yaml"
    path.write_text(_LEGACY_ERROR_RATE, encoding="utf-8")
    manifest = _load(path)
    (slo,) = manifest.slos
    assert slo.slo_type == "error_rate" and slo.indicator_query
    slos, skips = _generate(manifest, tmp_path / "out")
    assert "error-rate" not in slos
    assert skips == [
        {
            "event": "sloth_slo_skipped",
            "log_level": "warning",
            "slo": "error-rate",
            "manifest": manifest.name,
            "reason": "no_window_range",
            "queries": ["error_query"],
        }
    ]


def test_an_slo_whose_total_query_has_no_range_is_left_out(tmp_path: Path) -> None:
    # Sloth checks each query on its own (slo.go: error, then total). Good
    # over a recording-rule total: the error query (total minus good) holds
    # the good side's range, the total query holds none.
    query = 'sum(rate(http_requests_total{status="200"}[5m])) / job:http_requests:rate5m'
    manifest = _with_query(_load(SEARCH_API), "search-availability", query)
    slos, skips = _generate(manifest, tmp_path)
    assert "search-availability" not in slos
    assert [(s["slo"], s["queries"]) for s in skips if s["reason"] == "no_window_range"] == [
        ("search-availability", ["total_query"])
    ]


def test_an_slo_whose_query_has_no_range_is_left_out(tmp_path: Path) -> None:
    query = "service:availability:ratio_rate5m"
    manifest = _with_query(_load(SEARCH_API), "search-availability", query)
    slos, skips = _generate(manifest, tmp_path)
    assert "search-availability" not in slos
    assert [(s["slo"], s["queries"]) for s in skips if s["reason"] == "no_window_range"] == [
        ("search-availability", ["error_query", "total_query"])
    ]
    # The other SLOs keep their templated queries.
    assert slos and all(W in q for events in slos.values() for q in events.values())
