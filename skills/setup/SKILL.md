---
name: setup
description: "Installs onbelay in a project or removes it: detects the stack, shows the proposed setup in plain words for one OK, then writes the config, the AGENTS.md block, .onbelay/ and optional git hooks and CI. Use when adding onbelay to a project, changing its setup, or removing it."
---

# Setup

`apply.py`, next to this file, does the writing. You detect what it cannot, propose the whole setup at once, and check the result.

Run `python3 "${CLAUDE_PLUGIN_ROOT}/skills/setup/apply.py"` in the Claude Code plugin, else `python3 <this skill's folder>/apply.py`. A skills-only install has no `scripts/`: clone the kit and set `ONBELAY_KIT=<clone>` first.

Run it from the repository root. In a folder below an outer repository it refuses unless `--root DIR` names where to install. A monorepo gets one config at its root, shared by every package; a second config in a package shadows the root one for commands run there.

## 1. Detect

Run `apply.py apply --dry-run`: it prints the detected commands, the default and protected branches, and every file it would write. Then look yourself: the manifests, the CI folder, the top two levels of the tree. Note risky folders (`migrations`, `auth`, `billing`, `payments`, `tenants`, `db`, `deploy`) and database hosts named in env examples or compose files.

## 2. Propose once, ask one question

Show the proposal in plain words, one line each, then ask "OK, or what should change?":

- the test, lint, typecheck and build commands;
- the default branch and the branches only the human pushes to;
- the folders that always get the most careful review (`DEEP`). Write a folder as `dir/**` so files at any depth count; `dir/*` covers one level only;
- which database hosts are staging and which production (an unlisted host counts as production);
- git hooks on (in a git repo) and the CI workflow on (if `.github/` exists).

Take changes in the same words and confirm once more only if the answer was unclear. If the human is away, apply the proposal, then park it: `ledger.py add "Confirm setup answers" --tier LIGHT` and `ledger.py card new --blocks <that id> --kind scope --default A`.

## 3. Apply

Write the answers that differ from what was detected to a JSON file outside the repo with the file tool, for example:

```
{"tiers": {"floor": [{"glob": "supabase/migrations/**", "tier": "DEEP"}]},
 "protect": {"hosts": {"staging": ["stg-db"], "production": ["prod-db"]}}}
```

```
python3 .../apply.py apply --answers <file> [--git-hooks] [--ci]
```

- It checks the merged config against the schema before writing anything. On a mistake it writes nothing and names the field and the allowed keys; fix the answers and run it again. Never hand-edit the config into a broken state: the guard refuses shell commands until it loads.
- Answers merge over the existing config; a list you give replaces the old one.
- It prints, for each glob, a sample file and the tier `tier.py` gives it, and warns about globs that match no file. A glob that matches nothing protects nothing: fix it.
- It refreshes the block between `<!-- onbelay:begin -->` and `<!-- onbelay:end -->` in `AGENTS.md`, plus an `@AGENTS.md` import in `CLAUDE.md`. Text outside the markers is untouched. A `CLAUDE.md` that is not UTF-8, or links to a missing file elsewhere, is left alone with a note.
- It copies the gate scripts to `.onbelay/bin/` and creates `.onbelay/` with `memory/INDEX.md`, an empty `ledger.md` and a `.gitignore` for local state. The config is written last.
- Git hooks go in the git common dir, so every worktree and checkout runs them. Existing pre-commit and pre-push hooks run first; it refuses rather than switch any other hook off.
- With `--ci`, commit `.onbelay/bin/` and the config: the workflow runs the base branch's copy. PRs from dependabot, renovate or github-actions and lockfile-only PRs need no `Tier:` line.
- A second run changes nothing; rerun it after upgrading the kit.

## 4. Check, with receipts

```
python3 .onbelay/bin/validate.py config
python3 .onbelay/bin/session-start.py --text
```

Paste the output, including apply's glob lines. Offer the companions in the kit's `companions.json`, one line each; install none without a yes.

## Remove

```
python3 .../apply.py remove
```

It removes the blocks, `.onbelay/bin/`, the hooks and their setting and an unedited workflow, restoring files that existed before. It keeps `onbelay.config.json` and the state in `.onbelay/` (ledger, cards, memory): the user's work, and the guard stays on while the config exists. Say so.
