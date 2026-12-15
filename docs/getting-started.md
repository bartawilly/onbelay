# Getting started

From nothing to a first unattended run, then the commands you use every day. Every script command on this page was run against the kit's demo app before it was written down; the slash commands are the verbs in [`skills/autonomy/SKILL.md`](../skills/autonomy/SKILL.md).

Three things to know first:

- **Nothing is active until you run setup in a project.** Installing the plugin changes no repository.
- **Your work list is local.** The ledger, the question cards and the brief live in `.onbelay/` and are ignored by git. The gate scripts make no network calls.
- **Your agent's own permission prompts still apply.** onbelay does not change them. If the agent stops to ask you whether it may run a command, the run waits there until you answer. The one recorded session ran Claude Code headless with its tools allowed up front:

  ```
  claude -p "Run /onbelay:autonomy away and work the ledger until it is done." \
    --permission-mode acceptEdits \
    --allowedTools "Bash Read Edit Write Glob Grep Skill" \
    --max-budget-usd 15
  ```

  That allow-list lets the agent run any shell command, judged by the guard, which is a seatbelt and not a sandbox: use a repository you can reset and a credential that cannot write to production. In an interactive session, `/permissions` sets the same allow rules. See [the receipt](receipts/2026-12-15-away-session.md).

## 1. Install

Needs Python 3.8 or newer and git.

```
# Claude Code, inside a session: skills, agents and hooks
/plugin marketplace add bartawilly/onbelay
/plugin install onbelay@onbelay
```

Codex CLI, other agents and the skills-only route are in the [install guide](install.md). Only Claude Code gets the hooks (the guard, the loop that keeps a session going, the brief at session start); elsewhere you get the skills plus the git and CI gates.

## 2. Set up one project

Open your agent in the project and type:

```
/onbelay:setup
```

On another agent, ask it to "run the onbelay setup skill". It reads the project, then asks up to five questions in one message. Each has a default, so a short "yes to all" works.

| It asks | It writes |
|---|---|
| Are these your test, lint, typecheck and build commands? | `commands` in the config |
| Which paths hold money, auth, tenancy, data or migrations? | `tiers.floor`: changes there are DEEP |
| Which database hosts are staging, and which are production? | `protect.hosts`; a host it does not know is treated as production |
| Enable the git hooks? | pre-commit and pre-push gates |
| Add the gates workflow to CI? | `.github/workflows/onbelay-gates.yml` |

What appears in the project:

- `onbelay.config.json`: the answers above. Edit it by hand any time.
- a short marked block in `AGENTS.md` (text outside the markers is not touched), and an `@AGENTS.md` import in `CLAUDE.md`.
- `.onbelay/`: the gate scripts in `bin/`, an empty `ledger.md`, a memory index, and a `.gitignore` for local state.

Check it:

```
python3 .onbelay/bin/validate.py config
python3 .onbelay/bin/session-start.py --text
```

The first prints `validate config: PASS` and the path. The second prints what a new session is told first: the next item and any open questions.

## 3. Fill the ledger

The ledger is the one list of work. Add an item with a title and a tier:

```
python3 .onbelay/bin/ledger.py add "Reject blank member names" --tier STANDARD
python3 .onbelay/bin/ledger.py add "Document the balances endpoint" --tier LIGHT
python3 .onbelay/bin/ledger.py add "List late fees on the page" --tier UI --deps L-001
python3 .onbelay/bin/ledger.py list
```

Each `add` prints the new id (`L-001`, `L-002`, ...). You can also describe the work to the agent and ask it to add the items.

- **Tier** is `LIGHT`, `UI`, `STANDARD` or `DEEP`, in capitals. It is your estimate. When the change becomes a PR, the paths it touches set the real minimum, and the CI check fails a PR that claims less.
- **Order is priority.** Items are taken top to bottom, in the order you added them.
- **`--deps`** takes ids that already exist. An item is not started until the items it depends on are built.
- A title cannot contain ` | `.
- There is no remove command. To drop or reorder items, edit `.onbelay/ledger.md` (one line per item), then run `python3 .onbelay/bin/ledger.py check`.

## 4. Walk away

```
/onbelay:autonomy away
```

The agent arms the loop and starts the first ready item. On Claude Code a Stop hook then refuses to let the session end while work remains. The loop ends when one of these is true:

- no ready item is left;
- a cap is reached;
- two attempts to stop in a row changed neither the ledger nor the open questions (it is stuck);
- a background task is still running.

**Caps** live in the `away` section of `onbelay.config.json`. Without one, the defaults are 25 continues and 480 minutes. For a tighter first run, tell the agent ("away, at most 60 minutes"): the verb runs

```
python3 .onbelay/bin/keep-going.py arm --max-continues 10 --max-minutes 60
```

For a money cap, set `away.spend_cmd` to a command that prints the amount spent so far as the first thing on its output, and `away.max_spend` to the limit, before you start.

On agents without hooks, nothing forces the loop: the agent follows the same skill text over the same files, and is told to write the brief before it stops.

## 5. Come back

```
/onbelay:autonomy back
```

This disarms the loop and prints the brief:

- **Done**: each finished item with its commit id.
- **Answer these**: the question cards waiting for you.
- **Merge these**: the branches that are ready.
- **Not started**: what is left, with its state.

A loop that ended on its own has already saved its brief as `.onbelay/AWAY-BRIEF.md`. Read that file for the reason it stopped; the brief printed by `back` says "brief requested" instead.

**Answer a question.** Each card is a file in `.onbelay/questions/open/` with the question, an example, the options and a recommendation. Write your answer under `## Answer` in the file, or tell the agent and let it write your words there. Then close the card:

```
python3 .onbelay/bin/ledger.py card close Q-0001
```

Closing frees the item: a blocked item becomes ready again. Closing does not read your answer, so answer first.

**Merge.** Review the branches and merge them yourself. Agents do not merge.

## Everyday commands

On Claude Code:

| To | Type |
|---|---|
| Start an unattended run | `/onbelay:autonomy away` |
| End it and see the brief | `/onbelay:autonomy back` |
| Ask where things stand | `/onbelay:autonomy status` |
| Stop for now and write down where you are | `/onbelay:autonomy pause` |
| Pick up in a later session | `/onbelay:autonomy resume` |
| Refresh after upgrading the kit | `/onbelay:setup` |

On any agent, from the project root:

| To | Run |
|---|---|
| Add an item | `python3 .onbelay/bin/ledger.py add "TITLE" --tier TIER [--deps L-001,L-002]` |
| See the list | `python3 .onbelay/bin/ledger.py list` |
| See the next item | `python3 .onbelay/bin/ledger.py next` |
| Close an answered question | `python3 .onbelay/bin/ledger.py card close Q-0001` |
| Check the ledger | `python3 .onbelay/bin/ledger.py check` |
| Check the config | `python3 .onbelay/bin/validate.py config` |
| Print the brief | `python3 .onbelay/bin/keep-going.py brief` |
| Remove onbelay from the project | see [Remove](install.md#remove) |

The slash commands belong to Claude Code. On another agent, ask for the same verb in words ("use the onbelay autonomy skill: away").

## Start from your tracker

Jira, ClickUp, Linear, GitHub Issues: onbelay has no sync with any of them and never writes to them on its own. The ledger is a plain file, so the agent fills it from your tickets, and you ask it to report back at the end.

**1. Give the agent your tickets.** Connect your tracker's connector to the agent, or paste the tickets into the chat. None of the shipped guard packs covers a tracker, so the guard does not judge those calls: your tracker permissions are the boundary.

**2. Turn tickets into ledger items.** Paste this, with your board or filter filled in:

```
Read my open tickets in <board or filter>: at most 10, smallest first.
Add each one to the onbelay ledger:
  python3 .onbelay/bin/ledger.py add "<KEY> <title>" --tier <TIER> [--deps <L-ids>]
Rules:
- Start the title with the ticket key. No " | " in a title.
- TIER is LIGHT, UI, STANDARD or DEEP. Judge it from the paths the ticket will
  touch and tiers.floor in onbelay.config.json. When unsure, take the higher one.
- If a ticket needs another one first, add that one first and pass its id in --deps.
- Do not guess what a vague ticket means. Add it, then park the question:
  python3 .onbelay/bin/ledger.py card new --blocks <L-id> --kind scope --title "<the question>"
- Do not start any work. When you are done, show me:
  python3 .onbelay/bin/ledger.py list
```

Read the list before you leave. A vague ticket shows as `blocked` with a card; it waits for you and the rest goes ahead.

**3. Walk away.** `/onbelay:autonomy away`, as in step 4 above.

**4. Report back to the tracker.** When you are back, paste:

```
Read .onbelay/AWAY-BRIEF.md and the output of python3 .onbelay/bin/ledger.py list.
For each done item, comment on the ticket named at the start of its title:
the branch and the receipt commit id.
For each open card, comment on its ticket with the question.
Change no ticket status and close nothing.
```

The tracker changes only when you ask like this. Moving tickets to done is yours, after the merge.

**For a first run:**

- 5 to 10 small, clearly written tickets.
- A repository that is not critical, with a test command that works.
- A short cap, such as 60 minutes.
- Expect to pay for it. The one recorded session cost $13.21 of a $15 cap for six items in 19 minutes on a small demo app ([receipt](receipts/2026-12-15-away-session.md)). Your cost will differ with the model, the codebase and the tickets.

## Try it on the demo app first

The kit ships a small bill-splitting app with a config and a seeded ledger, so you can watch a run without touching your own code:

```
git clone https://github.com/bartawilly/onbelay
cp -R onbelay/examples/demo-app onbelay-demo
cd onbelay-demo
git init -b main
```

Open your agent there, run `/onbelay:setup`, commit the result (`git add -A && git commit -m "demo app"`), then `/onbelay:autonomy away`. The recorded session ran on a fresh copy of this app.

To see the gates alone, with no agent and no cost, run `make prove` in the kit: it feeds scripted calls to the real gate scripts in a temp folder.

## If something is off

| You see | Do |
|---|---|
| `no onbelay.config.json in this folder or above; run setup first` | Run setup in this project (step 2). |
| Every shell command is refused, quoting a config error | The config exists but is broken. Fix it in an editor, then `python3 .onbelay/bin/validate.py config`. |
| `tier must be one of LIGHT, UI, STANDARD, DEEP` | Tiers are written in capitals. |
| `unknown dep L-00N` | Add the item it depends on first. |
| The guard refused a command you wanted | Read [what the guard follows](guard.md). In away mode a refusal that would have asked you becomes a card. |
| The run stopped early | Open `.onbelay/AWAY-BRIEF.md`: the first lines give the reason. |
