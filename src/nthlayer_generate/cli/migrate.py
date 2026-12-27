"""
CLI command for migrating legacy NthLayer format to an opensrm.nthlayer.io/v2 manifest.

srm/v1 is deprecated, so migrate writes v2 directly (opensrm-h2zs). It used
to write srm/v1, and ``migrate-manifest`` then took it to v2, reading a
latency SLO's 500ms bound as a 500% target (opensrm-m8tg).

Usage:
    nthlayer migrate service.yaml
    nthlayer migrate service.yaml --output /tmp/
    nthlayer migrate service.yaml --dry-run
"""

from __future__ import annotations

import argparse
import warnings
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

import yaml
from nthlayer_common.manifest import (
    SRM_V1_JUDGMENT_THRESHOLD_TYPES,
    V2_JUDGMENT_THRESHOLD_TYPES,
    SourceFormat,
    threshold_to_v2_entry,
)
from nthlayer_common.manifest.openslo.parser import LATENCY_THRESHOLD_ANNOTATION
from nthlayer_common.manifest.parser.v2 import OpenSRMV2ParseError, parse_opensrm_v2
from nthlayer_common.manifest.v1_compat import convert_v1_to_v2

from nthlayer_generate.cli.migrate_manifest import tidy_floats
from nthlayer_generate.cli.ref_root import add_ref_root_argument
from nthlayer_generate.cli.ux import console, error, header, success, warning
from nthlayer_generate.specs.loading import load_manifest

if TYPE_CHECKING:
    from nthlayer_common.manifest import JudgmentThreshold, ReliabilityManifest, SLODefinition


# What srm/v1 can carry per threshold type, the inverse of nthlayer_common's
# srm_v1_threshold (manifest/thresholds.py): calibration is one ECE bound plus a
# window, over a fixed 10 bins; feedback_latency is one maximum_p50 over a fixed
# 30d window.
_SRM_V1_CALIBRATION_BINS = 10
_SRM_V1_FEEDBACK_LATENCY_WINDOW = "30d"

# schema.json's Duration units (``^[0-9]+(ms|s|m|h|d|w)$``), ``ms`` before ``s``
# and ``m`` so a suffix match takes the longest unit.
_DURATION_UNITS = ("ms", "s", "m", "h", "d", "w")

# common's lift caps an srm/v1 feedback_latency target at 2**53
# (thresholds._srm_v1_feedback_latency_bound).
_SRM_V1_MAX_WHOLE_TARGET = 2**53

# SLO names srm/v1 refuses: its parser sends every V2_JUDGMENT_THRESHOLD_TYPES
# name to thresholds.srm_v1_threshold (parser/v1.py), which lifts only
# SRM_V1_JUDGMENT_THRESHOLD_TYPES and rejects the rest (segments, stability,
# audit_backlog). common's legacy loader keeps these as classical SLOs.
_SRM_V1_REJECTED_SLO_NAMES = V2_JUDGMENT_THRESHOLD_TYPES - SRM_V1_JUDGMENT_THRESHOLD_TYPES

# Keys common's lift accepts on calibration/feedback_latency and then drops
# (thresholds._SRM_V1_THRESHOLD_KEYS), so the JudgmentThreshold no longer has them.
_LIFT_DROPPED_KEYS = ("description", "labels")


def _split_duration(value: str) -> tuple[int, str] | None:
    """``"90m"`` -> ``(90, "m")``: the inverse of common's ``f"{int(target)}{unit}"``.

    None when *value* is not a Duration.
    """
    for unit in _DURATION_UNITS:
        if value.endswith(unit):
            digits = value[: -len(unit)]
            if digits.isascii() and digits.isdigit():
                return int(digits), unit
            return None
    return None


# The next step for a bound or threshold srm/v1 has no form for.
_V2_NEXT_STEP = "declare it in an opensrm.nthlayer.io/v2 manifest under spec.judgment_threshold"


def _calibration_to_srm_v1(
    threshold: JudgmentThreshold, bounds: dict[str, Any], lost: list[str]
) -> dict[str, Any] | None:
    """The srm/v1 entry for a calibration threshold; pops the bound it carries."""
    ece = bounds.pop("maximum_expected_calibration_error", None)
    if ece is None:
        if not bounds:  # otherwise the leftover bounds are reported instead
            lost.append("calibration: no carriable bound")
        return None
    entry: dict[str, Any] = {"target": ece}
    if threshold.measurement.window:
        entry["window"] = threshold.measurement.window
    if threshold.measurement.bins != _SRM_V1_CALIBRATION_BINS:
        lost.append(
            f"calibration: bins={threshold.measurement.bins} (srm/v1 fixes "
            f"{_SRM_V1_CALIBRATION_BINS})"
        )
    return entry


def _feedback_latency_to_srm_v1(bounds: dict[str, Any], lost: list[str]) -> dict[str, Any] | None:
    """The srm/v1 entry for a feedback_latency threshold; pops the bound it carries.

    Digits and unit as written: common's lift emits ``f"{int(target)}{unit}"``,
    so this is its exact inverse. Re-spelling in seconds would change the bound
    ("90m" -> "5400s") and could pass the lift's 2**53 cap.
    """
    p50 = bounds.pop("maximum_p50", None)
    if p50 is None:
        if not bounds:  # otherwise the leftover bounds are reported instead
            lost.append("feedback_latency: no carriable bound")
        return None
    split = _split_duration(p50) if isinstance(p50, str) else None
    if split is None:
        lost.append(f"feedback_latency: maximum_p50={p50!r} (not a Duration)")
        return None
    target, unit = split
    if target > _SRM_V1_MAX_WHOLE_TARGET:
        lost.append(f"feedback_latency: maximum_p50={p50!r} (srm/v1 caps the target at 2**53)")
        return None
    return {"target": target, "unit": unit}


def _threshold_to_srm_v1(threshold: JudgmentThreshold, lost: list[str]) -> dict[str, Any] | None:
    """The srm/v1 ``spec.slos`` entry for *threshold*, or None if it has no srm/v1 form.

    Anything srm/v1 cannot express is appended to *lost* as a message naming the
    threshold and the bound, never dropped silently. No ``type`` key:
    srm/v1 rejects one on these names.
    """
    kind = threshold.type
    bounds = dict(threshold.bounds)
    entry: dict[str, Any] | None = None
    if kind == "calibration":
        entry = _calibration_to_srm_v1(threshold, bounds, lost)
    elif kind == "feedback_latency":
        entry = _feedback_latency_to_srm_v1(bounds, lost)
    else:
        lost.append(f"{kind}: threshold type has no srm/v1 form; {_V2_NEXT_STEP}")
    # Whatever the per-type carry did not pop has no srm/v1 form.
    for bound in sorted(bounds):
        lost.append(f"{kind}: {bound}={bounds[bound]!r} (no srm/v1 form); {_V2_NEXT_STEP}")
    return entry


def _lift_dropped_fields(raw: Any) -> list[str]:
    """Messages for the keys common's lift dropped from legacy threshold resources.

    The lift reads ``description`` and ``labels`` on a calibration or
    feedback_latency SLO resource and keeps neither (_LIFT_DROPPED_KEYS), so
    they are reported from the source document rather than from the manifest.
    """
    resources = raw.get("resources") if isinstance(raw, dict) else None
    lost: list[str] = []
    for resource in resources if isinstance(resources, list) else []:
        if not isinstance(resource, dict) or resource.get("kind") != "SLO":
            continue
        name = resource.get("name")
        spec = resource.get("spec")
        if name not in SRM_V1_JUDGMENT_THRESHOLD_TYPES or not isinstance(spec, dict):
            continue
        for key in _LIFT_DROPPED_KEYS:
            if key in spec:
                lost.append(f"{name}: {key}={spec[key]!r} (dropped when loaded)")
    return lost


def _whole_number_as_int(value: float) -> int | float:
    """``200.0`` -> ``200``, as srm/v1 files write a whole bound; ``2.5`` stays."""
    return int(value) if value == int(value) else value


def _legacy_to_srm_v1(
    manifest: ReliabilityManifest,
    lost: list[str] | None = None,
) -> dict[str, Any]:
    """Serialise a legacy-loaded manifest as an srm/v1 document.

    A port of generate's ``ReliabilityManifest.to_dict`` (opensrm-wo62.1, D7)
    over nthlayer-common's model, for the fields common's legacy parser
    populates: name, team, tier, type, description, labels, annotations,
    SLOs (with their ``type``, which to_dict omitted), dependencies and
    ownership. ``contract`` and ``instrumentation``
    are not ported: a legacy ``service:`` file has neither, and migrate only
    serialises legacy input.

    ``type`` is the RESOLVED spelling, deliberately: this writes a FILE, and a
    file carries the canonical spelling the spec accepts (``x-web``, not
    ``web``). The authored spelling is for ``${type}`` substitution into
    queries, which is not this destination (opensrm-z3ab).

    ``manifest.judgment_thresholds`` (calibration and feedback_latency, which
    common's legacy parser lifts out of ``slos``) are written back as srm/v1
    ``spec.slos`` entries. What the v2 manifest will not carry is appended to
    *lost* (when given) rather than dropped silently [opensrm-wo62.1].

    Since opensrm-h2zs this document is only ``legacy_to_v2``'s intermediate,
    never written, so what goes in *lost* is said in v2 terms
    (opensrm-zwvy): a latency SLO's objective, which srm/v1 has no form for,
    is not reported, because ``legacy_to_v2`` writes it itself.
    """
    result: dict[str, Any] = {
        "apiVersion": "srm/v1",
        "kind": "ServiceReliabilityManifest",
        "metadata": {
            "name": manifest.name,
            "team": manifest.team,
            "tier": manifest.tier,
        },
        "spec": {
            "type": manifest.type,
        },
    }

    if manifest.description:
        result["metadata"]["description"] = manifest.description
    if manifest.labels:
        result["metadata"]["labels"] = manifest.labels
    if manifest.annotations:
        result["metadata"]["annotations"] = manifest.annotations

    if lost is None:
        lost = []  # the caller does not want them
    if manifest.slos or manifest.judgment_thresholds:
        result["spec"]["slos"] = {}
        for slo in manifest.slos:
            if slo.name in _SRM_V1_REJECTED_SLO_NAMES:
                # A v2 judgment threshold type, which the legacy file declared
                # as a plain SLO: it names none of the threshold's bounds.
                lost.append(
                    f"{slo.name}: SLO target={slo.target!r} window={slo.window!r} "
                    f"('{slo.name}' is a v2 judgment threshold, and this SLO declares "
                    "none of its bounds); declare it under spec.judgment_threshold"
                )
                continue
            target: float = slo.target
            unit = slo.unit
            if slo.slo_type == "latency":
                # A legacy latency SLO keeps its bound in threshold_ms and its
                # 0-100 objective in target; srm/v1 carries the bound as the
                # target, with a unit, and has no form for the objective.
                # Written with the objective, "99% under 100ms" would read as
                # a bound of 99 (opensrm-wo62.4.9; Rob, 2026-11-16).
                if slo.threshold_ms is None:
                    lost.append(
                        f"{slo.name}: latency SLO objective={slo.target!r} "
                        f"window={slo.window!r} (no latency bound was loaded for it, "
                        "and a v2 latency SLO is defined by its bound)"
                    )
                    continue
                if slo.unit and slo.unit != "ms":
                    lost.append(
                        f"{slo.name}: unit={slo.unit!r} (the bound is threshold_ms, written in ms)"
                    )
                target = _whole_number_as_int(slo.threshold_ms)
                unit = "ms"
            elif slo.threshold_ms is not None:
                # common's legacy loader fills threshold_ms whatever the type
                # (`errors-p99` is error_rate by its name; an indicator.type
                # is kept as written). Only a latency SLO has a bound in
                # v2 (its latency-threshold annotation).
                lost.append(
                    f"{slo.name}: threshold_ms={slo.threshold_ms!r} (v2 carries a bound "
                    f"only on a latency SLO, and this one is typed {slo.slo_type!r})"
                )
            # ``type`` always: common's srm/v1 parser infers it only from a
            # few names and indicator shapes, and rejects the file otherwise
            # (``_infer_slo_type``) — six shipped legacy examples included.
            # Key order is the written file's order: ``type`` first. The
            # names srm/v1 lifts into thresholds (and rejects ``type`` on)
            # never reach here: common's legacy loader lifts them too.
            slo_data: dict[str, Any] = {
                "type": slo.slo_type,
                "target": target,
                "window": slo.window,
            }
            if unit:
                slo_data["unit"] = unit
            if slo.percentile:
                slo_data["percentile"] = slo.percentile
            if slo.description:
                slo_data["description"] = slo.description
            result["spec"]["slos"][slo.name] = slo_data
        for threshold in manifest.judgment_thresholds:
            entry = _threshold_to_srm_v1(threshold, lost)
            if entry is not None:
                result["spec"]["slos"][threshold.type] = entry
        if not result["spec"]["slos"]:
            del result["spec"]["slos"]

    if manifest.dependencies:
        result["spec"]["dependencies"] = [
            {
                "name": dep.name,
                "type": dep.type,
                "critical": dep.critical,
            }
            for dep in manifest.dependencies
        ]

    if manifest.ownership:
        ownership: dict[str, Any] = {"team": manifest.ownership.team}
        if manifest.ownership.slack:
            ownership["slack"] = manifest.ownership.slack
        if manifest.ownership.email:
            ownership["email"] = manifest.ownership.email
        if manifest.ownership.runbook:
            ownership["runbook"] = manifest.ownership.runbook
        result["spec"]["ownership"] = ownership

    return result


class V2Migration(NamedTuple):
    """A legacy manifest as an opensrm.nthlayer.io/v2 document.

    ``lost``: what v2 cannot carry, one message each. ``notes``: the
    converter's advice (a target that looks like a ratio, a dependency
    whose criticality needs a ``fallback``), for the author to check.
    """

    document: dict[str, Any]
    lost: list[str]
    notes: list[str]


# Ownership contacts v2's owner (entity refs only) has no field for, carried
# as annotations as the spec's migration example does
# (spec/v2/examples/migration/api-full-v2.yaml).
_OWNERSHIP_ANNOTATIONS = {
    "runbook": "opensrm.nthlayer.io/runbook",
    "slack": "slack.com/channel",
}

# The name part of an EntityRef (spec/v2 schema.json):
# [A-Za-z0-9][A-Za-z0-9._-]*. A team becomes group:default/<team>.
_REF_NAME_FIRST = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")
_REF_NAME_REST = _REF_NAME_FIRST | frozenset("._-")


def is_ref_name(value: str) -> bool:
    """Whether *value* can be the name of a v2 entity ref."""
    return bool(value) and value[0] in _REF_NAME_FIRST and set(value) <= _REF_NAME_REST


def _metric_source(query: str) -> dict[str, Any]:
    return {"metricSource": {"type": "Prometheus", "spec": {"query": query}}}


def _openslo_indicator(slo: SLODefinition, lost: list[str]) -> dict[str, Any] | None:
    """The OpenSLO indicator spec for *slo*'s queries, or None when it has none.

    srm/v1 carried no query, so without this a v2 document named none.

    - A good (or bad) and total pair, the legacy ``indicators[].success_ratio``,
      is a ratioMetric over the total.
    - A single query is a precomputed ratio, a ratioMetric ``raw``: a failure
      ratio for an error_rate SLO, a success ratio otherwise. OpenSLO's
      thresholdMetric needs an op and a value the legacy SLO never declared.
    - A latency SLO's single query is not carried: v2 types it by its bound
      annotation, and generate builds its queries from that bound.
    """
    part, query = ("good", slo.good_query) if slo.good_query else ("bad", slo.bad_query)
    if slo.total_query and query:
        return {
            "ratioMetric": {part: _metric_source(query), "total": _metric_source(slo.total_query)}
        }
    if not slo.indicator_query:
        return None
    if slo.slo_type == "latency":
        lost.append(f"{slo.name}: indicator query (a v2 latency SLO is built from its bound)")
        return None
    raw_type = "failure" if slo.slo_type == "error_rate" else "success"
    lost.append(
        f"{slo.name}: its error budget (v2 reads a single query as a precomputed "
        "ratio, which gets no budget yet; split it into good and total queries)"
    )
    return {"ratioMetric": {"raw": _metric_source(slo.indicator_query), "rawType": raw_type}}


def _drop_unloadable_slos(document: dict[str, Any], lost: list[str]) -> None:
    """Leave out, and report, each SLO the v2 parser refuses on its own.

    v2 has no field for an SLO's type: it infers one from the indicator's
    query or the SLO's name, so a legacy SLO whose single query is a
    precomputed ratio (``success-rate``, say) has no v2 form. Each SLO is
    loaded alone, with the rest of the document, so one such SLO costs only
    itself.
    """
    spec = document["spec"]
    kept = []
    for item in spec.get("slo", []):
        alone = {**document, "spec": {**spec, "slo": [item]}}
        try:
            parse_opensrm_v2(alone)
        except OpenSRMV2ParseError as e:
            name = item["metadata"]["name"]
            # what was reported about the SLO's parts goes with it
            lost[:] = [m for m in lost if not m.startswith(f"{name}: ")]
            lost.append(f"{name}: the whole SLO ({e})")
            continue
        kept.append(item)
    if kept:
        spec["slo"] = kept
    else:
        spec.pop("slo", None)


def _string_map(value: object, where: str, lost: list[str]) -> dict[str, str]:
    """A legacy labels/annotations mapping as v2's string map.

    common's legacy loader passes these through unchecked, so a list, a null
    or a nested value reaches here: what is no string is reported, never
    written as ``str()`` of itself.
    """
    if not value:
        return {}
    if not isinstance(value, dict):
        lost.append(f"{where}={value!r} (a v2 {where} is a mapping)")
        return {}
    out: dict[str, str] = {}
    for key, item in value.items():
        if item is None or isinstance(item, dict | list):
            lost.append(f"{where}.{key}={item!r} (a v2 {where} value is a string)")
            continue
        # YAML's spelling for a boolean, not Python's
        out[str(key)] = ("true" if item else "false") if isinstance(item, bool) else str(item)
    return out


def _overwrite(target: dict[str, str], key: str, value: str, where: str, lost: list[str]) -> None:
    """Set ``target[key]``, reporting an authored value it replaces."""
    authored = target.get(key)
    if authored is not None and authored != value:
        lost.append(f"{where}.{key}={authored!r} (replaced by {value!r} from the manifest)")
    target[key] = value


def legacy_to_v2(manifest: ReliabilityManifest) -> V2Migration:
    """Serialise a legacy-loaded manifest as an opensrm.nthlayer.io/v2 document.

    The SLOs, service type, owner and dependencies go through common's
    converter (``convert_v1_to_v2``, by way of ``_legacy_to_srm_v1``). What
    that path loses and v2 can carry is written from the manifest itself:

    - a latency SLO's objective and bound (the bound as the
      ``opensrm.nthlayer.io/latency-threshold`` annotation): through srm/v1
      the bound became the target, and v2 then read 500ms as 500%
      (opensrm-m8tg);
    - judgment thresholds, through common's ``threshold_to_v2_entry``, so a
      bound srm/v1 has no form for is kept;
    - each SLO's query (``_openslo_indicator``) and description;
    - metadata labels and annotations, the description, and the runbook and
      Slack contacts (as annotations).

    Raises:
        ValueError: the manifest has no v2 form (no team, a team that cannot
            be an entity ref name, judgment SLOs or thresholds on a service
            that is not an ai-gate, an invalid service type).
    """
    lost: list[str] = []
    notes: list[str] = []
    if not manifest.team:
        raise ValueError("it has no team, and v2 requires spec.owner.group")
    if not is_ref_name(manifest.team):
        raise ValueError(
            f"team {manifest.team!r} cannot name the v2 owner group:default/<team>: "
            "use letters, digits, '.', '_' or '-', starting with a letter or digit"
        )

    v1 = _legacy_to_srm_v1(replace(manifest, judgment_thresholds=[]), lost)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        document = convert_v1_to_v2(v1)
    notes.extend(str(w.message) for w in caught)

    spec = document["spec"]
    if manifest.judgment_thresholds:
        if spec["service"]["type"] != "ai-gate":
            names = ", ".join(sorted(t.type for t in manifest.judgment_thresholds))
            raise ValueError(
                f"it declares judgment thresholds ({names}) on a "
                f"{spec['service']['type']!r} service; v2 permits them only on an ai-gate"
            )
        spec["judgment_threshold"] = [
            threshold_to_v2_entry(t) for t in manifest.judgment_thresholds
        ]

    slo_items = {item["metadata"]["name"]: item for item in spec.get("slo", [])}
    for slo in manifest.slos:
        item = slo_items.get(slo.name)
        if item is None:
            continue
        indicator = _openslo_indicator(slo, lost)
        if indicator is not None:
            item["spec"]["indicator"]["spec"] = indicator
        if slo.description:
            # common's OpenSLO parser reads an SLO's description from its
            # objective's (or metadata's) displayName
            item["metadata"]["displayName"] = slo.description
        if slo.slo_type != "latency" or slo.threshold_ms is None:
            continue
        item["spec"]["objectives"] = [{"target": slo.target / 100.0}]
        bound = slo.threshold_ms
        if bound > 0 and bound == int(bound):
            item["metadata"]["annotations"] = {LATENCY_THRESHOLD_ANNOTATION: f"{int(bound)}ms"}
        else:
            lost.append(f"{slo.name}: threshold_ms={bound!r} (a v2 bound is a whole number of ms)")
        if slo.percentile:
            lost.append(
                f"{slo.name}: percentile={slo.percentile!r} (a v2 latency bound names no percentile)"
            )

    metadata = document["metadata"]
    labels = _string_map(manifest.labels, "metadata.labels", lost)
    for key, value in metadata.get("labels", {}).items():
        _overwrite(labels, key, value, "metadata.labels", lost)
    if labels:
        metadata["labels"] = labels
    annotations = _string_map(manifest.annotations, "metadata.annotations", lost)
    if manifest.ownership:
        for field_name, annotation in _OWNERSHIP_ANNOTATIONS.items():
            value = getattr(manifest.ownership, field_name)
            if value:
                _overwrite(annotations, annotation, value, "metadata.annotations", lost)
        if manifest.ownership.email:
            lost.append(
                f"ownership.email={manifest.ownership.email!r} "
                "(v2's owner takes entity refs, not an email)"
            )
        if manifest.ownership.pagerduty:
            lost.append("the PagerDuty resource (v2 has no on-call integration field)")
    if annotations:
        metadata["annotations"] = annotations
    if manifest.description:
        spec["service"]["description"] = manifest.description
    for dep in manifest.dependencies:
        if dep.type:
            lost.append(f"dependency {dep.name}: type={dep.type!r} (a v2 dependency has no type)")

    document = tidy_floats(document)
    _drop_unloadable_slos(document, lost)
    # The document must load as v2, and load as the same SLOs: v2 infers an
    # SLO's type from its query or name, so a type that changes is reported.
    try:
        loaded = parse_opensrm_v2(document)
    except OpenSRMV2ParseError as e:
        raise ValueError(f"the v2 document does not load: {e}") from e
    loaded_types = {slo.name: slo.slo_type for slo in loaded.slos}
    for slo in manifest.slos:
        now = loaded_types.get(slo.name)
        if now is not None and now != slo.slo_type:
            notes.append(f"{slo.name}: loads as a {now!r} SLO in v2, not {slo.slo_type!r}")
    return V2Migration(document, lost, notes)


def register_migrate_parser(subparsers: argparse._SubParsersAction[Any]) -> None:
    """Register the migrate command parser."""
    migrate_parser = subparsers.add_parser(
        "migrate",
        help="Migrate a legacy NthLayer service.yaml to an opensrm.nthlayer.io/v2 manifest",
    )
    migrate_parser.add_argument(
        "service_yaml",
        help="Path to legacy service YAML file",
    )
    migrate_parser.add_argument(
        "--output",
        "-o",
        help="Output directory (default: same directory as input)",
    )
    migrate_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print migrated YAML without writing file",
    )
    migrate_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing files",
    )
    add_ref_root_argument(migrate_parser)


def handle_migrate_command(args: argparse.Namespace) -> int:
    """Handle the migrate command."""
    return migrate_command(
        service_yaml=args.service_yaml,
        output_dir=getattr(args, "output", None),
        dry_run=getattr(args, "dry_run", False),
        force=getattr(args, "force", False),
        ref_root=getattr(args, "ref_root", None),
    )


def migrate_command(
    service_yaml: str,
    output_dir: str | None = None,
    dry_run: bool = False,
    force: bool = False,
    ref_root: str | None = None,
) -> int:
    """
    Migrate legacy NthLayer format to an opensrm.nthlayer.io/v2 manifest.

    Args:
        service_yaml: Path to legacy service YAML file
        output_dir: Output directory (default: same directory as input)
        dry_run: If True, print output without writing file
        force: If True, overwrite existing files
        ref_root: Load root for the ``$ref`` paths of a file that is already v2
            (default: its directory); a legacy file has none

    Returns:
        Exit code (0 for success, 1 for error)
    """
    input_path = Path(service_yaml)

    if not input_path.exists():
        error(f"File not found: {service_yaml}")
        return 1

    # Load manifest (auto-detects format)
    try:
        manifest = load_manifest(
            input_path, suppress_deprecation_warning=True, ref_root=ref_root or None
        )
    except Exception as e:
        error(f"Failed to parse {service_yaml}: {e}")
        return 1

    # Only legacy needs migrating: srm/v1 and v2 are both already OpenSRM.
    # Comparing with SRM_V1 instead would "migrate" a v2 file down to srm/v1
    # (spec §5.2 ruling on source_format).
    if manifest.source_format != SourceFormat.LEGACY:
        console.print()
        header(f"Migration: {manifest.name}")
        console.print()
        success("File is already in OpenSRM format. No migration needed.")
        console.print()
        return 0

    try:
        migration = legacy_to_v2(manifest)
    except ValueError as e:
        error(f"Cannot migrate {service_yaml}: {e}")
        return 1
    lost = list(migration.lost)
    # common's lift drops description/labels from legacy calibration and
    # feedback_latency resources, so the manifest no longer has them: read
    # them from the source (which load_manifest has already parsed).
    lost.extend(_lift_dropped_fields(yaml.safe_load(input_path.read_text(encoding="utf-8"))))
    for item in lost:
        warning(f"Not carried into v2: {item}")
    for note in migration.notes:
        warning(f"Check: {note}")

    # Generate output YAML
    yaml_output = yaml.safe_dump(
        migration.document,
        default_flow_style=False,
        sort_keys=False,
        allow_unicode=True,
    )

    # Add header comment
    header_comment = (
        "# OpenSRM v2 manifest (opensrm.nthlayer.io/v2)\n"
        "# Migrated from legacy NthLayer format\n"
        f"# Original file: {input_path.name}\n"
        "#\n"
        "# For more information, see:\n"
        "# https://github.com/rsionnach/opensrm\n"
        "#\n\n"
    )
    yaml_output = header_comment + yaml_output

    if dry_run:
        # Print to stdout
        console.print()
        header(f"Migration Preview: {manifest.name}")
        console.print()
        console.print("[muted]─" * 60 + "[/muted]")
        print(yaml_output)
        console.print("[muted]─" * 60 + "[/muted]")
        console.print()
        console.print("[muted]Run without --dry-run to write to file[/muted]")
        return 0

    # Determine output path
    if output_dir:
        output_path = Path(output_dir) / f"{manifest.name}.reliability.yaml"
    else:
        output_path = input_path.parent / f"{manifest.name}.reliability.yaml"

    # Check if output file exists
    if output_path.exists() and not force:
        error(f"Output file already exists: {output_path}")
        console.print("[muted]Use --force to overwrite[/muted]")
        return 1

    # Write output file
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(yaml_output)
    except Exception as e:
        error(f"Failed to write {output_path}: {e}")
        return 1

    # Print summary
    console.print()
    header(f"Migration Complete: {manifest.name}")
    console.print()

    console.print("  [success]✓[/success] Converted from legacy NthLayer format to OpenSRM v2")
    console.print()

    console.print("  [bold]Changes:[/bold]")
    console.print("    • Added apiVersion: opensrm.nthlayer.io/v2")
    console.print("    • Added kind: ServiceManifest")
    console.print("    • The team is now the owner group, SLOs are OpenSLO documents")

    if manifest.type in ("background-job", "pipeline"):
        original_type = "background-job" if manifest.type == "worker" else "pipeline"
        console.print(f"    • Normalized service type: {original_type} → {manifest.type}")

    console.print()
    console.print(f"  [bold]Output:[/bold] {output_path}")
    console.print()

    # Show next steps
    console.print("  [bold]Next steps:[/bold]")
    console.print(f"    1. Review the migrated file: [info]{output_path}[/info]")
    console.print(f"    2. Validate: [info]nthlayer validate {output_path}[/info]")
    console.print(f"    3. Test: [info]nthlayer plan {output_path}[/info]")
    console.print()

    # Warn about legacy file
    warning(f"The legacy file ({input_path.name}) can be removed after validation")
    console.print()

    return 0
