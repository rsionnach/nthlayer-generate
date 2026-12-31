# nthlayer-generate

Reliability at build time, not incident time. Validate production
readiness in CI/CD (Generate → Validate → Gate). Pure deterministic
compiler: specs → artifacts (Python, stateless, no runtime).

## Stack

- Python ≥3.11, `uv`-managed.
- Apache 2.0 licensed, like every repo in the ecosystem.
- Package: PyPI name `nthlayer-generate`, Python import name
  `nthlayer_generate` (underscore). All imports use
  `from nthlayer_generate.*` — not `from nthlayer.*`. Entry points:
  `nthlayer` and `nthlayer-generate` both map to
  `nthlayer_generate.demo:main`.
- Version: source of truth is `pyproject.toml`; read at runtime via
  `importlib.metadata.version("nthlayer-generate")`.

## Build / test / lint / typecheck commands

→ See `AGENTS.md` (existing canonical Core Commands section + project
roadmap + conventions).

Short form for quick reference:

- Local dev install: `uv sync --extra dev`.
- CI install: `uv sync --extra dev`, with nthlayer-common checked out
  beside the repo at its floor tag (`scripts/common_floor_tag.py`).
- Tests: `make test`. Smoke: `make smoke` (CLI smoke, ~40s offline).
  Smoke + Synology: `make smoke-full`.
- Lint: `make lint` + `./scripts/lint/run-all.sh` (custom
  golden-principle linters).
- Typecheck: `make typecheck` (mypy is configured in
  `pyproject.toml` under `[tool.mypy]`).
- Format: `make format`.

## Documentation map

| What | Where |
|------|-------|
| Architecture & package layout | `docs/architecture.md` |
| Coding conventions | `docs/conventions.md` |
| Golden principles (mechanical rules) | `docs/golden-principles.md` |
| Testing patterns | `docs/testing.md` |
| Quality grades by package | `docs/quality.md` |
| Active specs | `specs/` |
| Execution plans (spec implementations) | `plans/` |
| Technical debt backlog | `plans/tech-debt.md` |
| Design & promotion plans | `docs/plans/` |
| Ecosystem capability audit (generate migration plan) | `docs/generate-capability-audit.md` |
| Mimir move + ExplanationEngine design (nthlayer-2xe, nthlayer-hmj) | `docs/superpowers/specs/2026-04-10-mimir-move-and-explanation-engine-design.md` |
| Mimir move + ExplanationEngine implementation plan (nthlayer-2xe, nthlayer-hmj) | `docs/superpowers/plans/2026-04-10-mimir-move-and-explanation-engine.md` |
| Runtime → nthlayer-observe migration guide | `MIGRATION.md` |
| Demo improvement — accountability & portfolio story (opensrm-42y) | `plans/active/2026-04-16-demo-improvement-accountability-portfolio.md` |

Read the specific doc relevant to your task. Do **NOT** try to load
all docs at once.

MkDocs site: configuration in `mkdocs.yml`, source in `docs-site/`,
build output `site/` (gitignored). **Nothing here is published**:
`.github/workflows/docs.yml` only runs `mkdocs build --strict` (locally:
`make docs`), on pull requests and pushes to `main` that touch the docs or
`uv.lock`. The published site, rsionnach.github.io/nthlayer/, is built from
the front door repo's (`nthlayer`) own `docs-site/`, so a change its readers
need goes there too.

## Hard rules

These are load-bearing — enforced by linters and structural tests.
See `docs/golden-principles.md` for the full list with rationale.

1. **Validate inputs at the boundary, not inline.** Manifests and
   templates are parsed once at entry; downstream code trusts the
   parsed dataclass shape. Do not re-validate.

2. **Use shared utilities — do not hand-roll helpers that already
   exist.** If a shape is in `nthlayer_common`, import it; do not
   re-implement.

3. **Structured logging only — no bare `print()` outside CLI
   entrypoints.** `structlog` is the canonical logger. Bare `print`
   is reserved for CLI user-facing output. Lint enforces this via
   `scripts/lint/check-no-unstructured-logging.sh`; the modules allowed
   to print are listed in the `.py` beside it.

4. **Handle exceptions with context at module boundaries.** No bare
   `except: pass`. Catch specific types, attach context via
   structlog, re-raise or fail-open per the module's documented
   posture. Lint enforces via
   `scripts/lint/check-exception-handling.sh`.

5. **Use the template system for all generated output — no raw
   string construction.** Dashboards, alerts, and SLO YAML go
   through templated emitters; `f"…"` for output is a code smell.

6. **Every `TODO` must reference a Beads issue ID** (format
   `TODO(opensrm-XXXX)` or `TODO(bd-XXXX)`). Lint enforces via
   `scripts/lint/check-no-orphan-todos.sh`. Untagged TODOs rot.

7. **The compiler is stateless and pure.** No runtime, no
   network, no LLM in the generator path. Generated artifacts are a
   deterministic function of inputs. If a step needs external state
   (e.g. Prometheus metric existence verification), it belongs in a
   verifier subcommand, not the generation path.

8. **Branching: feature branch → PR → `main`.** Same as every other
   ecosystem repo. Feature branches are `feat/<slug>` or `fix/<slug>`,
   branched from `main` and merged back via PR. Never commit directly
   to `main`.

   This rule previously described a `develop` → `main` flow. No
   `origin/develop` ever existed; the stale local branch was archived as
   tag `archive/develop-2026-08-26` and deleted (opensrm-z9sz). Do not
   recreate it.

9. **Commit messages: `<type>: <description> (<bead-id>)`.** Types:
   `feat`, `fix`, `refactor`, `docs`, `test`, `chore`, `lint`. When
   fixing a GitHub Issue: `fix: <description> (<bead-id>, closes
   #<number>)`.

10. **A declared dependency range must admit exactly the versions tested.**
    Not the oldest that imports, not a future major. The floor equals the
    installed sibling and there is always a ceiling. This repo had neither:
    `nthlayer-common>=2.0.0` published support for 2.0.0/2.1.0/2.1.1, none of
    which the suite ran against, and no upper bound at all — which made this
    the ecosystem's last remaining escape hatch, the package a resolver reaches
    for when it cannot otherwise satisfy a constraint. That is the role
    nthlayer-core 1.0.0 played in opensrm-p3bm.

    Enforced by two guards reading different things:
    `tests/test_dependency_declarations.py` reads `pyproject.toml`;
    `tests/release-smoke/test_resolved_dependencies.py` reads the BUILT
    artifact's
    metadata in the release container. Do not derive the expected major from
    the declared range — that makes the test agree with a wrong range.

    CI checks nthlayer-common out at the tag the floor declares
    (`scripts/common_floor_tag.py`, a verbatim copy of core's) as the
    `../nthlayer-common` sibling, so a common release no longer turns CI red;
    the guard still reddens locally when the sibling checkout advances. This
    repo used to set `UV_NO_SOURCES` and take common from PyPI; it now matches
    core [opensrm-z7gn, opensrm-nzs2.6]. The non-required, scheduled
    `common-main-canary.yml` runs the suite against common's main, and a red
    canary is a bead or a floor bump, not a red `main` (decisions:
    `nthlayer/docs/superpowers/decisions/dependency-pinning-and-release-cadence.md`,
    `canary-alerting-and-floor-script.md`). A change to `ci.yml`'s test job
    belongs in the canary too; `tests/test_ci_common_floor.py` compares them, and
    `tests/test_propose_lock.py` pins that job's steps up to mypy.

    `uv.lock` is upgraded each week by `lock-refresh.yml`, as one pull request
    (branch `lock-refresh`); Dependabot cannot read `../nthlayer-common`. Nothing
    merges it by itself: read what it upgrades, then merge on green CI. If CI is
    red, push the fix to its branch, which then needs a gate. A new dependency
    with no wheel at all needs a `[[tool.uv.dependency-metadata]]` entry, a name
    in that workflow and its version in `tests/test_propose_lock.py`, or the
    refresh fails [opensrm-3c32g; decision:
    `nthlayer/docs/superpowers/decisions/consumer-lock-refresh.md`].

    A commit that only raises the floor (and relocks) is typed `chore(deps):`,
    not `fix:`. `chore` is hidden in `release-please-config.json`, so the bump
    alone cuts no release and ships with this repo's next real change; a
    `fix:` bump cuts a release that changes nothing for anyone [opensrm-nkve].

11. **An action from outside GitHub is pinned to a commit, in every workflow.**
    Its version goes in a comment beside it; GitHub's own `actions/*` stay on a
    major tag. Dependabot proposes updates on Mondays and nothing merges them by
    itself. Before merging one, read the action's changes and check that its new
    commit is what the version's tag names (`gh api
    repos/<owner>/<repo>/commits/<tag> --jq .sha`): no test can.
    `tests/test_workflow_actions.py` holds the rest, and lists the steps and
    permissions of each job that can write or is given a secret: a new one is
    added there [opensrm-r7pu5].

## Beads (quick reference)

```bash
bd ready              # Show tasks ready to work on
bd update <id> --claim           # Claim it (in_progress + assignee)
bd close <id> --reason "What was done"
bd create --title "..." --description "..." --priority 1 --type feature
```

The beads DB for this ecosystem lives in `../opensrm/`. All `bd`
commands must run from that directory; `cd ../opensrm` first if not
already there. See `docs/conventions.md` for the full Beads workflow.

## Workflow tooling

Slash commands (in this repo's `.claude/commands/`):

- `/audit-codebase` — codebase audit.
- `/gc-sweep` — entropy cleanup.
- `/doc-garden` — doc gardening.
- `/spec-to-beads <spec-file>` — turn a spec doc into bead tasks.
- `/desloppify` — code-quality sweep (scan → fix → resolve loop for
  technical debt, dead code, code smells).

Autonomous loop: `.claude/ralph-loop.sh [max-iterations]` runs the
Ralph loop; prompt at `.claude/ralph-prompt.md`; signal completion
with `RALPH_COMPLETE`.

Release: driven by `release-please` (`.github/workflows/release-please.yml`,
`release-please-config.json`, `.release-please-manifest.json`), same as the
other ecosystem repos. Merging a conventional commit to `main` updates the
standing release PR; merging that PR tags the release and publishes to PyPI
via `release.yml`. **`CHANGELOG.md` and the version are generated — do not
hand-edit either.** A `feat!:` or a `BREAKING CHANGE:` footer drives the
major bump.

## Where to find detail

- Architecture, source layout, core modules, data flow:
  `docs/architecture.md`.
- Conventions (coding style, structured logging, beads workflow,
  release process): `docs/conventions.md`.
- Mechanical rules and lint enforcement: `docs/golden-principles.md`.
- Testing patterns: `docs/testing.md`.
- Quality grades per package: `docs/quality.md`.
- AGENTS.md (long form): project vision, roadmap, project layout,
  development patterns, git workflow, beads integration.
- nthlayer-common public API the compiler consumes:
  `../nthlayer-common/docs/architecture.md`.
- Project memory / Rob's preferences across sessions:
  `~/.claude/projects/-Users-robfox-Documents-GitHub-nthlayer-ecosystem/memory/MEMORY.md`.
- Beads: `cd ../opensrm && bd ready --json`.
