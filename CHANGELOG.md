# Changelog

All notable changes to onbelay are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). The version lives in `kit.json`; `scripts/validate.py kit` fails when a manifest disagrees with it.

## [Unreleased]

### Added

- Receipt for installing from the GitHub URL with Claude Code and `npx skills` (`docs/receipts/2026-12-15-url-install.md`).

## [0.1.0] - 2026-12-15

First release. What each agent supports, and the receipt behind it, is in `capabilities.json`.

### Added

- **Away loop.** A ledger (`.onbelay/ledger.md`) with `ledger.py next`, question cards that hold or block only the item that depends on them, dated checks in `STATE.md`, and a Stop hook (`keep-going.py`, Claude Code) that refuses to stop while ready work and the caps remain, then writes `AWAY-BRIEF.md`.
- **Guard.** `protect.py`, driven by provider packs (`stripe`, `database-url`, `git-protected`, `process`), as a Claude Code PreToolUse hook and a git pre-push hook. In away mode a decision that would ask the human becomes a deny plus a card. It reads flags in any position, text run as code (`sh -c`, `eval`, heredocs, interpreter one-liners), common wrappers, and the real database target (URLs, `PG*` variables, service files); a target it cannot resolve is never treated as local. 222 must-block and 123 must-allow cases, each judged in under 200 ms. It is a seatbelt, not a sandbox: [docs/guard.md](docs/guard.md) lists what it does not follow.
- **Off until setup.** In a project without `onbelay.config.json` the guard and the away loop do nothing, and away mode refuses to arm; a config that exists but is broken makes the guard refuse every shell call.
- **Gates for CI and git hooks.** In CI they run the base branch's copy of the scripts and rules, so a pull request cannot loosen the gates that judge it. `tier.py` (path globs set a tier floor), `doc-freshness.py`, `receipt-check.py`, `memory-lint.py` and `validate.py config`, wired into `ci/gates.yml` for projects that adopt the kit.
- **Skills:** `grounding`, `autonomy`, `evidence`, `orchestration`, `review-loop`, `test-proof`, `design-gate`, `risk`, `memory`, `setup`.
- **Agents:** `builder-deep`, `builder-standard`, `worker-light`, `reviewer`, `planner`.
- **Setup.** The `setup` skill and `skills/setup/apply.py`: writes the config, the `AGENTS.md` block and `.onbelay/`; optional git hooks and CI workflow; idempotent; `remove` restores the tree.
- **Lanes.** `lane.py` creates a worktree with its brief files and keeps a registry of resources to clean up.
- **Size caps.** `budget-check.py` holds the kit to the caps in `kit.json`, including the bytes loaded into every session.
- **Proof.** `make prove` runs scripted scenarios against the real gate scripts on `examples/demo-app`; `make check` adds the unit tests, the validator and the budget.
- **Generated README facts.** `make facts` fails when the README's tables and the tree disagree.
- **Manifests** for Claude Code, Codex and Cursor plugins, generated from `kit.json`; `rename.py` renames the kit in one step.
- **Docs and assets.** README, install guide, roadmap, dated receipts, illustrations (the away strip, the lifecycle, tier icons), the recording tapes under `assets/tapes/`, issue forms and the community files.
- **Film.** A 38-second animated short and a 10-second hero loop, built with HyperFrames from `assets/video/` (`render.sh`), drawn from the real session's ledger and commit ids.

### Known limits

- The away loop has one real-session receipt: one Claude Code run on the demo app (`docs/receipts/2026-12-15-away-session.md`). Nothing here measures it on a large codebase.
- Agent hooks exist for Claude Code only. Cursor, Gemini CLI, OpenCode and GitHub Copilot are untested.
- Installs from the GitHub URL have not been rehearsed; the receipts used a local path.

[Unreleased]: https://github.com/bartawilly/onbelay/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/bartawilly/onbelay/releases/tag/v0.1.0
