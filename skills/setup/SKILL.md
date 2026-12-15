---
name: setup
description: "Installs onbelay in a project or removes it: detects the stack, asks at most five questions, then writes the config, the AGENTS.md block, .onbelay/ and optional git hooks and CI. Use when adding onbelay to a project, changing its setup, or removing it."
---

# Setup

`apply.py`, next to this file, does the writing. You fill in what it cannot detect, in one round of questions, and check the result.

Run `python3 "${CLAUDE_PLUGIN_ROOT}/skills/setup/apply.py"` in the Claude Code plugin, else `python3 <this skill's folder>/apply.py`. A skills-only install has no `scripts/`: clone the kit and set `ONBELAY_KIT=<clone>` first.

## 1. Detect

Look first: the manifest files (`package.json`, `pyproject.toml`, `go.mod`, `Cargo.toml`, `Makefile`), the CI folder, the top two levels of the tree. Note risky folders: `migrations`, `auth`, `billing`, `payments`, `tenants`, `db`.

## 2. Ask at most five questions, in one message

Each has a default, so silence still works.

| # | Question | Writes | Default |
|---|---|---|---|
| 1 | Are these the test, lint, typecheck and build commands? | `commands` | what `apply.py` detected |
| 2 | Which paths hold money, auth, tenancy, data or migrations? | `tiers.floor`, tier `DEEP` | the risky folders you found |
| 3 | Which database hosts are staging, and which are production? | `protect.hosts` | none listed; an unknown host is treated as production |
| 4 | Enable the git hooks? | `--git-hooks` | yes in a git repo |
| 5 | Add the gates workflow to CI? | `--ci` | yes if `.github/` exists |

Skip any question already answered. If the human is away, apply the defaults, then park them: `ledger.py add "Confirm setup answers" --tier LIGHT` and `ledger.py card new --blocks <that id> --kind scope --default A`.

## 3. Apply

```
python3 .../apply.py apply [--git-hooks] [--ci]
```

- It writes `onbelay.config.json` only when absent; edit the file for answers 2 and 3.
- It refreshes the block between `<!-- onbelay:begin -->` and `<!-- onbelay:end -->` in `AGENTS.md`, plus an `@AGENTS.md` import in `CLAUDE.md`. Text outside the markers is untouched.
- It copies the gate scripts to `.onbelay/bin/` and creates `.onbelay/` with `memory/INDEX.md`, an empty `ledger.md` and a `.gitignore` for local state.
- With git hooks it chains existing pre-commit and pre-push hooks, and refuses rather than switch any other hook off.
- A second run changes nothing; rerun it after upgrading the kit.

## 4. Check, with receipts

```
python3 .onbelay/bin/validate.py config
git ls-files > /tmp/f && python3 .onbelay/bin/tier.py floor --files-from /tmp/f
python3 .onbelay/bin/session-start.py --text
```

Paste the output. Offer the companions in the kit's `companions.json`, one line each; install none without a yes.

## Remove

```
python3 .../apply.py remove
```

It removes the blocks, `.onbelay/bin/`, `.onbelay/hooks/`, the hooks setting and an unedited workflow, restoring files that existed before. It keeps `onbelay.config.json` and the state in `.onbelay/` (ledger, cards, memory): the user's work. Say so.
