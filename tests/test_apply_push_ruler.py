"""apply --push-ruler pushes this run's recording rules and alerts (opensrm-pm33).

The ruler is the real nthlayer-common client over an httpx MockTransport, so
each request is what Mimir would receive: one rule group per POST, under the
service's namespace (Mimir's ruler API, POST <prefix>/rules/{namespace}).
"""

from __future__ import annotations

import contextlib
import io
from pathlib import Path

import httpx
import pytest
import yaml
from golden._corpus import V2_EXAMPLES

from nthlayer_generate.cli import apply as apply_module
from nthlayer_generate.cli.apply import RulerPushFailure, apply_command
from nthlayer_generate.providers.mimir import CORTEX_RULES_API_PATH, MIMIR_RULES_API_PATH

# A v2 example with request-ratio SLOs: it yields both recording rules and alerts.
MANIFEST = V2_EXAMPLES / "services" / "api.yaml"
NAMESPACE = "checkout-api"


@pytest.fixture
def ruler(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Route the ruler client to a recorder; ``refuse`` names groups it rejects."""
    state: dict[str, object] = {"requests": [], "refuse": set()}
    real_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        group = yaml.safe_load(request.content.decode())
        state["requests"].append((request.method, request.url.path, group["name"]))  # type: ignore[union-attr]
        if group["name"] in state["refuse"]:  # type: ignore[operator]
            return httpx.Response(400, text="bad group")
        return httpx.Response(202, json={})

    def client(*args: object, **kwargs: object) -> httpx.AsyncClient:
        return real_client(*args, transport=httpx.MockTransport(handler), **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx, "AsyncClient", client)
    monkeypatch.setenv("MIMIR_RULER_URL", "http://mimir.invalid:8080")
    monkeypatch.delenv("MIMIR_RULES_API_PATH", raising=False)
    return state


@pytest.fixture
def failures(monkeypatch: pytest.MonkeyPatch) -> list[RulerPushFailure]:
    """Record each push failure apply reports, then report it as usual."""
    seen: list[RulerPushFailure] = []
    real = apply_module._report_push_failure

    def record(failure: RulerPushFailure) -> None:
        seen.append(failure)
        real(failure)

    monkeypatch.setattr(apply_module, "_report_push_failure", record)
    return seen


def _groups(path: Path) -> list[str]:
    return [g["name"] for g in yaml.safe_load(path.read_text(encoding="utf-8"))["groups"]]


def _apply(out: Path, **kwargs: object) -> int:
    assert MANIFEST.is_file(), "the sibling opensrm checkout has the v2 examples"
    with contextlib.redirect_stdout(io.StringIO()):
        return apply_command(str(MANIFEST), output_dir=str(out), push_ruler=True, **kwargs)  # type: ignore[arg-type]


def test_recording_rules_are_pushed_before_the_alerts(tmp_path: Path, ruler: dict) -> None:
    assert _apply(tmp_path) == 0

    recording = _groups(tmp_path / "recording-rules.yaml")
    alerts = _groups(tmp_path / "alerts.yaml")
    assert recording and alerts
    path = f"{MIMIR_RULES_API_PATH}/{NAMESPACE}"
    assert ruler["requests"] == [("POST", path, name) for name in recording + alerts]


def test_rules_api_path_reaches_cortex(
    tmp_path: Path, ruler: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MIMIR_RULES_API_PATH", CORTEX_RULES_API_PATH)

    assert _apply(tmp_path) == 0

    assert {path for _, path, _ in ruler["requests"]} == {f"/api/v1/rules/{NAMESPACE}"}


def test_a_recording_rules_only_run_pushes_them(tmp_path: Path, ruler: dict) -> None:
    assert _apply(tmp_path, only=["recording-rules"]) == 0

    assert [name for _, _, name in ruler["requests"]] == _groups(tmp_path / "recording-rules.yaml")
    assert not (tmp_path / "alerts.yaml").exists()


def test_a_recording_rules_file_from_an_earlier_run_is_not_pushed(
    tmp_path: Path, ruler: dict
) -> None:
    """Only what this run generated is pushed, as env3 did for alerts."""
    (tmp_path / "recording-rules.yaml").write_text(
        "groups:\n- name: stale\n  rules:\n  - record: x\n    expr: vector(1)\n"
    )

    assert _apply(tmp_path, only=["alerts"]) == 0

    assert [name for _, _, name in ruler["requests"]] == _groups(tmp_path / "alerts.yaml")


def test_a_run_with_no_rule_files_pushes_nothing_and_fails(tmp_path: Path, ruler: dict) -> None:
    assert _apply(tmp_path, only=["dashboard"]) == 1

    assert ruler["requests"] == []


def test_a_refused_recording_group_stops_the_alerts(
    tmp_path: Path, ruler: dict, failures: list[RulerPushFailure]
) -> None:
    """Alerts are not sent without the recording rules they read."""
    assert _apply(tmp_path, skip=["alerts"]) == 0  # learn the group names
    recording = _groups(tmp_path / "recording-rules.yaml")
    ruler["requests"].clear()
    ruler["refuse"] = {recording[0]}

    assert _apply(tmp_path) == 1

    sent = [name for _, _, name in ruler["requests"]]
    assert sent == recording  # each recording group tried, no alert group
    assert not set(sent) & set(_groups(tmp_path / "alerts.yaml"))
    # The report names the refused group and the file left unsent.
    assert [(f.file, f.refused_groups, f.not_pushed) for f in failures] == [
        ("recording-rules.yaml", (recording[0],), ("alerts.yaml",))
    ]


def test_a_group_name_in_both_files_pushes_nothing(
    tmp_path: Path, ruler: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One namespace holds both files: a shared name would replace a group."""
    from nthlayer_generate.recording_rules.models import RecordingRuleGroup

    real_init = RecordingRuleGroup.__init__
    built: list[RecordingRuleGroup] = []

    def named_like_the_alerts(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        real_init(self, *args, **kwargs)
        if not built:
            # Only the first: two of one name in one file is the client's
            # own refusal, not the cross-file check under test.
            self.name = f"{NAMESPACE}-slo"  # the alert group's name
        built.append(self)

    monkeypatch.setattr(RecordingRuleGroup, "__init__", named_like_the_alerts)

    assert _apply(tmp_path) == 1

    recording = _groups(tmp_path / "recording-rules.yaml")
    assert recording.count(f"{NAMESPACE}-slo") == 1 and len(set(recording)) == len(recording)
    assert f"{NAMESPACE}-slo" in _groups(tmp_path / "alerts.yaml")
    assert ruler["requests"] == []


def test_a_rules_file_that_is_not_yaml_fails_without_a_traceback(
    tmp_path: Path, ruler: dict, failures: list[RulerPushFailure]
) -> None:
    """The name check skips an unreadable file; the client refuses it."""
    (tmp_path / "recording-rules.yaml").write_text("groups: [unclosed\n", encoding="utf-8")
    (tmp_path / "alerts.yaml").write_text("groups: []\n", encoding="utf-8")

    with contextlib.redirect_stdout(io.StringIO()):
        code = apply_module._push_to_mimir_ruler(
            tmp_path, NAMESPACE, ["recording-rules.yaml", "alerts.yaml"]
        )

    assert code == 1
    assert ruler["requests"] == []
    assert [(f.file, f.refused_groups, f.not_pushed) for f in failures] == [
        ("recording-rules.yaml", (), ("alerts.yaml",))
    ]


def test_a_push_failure_report_names_the_refused_groups_and_unsent_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bead note (c): a partial push shows RulerPushResult.failed_groups."""
    printed: list[str] = []
    monkeypatch.setattr(apply_module.console, "print", lambda *a, **k: printed.extend(map(str, a)))

    apply_module._report_push_failure(
        RulerPushFailure("recording-rules.yaml", "refused", ("g-one", "g-two"), ("alerts.yaml",))
    )

    # Membership of the structured names, not the wording around them.
    for name in ("recording-rules.yaml", "g-one", "g-two", "alerts.yaml"):
        assert any(name in line for line in printed), name
