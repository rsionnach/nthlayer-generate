"""Tests for the `nthlayer migrate-manifest` CLI command (opensrm-b22.2)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from golden._corpus import OPENSRM


def _v1_payload() -> dict:
    return {
        "apiVersion": "srm/v1",
        "kind": "ServiceReliabilityManifest",
        "metadata": {"name": "svc", "team": "team-a", "tier": "critical"},
        "spec": {
            "type": "api",
            "slos": {
                "availability": {
                    "target": 99.9,
                    "window": "30d",
                    "indicator": {"query": "rate(http[5m])"},
                },
            },
        },
    }


class TestMigrateManifestCommand:
    def test_writes_v2_file_alongside_input(self, tmp_path):
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        in_file = tmp_path / "svc.yaml"
        in_file.write_text(yaml.safe_dump(_v1_payload()))

        rc = migrate_manifest_command(str(in_file))
        assert rc == 0
        out_file = tmp_path / "svc.v2.yaml"
        assert out_file.exists()
        out_data = yaml.safe_load(out_file.read_text())
        assert out_data["apiVersion"] == "opensrm.nthlayer.io/v2"
        assert out_file.read_text().splitlines()[0] == (
            "# OpenSRM v2 manifest (migrated from srm/v1)"
        )

    def test_explicit_output_path(self, tmp_path):
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        in_file = tmp_path / "svc.yaml"
        in_file.write_text(yaml.safe_dump(_v1_payload()))
        out_file = tmp_path / "subdir" / "v2.yaml"

        rc = migrate_manifest_command(str(in_file), output_path=str(out_file))
        assert rc == 0
        assert out_file.exists()

    def test_dry_run_does_not_write(self, tmp_path, capsys):
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        in_file = tmp_path / "svc.yaml"
        in_file.write_text(yaml.safe_dump(_v1_payload()))

        rc = migrate_manifest_command(str(in_file), dry_run=True)
        assert rc == 0
        # No .v2.yaml file should be created.
        assert not (tmp_path / "svc.v2.yaml").exists()
        captured = capsys.readouterr()
        assert "opensrm.nthlayer.io/v2" in captured.out

    def test_existing_output_without_force_fails(self, tmp_path):
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        in_file = tmp_path / "svc.yaml"
        in_file.write_text(yaml.safe_dump(_v1_payload()))
        out_file = tmp_path / "svc.v2.yaml"
        out_file.write_text("# pre-existing")

        rc = migrate_manifest_command(str(in_file), output_path=str(out_file))
        assert rc == 1
        # Pre-existing file unchanged.
        assert out_file.read_text() == "# pre-existing"

    def test_force_overwrites(self, tmp_path):
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        in_file = tmp_path / "svc.yaml"
        in_file.write_text(yaml.safe_dump(_v1_payload()))
        out_file = tmp_path / "svc.v2.yaml"
        out_file.write_text("# pre-existing")

        rc = migrate_manifest_command(str(in_file), output_path=str(out_file), force=True)
        assert rc == 0
        assert "opensrm.nthlayer.io/v2" in out_file.read_text()

    def test_already_v2_input_is_noop(self, tmp_path):
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        in_file = tmp_path / "svc.yaml"
        in_file.write_text(
            yaml.safe_dump(
                {
                    "apiVersion": "opensrm.nthlayer.io/v2",
                    "kind": "ServiceManifest",
                    "metadata": {"name": "svc", "labels": {"tier": "critical", "type": "api"}},
                    "spec": {
                        "owner": {"group": "group:default/team-a"},
                        "service": {"name": "svc"},
                    },
                }
            )
        )

        rc = migrate_manifest_command(str(in_file))
        assert rc == 0
        # No .v2.yaml side-output created (already-v2 input is a no-op).
        assert not (tmp_path / "svc.v2.yaml").exists()

    def test_missing_input_returns_1(self, tmp_path):
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        rc = migrate_manifest_command(str(tmp_path / "nonexistent.yaml"))
        assert rc == 1

    def test_invalid_yaml_returns_1(self, tmp_path):
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        in_file = tmp_path / "bad.yaml"
        in_file.write_text("apiVersion: srm/v1\n  bad indent: oops:")
        rc = migrate_manifest_command(str(in_file))
        assert rc == 1

    def test_unsupported_input_apiversion_returns_1(self, tmp_path):
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        in_file = tmp_path / "weird.yaml"
        in_file.write_text(yaml.safe_dump({"apiVersion": "something/else"}))
        rc = migrate_manifest_command(str(in_file))
        assert rc == 1


DEMO_SPECS = Path(__file__).resolve().parent / "fixtures" / "demo_specs"
DEMO_FILES = ["payment-api.yaml", "fraud-detect.yaml", "order-service.yaml", "checkout-svc.yaml"]


class TestDemoSpecsViaCLI:
    """End-to-end: every demo spec converts via the CLI command + writes a parseable v2 file.

    The specs are the front door's demo/specs, vendored under
    tests/fixtures/demo_specs (see its README for the source and why).
    Nothing here skips: a missing directory or file fails.
    """

    def test_vendored_demo_specs_are_the_listed_files(self):
        assert DEMO_SPECS.is_dir(), f"demo specs directory missing: {DEMO_SPECS}"
        assert sorted(p.name for p in DEMO_SPECS.glob("*.yaml")) == sorted(DEMO_FILES)

    @pytest.mark.parametrize("filename", DEMO_FILES)
    def test_demo_spec_migrates_via_cli(self, tmp_path, filename: str):
        from nthlayer_common.manifest.parser.v2 import parse_opensrm_v2

        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        src = DEMO_SPECS / filename
        assert src.is_file(), f"{filename} missing from {DEMO_SPECS}"

        out = tmp_path / f"{src.stem}.v2.yaml"
        rc = migrate_manifest_command(str(src), output_path=str(out))
        assert rc == 0, f"CLI returned {rc} for {filename}"
        assert out.exists()

        # Parse the written file end-to-end through the v2 parser.
        v2_data = yaml.safe_load(out.read_text())
        manifest = parse_opensrm_v2(v2_data)
        assert manifest.name == src.stem
        # The parser takes the name from spec.service.name when it is set, so
        # the written metadata.name is checked on the document itself.
        assert v2_data["metadata"]["name"] == src.stem


class TestMigratedTargetsHaveNoFloatNoise:
    """A converted percentage is written as the decimal it names (opensrm-18uw).

    srm/v1 targets are 0-100 percentages; v2 writes ratios. 99.9 / 100 is
    0.9990000000000001 in binary floating point, and 1 - 98.5 / 100 (a
    reversal-rate ceiling) is 0.015000000000000013. The expected values here
    are computed in decimal from each demo spec's own percentages, never by
    the converter: classical targets are ``pct / 100``, the reversal-rate
    ceiling is ``1 - pct / 100`` (OpenSRM v2 judgment ``maximum_*`` fields).
    """

    @staticmethod
    def _migrate(tmp_path, filename: str) -> tuple[dict, dict]:
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        src = DEMO_SPECS / filename
        out = tmp_path / f"{src.stem}.v2.yaml"
        assert migrate_manifest_command(str(src), output_path=str(out)) == 0
        return yaml.safe_load(src.read_text())["spec"]["slos"], yaml.safe_load(out.read_text())[
            "spec"
        ]

    @staticmethod
    def _nearest_float(value) -> float:
        """The float nearest the exact decimal *value*: what the manifest should hold."""
        return float(value)

    @pytest.mark.parametrize("filename", ["payment-api.yaml", "fraud-detect.yaml"])
    def test_classical_target_is_the_percentage_over_100(self, tmp_path, filename: str):
        from decimal import Decimal

        slos, spec = self._migrate(tmp_path, filename)
        written = {s["metadata"]["name"]: s["spec"]["objectives"][0]["target"] for s in spec["slo"]}
        assert written, f"{filename}: no classical SLO written"
        for name, target in written.items():
            expected = self._nearest_float(Decimal(str(slos[name]["target"])) / 100)
            assert target == expected, f"{filename} {name}: {target!r} != {expected!r}"

    def test_reversal_rate_ceiling_is_one_minus_the_percentage(self, tmp_path):
        from decimal import Decimal

        slos, spec = self._migrate(tmp_path, "fraud-detect.yaml")
        (item,) = [j for j in spec["judgment_slo"] if j["judgment_type"] == "reversal_rate"]
        ceiling = item["target"]["maximum_reversal_rate"]
        expected = self._nearest_float(1 - Decimal(str(slos["reversal_rate"]["target"])) / 100)
        assert ceiling == expected, f"{ceiling!r} != {expected!r}"

    @pytest.mark.parametrize("percent", ["99.999", "99.9995", "99.9999"])
    def test_small_ceiling_has_no_noise(self, tmp_path, percent: str):
        """1 - pct / 100 carries ~1e-16 absolute error, which for a ceiling near
        zero is large relative error: five or more nines must still come out clean."""
        from decimal import Decimal

        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        doc = yaml.safe_load((DEMO_SPECS / "fraud-detect.yaml").read_text())
        doc["spec"]["slos"]["reversal_rate"]["target"] = float(percent)
        src = tmp_path / "fraud-detect.yaml"
        src.write_text(yaml.safe_dump(doc))
        out = tmp_path / "fraud-detect.v2.yaml"
        assert migrate_manifest_command(str(src), output_path=str(out)) == 0
        spec = yaml.safe_load(out.read_text())["spec"]
        (item,) = [j for j in spec["judgment_slo"] if j["judgment_type"] == "reversal_rate"]
        ceiling = item["target"]["maximum_reversal_rate"]
        expected = self._nearest_float(1 - Decimal(percent) / 100)
        assert ceiling == expected, f"{ceiling!r} != {expected!r}"
        # Non-vacuous: the plain binary complement is noisy for this input.
        assert 1 - float(percent) / 100.0 != expected

    def test_noisy_demo_values_are_present(self):
        """Non-vacuous: the fixtures hold percentages whose binary ratio is noisy."""
        fraud = yaml.safe_load((DEMO_SPECS / "fraud-detect.yaml").read_text())["spec"]["slos"]
        payment = yaml.safe_load((DEMO_SPECS / "payment-api.yaml").read_text())["spec"]["slos"]
        assert repr(fraud["availability"]["target"] / 100.0) != "0.999"
        assert repr(1 - fraud["reversal_rate"]["target"] / 100.0) != "0.015"
        assert repr(payment["availability"]["target"] / 100.0) != "0.9999"


class TestTidyFloats:
    """Unit behaviour of the float tidy (opensrm-18uw)."""

    def test_nested_floats_are_tidied_and_other_values_kept(self):
        from nthlayer_generate.cli.migrate_manifest import tidy_floats

        doc = {
            "a": [0.9990000000000001, {"b": 0.015000000000000013}],
            "n": 3,
            "flag": True,
            "s": "0.9990000000000001",
            "none": None,
        }
        assert tidy_floats(doc) == {
            "a": [0.999, {"b": 0.015}],
            "n": 3,
            "flag": True,
            "s": "0.9990000000000001",
            "none": None,
        }
        assert type(tidy_floats(doc)["n"]) is int
        assert tidy_floats(doc)["flag"] is True

    def test_declared_precision_is_kept(self):
        from nthlayer_generate.cli.migrate_manifest import tidy_floats

        # Values a manifest plausibly declares survive unchanged.
        for value in (0.999, 0.99999, 0.0005, 1e-06, 0.123456789012, 250.0, 0.0):
            assert tidy_floats(value) == value

    def test_large_floats_keep_every_digit(self):
        """Only decimal places are cut: a float copied through from the input
        keeps its significant digits, however many it has."""
        from nthlayer_generate.cli.migrate_manifest import tidy_floats

        for value in (12345.678901234567, 1234567890123.5, 250.123456789012):
            assert tidy_floats(value) == value

    def test_input_is_not_changed(self):
        from nthlayer_generate.cli.migrate_manifest import tidy_floats

        doc = {"a": [0.9990000000000001]}
        tidy_floats(doc)
        assert doc == {"a": [0.9990000000000001]}


AI_GATE_EXAMPLE = (
    Path(__file__).resolve().parents[1] / "examples" / "opensrm" / "ai-gate.reliability.yaml"
)


class TestAiGateJudgmentThresholds:
    """srm/v1 judgment magnitudes migrate to spec.judgment_threshold (opensrm-tnz3).

    Expected values are read from the example file, never hardcoded. The shapes
    asserted follow nthlayer-common 4.0 (docs/upgrading-4.0.md): calibration's
    target is `maximum_expected_calibration_error`; feedback_latency's is
    `maximum_p50` as a "<n>s" Duration string.
    """

    def test_example_calibration_and_feedback_latency_become_thresholds(self, tmp_path):
        """Relies on `nthlayer_common.manifest.v1_compat.convert_v1_to_v2`."""
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        src = yaml.safe_load(AI_GATE_EXAMPLE.read_text())["spec"]["slos"]
        cal_target = src["calibration"]["target"]
        lat_target = src["feedback_latency"]["target"]

        out = tmp_path / "ai-gate.v2.yaml"
        rc = migrate_manifest_command(str(AI_GATE_EXAMPLE), output_path=str(out))
        assert rc == 0
        spec = yaml.safe_load(out.read_text())["spec"]

        thresholds = {t["type"]: t for t in spec["judgment_threshold"]}
        assert thresholds["calibration"]["bounds"] == {
            "maximum_expected_calibration_error": cal_target
        }
        # srm/v1 had no bins key and defaulted to 10; v2 calibration requires bins.
        assert thresholds["calibration"]["measurement"] == {
            "bins": 10,
            "window": src["calibration"]["window"],
        }
        assert thresholds["feedback_latency"]["bounds"] == {"maximum_p50": f"{int(lat_target)}s"}
        slo_types = {s["judgment_type"] for s in spec["judgment_slo"]}  # inline items (a742)
        # Non-vacuous: the other judgment SLOs are still there.
        assert {"reversal_rate", "high_confidence_failure"} <= slo_types
        assert not slo_types & {"calibration", "feedback_latency"}

    @pytest.mark.parametrize("section", ["segments", "stability", "audit_backlog"])
    def test_removed_srm_v1_threshold_is_rejected_cleanly(self, tmp_path, section):
        """Cleanly = returns exit code 1 (the command handles the error, so no
        exception/traceback escapes this direct call) and writes no output file.

        The 0.05 / 30d payload is a placeholder: the section type alone triggers
        the rejection in nthlayer-common 4.0.0.
        """
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        payload = yaml.safe_load(AI_GATE_EXAMPLE.read_text())
        payload["spec"]["slos"][section] = {"target": 0.05, "window": "30d"}
        in_file = tmp_path / "ai-gate.yaml"
        in_file.write_text(yaml.safe_dump(payload))
        out = tmp_path / "ai-gate.v2.yaml"

        rc = migrate_manifest_command(str(in_file), output_path=str(out))
        assert rc == 1
        assert not out.exists()


class TestOpensrmV1:
    """opensrm/v1 -> v2 (opensrm-pnmv).

    Fixtures follow opensrm/spec/v1/schema.json and the spec's
    opensrm/examples/*.yaml (api-minimal, ai-gate-minimal), not the converter.
    """

    @staticmethod
    def _doc(**spec) -> dict:
        return {
            "apiVersion": "opensrm/v1",
            "kind": "ServiceReliabilityManifest",
            "metadata": {"name": "my-service", "team": "platform", "tier": "standard"},
            "spec": {
                "type": "api",
                "slos": {"availability": {"target": 0.999, "window": "30d"}},
                **spec,
            },
        }

    def _write(self, tmp_path, doc=None, **spec) -> Path:
        p = tmp_path / "svc.yaml"
        p.write_text(yaml.safe_dump(doc if doc is not None else self._doc(**spec)))
        return p

    @staticmethod
    def _run(*args, **kwargs) -> int:
        from nthlayer_generate.cli.migrate_manifest import migrate_manifest_command

        return migrate_manifest_command(*args, **kwargs)

    @staticmethod
    def _capture_warnings(monkeypatch) -> list[str]:
        from nthlayer_generate.cli import migrate_manifest

        calls: list[str] = []
        monkeypatch.setattr(migrate_manifest, "warning", calls.append)
        return calls

    def test_lossless_converts(self, tmp_path):
        p = self._write(tmp_path)
        assert self._run(str(p)) == 0
        text = (tmp_path / "svc.v2.yaml").read_text()
        assert yaml.safe_load(text)["apiVersion"] == "opensrm.nthlayer.io/v2"
        assert text.splitlines()[0] == "# OpenSRM v2 manifest (migrated from opensrm/v1)"

    def test_lossy_refuses_without_the_flag(self, tmp_path):
        p = self._write(tmp_path, deployment={"gates": {}})
        assert self._run(str(p)) == 1
        assert not (tmp_path / "svc.v2.yaml").exists()

    def test_lossy_writes_with_the_flag(self, tmp_path):
        p = self._write(tmp_path, deployment={"gates": {}})
        assert self._run(str(p), allow_lossy=True) == 0
        out = yaml.safe_load((tmp_path / "svc.v2.yaml").read_text())
        assert "deployment" not in out["spec"]

    def test_dropped_field_is_warned_with_path(self, tmp_path, monkeypatch):
        calls = self._capture_warnings(monkeypatch)
        p = self._write(tmp_path, deployment={"gates": {}})
        assert self._run(str(p), allow_lossy=True) == 0
        assert any(c.startswith("Not migrated: spec.deployment") for c in calls)

    def test_missing_type_needs_service_type(self, tmp_path):
        doc = self._doc()
        del doc["spec"]["type"]
        p = self._write(tmp_path, doc)
        assert self._run(str(p)) == 1
        assert self._run(str(p), service_type="api") == 0

    def test_unconvertible_document_returns_1(self, tmp_path):
        doc = self._doc()
        doc["metadata"]["tier"] = "gold"
        p = self._write(tmp_path, doc)
        assert self._run(str(p), allow_lossy=True) == 1
        assert not (tmp_path / "svc.v2.yaml").exists()

    def test_assumed_only_field_does_not_refuse(self, tmp_path, monkeypatch):
        """ai-gate calibration declares no bins in v1; the assumption is
        reported but is not loss, so no --allow-lossy is needed."""
        calls = self._capture_warnings(monkeypatch)
        doc = self._doc(
            type="ai-gate",
            slos={
                "availability": {"target": 0.999, "window": "30d"},
                "judgment": {"calibration": {"target": 0.10, "window": "30d"}},
            },
        )
        p = self._write(tmp_path, doc)
        assert self._run(str(p)) == 0
        out = yaml.safe_load((tmp_path / "svc.v2.yaml").read_text())
        assert out["spec"]["judgment_threshold"][0]["type"] == "calibration"
        assumed = [c for c in calls if c.startswith("Converted with an assumption:")]
        assert len(assumed) == 1
        assert "spec.slos.judgment.calibration" in assumed[0]
        assert not any(c.startswith("Not migrated:") for c in calls)

    def _with_openslo_ref(self, tmp_path, ref: str = "extra-slo.yaml") -> Path:
        # A valid OpenSLO v1 SLO per the OpenSLO v1 spec (github.com/OpenSLO/OpenSLO,
        # "SLO" kind): spec.service, an inline spec.indicator (SLI with a
        # ratioMetric of good/total metricSources), spec.timeWindow,
        # spec.budgetingMethod and spec.objectives. Written independently of the
        # converter's own output, which omits indicator and budgetingMethod.
        (tmp_path / "extra-slo.yaml").write_text(
            yaml.safe_dump(
                {
                    "apiVersion": "openslo/v1",
                    "kind": "SLO",
                    "metadata": {"name": "my-service-availability"},
                    "spec": {
                        "service": "my-service",
                        "indicator": {
                            "metadata": {"name": "my-service-good-requests"},
                            "spec": {
                                "ratioMetric": {
                                    "counter": True,
                                    "good": {
                                        "metricSource": {
                                            "type": "Prometheus",
                                            "spec": {
                                                "query": 'sum(rate(http_requests_total{code!~"5.."}[5m]))'
                                            },
                                        }
                                    },
                                    "total": {
                                        "metricSource": {
                                            "type": "Prometheus",
                                            "spec": {"query": "sum(rate(http_requests_total[5m]))"},
                                        }
                                    },
                                }
                            },
                        },
                        "timeWindow": [{"duration": "30d", "isRolling": True}],
                        "budgetingMethod": "Occurrences",
                        "objectives": [{"displayName": "99.9% availability", "target": 0.999}],
                    },
                }
            )
        )
        doc = self._doc(slos={"openslo": [{"path": ref}]})
        return self._write(tmp_path, doc)

    def test_relative_ref_warns_when_output_moves(self, tmp_path, monkeypatch):
        calls = self._capture_warnings(monkeypatch)
        p = self._with_openslo_ref(tmp_path)
        out = tmp_path / "elsewhere" / "svc.v2.yaml"
        assert self._run(str(p), output_path=str(out)) == 0
        assert out.exists()
        refs = [c for c in calls if "extra-slo.yaml" in c]
        assert len(refs) == 1

    def test_a_dry_run_warns_as_the_write_would(self, tmp_path, monkeypatch):
        """A preview for another directory showed the YAML and not that its
        relative $ref would resolve elsewhere (opensrm-xsz2)."""
        calls = self._capture_warnings(monkeypatch)
        p = self._with_openslo_ref(tmp_path)
        out = tmp_path / "elsewhere" / "svc.v2.yaml"
        assert self._run(str(p), output_path=str(out), dry_run=True) == 0
        assert not out.parent.exists()
        previewed = list(calls)
        calls.clear()
        assert self._run(str(p), output_path=str(out)) == 0
        assert len(previewed) == 1 and "extra-slo.yaml" in previewed[0]
        assert previewed == calls

    def test_relative_ref_silent_when_output_beside_input(self, tmp_path, monkeypatch):
        calls = self._capture_warnings(monkeypatch)
        p = self._with_openslo_ref(tmp_path)
        assert self._run(str(p)) == 0
        assert (tmp_path / "svc.v2.yaml").exists()
        assert not [c for c in calls if "extra-slo.yaml" in c]

    # A v2 $ref is relative and stays inside the load root (opensrm-a742);
    # an absolute v1 openslo.path is written relative to the output's
    # directory, naming the same file (Rob, 2026-12-15, opensrm-vwwd).

    def _shared_ref(self, tmp_path) -> Path:
        """svc/svc.yaml whose openslo.path is the absolute shared/extra-slo.yaml."""
        (tmp_path / "svc").mkdir()
        p = self._with_openslo_ref(tmp_path / "svc", ref="placeholder")
        (tmp_path / "shared").mkdir()
        target = (tmp_path / "svc" / "extra-slo.yaml").rename(
            tmp_path / "shared" / "extra-slo.yaml"
        )
        doc = yaml.safe_load(p.read_text())
        doc["spec"]["slos"]["openslo"][0]["path"] = str(target.resolve())
        p.write_text(yaml.safe_dump(doc))
        return p

    @staticmethod
    def _slo_names(path: Path, **kwargs) -> list[str]:
        from nthlayer_common.manifest import load_manifest

        return [s.name for s in load_manifest(path, **kwargs).slos]

    def test_absolute_ref_inside_input_dir_is_written_relative(self, tmp_path, monkeypatch):
        calls = self._capture_warnings(monkeypatch)
        p = self._with_openslo_ref(tmp_path, ref=str((tmp_path / "extra-slo.yaml").resolve()))
        assert self._run(str(p)) == 0
        out = tmp_path / "svc.v2.yaml"
        assert yaml.safe_load(out.read_text())["spec"]["slo"][0] == {"$ref": "extra-slo.yaml"}
        assert not [c for c in calls if "extra-slo.yaml" in c]
        assert self._slo_names(out) == ["my-service-availability"]

    def test_absolute_ref_follows_a_moved_output(self, tmp_path, monkeypatch):
        """The rewritten ref names the same file from the output's directory,
        and says so when that means climbing out of it."""
        calls = self._capture_warnings(monkeypatch)
        p = self._with_openslo_ref(tmp_path, ref=str((tmp_path / "extra-slo.yaml").resolve()))
        out = tmp_path / "elsewhere" / "svc.v2.yaml"
        assert self._run(str(p), output_path=str(out)) == 0
        assert yaml.safe_load(out.read_text())["spec"]["slo"][0] == {"$ref": "../extra-slo.yaml"}
        (climbs,) = [c for c in calls if "climbs out" in c]
        assert "../extra-slo.yaml" in climbs
        assert "--ref-root" in climbs
        # It was absolute, so the "relative ref moved" warning is not its.
        assert not [c for c in calls if "is relative" in c]
        assert self._slo_names(out, ref_root=tmp_path) == ["my-service-availability"]

    def test_absolute_ref_outside_input_dir_migrates_and_warns(self, tmp_path, monkeypatch):
        calls = self._capture_warnings(monkeypatch)
        p = self._shared_ref(tmp_path)
        assert self._run(str(p)) == 0
        out = tmp_path / "svc" / "svc.v2.yaml"
        assert yaml.safe_load(out.read_text())["spec"]["slo"][0] == {
            "$ref": "../shared/extra-slo.yaml"
        }
        (climbs,) = [c for c in calls if "climbs out" in c]
        assert (
            f"update the v1 path {str((tmp_path / 'shared' / 'extra-slo.yaml').resolve())!r}"
            in climbs
        )
        assert self._slo_names(out, ref_root=tmp_path) == ["my-service-availability"]

    def test_the_climb_warning_offers_a_fix_the_cli_can_make(self, tmp_path, monkeypatch):
        """Move the file or the output (opensrm-rp5r), or name a root: every
        command that loads a manifest takes one (opensrm-8znm)."""
        calls = self._capture_warnings(monkeypatch)
        assert self._run(str(self._shared_ref(tmp_path))) == 0
        (climbs,) = [c for c in calls if "climbs out" in c]
        assert "--ref-root" in climbs
        # Rewritten from an absolute path: moving the output beside the file works.
        assert "or write the output beside the file" in climbs

    def test_a_kept_climbing_ref_is_told_to_change_the_v1_path(self, tmp_path, monkeypatch):
        """A relative v1 path is written verbatim, so moving the output does
        not help; only a new v1 path does (opensrm-rp5r)."""
        calls = self._capture_warnings(monkeypatch)
        p = self._shared_ref(tmp_path)
        doc = yaml.safe_load(p.read_text())
        doc["spec"]["slos"]["openslo"][0]["path"] = "../shared/extra-slo.yaml"
        p.write_text(yaml.safe_dump(doc))
        assert self._run(str(p)) == 0
        (climbs,) = [c for c in calls if "climbs out" in c]
        assert "point the v1 openslo path at it, and re-run" in climbs
        assert "--ref-root" in climbs
        assert "write the output beside" not in climbs

    def test_no_root_is_offered_for_a_kept_ref_that_names_another_file(self, tmp_path, monkeypatch):
        """From an output at another depth the same words name a file that is
        not there, and no --ref-root makes that load."""
        calls = self._capture_warnings(monkeypatch)
        p = self._shared_ref(tmp_path)
        doc = yaml.safe_load(p.read_text())
        doc["spec"]["slos"]["openslo"][0]["path"] = "../shared/extra-slo.yaml"
        p.write_text(yaml.safe_dump(doc))
        out = tmp_path / "b" / "c" / "svc.v2.yaml"
        assert self._run(str(p), output_path=str(out)) == 0
        (climbs,) = [c for c in calls if "climbs out" in c]
        assert "--ref-root" not in climbs
        assert "point the v1 openslo path at it, and re-run" in climbs

        # A sibling directory at the same depth names the same file.
        calls.clear()
        out = tmp_path / "other" / "svc.v2.yaml"
        assert self._run(str(p), output_path=str(out)) == 0
        (climbs,) = [c for c in calls if "climbs out" in c]
        assert "--ref-root" in climbs
        assert self._slo_names(out, ref_root=tmp_path) == ["my-service-availability"]

    def test_placing_refs_leaves_the_converted_manifest_unchanged(self, tmp_path):
        """_place_refs returns the manifest to write; it does not edit its
        argument (opensrm-rp5r)."""
        import copy

        from nthlayer_generate.cli.migrate_manifest import _place_refs

        target = str((tmp_path / "shared" / "extra-slo.yaml").resolve())
        v2 = {"spec": {"slo": [{"$ref": target}]}}
        before = copy.deepcopy(v2)
        placed = _place_refs(v2, tmp_path / "svc" / "svc.yaml", tmp_path / "svc" / "svc.v2.yaml")
        assert v2 == before
        assert placed.written == {"spec": {"slo": [{"$ref": "../shared/extra-slo.yaml"}]}}
        assert placed.checked == placed.written
        assert placed.climbing == [("../shared/extra-slo.yaml", target)]

    def test_relative_climbing_ref_migrates_and_warns(self, tmp_path, monkeypatch):
        """The round trip checks a climbing v1 path inside a root that holds
        it; a 5.22.0 default root would refuse it, though the file exists.
        The output is refused by a default load too, so it says so."""
        calls = self._capture_warnings(monkeypatch)
        p = self._shared_ref(tmp_path)
        doc = yaml.safe_load(p.read_text())
        doc["spec"]["slos"]["openslo"][0]["path"] = "../shared/extra-slo.yaml"
        p.write_text(yaml.safe_dump(doc))
        assert self._run(str(p)) == 0
        out = tmp_path / "svc" / "svc.v2.yaml"
        assert yaml.safe_load(out.read_text())["spec"]["slo"][0] == {
            "$ref": "../shared/extra-slo.yaml"
        }
        climbs = [c for c in calls if "climbs out" in c]
        assert len(climbs) == 1 and "update the v1 path" not in climbs[0]
        assert self._slo_names(out, ref_root=tmp_path) == ["my-service-availability"]

    def test_dry_run_warns_about_a_climbing_ref(self, tmp_path, monkeypatch):
        calls = self._capture_warnings(monkeypatch)
        p = self._shared_ref(tmp_path)
        assert self._run(str(p), dry_run=True) == 0
        assert len([c for c in calls if "climbs out" in c]) == 1
        assert not (tmp_path / "svc" / "svc.v2.yaml").exists()

    def test_openslo_path_through_a_symlink_loop_returns_1(self, tmp_path):
        """Path.resolve raises RuntimeError for a loop before Python 3.13."""
        (tmp_path / "a").symlink_to(tmp_path / "b")
        (tmp_path / "b").symlink_to(tmp_path / "a")
        p = self._write(tmp_path, self._doc(slos={"openslo": [{"path": "a/x.yaml"}]}))
        assert self._run(str(p)) == 1
        assert not (tmp_path / "svc.v2.yaml").exists()

    def test_openslo_path_with_a_nul_byte_returns_1(self, tmp_path):
        p = self._write(tmp_path, self._doc(slos={"openslo": [{"path": "a\x00b.yaml"}]}))
        assert self._run(str(p)) == 1
        assert not (tmp_path / "svc.v2.yaml").exists()

    def test_openslo_path_that_is_a_directory_returns_1(self, tmp_path):
        (tmp_path / "sub").mkdir()
        p = self._write(tmp_path, self._doc(slos={"openslo": [{"path": "sub"}]}))
        assert self._run(str(p)) == 1
        assert not (tmp_path / "svc.v2.yaml").exists()

    def test_openslo_path_with_invalid_utf8_returns_1(self, tmp_path):
        (tmp_path / "bad.yaml").write_bytes(b"\xff\xfe\x00")
        p = self._write(tmp_path, self._doc(slos={"openslo": [{"path": "bad.yaml"}]}))
        assert self._run(str(p)) == 1
        assert not (tmp_path / "svc.v2.yaml").exists()

    def test_openslo_path_to_missing_file_returns_1(self, tmp_path):
        p = self._write(tmp_path, self._doc(slos={"openslo": [{"path": "nope.yaml"}]}))
        assert self._run(str(p)) == 1
        assert not (tmp_path / "svc.v2.yaml").exists()

    def test_srm_v1_warns_that_opensrm_flags_are_ignored(self, tmp_path, monkeypatch):
        src = tmp_path / "old.yaml"
        src.write_text(yaml.safe_dump(_v1_payload()))
        calls = self._capture_warnings(monkeypatch)
        baseline = self._run(str(src), dry_run=True)
        assert not [c for c in calls if "--service-type" in c]
        rc = self._run(str(src), dry_run=True, service_type="api")
        assert rc == baseline
        assert [c for c in calls if "--service-type" in c]

    def test_srm_v1_warns_once_when_only_allow_lossy_is_given(self, tmp_path, monkeypatch):
        src = tmp_path / "old.yaml"
        src.write_text(yaml.safe_dump(_v1_payload()))
        calls = self._capture_warnings(monkeypatch)
        assert self._run(str(src), dry_run=True, allow_lossy=True) == 0
        assert len([c for c in calls if "--allow-lossy" in c]) == 1

    def test_flags_are_wired(self):
        from nthlayer_generate.demo import build_parser

        args = build_parser().parse_args(
            ["migrate-manifest", "x.yaml", "--allow-lossy", "--service-type", "api"]
        )
        assert (args.allow_lossy, args.service_type) == (True, "api")


# The spec repo is a sibling checkout; its location is declared once, in the
# golden corpus, and the tests below assert the examples are there.
OPENSRM_EXAMPLES = OPENSRM / "examples"

# Expected CLI outcome per published opensrm/v1 example, derived from each
# file's keys against the design spec's §4 field-mapping table
# (nthlayer/docs/superpowers/specs/2026-10-22-pnmv-opensrm-v1-migration-design.md),
# not from running the converter. Every example declares
# spec.observability.metrics, which §4 marks unmapped ("v2 needs a type per
# metric") and absent from the output, i.e. dropped => lossy => exit 1 without
# --allow-lossy. An example without spec.type also needs --service-type
# (§4 spec.type row). Tuple: (service_type needed, a dropped path §4 names).
OPENSRM_EXAMPLE_EXPECTATIONS: dict[str, tuple[str | None, str]] = {
    # §4 spec.observability.metrics; also judgment.reversal_rate/high_confidence_failure, contract.judgment
    "ai-gate-full.yaml": (None, "spec.observability.metrics"),
    # §4 spec.observability.metrics; also spec.slos.judgment.reversal_rate
    "ai-gate-minimal.yaml": (None, "spec.observability.metrics"),
    # §4 spec.observability.metrics; also judgment.reversal_rate/high_confidence_failure
    "ai-gate-security-scanner.yaml": (None, "spec.observability.metrics"),
    # §4 spec.type absent => --service-type; spec.deployment, notifications, slos.throughput unmapped
    "api-full.yaml": ("api", "spec.deployment"),
    # §4 spec.type absent (labels.type is metadata) => --service-type; spec.deployment unmapped
    "api-internal.yaml": ("api", "spec.deployment"),
    # §4 spec.observability.metrics unmapped
    "api-minimal.yaml": (None, "spec.observability.metrics"),
    # §4 spec.slos.success_rate / schedule_adherence / data_freshness / throughput unmapped
    "batch-etl.yaml": (None, "spec.slos.success_rate"),
    # §4 spec.slos.replication_lag / throughput unmapped; spec.deployment unmapped
    "database-mysql.yaml": (None, "spec.slos.replication_lag"),
}

# At import: a parametrize over an empty list would collect nothing.
OPENSRM_EXAMPLE_NAMES = sorted(OPENSRM_EXAMPLE_EXPECTATIONS)
assert OPENSRM_EXAMPLE_NAMES, "no opensrm/v1 example expectations declared"


def test_opensrm_examples_are_all_covered():
    found = sorted(p.name for p in OPENSRM_EXAMPLES.glob("*.yaml"))
    assert len(found) >= 8, f"expected >=8 opensrm/v1 examples in {OPENSRM_EXAMPLES}"
    assert set(found) == set(OPENSRM_EXAMPLE_EXPECTATIONS)


@pytest.mark.parametrize("name", OPENSRM_EXAMPLE_NAMES)
def test_opensrm_example_migrates_per_field_map(tmp_path, monkeypatch, name):
    from nthlayer_generate.cli import migrate_manifest

    service_type, dropped_path = OPENSRM_EXAMPLE_EXPECTATIONS[name]
    src = OPENSRM_EXAMPLES / name
    out = tmp_path / "out.v2.yaml"

    assert migrate_manifest.migrate_manifest_command(str(src), output_path=str(out)) == 1
    assert not out.exists()
    if service_type is not None:
        # Lossy acknowledged but the type is still missing.
        assert (
            migrate_manifest.migrate_manifest_command(
                str(src), output_path=str(out), allow_lossy=True
            )
            == 1
        )
        assert not out.exists()

    calls: list[str] = []
    monkeypatch.setattr(migrate_manifest, "warning", calls.append)
    rc = migrate_manifest.migrate_manifest_command(
        str(src), output_path=str(out), allow_lossy=True, service_type=service_type
    )
    assert rc == 0
    written = yaml.safe_load(out.read_text())
    assert written["apiVersion"] == "opensrm.nthlayer.io/v2"
    assert written["metadata"]["name"] == yaml.safe_load(src.read_text())["metadata"]["name"]
    # The whole path, up to the documented separator (docs-site
    # commands/migrate-manifest.md): a prefix also matched its children.
    assert any(c.startswith(f"Not migrated: {dropped_path} — ") for c in calls)
