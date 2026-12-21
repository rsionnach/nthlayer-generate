"""Check commands report success only when they checked something (batch opensrm-qcoj).

Decision fail-closed (nthlayer docs/superpowers/decisions/fail-closed.md,
item 2): "could not decide" and "did not happen" are their own outcomes,
never folded into success. Each case here used to exit 0 having checked
nothing. Inputs are shipped files where one exists: generate's examples/ and
the OpenSRM spec's v2 examples in the sibling opensrm checkout.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from nthlayer_generate.cli.validate_spec import validate_spec_command
from nthlayer_generate.demo import load_demo_data
from nthlayer_generate.validation.conftest import ConftestValidator

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples" / "services"
V2_EXAMPLES = REPO.parent / "opensrm" / "spec" / "v2" / "examples"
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


def test_a_v2_directory_is_not_a_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    services = V2_EXAMPLES / "services"
    assert sorted(services.glob("*.yaml")), "the sibling opensrm checkout has the v2 examples"

    assert validate_spec_command(str(services)) == 2


def test_a_v2_manifest_is_not_a_pass() -> None:
    assert validate_spec_command(str(V2_EXAMPLES / "services" / "api.yaml")) == 2


def test_a_legacy_spec_is_still_checked() -> None:
    # The shipped payment-api example passes the shipped policies.
    assert validate_spec_command(str(LEGACY_SPEC)) == 0
