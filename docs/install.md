# Install

Two steps: add the kit to your agent, then run the `setup` skill inside your project. What each agent supports, and the receipt behind it, is in [`capabilities.json`](../capabilities.json). The steps below match [`receipts/2026-12-15-install.md`](receipts/2026-12-15-install.md), which ran them from a local path; [`receipts/2026-12-15-url-install.md`](receipts/2026-12-15-url-install.md) ran the Claude Code and `npx skills` installs against the GitHub URL.

Requirements: Python 3.8 or newer and git. Nothing else is installed.

This page covers installing and removing. For the whole path, from install to a first unattended run and what you say to the agent day to day, see [Getting started](getting-started.md).

## 1. Add the kit

### Claude Code: plugin (skills, agents and hooks)

```
claude plugin marketplace add bartawilly/onbelay
claude plugin install onbelay@onbelay
```

Inside a session, `/plugin marketplace add bartawilly/onbelay` then `/plugin install onbelay@onbelay` do the same. From a local clone, pass its path instead of `bartawilly/onbelay`. `claude plugin details onbelay@onbelay` should list 10 skills, 5 agents and 3 hooks.

### Codex CLI: plugin (skills)

```
codex plugin marketplace add bartawilly/onbelay
codex plugin add onbelay@onbelay
```

Codex reads the kit's `.claude-plugin/marketplace.json` and its `.codex-plugin/plugin.json`. Skills then appear as `onbelay:<name>`. Codex has no hooks for onbelay in v1, so an unattended run is skill text plus the files; the git and CI gates still apply.

### Any agent that reads `.agents/skills/`: skills only

```
npx skills add bartawilly/onbelay
```

This copies the 10 skills into `.agents/skills/` in the current project and links them for the agents it detects. It does not copy the gate scripts. Clone the kit once and point setup at it:

```
git clone https://github.com/bartawilly/onbelay ~/onbelay
export ONBELAY_KIT=~/onbelay
```

Without npx, copying or symlinking the kit's `skills/*` folders into `.agents/skills/` works the same way; Codex was checked reading that folder.

### Cursor

Not verified. The Cursor CLI could not log in under a test home, so skill discovery was not observed. The skills-only route above is the likely path; please report what you see.

## 2. Run setup in your project

Until this step has run, onbelay does nothing in the project: the guard allows every command and the away loop never holds a session, because both switch on only where `onbelay.config.json` exists. A config that exists but is broken does the opposite: the guard refuses every shell call until it is fixed. An unattended run will not start without a config.

Open your agent in the project and say "set up onbelay in this project" (or type `/onbelay:setup` on Claude Code). It looks at the project, shows what it would set up in plain words, and asks once: "OK, or what should change?" Then it runs:

```
python3 <kit>/skills/setup/apply.py apply --git-hooks --ci
```

| Flag | Adds |
|---|---|
| none | `onbelay.config.json` (only if absent), the managed block in `AGENTS.md`, an `@AGENTS.md` import in `CLAUDE.md` (skipped when `CLAUDE.md` is a link to `AGENTS.md`), and `.onbelay/` with the scripts in `bin/` |
| `--git-hooks` | installs the pre-commit and pre-push gates in `onbelay-hooks/` inside the repository's git folder and points `core.hooksPath` at it, so every checkout and worktree runs them. Hooks that ran before, in `.git/hooks` or another hooks path, still run first. It refuses if a hook it cannot chain would stop running; husky 9 and git-lfs installs always hit this. `remove` restores the old setting |
| `--ci` | `.github/workflows/onbelay-gates.yml` |

Running it again changes nothing. After upgrading the kit, say "set up onbelay again" to refresh `.onbelay/bin/` and the block.

The agent checks the result and shows you the output of:

```
python3 .onbelay/bin/validate.py config
python3 .onbelay/bin/session-start.py --text
```

To see the gates work without touching your project, run `make prove` in the kit: seven scripted scenarios in a temp folder, about a second.

Next: [give it work in your own words and start a run](getting-started.md#3-give-it-work), or [try it on one job first](getting-started.md#try-it-on-one-job-first). You do not type commands: you describe the work and the agent adds it to its list. Before a first unattended run, read [leaving without permission prompts](getting-started.md#leaving-without-permission-prompts).

## Remove

Say "remove onbelay from this project", or run the first line yourself. The other lines take the kit off your machine.

```
python3 <kit>/skills/setup/apply.py remove
claude plugin uninstall onbelay@onbelay        # Claude Code
codex plugin remove onbelay@onbelay            # Codex
npx skills remove autonomy design-gate evidence grounding memory orchestration review-loop risk setup test-proof -y
```

`remove` takes out the blocks, `.onbelay/bin/`, the installed hooks, the hooks setting and the workflow file if you did not edit it, and restores files that existed before. It keeps `onbelay.config.json` and the state in `.onbelay/` (the list, the questions, memory); delete those by hand if you want no trace.
