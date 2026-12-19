"""
Sloth SLO generator.

Generates Sloth specification YAML from NthLayer service definitions.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import structlog
import yaml
from nthlayer_common.manifest import ReliabilityManifest, SLODefinition

from nthlayer_generate.core.placeholders import substitute_manifest_placeholders
from nthlayer_generate.core.slo_kind import slo_kind
from nthlayer_generate.recording_rules.manifest_builder import (
    budget_skip_reason,
    has_own_queries,
    prometheus_le,
)

logger = structlog.get_logger()


@dataclass
class SlothGenerationResult:
    """Result of Sloth spec generation."""

    success: bool
    service: str
    output_file: Path | None = None
    slo_count: int = 0
    error: str | None = None


def generate_sloth_from_manifest(
    manifest: ReliabilityManifest, output_dir: str | Path
) -> SlothGenerationResult:
    """Generate Sloth specification from ReliabilityManifest.

    Args:
        manifest: ReliabilityManifest instance
        output_dir: Directory to write Sloth spec

    Returns:
        SlothGenerationResult with generation details
    """
    try:
        if not manifest.slos:
            return SlothGenerationResult(
                success=False,
                service=manifest.name,
                error="No SLOs found in manifest",
            )

        # Build Sloth spec
        slos: list[dict[str, Any]] = []
        sloth_spec: dict[str, Any] = {
            "version": "prometheus/v1",
            "service": manifest.name,
            "labels": {
                "tier": manifest.tier,
                "team": manifest.team,
                # Resolved: this is an emitted LABEL on the generated rule,
                # not a matcher against existing series, so it carries
                # the canonical spelling. The SLI query in the same
                # document keeps the authored one — see the ${type}
                # substitution below (opensrm-z3ab).
                "type": manifest.type,
            },
            "slos": slos,
        }

        # Convert each SLO definition to Sloth format
        for slo in manifest.slos:
            reason = sloth_skip_reason(slo)
            if reason == NO_RULE_FAMILY:
                # No rule family (custom, freshness, lag): its target is not
                # known to be a success percentage, so a Sloth objective and
                # burn-rate alerts on it would be wrong (opensrm-onc6).
                logger.info(
                    "Sloth: skipping SLO '%s' in manifest '%s': no rule family",
                    slo.name,
                    manifest.name,
                )
                continue
            if reason is not None:
                # The recording rules give this SLO no error budget, so a
                # Sloth objective and burn-rate alerts on it would be wrong,
                # whatever queries it declares (opensrm-u8l4, opensrm-h66s).
                logger.warning(
                    "sloth_slo_skipped",
                    slo=slo.name,
                    manifest=manifest.name,
                    reason=reason,
                )
                continue
            sloth_slo = _convert_slo_definition_to_sloth(slo, manifest)
            # Sloth reads each query over each of its windows, and refuses
            # one with no {{.window}} (opensrm-t6rb): every range is the
            # window. An SLO left with a query that has no range to template
            # (none at all, only subqueries, or empty) is one Sloth rejects.
            events = sloth_slo["sli"]["events"]
            for key in ("error_query", "total_query"):
                events[key] = _window_templated(events[key])
            unwindowed = [
                key for key in ("error_query", "total_query") if _WINDOW not in events[key]
            ]
            if unwindowed:
                # Name the query (or both) with no range, so the author knows
                # which one to fix.
                logger.warning(
                    "sloth_slo_skipped",
                    slo=slo.name,
                    manifest=manifest.name,
                    reason="no_window_range",
                    queries=unwindowed,
                )
                continue
            slos.append(sloth_slo)

        if not slos:
            # Every SLO was skipped: a Sloth spec with no SLOs is not one,
            # so write no file. Not an error: the manifest is valid.
            return SlothGenerationResult(success=True, service=manifest.name, slo_count=0)

        # Write output
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        output_file = output_dir / f"{manifest.name}.yaml"
        with open(output_file, "w", encoding="utf-8") as f:
            yaml.dump(sloth_spec, f, sort_keys=False, default_flow_style=False)

        return SlothGenerationResult(
            success=True,
            service=manifest.name,
            output_file=output_file,
            slo_count=len(slos),
        )

    except Exception as e:
        logger.error(
            "Sloth generation from manifest failed for %s: %s",
            manifest.name,
            e,
        )
        return SlothGenerationResult(
            success=False,
            service=manifest.name,
            error=str(e),
        )


def _convert_slo_definition_to_sloth(
    slo: SLODefinition,
    manifest: ReliabilityManifest,
) -> dict[str, Any]:
    """Convert SLODefinition to Sloth SLO format.

    Handles ${service} variable substitution in indicator queries.

    Only for an SLO ``sloth_skip_reason`` passes: an SLO with neither its
    own queries nor an indicator query gets its kind's canned series
    (``_canned_events``), which exist only for the kinds that rule keeps.

    Args:
        slo: SLO definition from manifest
        manifest: Parent manifest for context (service name, tier)

    Returns:
        Sloth SLO dict
    """
    # Determine indicator type
    indicator_type = slo.slo_type or slo.name
    if not slo.slo_type:
        logger.debug(
            "SLO '%s' has no explicit slo_type, using name '%s' as type",
            slo.name,
            slo.name,
        )

    query = slo.indicator_query or ""

    # Substitute the service template variables into the query.
    query = substitute_manifest_placeholders(query, manifest)

    # Build SLI based on indicator type
    indicator: dict[str, Any] = {
        "type": indicator_type,
        "query": query,
    }
    if "latency" in indicator_type and slo.threshold_ms is not None:
        # The declared bound (common's threshold_ms, opensrm-wo62.4.7). A
        # latency SLO without one and without its own queries never gets
        # here: the recording rules give it no budget (budget_skip_reason's
        # latency_bound_not_declared), so the generate loop left it out
        # (opensrm-h66s).
        indicator["threshold_ms"] = slo.threshold_ms

    # The SLO's own good (or bad) and total queries, when it declares them,
    # are the events Sloth counts: the same ones the recording rules read
    # (ruling Z3). Only without them is one indicator query taken apart.
    # With neither, the kind's canned series, as the recording rules read
    # them (the generate loop has already left out SLOs without those).
    if has_own_queries(slo):
        sli = _own_query_events(slo, manifest)
    elif not query.strip():
        sli = _canned_events(slo, manifest)
    else:
        sli = convert_indicator_to_sli(indicator)
        # convert_indicator_to_sli takes an availability query apart with
        # _extract_error_query; _error_query_shape is the one reading of the
        # query both use (opensrm-oybp). The availability test repeats that
        # function's routing on purpose: it is public and returns only the
        # events, and the warning needs the SLO and manifest named here.
        shape = _error_query_shape(query)
        if indicator_type == "availability" and shape in _NUMERATOR_SHAPES:
            # The error query is the query's numerator, not its bad events:
            # say so, naming the SLO, rather than ship a spec that burns its
            # budget. Only this path takes a query apart.
            logger.warning(
                "sloth_error_query_is_the_numerator",
                slo=slo.name,
                manifest=manifest.name,
                query=query,
                hint=_NUMERATOR_HINTS[shape],
            )

    # Build alerting config
    alerting = generate_alerting_config(
        slo.name,
        manifest.name,
        manifest.tier,
    )

    return {
        "name": slo.name,
        "objective": slo.target,
        "description": slo.description or f"{slo.target}% {slo.name.replace('-', ' ')}",
        "sli": sli,
        "alerting": alerting,
    }


def convert_indicator_to_sli(indicator: dict[str, Any]) -> dict[str, Any]:
    """
    Convert NthLayer indicator to Sloth SLI format.

    Sloth SLI uses "events" model:
        - error_query: Query for bad events
        - total_query: Query for all events

    Args:
        indicator: Indicator spec from resource

    Returns:
        Sloth SLI dict
    """
    indicator_type = indicator.get("type", "availability")
    query = indicator.get("query", "")

    if indicator_type == "availability":
        # For availability, query should return success ratio
        # We need to convert to error/total format for Sloth
        return {
            "events": {
                "error_query": _extract_error_query(query),
                "total_query": _extract_total_query(query),
            }
        }

    elif indicator_type == "latency":
        # For latency, query should return p95/p99 value
        # Sloth needs error (over threshold) and total queries
        if not query:
            # Nothing to translate: building from an empty query yields
            # " > t" and ")", which are not PromQL. Empty queries match the
            # generic branch and the warning logged for a missing query.
            return {"events": {"error_query": "", "total_query": ""}}
        threshold_ms = indicator.get("threshold_ms", 1000)
        _percentile = indicator.get("percentile", 95)  # Reserved for future use

        return {
            "events": {
                "error_query": f"{query} > {threshold_ms / 1000.0}",
                "total_query": query.replace("histogram_quantile", "sum(rate") + ")",
            }
        }

    else:
        # Generic - assume query is already in correct format
        return {
            "events": {
                "error_query": indicator.get("error_query", ""),
                "total_query": indicator.get("total_query", query),
            }
        }


def _summed(query: str, manifest: ReliabilityManifest) -> str:
    """``sum(<author query>)``, placeholders substituted, the closing paren on
    its own line so a trailing ``# comment`` in the query cannot swallow it
    (as the recording rules write it)."""
    return f"sum({substitute_manifest_placeholders(query, manifest)}\n)"


def _comment_safe(query: str) -> str:
    """``query`` stripped, ending in a newline when it holds a ``#``.

    A PromQL comment runs to the end of the line, so a query that ends in one
    would swallow a closing paren written after it. A ``#`` inside a label
    value only gains a harmless newline; a query without one is unchanged.
    """
    query = query.strip()
    return f"{query}\n" if "#" in query else query


def _bad_events(good: str, total: str) -> str:
    """Total minus good, per series, where a total with no matching good
    counts every event as bad, rather than having no sample.

    That fill (``total unless good``) applies only when ``total - good``
    matched some series, or good has none at all (``absent``). Otherwise
    good and total carry different labels, so no series of one can ever
    match the other, and the author's own ratio has no sample: neither
    does this. A plain ``or`` would read that mismatch as every event bad,
    and an ``or on()`` would drop a group failing every request whenever
    another group had good events.
    """
    matched = f"({total}) - ({good})"
    fill_applies = f"({matched}) or on() absent({good})"
    return f"({matched}) or ((({total}) unless ({good})) and on() ({fill_applies}))"


# PromQL functions that return a scalar, not a vector (Prometheus "Query
# functions"); `unless` and `absent` in _bad_events take only vectors.
_SCALAR_FUNCTIONS = ("scalar(", "time(", "pi(")


# Characters of an expression built from decimal numbers alone. No `/`: the
# query is split at `/` before a side is read.
_NUMBER_ARITHMETIC = frozenset("0123456789.eE+-*%^()")


def _is_scalar(query: str) -> bool:
    """A scalar side: a number literal (decimal, scientific, Inf/NaN or
    hex), arithmetic of decimal numbers, or one starting with a call to a
    scalar function, read with comments and whitespace removed.

    Textual, not a parse: a vector that starts with a scalar function
    (``time() - x``) also reads as a scalar, which only keeps the
    numerator fallback, as before opensrm-2no9.
    """
    lines = (line.split("#", 1)[0] for line in query.splitlines())
    text = "".join("".join(lines).split())
    while text.startswith("(") and text.endswith(")"):
        text = text[1:-1]
    if text.startswith(_SCALAR_FUNCTIONS):
        return True
    if text and set(text) <= _NUMBER_ARITHMETIC:
        return True
    for parse in (float, lambda s: int(s, 0)):
        try:
            parse(text)
        except ValueError:
            continue
        return True
    return False


# PromQL binary operators other than `/` (Prometheus "Operators"): a side of
# the split holding one at its top level is not a single good or total
# operand. `!=` and `>=`/`<=` are caught by their `=`, `>` and `<`.
_OPERATOR_CHARS = frozenset("+-*%^<>=")
_OPERATOR_WORDS = frozenset({"and", "or", "unless", "atan2"})


def _top_level(query: str, *, skip_bracketed: bool = True) -> str:
    """``query`` outside any parentheses, braces, brackets, quoted string
    or ``#`` comment: the text an operator binding the whole side sits in.

    With ``skip_bracketed=False`` only strings and comments are left out:
    the query's own code, label matchers included."""
    out: list[str] = []
    depth = 0
    quote = ""
    comment = False
    escaped = False
    for char in query:
        if comment:
            comment = char != "\n"
        elif quote:
            if escaped:
                escaped = False
            elif char == "\\" and quote != "`":
                # Backtick strings are raw: no escapes (Prometheus "Querying
                # basics", String literals).
                escaped = True
            elif char == quote:
                quote = ""
        elif char in "\"'`":
            quote = char
        elif char == "#":
            comment = True
        elif skip_bracketed and char in "([{":
            depth += 1
        elif skip_bracketed and char in ")]}":
            depth -= 1
        elif depth == 0:
            out.append(char)
    return "".join(out)


def _has_top_level_operator(query: str) -> bool:
    """Whether a binary operator binds the whole of ``query``, so that the
    split at ``/`` cut through a larger expression (``G / T * 100``)."""
    text = _top_level(query)
    if set(text) & _OPERATOR_CHARS:
        return True
    words = "".join(c if c.isalnum() or c == "_" else " " for c in text).split()
    return bool(set(words) & _OPERATOR_WORDS)


def _own_query_events(slo: SLODefinition, manifest: ReliabilityManifest) -> dict[str, Any]:
    """Sloth events from an SLO's own total and good or bad queries.

    nthlayer-common fills them from OpenSLO's ratioMetric or the legacy
    indicators[].success_ratio, and refuses good and bad together.
    """
    total = _summed(slo.total_query or "", manifest)
    if slo.good_query:
        error = _bad_events(_summed(slo.good_query, manifest), total)
    else:
        # A bad counter with no series yet (no failure since the exporter
        # started) is zero bad, not an error ratio with no sample.
        error = f"({_summed(slo.bad_query or '', manifest)} or (0 * {total}))"
    return {"events": {"error_query": error, "total_query": total}}


# The kinds the recording rules give canned request series (and a budget).
_CANNED_KINDS = frozenset({"availability", "latency", "error_rate"})


NO_RULE_FAMILY = "no_rule_family"


def sloth_skip_reason(slo: SLODefinition) -> str | None:
    """Why the Sloth spec leaves this SLO out, or None to convert it.

    The one rule the Sloth generate loop and the orchestration plan share, so
    the plan never promises an SLO the spec will not hold (opensrm-onc6,
    opensrm-h66s). It decides before conversion; a converted SLO whose
    queries have no range to template is still dropped afterwards
    (``no_window_range``, opensrm-t6rb).

    An SLO with no rule family (custom, freshness, lag) has a target not known
    to be a success percentage (opensrm-onc6). The rest are left out exactly
    when the recording rules give them no error budget, whatever queries they
    declare: a judgment SLO (the recording rules read only
    get_standard_slos(), and its events are decisions, not HTTP requests), a
    kind that is not a request ratio (throughput, ruling D5), or an SLO
    budget_skip_reason refuses (a target that is not a success percentage, a
    canned latency bound never declared), as it does for every budget the
    recording rules write.
    """
    kind = slo_kind(slo)
    if kind is None:
        return NO_RULE_FAMILY
    if slo.is_judgment_slo():
        return "judgment_slo"
    if kind not in _CANNED_KINDS:
        return "not_a_request_ratio"
    return budget_skip_reason(slo)


# Sloth's per-window range variable. Sloth rejects an events query that does
# not contain it (pkg/common/validation/slo.go, isValidSLIQueryTemplate, matched
# by `{{ *\.window *}}`), and substitutes each SLI window for it when it builds
# its multi-window, multi-burn-rate rules.
_WINDOW = "{{.window}}"

# PromQL duration units (Prometheus "Querying basics", Time durations). The
# order is load-bearing: _is_duration takes the first unit that matches, so
# "ms" must come before "m" (or 500ms reads as 500m and a stray "s").
_DURATION_UNITS = ("ms", "s", "m", "h", "d", "w", "y")


def _is_duration(text: str) -> bool:
    """Whether ``text`` is a PromQL duration: one or more number-unit pairs,
    such as ``5m``, ``1h30m`` or ``500ms``. The order of the units is not
    checked."""
    if not text:
        return False
    i = 0
    while i < len(text):
        start = i
        while i < len(text) and text[i].isdigit():
            i += 1
        if i == start:
            return False
        unit = next((u for u in _DURATION_UNITS if text.startswith(u, i)), None)
        if unit is None:
            return False
        i += len(unit)
    return True


def _window_templated(query: str) -> str:
    """``query`` with every range-vector duration (``[5m]``) as ``[{{.window}}]``.

    Only a bracket outside any quoted string or ``#`` comment is a range;
    one in a label value (``status=~"[45].."``) is text. A subquery range
    (``[1h:5m]``) is not a range-vector duration and stays as written.
    """
    out: list[str] = []
    quote = ""
    comment = False
    escaped = False
    i = 0
    while i < len(query):
        char = query[i]
        if comment:
            comment = char != "\n"
        elif quote:
            if escaped:
                escaped = False
            elif char == "\\" and quote != "`":
                escaped = True
            elif char == quote:
                quote = ""
        elif char in "\"'`":
            quote = char
        elif char == "#":
            comment = True
        elif char == "[":
            close = query.find("]", i)
            if close != -1 and _is_duration(query[i + 1 : close].strip()):
                out.append(f"[{_WINDOW}]")
                i = close + 1
                continue
        out.append(char)
        i += 1
    return "".join(out)


def _canned_events(slo: SLODefinition, manifest: ReliabilityManifest) -> dict[str, Any]:
    """Sloth events from the series the recording rules read for this kind.

    Only for an SLO ``sloth_skip_reason`` passes: availability and
    error_rate count 5xx responses as bad, latency counts requests over the
    declared threshold_ms. The selectors are the recording rules' own
    (manifest_builder's canned rules), as rates rather than window increases.
    """
    service = manifest.name
    if slo_kind(slo) == "latency":
        # budget_skip_reason passed, so threshold_ms is declared.
        le = prometheus_le((slo.threshold_ms or 0) / 1000)
        total = f'sum(rate(http_request_duration_seconds_count{{service="{service}"}}[{_WINDOW}]))'
        fast = f'sum(rate(http_request_duration_seconds_bucket{{service="{service}",le="{le}"}}[{_WINDOW}]))'
        return {"events": {"error_query": _bad_events(fast, total), "total_query": total}}
    total = f'sum(rate(http_requests_total{{service="{service}"}}[{_WINDOW}]))'
    # No 5xx series yet (no failure since the exporter started) is zero bad.
    errors = f'sum(rate(http_requests_total{{service="{service}",status=~"5.."}}[{_WINDOW}]))'
    return {"events": {"error_query": f"({errors} or (0 * {total}))", "total_query": total}}


class _ErrorQueryShape(Enum):
    """How ``_extract_error_query`` reads an availability query.

    The one classifier the extraction and the fallback warning share
    (opensrm-oybp), so the two cannot disagree on a query.
    """

    EMPTY = "empty"
    # A `code!~` matcher in the numerator's code: rewritten to `code=~`, the
    # errors.
    CODE_EXCLUSION = "code_exclusion"
    # A `code!~` only in the total, a comment or a label value: the same
    # rewrite runs, but it changes no matcher (at most a comment or a label
    # value's text), so the numerator still selects the good events.
    CODE_EXCLUSION_ELSEWHERE = "code_exclusion_elsewhere"
    # One good vector over one total: total minus good (opensrm-2no9).
    GOOD_OVER_TOTAL = "good_over_total"
    # Anything else: the numerator.
    NUMERATOR = "numerator"


# The shapes whose error query is the numerator: for a good-over-total query
# that is the good events, so Sloth would burn the whole budget.
_NUMERATOR_SHAPES = frozenset(
    {_ErrorQueryShape.CODE_EXCLUSION_ELSEWHERE, _ErrorQueryShape.NUMERATOR}
)

# What the author can change to clear the warning, by shape. A `code!~`
# outside the numerator is read before the good-over-total split, so even
# one vector over one vector stays a fallback until the matcher moves.
_NUMERATOR_HINTS = {
    _ErrorQueryShape.CODE_EXCLUSION_ELSEWHERE: (
        "declare good and total queries, or put the code!~ matcher in the numerator"
    ),
    _ErrorQueryShape.NUMERATOR: (
        "declare good and total queries, or write the indicator as one vector over one vector"
    ),
}


def _error_query_shape(availability_query: str) -> _ErrorQueryShape:
    """Which branch ``_extract_error_query`` takes for this query."""
    if not availability_query:
        return _ErrorQueryShape.EMPTY
    parts = availability_query.split("/")
    if "code!~" in availability_query:
        # The rewrite reaches only the numerator, and only a matcher in its
        # code is one (Prometheus "Querying basics", Comments, String
        # literals).
        if "code!~" in _top_level(parts[0], skip_bracketed=False):
            return _ErrorQueryShape.CODE_EXCLUSION
        return _ErrorQueryShape.CODE_EXCLUSION_ELSEWHERE
    if _is_good_over_total(parts):
        return _ErrorQueryShape.GOOD_OVER_TOTAL
    return _ErrorQueryShape.NUMERATOR


def _extract_error_query(availability_query: str) -> str:
    """
    Extract error query from availability query.

    Input: sum(rate(http[code!~"5.."]])) / sum(rate(http))
    Output: sum(rate(http[code=~"5.."]))

    By ``_error_query_shape``: a query with ``code!~`` anywhere, its
    numerator with each ``code!~`` turned to ``code=~``; a two-part
    good-over-total query whose sides are single vector operands (no
    scalar, no operator outside parentheses), total minus good; anything
    else, the numerator as written.
    """
    shape = _error_query_shape(availability_query)
    if shape is _ErrorQueryShape.EMPTY:
        return ""

    parts = availability_query.split("/")
    if shape in (_ErrorQueryShape.CODE_EXCLUSION, _ErrorQueryShape.CODE_EXCLUSION_ELSEWHERE):
        # Has error exclusion - convert to inclusion
        return parts[0].strip().replace("code!~", "code=~")

    if shape is _ErrorQueryShape.GOOD_OVER_TOTAL:
        # Good over total: the bad events are total minus good. Returning the
        # numerator here made the good events Sloth's errors (opensrm-2no9).
        return _bad_events(_comment_safe(parts[0]), _comment_safe(parts[1]))

    # Not a two-part ratio of vectors: the numerator, as before opensrm-2no9.
    # _convert_slo_definition_to_sloth warns about it (opensrm-7wzp).
    return parts[0].strip()


def _is_good_over_total(parts: list[str]) -> bool:
    """Whether a query split at ``/`` is one good vector over one total.

    A scalar on either side scales a series; there is no total there. An
    operator outside any bracket, string or comment (see ``_top_level``)
    binds more than the side it sits in (`G / T * 100` is `(G / T) * 100`),
    so the split is not G and T. Three or more parts (a `/` in a label
    value) are not a split at all.
    """
    return len(parts) == 2 and not any(
        _is_scalar(part) or _has_top_level_operator(part) for part in parts
    )


def _extract_total_query(availability_query: str) -> str:
    """
    Extract total query from availability query.

    Input: sum(rate(http[code!~"5.."])) / sum(rate(http))
    Output: sum(rate(http))
    """
    if not availability_query:
        return ""

    parts = availability_query.split("/")
    if len(parts) > 1:
        return _comment_safe(parts[1])

    return availability_query


def generate_alerting_config(
    slo_name: str,
    service_name: str,
    tier: str,
) -> dict[str, Any]:
    """
    Generate Sloth alerting configuration.

    Creates multi-window, multi-burn-rate alerts based on tier.

    Args:
        slo_name: Name of the SLO
        service_name: Service name
        tier: Service tier (critical, standard, low)

    Returns:
        Sloth alerting config
    """
    # Alert name in PascalCase
    alert_name = "".join(
        word.capitalize() for word in service_name.replace("-", " ").split()
    ) + "".join(word.capitalize() for word in slo_name.replace("-", " ").split())

    # Page alert for critical services
    page_alert = None
    if tier == "critical":
        page_alert = {
            "labels": {
                "severity": "critical",
            },
            "annotations": {
                "summary": f"High error budget burn on {service_name}",
            },
        }

    # Ticket alert for all tiers
    ticket_alert = {
        "labels": {
            "severity": "warning",
        },
        "annotations": {
            "summary": f"Error budget burn on {service_name}",
        },
    }

    config = {
        "name": alert_name,
        "labels": {
            "tier": tier,
            "service": service_name,
        },
        "annotations": {
            "summary": f"SLO {slo_name} for {service_name}",
        },
        "ticket_alert": ticket_alert,
    }

    if page_alert:
        config["page_alert"] = page_alert

    return config
