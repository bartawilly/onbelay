# Getting started

From nothing to a first unattended run, then what you say day to day. You talk to the agent in your own words; it runs onbelay's scripts. Each step below gives what you say first, then what the agent runs for you, so you can check its work or do a step by hand.

How this page was checked: every script command on it was run before it was written down, against the kit's demo app or a fresh empty project. The slash commands are the verbs in [`skills/autonomy/SKILL.md`](../skills/autonomy/SKILL.md). The plain-language phrases are picked up from that skill's text, which the agent is asked to follow; no session that started from them is on record yet. If your agent misses a phrase, the slash command next to it is the sure route on Claude Code.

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

Open your agent in the project and say:

```
Set up onbelay in this project.
```

On Claude Code, `/onbelay:setup` does the same. The agent reads the project, shows what it would set up in plain words, and asks once: "OK, or what should change?". A short "OK" works.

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

The agent checks its own work and shows you the result of:

```
python3 .onbelay/bin/validate.py config
python3 .onbelay/bin/session-start.py --text
```

The first prints `validate config: PASS` and the path. The second prints what a new session is told first: the next item and any open questions.

## 3. Give it work

Say what you want built. One sentence is enough, and so is a list:

```
Add login with email and password.
```

```
Integrate Stripe checkout for the Pro plan.
```

```
Here are 6 Jira tickets: <links, keys or pasted text>. Work through them.
```

A screenshot or a pasted stack trace with "fix this" works the same way. So does a bare ticket link or key, when the agent can open your tracker: see [Start from your tracker](#start-from-your-tracker).

What the agent does with it:

1. It splits the work into items that can each be built and checked alone. A single task stays a single item.
2. It gives each item a tier: `LIGHT`, `UI`, `STANDARD` or `DEEP`. The tier comes from the files the item will touch and the `tiers.floor` globs in your config. When the change becomes a PR, the paths it really touched set the minimum, and the CI check fails a PR that claims less.
3. It adds the items to the ledger, the one list of work, in the order to work them. An item that needs another one waits for it.
4. It parks a question, instead of guessing, when an item is too vague to build.
5. It tells you the list in plain words, then starts the first item.

Read the list back before you leave. If it split the work in a way you do not want, say so: "merge the last two", "do the form first", "drop the docs item".

What it ran, for the login example:

```
python3 .onbelay/bin/tier.py floor --files-from FILE
python3 .onbelay/bin/ledger.py add "Add the users table" --tier DEEP
python3 .onbelay/bin/ledger.py add "Sign in with email and password" --tier DEEP --deps L-001
python3 .onbelay/bin/ledger.py add "Sign-in form" --tier UI --deps L-002
python3 .onbelay/bin/ledger.py card new --blocks L-002 --kind scope --title "Minimum password length?" --default A
python3 .onbelay/bin/ledger.py list
```

- `FILE` lists the paths an item is expected to touch, one per line; `tier.py floor` prints the lowest tier those paths allow.
- Each `add` prints the new id (`L-001`, `L-002`, ...). **Order is priority:** items are taken top to bottom.
- `--deps` takes ids that already exist. An item is not started until the items it depends on are built.
- A title cannot contain ` | `.
- `card new` prints the path of the new question card. With a default (here option A, which the agent wrote on the card) the item is `held`: it is built on the default and only its merge waits for your answer. Without one the item is `blocked` until you answer, and the agent moves to the next item that does not depend on it.

## 4. Walk away

Say:

```
I'm heading out, keep going.
```

On Claude Code, `/onbelay:autonomy away` does the same. The agent arms the loop and starts the first ready item. On Claude Code a Stop hook then refuses to let the session end while work remains. The loop ends when one of these is true:

- no ready item is left;
- a cap is reached;
- two attempts to stop in a row changed neither the ledger nor the open questions (it is stuck);
- a background task is still running.

**Caps** live in the `away` section of `onbelay.config.json`. Without one, the defaults are 25 continues and 480 minutes. For a tighter first run, say it ("keep going, at most 60 minutes"), and the agent runs:

```
python3 .onbelay/bin/keep-going.py arm --max-continues 10 --max-minutes 60
```

For a money cap, set `away.spend_cmd` to a command that prints the amount spent so far as the first thing on its output, and `away.max_spend` to the limit, before you start.

If you stay at the keyboard, say "work through these" instead: the agent takes the items in the same order without arming the loop, so it can stop when you ask.

On agents without hooks, nothing forces the loop: the agent follows the same skill text over the same files, and is told to write the brief before it stops.

## 5. Come back

Say:

```
I'm back, what happened?
```

On Claude Code, `/onbelay:autonomy back` does the same. The agent disarms the loop and tells you:

- **Done**: each finished item with its commit id.
- **Answer these**: the question cards waiting for you.
- **Merge these**: the branches that are ready.
- **Not started**: what is left, with its state.

It runs:

```
python3 .onbelay/bin/keep-going.py disarm
python3 .onbelay/bin/keep-going.py brief
```

A loop that ended on its own has already saved its brief as `.onbelay/AWAY-BRIEF.md`. That file gives the reason it stopped; the brief printed on request says "brief requested" instead.

**Answer a question.** Answer in the chat, in your own words: "Q-0001: eight characters is fine." Each card has the question, an example, the options and a recommendation, and is a file in `.onbelay/questions/open/` if you would rather read it there. The agent writes your words under `## Answer` in the card, then closes it:

```
python3 .onbelay/bin/ledger.py card close Q-0001
```

Closing frees the item: a blocked item becomes ready again. Closing does not read the answer, which is why the agent writes it down first.

**Merge.** Review the branches and merge them yourself. Agents do not merge.

## Everyday use

| Say | Or type (Claude Code) | What happens |
|---|---|---|
| "Add login with email and password", "fix this" with a screenshot or a stack trace, a ticket link or key | - | The agent adds the work to the list, tells you the list and starts |
| "I'm heading out, keep going" | `/onbelay:autonomy away` | An unattended run starts |
| "I'm back, what happened?" | `/onbelay:autonomy back` | The run ends and you get the brief |
| "Where are we?" | `/onbelay:autonomy status` | An answer read from the ledger, the cards and `STATE.md` |
| "Also do X", "do Y first", "drop that one" | - | The list changes; the rest carries on |
| "Q-0001: go with option B" | - | Your answer goes on the card and the item it blocked is freed |
| "Stop for now" | `/onbelay:autonomy pause` | The agent writes down where it is, and tells you what is done and what is left |
| "Pick up where we left off" | `/onbelay:autonomy resume` | A later session reads those files and carries on |
| "Set up onbelay again" (after upgrading the kit) | `/onbelay:setup` | The scripts and the `AGENTS.md` block are refreshed |
| "Remove onbelay from this project" | - | See [Remove](install.md#remove) |

The slash commands belong to Claude Code. On another agent, the phrases are the way in; no hook runs there, so the loop is the agent following the skill.

### Change the plan mid-run

Tell the agent: "also add rate limiting", "do the form first", "drop the docs item". New work is added to the ledger. To move or drop an item the agent edits `.onbelay/ledger.md`, because no command does either: one line per item, worked top to bottom. Moving a line changes its turn; deleting a line drops the item, its id has to come out of any other line's `deps`, and a question card it had is closed. Then it runs `python3 .onbelay/bin/ledger.py check`, which fails on a dependency that no longer exists.

"Stop" or "stop for now" ends the run: the agent disarms the loop, writes where it is to `.onbelay/STATE.md` and tells you what is done and what is left.

### What the agent runs for you

You do not need these. They are here so you can see what happens, or do a step by hand. Run from the project root.

| Step | Command |
|---|---|
| Size an item from the paths it will touch | `python3 .onbelay/bin/tier.py floor --files-from FILE` |
| Add an item | `python3 .onbelay/bin/ledger.py add "TITLE" --tier TIER [--deps L-001,L-002]` |
| See the list | `python3 .onbelay/bin/ledger.py list` |
| See the next item | `python3 .onbelay/bin/ledger.py next` |
| Park a question on an item | `python3 .onbelay/bin/ledger.py card new --blocks L-001 --kind scope --title "QUESTION"` |
| Close an answered question | `python3 .onbelay/bin/ledger.py card close Q-0001` |
| Start an unattended run | `python3 .onbelay/bin/keep-going.py arm [--max-continues N] [--max-minutes M]` |
| End it | `python3 .onbelay/bin/keep-going.py disarm` |
| Print the brief | `python3 .onbelay/bin/keep-going.py brief` |
| Check the ledger | `python3 .onbelay/bin/ledger.py check` |
| Check the config | `python3 .onbelay/bin/validate.py config` |
| Remove onbelay from the project | see [Remove](install.md#remove) |

Tiers are written in capitals. A question's `--kind` is `business`, `money`, `scope` or `permission`; `guard` is the kind the guard raises in away mode.

## Start from your tracker

Jira, ClickUp, Linear, GitHub Issues: onbelay has no sync with any of them and never writes to them on its own. The agent reads your tickets and puts them on its list, and you ask it to report back at the end.

**1. Let the agent see the tickets.** Connect your tracker's connector to the agent, or paste the tickets into the chat. A bare link or a key such as `ABC-123` is enough when the agent can open it. When it cannot, it tells you in one line and asks you to paste the ticket or connect the tracker; it does not guess what a ticket says from its URL. None of the shipped guard packs covers a tracker, so the guard does not judge those calls: your tracker permissions are the boundary.

**2. Say what to take.** For example:

```
Take my open tickets on the Payments board, at most 10, smallest first.
Show me the list before you start. If a ticket is vague, ask me instead of guessing.
```

Or just: "ABC-123 and ABC-131, work through them."

The agent adds one item per ticket:

- The ticket key starts the title, so the brief and the branch can be traced back to it.
- The tier comes from the files the ticket will touch and `tiers.floor` in your config. When it is unsure between two, it takes the higher.
- A ticket that needs another one first goes after it and depends on it.
- A vague ticket is added with a question card. It shows as `blocked` and waits for you; the rest goes ahead.
- For a board, list or filter with more than about ten tickets, it tells you the count and waits for a yes before adding them.

Read the list before you leave.

**3. Walk away.** "Looks right. I'm heading out, keep going." As in step 4 above.

**4. Report back to the tracker.** When you are back, say:

```
Comment on each finished ticket with its branch and commit id.
For each open question, comment on its ticket with the question.
Change no ticket status and close nothing.
```

The agent reads `.onbelay/AWAY-BRIEF.md` and the ledger to find them. The tracker changes only when you ask like this. Moving tickets to done is yours, after the merge.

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

Open your agent there and say "set up onbelay in this project" (`/onbelay:setup`). Commit the result (`git add -A && git commit -m "demo app"`), then say "I'm heading out, keep going" (`/onbelay:autonomy away`). The recorded session ran on a fresh copy of this app, started with the slash command.

To see the gates alone, with no agent and no cost, run `make prove` in the kit: it feeds scripted calls to the real gate scripts in a temp folder.

## If something is off

| You see | Do |
|---|---|
| The agent starts building without telling you a list | Say "put that on the onbelay ledger first and show me the list", or load the skill by name: "use the onbelay autonomy skill". |
| "I'm heading out" did not start a run | Type `/onbelay:autonomy away` on Claude Code, or say "use the onbelay autonomy skill: away". |
| `no onbelay.config.json in this folder or above; run setup first` | Run setup in this project (step 2). |
| Every shell command is refused, quoting a config error | The config exists but is broken. Fix it in an editor, then `python3 .onbelay/bin/validate.py config`. |
| `tier must be one of LIGHT, UI, STANDARD, DEEP` | Tiers are written in capitals. |
| `unknown dep L-00N` | The item it depends on is not on the list: add that one first, or take the id out of `deps`. |
| The guard refused a command you wanted | Read [what the guard follows](guard.md). In away mode a refusal that would have asked you becomes a card. |
| The run stopped early | Open `.onbelay/AWAY-BRIEF.md`: the first lines give the reason. |
