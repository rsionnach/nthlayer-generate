"""The SLO-level query pieces every generator shares (opensrm-g6je).

The recording rules and the Sloth spec must read an SLO the same way: which
SLOs bring their own queries, which get an error budget, how an author's
query is summed, and which canned request series a kind counts. Each piece
lives here once, beside ``slo_kind``, so the two generators cannot drift; they
differ only in how they wrap a selector (``increase`` over a window for the
recording rules, ``rate`` over Sloth's window template).
"""

from __future__ import annotations

from decimal import Decimal

from nthlayer_common.manifest import ReliabilityManifest, SLODefinition

from nthlayer_generate.core.placeholders import substitute_manifest_placeholders
from nthlayer_generate.core.slo_kind import slo_kind

# The canned request series (opensrm-u8l4): what the recording rules and the
# Sloth spec count for an SLO with no queries of its own.
REQUESTS_SERIES = "http_requests_total"
DURATION_SERIES = "http_request_duration_seconds"
# The status matchers that split requests into failures (5xx) and the rest.
SERVER_ERRORS = 'status=~"5.."'
NOT_SERVER_ERRORS = 'status!~"5.."'


def requests_selector(service: str, status: str = "") -> str:
    """``http_requests_total{service="..."}``, with ``status`` (one of the
    matchers above) after the service when given."""
    matchers = f'service="{service}"' + (f",{status}" if status else "")
    return f"{REQUESTS_SERIES}{{{matchers}}}"


def duration_count_selector(service: str) -> str:
    """The service's request-duration histogram count: every timed request."""
    return f'{DURATION_SERIES}_count{{service="{service}"}}'


def duration_bucket_selector(service: str, bound_seconds: float) -> str:
    """The service's requests at or under ``bound_seconds``, ``le`` written as
    exporters write it (``prometheus_le``)."""
    return f'{DURATION_SERIES}_bucket{{service="{service}",le="{prometheus_le(bound_seconds)}"}}'


def summed(query: str | None, manifest: ReliabilityManifest) -> str:
    """``sum(<author query>)``, placeholders substituted, the closing paren on
    its own line: a trailing ``# comment`` in the author's query would
    otherwise swallow it, and Prometheus would refuse the whole rule file."""
    return f"sum({substitute_manifest_placeholders(query or '', manifest)}\n)"


def prometheus_le(value: float) -> str:
    """``value`` as exporters write an ``le`` label, so a selector on it matches.

    Go's shortest ``%g`` (exponent form below 1e-4 and from 1e6), plus ".0"
    on a plain integer, which is what the Go and Python clients and
    Prometheus 3's ``le`` normalisation produce: 3600 is "3600.0", but two
    weeks is "1.2096e+06", not "1209600.0".
    """
    if value == 0:
        return "0.0"
    shortest = Decimal(repr(float(value)))
    exponent = shortest.adjusted()
    if -4 <= exponent < 6:
        # repr() of a float in this range always has a ".", so "3600.0" stays.
        return format(shortest, "f")
    digits = "".join(map(str, shortest.as_tuple().digits)).rstrip("0") or "0"
    mantissa = digits[0] + (f".{digits[1:]}" if len(digits) > 1 else "")
    return f"{mantissa}e{'+' if exponent >= 0 else '-'}{abs(exponent):02d}"


def has_own_queries(slo: SLODefinition) -> bool:
    """True when the SLO declares its own total query and a good or bad one.

    nthlayer-common fills these from OpenSLO's ratioMetric or the legacy
    indicators[].success_ratio, and refuses good and bad together.
    """
    return bool(slo.total_query) and bool(slo.good_query or slo.bad_query)


def or_zero(numerator: str, denominator: str) -> str:
    """``numerator``, or zero where only ``denominator`` has a series.

    A count of failures (or of successes) has no series until the first one
    happens; without this the ratio would be absent under healthy traffic.
    Callers pass two expressions that leave the same labels, such as two
    bare ``sum()``s. Whether there is traffic at all is a question for the
    ratio built from it, not for this.
    """
    return f"({numerator} or (0 * {denominator}))"


def budget_skip_reason(slo: SLODefinition) -> str | None:
    """Why ``slo`` must get no error budget, or None when it may have one.

    Applies to every manifest format. (a) An objective outside [50, 100)
    is not a usable success percentage; it catches srm/v1 error_rate
    targets, which are maxima. (b) A canned latency SLO with no declared
    threshold_ms counts requests under a guessed bound: srm/v1 keeps the
    bound in its target, a v2 SLO without the
    opensrm.nthlayer.io/latency-threshold annotation (CORE §4.2.1,
    opensrm-8jpp) declares none, and a legacy SLO need not declare one.
    An SLO with its own queries is exempt from (b): its bound is in the
    good query.
    Writing no budget is better than writing a wrong one: a reader treats
    a missing series as no data.

    (a)'s error_rate case and (b)'s srm/v1 case stay while srm/v1 is read:
    converting srm/v1 targets in common is won't-fix under the srm/v1
    deprecation (opensrm-t13c, closed 2026-12-18).
    """
    # opensrm-t13c: a request-ratio objective is a success percentage. Under
    # 50 it is not one -- srm/v1 error_rate targets are MAXIMUM error rates
    # (0.1 means at most 0.1% errors) -- and 100 or more leaves no budget
    # to divide by.
    if not 50 <= slo.target < 100:
        return "objective_not_a_success_percentage"
    # A canned latency ratio counts requests under a bound; without one the
    # manifest declared (threshold_ms), the recording-rules builder falls back to the target
    # (srm/v1 writes the bound there, opensrm-t13c) or to 500ms (a v2 SLO
    # without the latency-threshold annotation, opensrm-8jpp, or a legacy
    # SLO that declares no threshold_ms). A budget on a guessed bound is
    # confidently wrong. An SLO with its own queries carries its bound in
    # the good query.
    if slo_kind(slo) == "latency" and slo.threshold_ms is None and not has_own_queries(slo):
        return "latency_bound_not_declared"
    return None
