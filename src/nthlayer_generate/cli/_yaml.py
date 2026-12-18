"""Scalar helpers for YAML that the CLI builds by interpolation (opensrm-d5ce).

`nthlayer init` and `nthlayer setup` both write manifests from templates
filled with user input; these helpers are what keep that input from altering
the document. They lived in cli/init.py, and setup imported them privately
from there.
"""

from __future__ import annotations

import re

import yaml

# WHY THE SCALAR HELPERS BELOW EXIST (opensrm-t4rd).
#
# generate's hard rule 5 — no raw string construction for generated output —
# applied at the one input that is scriptable and unvalidated. `--team` was
# interpolated raw with only a truthiness check. Measured before the fix, all
# exiting 0:
#
#   --team 'Platform: Core'            -> the manifest failed to parse
#   --team $'ops\nname: hijacked'      -> injected a second service.name
#   --team $'ops\ntier: critical'      -> manifest VALIDATED CLEAN carrying a
#                                         bogus tier shadowed by the real one
#
# A colon in a team name is ordinary, so quoting has to be available. It is
# applied conditionally, for the reason in `yaml_scalar`, and done with
# pyyaml rather than `json.dumps`, for the reason in `quoted_yaml_scalar`.
#
# The allowlist is deliberately narrow: anything outside it is quoted rather
# than reasoned about. It excludes every YAML indicator character (`:` `#`
# `-` at the start, `{` `[` `&` `*` `!` `|` `>` `%` `@` and a backtick),
# leading whitespace, and anything non-ASCII. Matching it is necessary but NOT
# sufficient — see `emits_as_same_string`.
PLAIN_SCALAR_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]*")


def yaml_scalar(value: object) -> str:
    """Render *value* as a YAML scalar that cannot alter the document.

    Plain when it provably round-trips, quoted otherwise. Quoting is
    conditional so the documented example output stays byte-identical to what
    init writes (``test_block_is_byte_identical_to_real_output``, the
    docs-vs-reality guard from opensrm-noc6).

    A non-str is quoted rather than rejected: values arrive straight from a
    YAML loader, so a template declaring ``name: on`` makes this a bool and
    ``re.fullmatch`` would raise on it.
    """
    if not isinstance(value, str):
        return quoted_yaml_scalar(str(value))
    if PLAIN_SCALAR_RE.fullmatch(value) and emits_as_same_string(value):
        return value
    return quoted_yaml_scalar(value)


# pyyaml wraps long scalars by default, which would emit a second line into a
# document built by string interpolation. Large enough to never wrap.
NO_WRAP = 10**9


def quoted_yaml_scalar(value: str) -> str:
    """Render *value* as a double-quoted YAML scalar on exactly one line.

    ``default_style='"'`` forces the quoted form for every input, so the result
    is always a single line and never a block scalar.

    ``json.dumps`` was used here first, on the reasoning that a JSON string is
    also a valid YAML double-quoted scalar. True for the BMP, false above it:
    with ``ensure_ascii=True`` json escapes a non-BMP character as a UTF-16
    surrogate PAIR, and pyyaml resolves each 16-bit escape separately without
    recombining them, so an emoji team name read back as two lone surrogates,
    validated clean, and could not be re-encoded to UTF-8 at all.
    ``ensure_ascii=False`` is no better: it mismatches on U+0085 and makes
    pyyaml raise on U+007F.

    ``allow_unicode=True`` is readability only, not correctness: it emits BMP
    non-ASCII literally (``cafe`` with its accent, rather than an escape).
    Above the BMP pyyaml escapes regardless of the flag -- but as ONE 32-bit
    escape, which its own reader resolves back to one character. That single
    escape, not the flag, is what json's surrogate pair got wrong. Measured:
    both settings round-trip every value in the corpus.

    The trailing newline pyyaml adds is stripped. No document-end marker is
    stripped, because ``default_style='"'`` means only pyyaml's
    double-quoted writer ever runs, and that writer never emits one.
    """
    return yaml.safe_dump(value, default_style='"', allow_unicode=True, width=NO_WRAP).rstrip("\n")


def emits_as_same_string(value: str) -> bool:
    """True if *value* written as a plain YAML scalar reads back identically.

    The allowlist excludes every YAML *indicator*, but says nothing about
    implicit *type resolution*, which is the half that was missing. Measured,
    every one of these matched the allowlist, was emitted unquoted, and loaded
    back as something other than the string written -- all at exit 0:

      --team null         -> None       -> validate FAILS, "team is required"
      --team yes/on/true  -> True       -> validates CLEAN, bool in a str field
      --team no/off/false -> False      -> validate FAILS
      --team 123          -> 123        -> int
      --team 1_000        -> 1000       -> int
      --team 1.5          -> 1.5        -> float
      --team 0x1f         -> 31         -> int
      --team 2026-01-01   -> date(...)  -> datetime.date, validates CLEAN
      --team 'ops '       -> 'ops'      -> trailing space silently stripped

    Case variants resolve too (``NULL``, ``Yes``), which is why this asks the
    loader instead of carrying a deny list that would have to track the YAML 1.1
    type schema -- and stay correct as pyyaml changes. Both shapes above are the
    bead's own defects one field over: the first writes a manifest generate's
    validator rejects, the second a clean manifest carrying a wrong value.

    Checking the bare scalar is faithful to the mapping-value position it is
    emitted into, because the allowlist already excludes every character whose
    resolution differs between those two contexts.

    ``ValueError`` is caught alongside ``YAMLError`` because pyyaml's integer
    constructor raises it rather than a YAML error on an allowlist-matching
    input: ``0b_`` reaches ``int("", 2)``. Uncaught, that crashed ``nthlayer
    init`` with a traceback and wrote nothing. Fuzzing every
    allowlist-matching string up to length 4 (10248 of them) reaches exactly
    these two types, ``ValueError`` on 3 inputs -- ``0b_``, ``0x_``, ``0b__``.

    Either way the answer is the same: a value that will not load is not
    provably a plain string, so it gets quoted.
    """
    try:
        loaded = yaml.safe_load(value)
    except (yaml.YAMLError, ValueError):
        return False
    return isinstance(loaded, str) and loaded == value


def is_valid_team(team: str) -> bool:
    r"""True if *team* contains no line break, tab or NUL.

    Those four only, not every control character: the rest are quoted correctly
    by ``yaml_scalar`` and are merely odd, not dangerous. Blankness is not
    checked here either — the caller rejects it first, with a message that
    actually fits it.

    Quoting alone already makes the document safe, so this is not what prevents
    injection. It is what turns a newline in --team into a clear error rather
    than a silently escaped ``\n`` in the output, because a team name spanning
    lines is a mistake every time.
    """
    return not any(ch in team for ch in "\n\r\t\x00")
