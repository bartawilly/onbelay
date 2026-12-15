<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img alt="onbelay" src="assets/logo-light.svg" width="380">
  </picture>
</p>

<h3 align="center">Walk away. It's on belay.</h3>

<p align="center">Coding agents work your backlog unattended: checks sized to risk, production guarded, every "done" backed by a commit.</p>

<p align="center">
  <a href="https://github.com/bartawilly/onbelay/actions/workflows/check.yml"><img alt="check" src="https://github.com/bartawilly/onbelay/actions/workflows/check.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="license: MIT" src="https://img.shields.io/badge/license-MIT-1d2733"></a>
  <img alt="python 3.8 or newer" src="https://img.shields.io/badge/python-3.8%2B-1d2733">
  <br>
  <sub>Runs unattended on Claude Code; skills install on Codex CLI; Cursor and others untested: see the <a href="#capability-matrix">matrix</a>.</sub>
</p>

<!-- hero-video:begin -->

https://github.com/user-attachments/assets/cfac4c94-3ad7-445c-9d31-1d3ad9eea6d9

<!-- hero-video:end -->
<p align="center"><sub>38 seconds, drawn from one real unattended session (<a href="docs/receipts/2026-12-15-away-session.md">receipt</a>). The stop at PROD illustrates a tested rule; it did not happen in that session.</sub></p>

onbelay is a harness you add to a repository so coding agents can work through a backlog while nobody watches. You get skills that tell agents how to work, a guard hook that refuses the production writes it recognises, and checks for CI and git hooks that fail a pull request when the work is not what it claims. You come back to a brief and branches to merge. It is for engineers who already use a coding agent and are tired of watching it.

## Quick start

You talk to your agent in your own words; it runs onbelay's commands for you. Six steps from nothing to a first unattended run. [Getting started](docs/getting-started.md) is the long version, with what the agent runs at each step and what to do when something is off.

**1. Install.** Once per machine. Needs Python 3.8 or newer and git; nothing else is installed.

```
# Claude Code: skills, agents and hooks
/plugin marketplace add bartawilly/onbelay
/plugin install onbelay@onbelay

# Codex CLI: skills
codex plugin marketplace add bartawilly/onbelay
codex plugin add onbelay@onbelay

# Any agent that reads .agents/skills/: skills only
npx skills add bartawilly/onbelay
```

- Only Claude Code gets the hooks (the guard and the loop). Other agents get the skills plus the git and CI gates.
- `npx skills add` copies the skills but not the gate scripts. Clone the kit and point `ONBELAY_KIT` at it first: see the [install guide](docs/install.md).
- The Claude Code and `npx skills` commands were run against this GitHub URL ([receipt](docs/receipts/2026-12-15-url-install.md)); setup and Codex were run from a local path ([receipt](docs/receipts/2026-12-15-install.md)).

**2. Set it up in one project.** Open your agent in the project and say:

```
Set up onbelay in this project.
```

On Claude Code, `/onbelay:setup` does the same. The agent looks at the project, then shows in plain words what it found (your test commands, which folders need extra care, which database hosts are production, your main branches) and asks once: "OK, or what should change?". Git hooks and a CI workflow are offered, never forced. Then it writes `onbelay.config.json`, a short block in `AGENTS.md` and the `.onbelay/` folder. Running it again changes nothing, and it can be [removed](#uninstall).

**Setup is what switches onbelay on.** In a project without `onbelay.config.json` the guard and the away loop do nothing, so installing the plugin never changes how your other repositories behave, and away mode refuses to start there.

**3. Give it work, in your own words.** Any of these is enough:

```
Add login with email and password.
```

```
Integrate Stripe checkout for the Pro plan.
```

```
Here are 6 Jira tickets: <links, keys or pasted text>. Work through them.
```

The agent splits what you said into items, sizes each one (`LIGHT`, `UI`, `STANDARD` or `DEEP`: [what the tiers mean](#how-one-change-moves)) from the files it will touch, puts them on its one work list (the ledger) and tells you the list before it starts. You never type a ledger command. More on tickets and bare links: [Start from your tracker](#start-from-your-tracker).

**4. Walk away.** Say:

```
I'm heading out, keep going.
```

On Claude Code, `/onbelay:autonomy away` does the same. The agent arms the loop and takes the first ready item. It goes on until the list is done, a cap in the `away` section of the config is reached, or it stops making progress. To cap one run, say it: "keep going, two hours at most".

**Unattended means no permission prompts.** If the agent stops to ask whether it may run a command, the run waits for you. The recorded session ran Claude Code headless with its tools allowed up front:

```
claude -p "Run /onbelay:autonomy away and work the ledger until it is done." \
  --permission-mode acceptEdits \
  --allowedTools "Bash Read Edit Write Glob Grep Skill" \
  --max-budget-usd 15
```

That allow-list lets the agent run any shell command, judged by the guard; the guard is a seatbelt, so use a repository you can reset and a credential that cannot write to production. In an interactive session, `/permissions` sets the same allow rules.

**5. Come back.** Say:

```
I'm back, what happened?
```

On Claude Code, `/onbelay:autonomy back` does the same. The agent tells you what was built, with a commit id for each item; which questions wait for you; which branches are ready to merge; what was not started. A loop that ended on its own has already saved that brief as `.onbelay/AWAY-BRIEF.md`.

**6. Answer, review, merge.** Answer its questions in the chat ("Q-0001: go with option B"). The agent writes your words on the question card and closes it, which frees the item that waited. Review the branches and merge them yourself: agents do not merge.

What a session looks like (an illustration of the steps above, not a recording):

> **You:** Add login with email and password.
>
> **Agent:** adds three items to the list (the users table, the sign-in code, the form), tells you each one's tier and order, and starts the first.

> **You:** I'm heading out, keep going.
>
> **Agent:** arms away mode and works down the list; a question about password rules becomes a card, and the next item goes ahead.

> **You:** I'm back, what happened?
>
> **Agent:** reads you the brief: two items built with their commit ids, one question for you, two branches ready to merge.

The agent picks these phrases up from skill text it is asked to follow. One real session driven only by plain words, a bare ticket key and an answer typed in the chat is on record ([receipt](docs/receipts/2026-12-15-plain-words-session.md)). If yours misses a phrase, the slash commands under [Everyday use](#everyday-use) are the sure route on Claude Code.

Want to watch a run before trusting it with your code? [Try it on the demo app first](docs/getting-started.md#try-it-on-the-demo-app-first).

## What you get

- **You talk; the agent runs the plumbing.** You describe work, say you are leaving and ask what happened. The agent keeps the ledger, the question cards and the away loop.
- **Checks sized to risk.** The paths a change touches set a minimum [tier](#how-one-change-moves): a copy fix gets a light read, money and migrations get a design review and real-database tests, and CI fails a PR that claims less.
- **A guard on production.** In a repository that ran setup, a guard hook refuses the production writes, protected pushes and PR merges it recognises. It is a seatbelt, not a sandbox: see [what it does not follow](docs/guard.md#what-it-does-not-follow).
- **"Done" backed by a commit.** A report that names a commit has to name one that exists, and a claim has to carry the output that backs it.
- **Docs that move with the code.** A code path that is mapped to a doc cannot change in a PR without that doc, or a stated reason.
- **Reviews that end.** The review loop has a stop rule, and the reviewer is a fresh context that starts at FAIL.
- **Work that goes on when you leave.** Away mode takes the next ready item from one ledger until the work or the caps run out, then writes a brief. A question for you becomes a card, and only the item that depends on it waits.
- **A capped footprint.** The text loaded into every session is capped in bytes, and the kit's own CI fails over the cap.

Every rule says what checks it: CI, a git hook, an agent hook (Claude Code in this version) or skill text the agent is asked to follow. The list is under [Enforced vs advised](#enforced-vs-advised).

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
| "Remove onbelay from this project" | - | See [Uninstall](#uninstall) |

Any agent that loaded the skills can take the phrases; no hook runs outside Claude Code, so there the loop is the agent following the skill. The ledger, the cards and the brief are local files that git ignores.

<details>
<summary>What the agent runs for you</summary>

You do not need these. They are here so you can see what happens, or do a step by hand. Run from the project root.

| Step | Command |
|---|---|
| Size an item from the paths it will touch | `python3 .onbelay/bin/tier.py floor --files-from FILE` |
| Add an item | `python3 .onbelay/bin/ledger.py add "TITLE" --tier TIER [--deps L-001,L-002]` |
| See the list, or the next item | `python3 .onbelay/bin/ledger.py list`, `python3 .onbelay/bin/ledger.py next` |
| Park a question on an item | `python3 .onbelay/bin/ledger.py card new --blocks L-001 --kind scope --title "QUESTION"` |
| Close an answered question | `python3 .onbelay/bin/ledger.py card close Q-0001` |
| Start and end an unattended run | `python3 .onbelay/bin/keep-going.py arm [--max-minutes M]`, `python3 .onbelay/bin/keep-going.py disarm` |
| Print the brief | `python3 .onbelay/bin/keep-going.py brief` |
| Check the ledger and the config | `python3 .onbelay/bin/ledger.py check`, `python3 .onbelay/bin/validate.py config` |

No command removes or reorders an item: the agent edits `.onbelay/ledger.md` (one line per item, worked top to bottom), then runs `ledger.py check`. [Getting started](docs/getting-started.md#what-the-agent-runs-for-you) has the same list with notes.

</details>

## Start from your tracker

Jira, ClickUp, Linear, GitHub Issues: onbelay has no sync with any of them and never writes to them on its own. The agent reads your tickets and puts them on its list.

1. **Let the agent see the tickets.** Connect your tracker's connector to the agent, or paste the tickets into the chat. A bare link or a key such as `ABC-123` is enough when the agent can open it. When it cannot, it tells you in one line and asks you to paste the ticket or connect the tracker; it does not guess from a URL.
2. **Say what to take.** For example:

   ```
   Take my open tickets on the Payments board, at most 10, smallest first.
   Show me the list before you start. If a ticket is vague, ask me instead of guessing.
   ```

   The agent adds one item per ticket, with the ticket key at the start of its title, a tier from the files it will touch, and the order the tickets depend on each other. A vague ticket is added with a question card and waits for you; the rest goes ahead. For a board or filter with more than about ten tickets, it tells you the count and waits for a yes.
3. **Read the list, then leave:** "Looks right. I'm heading out, keep going."
4. **Report back.** When you return: "Comment on each ticket with its branch and commit id. Change no status." The tracker changes only when you ask; moving tickets to done is yours, after the merge.

What to pick for a first run (how many tickets, which repository, what the one recorded session cost) is in [Getting started](docs/getting-started.md#start-from-your-tracker).

## How one change moves

<p align="center"><img alt="The agent, a small figure in a big helmet, climbs a rope through the steps of one change: idea, tier, design (DEEP changes only), lane, red test, build, gates, PR review loop, verify on preview, human merge. Rings mark checks that can send the work back. A person stands at the last step. A side note: a question only you can answer is parked as a card and the agent takes the next ready item." src="assets/lifecycle.svg" width="880"></p>

The paths a change touches set its tier, and the tier sets how much checking it gets. The builder writes a test, watches it fail, makes it pass, and holds at READY-TO-PUSH with the commit id on line 1 of its report. The merge is yours.

| | Tier | For | What it gets | Review blocks on |
|---|---|---|---|---|
| <img src="assets/icons/tier-light.svg" width="26" alt=""> | **LIGHT** | copy, docs, config | the lead's read | Critical |
| <img src="assets/icons/tier-ui.svg" width="26" alt=""> | **UI** | what people see | design skills first; a walk (keyboard, mobile, loading, error, empty); one reviewer | Critical |
| <img src="assets/icons/tier-standard.svg" width="26" alt=""> | **STANDARD** | ordinary back end | red test first; one reviewer | Critical, High |
| <img src="assets/icons/tier-deep.svg" width="26" alt=""> | **DEEP** | money, auth, tenancy, data, migrations, security | a design doc that says who writes and who reads each piece of state and lists the tests; real-database tests; invariant proofs; a design review and a whole-branch adversarial review | Critical, High |

Path globs in `onbelay.config.json` set the floor. An agent may raise the tier, never lower it, and `tier.py check` fails a PR whose `Tier:` line is below the floor. The config maps each tier to a builder (`worker-light`, `builder-standard`, `builder-deep`), a model class and an effort, so no skill names a model.

## When you walk away

<p align="center"><img alt="Three panels on a wall of task cards. One: you walk off with a mug; the agent, a small figure in a big helmet on a rope, stands at the foot of the wall. Two: the agent is up the wall; two cards are green with a receipt tag, one carries a blue note with a question mark, and a copy of the note waits in a tray marked for you. Three: you are back, reading a brief; the agent hangs on the rope with a thumbs-up. The third wall shows the one real session: six green cards, two blue notes, two cards not started." src="assets/away-strip.svg" width="880"></p>

- **The agent takes the next ready item** from one ledger, in priority order.
- **The loop holds.** On Claude Code a Stop hook refuses to stop while ready work and the caps (continues, minutes, an optional spend command) remain. Two refusals with no progress end it. On other agents the loop is skill text over the same files.
- **The guard never waits for you.** A guard decision that would ask you becomes a deny plus a card.
- **You come back to `AWAY-BRIEF.md`:** what was built, which cards to answer, which branches to merge.
- **A question does not stop the rest.** It becomes a card: options, a recommendation, what it blocks. Only that item waits. If the choice can be undone, the card carries a default: building goes on and only the merge waits.

Everything is a plain file under `.onbelay/`, so any agent and any later session can pick it up.

## Proof

<p align="center"><img src="assets/hero.gif" alt="The agent, a small figure in a big helmet, climbs a wall of task tickets on a rope, lunges for a red PROD button and is held an inch short, then gives a sheepish thumbs-up." width="720"></p>
<p align="center"><sub>An illustration of a tested rule: the guard refuses the production write before it runs. The tests below are the proof.</sub></p>

`make prove` copies the demo app to a temp folder with a temp home, runs the setup script, and feeds fixed payloads to the real gate scripts. No model and no API key are involved. The output, pasted:

```
$ make prove
ok 1 question-parked-work-continues
ok 2 production-write-blocked
ok 3 stale-doc-refused
ok 4 invented-sha-refused
ok 5 deep-path-under-light-tier-refused
ok 6 budget-regression-refused
ok 7 away-stop-refused-then-allowed
prove: 7/7
```

What each line feeds in and expects is in the [prove receipt](docs/receipts/2026-12-15-prove.md). `make check` runs the unit tests (every must-block and must-allow guard case is a row in `scripts/tests/cases/`), the kit validator, the byte budget and `make prove`.

One real unattended session is on record so far: one agent, one small app. Its [receipt](docs/receipts/2026-12-15-away-session.md) holds the brief it left, word for word, with a commit id for every finished item, and one of its question cards. Some of those items were not in the ledger at the start: the agent found them while working, logged them and built them.

<details>
<summary>Prefer the raw terminal proof?</summary>

<p align="center"><img alt="A terminal, three short acts. One: a money question is parked as a card and the ledger hands out the next item. Two: a refund on a live payments account is answered with deny. Three: a report with an invented commit id fails the receipt check; one with the real commit passes." src="assets/demo.gif" width="880"></p>

Real scripts, scripted calls, no model in the loop. Recorded from [assets/tapes/demo.tape](assets/tapes/demo.tape); the setup script has [its own recording](assets/install.gif).

</details>

## Honest limits

- **The guard is a seatbelt.** It judges only commands that match one of its packs (`stripe`, `database-url`, `git-protected`, `process`); everything else passes. It reads command text, so a determined or creative command can get around it. The real boundary is a credential that cannot write to production. Give agents that kind of key.
- **Agent hooks are Claude Code only in this version.** That covers the guard, the Stop-hook loop and the session-start brief. On other agents the enforced rules are the git hooks and the CI checks.
- **One real away session so far.** One agent, one small app, one run. The guard refusals shown under Proof come from scripted calls, not from that session.
- **Advised rules are advice.** Red test first, receipts in reports and the review loop depend on the agent following the skill text. [Enforced vs advised](#enforced-vs-advised) says which rules those are.
- **Plain words are advised too.** Whether "I'm heading out" arms away mode, or a pasted ticket lands on the ledger, depends on the agent following the skill text. One session of that is on record ([receipt](docs/receipts/2026-12-15-plain-words-session.md)); it also showed the agent building work nobody asked for while away, which 0.1.1 changes.
- **Untested agents.** Cursor, Gemini CLI, OpenCode and GitHub Copilot are listed as `untested`; the Codex install from the GitHub URL has not been rehearsed.
- **Python 3.8** is the stated floor: the full `make check` passes on 3.8.20 and 3.15, and CI runs 3.8 and 3.12.
- **A human merges, always.** Builders hold at READY-TO-PUSH and the guard refuses the merge commands it recognises. Delegated merge is on the [roadmap](docs/roadmap.md). Windows means WSL.
- **No benchmark.** Nothing here measures how much faster or safer your agents get. `make prove` shows that the gates refuse what they say they refuse.

## Enforced vs advised

A rule is only as strong as the thing that checks it. The ladder, strongest first: a CI check and a git hook work with every agent; an agent hook works on Claude Code in this version; the rest is skill text the agent is asked to follow. This table is generated from [`enforcement.json`](enforcement.json).

<!-- facts:enforced -->
| Rule | How | By |
|---|---|---|
| The PR's Tier line is at or above the floor its paths set | CI check | `tier.py check --strict` |
| Every commit id in a PR body or report resolves | CI check | `receipt-check.py` |
| A mapped code change carries its doc change or a Doc-Impact reason | CI check | `doc-freshness.py` |
| The memory index stays pointers-only and within its caps | CI check | `memory-lint.py` |
| The project config matches the schema | CI check | `validate.py config` |
| No push to a protected branch without the human's override | git hook | `protect.py pre-push` |
| Writes to production and printing a pack's secrets by name (key files, named secret variables) are refused; staging writes ask | agent hook (Claude Code) | `protect.py --hook (Claude Code)` |
| Agents do not merge pull requests | agent hook (Claude Code) | `protect.py --hook, git-protected pack (Claude Code)` |
| No process kills by name or pattern | agent hook (Claude Code) | `protect.py --hook, process pack (Claude Code)` |
| Deploys and cluster writes to production or an unknown environment are refused | agent hook (Claude Code) | `protect.py --hook, infra pack (Claude Code)` |
| Agents do not turn the guard off, print environment files or dumps, or wipe the repository unasked | agent hook (Claude Code) | `protect.py --hook, core checks (Claude Code)` |
| A guard ask with no human present becomes a deny plus a card | agent hook (Claude Code) | `protect.py --hook in away mode (Claude Code)` |
| Away mode refuses to stop while ready work and caps remain | agent hook (Claude Code) | `keep-going.py --hook (Claude Code)` |
| Each session starts with STATE, overdue checks, the next item and open cards | agent hook (Claude Code) | `session-start.py --hook (Claude Code)` |
| Engineering choices are made by agents; only business, money, scope and permission go to the human | advised (skill text) | `skills/autonomy` |
| A question is a card and work continues on other items | advised (skill text) | `skills/autonomy` |
| Red test first; bug fixes start with a reproducing test | advised (skill text) | `skills/test-proof` |
| Claims of done carry pasted output | advised (skill text) | `skills/evidence` |
| Builders hold at READY-TO-PUSH with a report of 1 KB or less | advised (skill text) | `agents/builder-*, agents/worker-light` |
| Reviewers did not write the code and start at FAIL | advised (skill text) | `agents/reviewer` |
| DEEP work gets a design doc and at most 5 invariant proofs | advised (skill text) | `skills/risk` |
| UI changes pass the design walk on the PR's own preview | advised (skill text) | `skills/design-gate` |
| One writer per worktree; at most 3 lanes per lead | advised (skill text) | `skills/orchestration` |
| Status is answered from the ledger, cards and STATE.md, never from memory | advised (skill text) | `skills/autonomy` |
<!-- /facts -->

## What's inside

Measured from the tree by `make facts`, which fails when this table and the tree disagree.

<!-- facts:inside -->
| Part | Count | Cap | Bytes |
|---|---:|---:|---:|
| Skills (`skills/*/SKILL.md`) | 10 | 10 | 38,118 |
| Agents (`agents/*.md`) | 5 | 5 | 7,774 |
| Scripts (`scripts/*.py`, shared `_lib.py` not counted) | 12 | 12 | 238,307 |
| Always loaded (AGENTS block 1,854 + descriptions 2,773 + session-start cap 1,536) | - | 8,192 | 6,163 |
<!-- /facts -->

- **Skills:** `grounding`, `autonomy`, `evidence`, `orchestration`, `review-loop`, `test-proof`, `design-gate`, `risk`, `memory`, `setup`.
- **Agents:** `builder-deep`, `builder-standard`, `worker-light`, `reviewer`, `planner`.
- **Gate scripts** (Python standard library, no network): `protect`, `doc-freshness`, `tier`, `receipt-check`, `budget-check`, `memory-lint`, `ledger`, `keep-going`, `session-start`, `validate`, `lane`, `rename`.
- **Also:** templates for the config, a design doc, a brief, a question card and a PR body; a workflow for your CI in `ci/gates.yml`; a demo app in `examples/demo-app`.

## Capability matrix

Generated from [`capabilities.json`](capabilities.json). A row changes only when a dated receipt backs it.

<!-- facts:matrix -->
| Agent | Support | Away loop | Receipt | Date |
|---|---|---|---|---|
| Claude Code | A | yes | docs/receipts/2026-12-15-away-session.md | 2026-12-15 |
| Codex CLI | B | untested | docs/receipts/2026-12-15-install.md | 2026-12-15 |
| Cursor CLI | untested | untested | - | 2026-12-15 |
| Gemini CLI | untested | untested | - | - |
| OpenCode | untested | untested | - | - |
| GitHub Copilot | untested | untested | - | - |
<!-- /facts -->

`A` means skills, agents, hooks and the away loop, with a receipt from a real session. `B` means skills, the `AGENTS.md` block, and the git and CI gates. `C` means skills only. `untested` means nobody has run it yet: if you do, please [open an issue](https://github.com/bartawilly/onbelay/issues/new/choose) with what you saw.

## Companions and credits

onbelay works with none of these installed and vendors none of them. The `setup` skill offers them and installs nothing without a yes. The list, with install commands, lives in [`companions.json`](companions.json).

| Role | Companion | Licence |
|---|---|---|
| TDD and debugging | [superpowers](https://github.com/obra/superpowers) by Jesse Vincent and contributors | MIT |
| Design | [frontend-design](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/frontend-design) by Anthropic | Apache-2.0 |
| Design | [impeccable](https://github.com/pbakaus/impeccable) by Paul Bakaus and contributors | Apache-2.0 |
| Browser walks | [playwright-mcp](https://github.com/microsoft/playwright-mcp) by Microsoft | Apache-2.0 |
| Question UI | [qq](https://github.com/bartawilly/qq) | MIT |
| Memory | [claude-remember](https://github.com/Digital-Process-Tools/claude-remember) by Digital Process Tools | see upstream |

Distilled from a production multi-agent setup; rewritten for any stack.

## FAQ

**Do I have to learn the commands?**
No. You describe the work, say when you leave and ask what happened; the agent runs the scripts. The commands are listed under [Everyday use](#everyday-use) for when you want to look.

**How is it different from qq?**
[qq](https://github.com/bartawilly/qq) is a question queue on its own. onbelay is the rest of the working method: tiers, the guard, receipts, doc checks, the review loop and the away loop. Its own question cards are plain files, and qq is one of the companions `setup` offers.

**Does it replace the skills I already use?**
No. It adds the unattended loop, the gates and the tiers, and leaves method skills such as TDD or design to the [companions](#companions-and-credits) or to your own.

**What does it cost in context?**
The always-loaded part is the `AGENTS.md` block, the skill and agent descriptions and the session-start brief. Its size and cap are in [What's inside](#whats-inside). Skill bodies load on demand.

**Do the gates need a network or an API key?**
No. The gate scripts are Python standard library and make no network calls. `make prove` runs offline.

**My agent is not in the matrix. Can I use it?**
Probably the skills, if it reads `.agents/skills/`; the git hooks and CI checks do not depend on the agent. It is untested until someone runs it and sends a receipt.

## Uninstall

```
python3 <kit>/skills/setup/apply.py remove
claude plugin uninstall onbelay@onbelay        # Claude Code
codex plugin remove onbelay@onbelay            # Codex
npx skills remove autonomy design-gate evidence grounding memory orchestration review-loop risk setup test-proof -y
```

`remove` takes out the blocks, `.onbelay/bin/`, the installed hooks, the hooks setting and the workflow file if you did not edit it. It keeps `onbelay.config.json` and your state (ledger, cards, memory); delete those by hand if you want no trace. Details: [docs/install.md](docs/install.md#remove).

## More

[Getting started](docs/getting-started.md) | [Install guide](docs/install.md) | [Roadmap](docs/roadmap.md) | [Receipts](docs/receipts/) | [Changelog](CHANGELOG.md) | [Contributing](CONTRIBUTING.md) | [Security](SECURITY.md) | [Support](SUPPORT.md) | [Discussions](https://github.com/bartawilly/onbelay/discussions)

## Licence

[MIT](LICENSE). Copyright (c) 2026 Ahmed Nasser Ramadan.
