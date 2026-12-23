"""generate-dashboard --full and setup's next steps (opensrm-l0xo).

--full never changed the output: both paths already build every template
panel. It is kept accepted and hidden, with a FutureWarning, as apply --force
is (opensrm-6sz0). Setup suggested ``nthlayer portfolio``, a command the CLI
does not register; every command it suggests must be one the parser accepts.
"""

from __future__ import annotations

import argparse
import shlex
from pathlib import Path

import pytest
from golden._corpus import V2_EXAMPLES

import nthlayer_generate.cli.setup as setup_cli
from nthlayer_generate.cli.dashboard import generate_dashboard_command
from nthlayer_generate.demo import build_parser

API_FULL_V2 = V2_EXAMPLES / "migration" / "api-full-v2.yaml"


def test_full_has_no_effect_and_warns(tmp_path: Path) -> None:
    assert API_FULL_V2.is_file(), "the spec's migration example moved: this must not skip"
    plain, full = tmp_path / "plain.json", tmp_path / "full.json"

    assert generate_dashboard_command(str(API_FULL_V2), output=str(plain), quiet=True) == 0
    with pytest.warns(FutureWarning):
        assert (
            generate_dashboard_command(
                str(API_FULL_V2), output=str(full), full_panels=True, quiet=True
            )
            == 0
        )

    assert full.read_bytes() == plain.read_bytes()


def test_full_is_still_accepted_but_hidden() -> None:
    parser = build_parser()
    assert parser.parse_args(["generate-dashboard", "x.yaml", "--full"]).full is True

    (sub,) = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    (full,) = [
        a for a in sub.choices["generate-dashboard"]._actions if "--full" in a.option_strings
    ]
    assert full.help == argparse.SUPPRESS


def _suggested_commands(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    printed: list[str] = []
    monkeypatch.setattr(setup_cli.console, "print", lambda *a, **k: printed.extend(map(str, a)))
    setup_cli._print_next_steps()
    commands = []
    for line in printed:
        # "  [cyan]1.[/cyan] nthlayer plan ..." and "  nthlayer config show  [muted]# ...[/muted]"
        _, sep, rest = line.partition("nthlayer ")
        if sep:
            commands.append(shlex.split(rest.split("[muted]")[0]))
    return commands


def test_every_suggested_command_is_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    commands = _suggested_commands(monkeypatch)
    assert len(commands) >= 3, commands
    parser = build_parser()
    for argv in commands:
        if argv == ["--help"]:
            continue
        parser.parse_args(argv)  # SystemExit(2) on an unknown command


def test_the_report_counts_panels_not_row_headers() -> None:
    """Grafana's dashboard JSON model: a row is a ``type: row`` entry in
    ``panels``; an expanded row's panels follow it at the top level, and a
    collapsed row holds its own in a ``panels`` list."""
    from nthlayer_generate.cli.dashboard import _panel_count

    dashboard = {
        "panels": [
            {"type": "row", "collapsed": False, "panels": []},
            {"type": "timeseries"},
            {"type": "stat"},
            {"type": "row", "collapsed": True, "panels": [{"type": "gauge"}, {"type": "table"}]},
        ]
    }
    assert _panel_count(dashboard) == 4
    assert _panel_count({}) == 0
