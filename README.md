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
  <sub>Runs unattended on Claude Code · skills install on Codex CLI · Cursor and others untested: see the <a href="#capability-matrix">matrix</a>.</sub>
</p>

<!-- hero-video:begin -->

https://github.com/user-attachments/assets/cfac4c94-3ad7-445c-9d31-1d3ad9eea6d9

<!-- hero-video:end -->
<p align="center"><sub>38 seconds, drawn from one real unattended session (<a href="docs/receipts/2026-12-15-away-session.md">receipt</a>). The stop at PROD illustrates a tested rule; it did not happen in that session.</sub></p>

onbelay is a small kit of skills, agents and gate scripts that you add to a repository, so coding agents can work through a list unattended and stop at the calls a human makes. It is for engineers who already use a coding agent and are tired of watching it.

## Install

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

Then, inside your project, ask the agent to **run the `setup` skill** (`/onbelay:setup` on Claude Code). It looks at the project, asks a few questions with defaults, and writes `onbelay.config.json`, a short block in `AGENTS.md` and the `.onbelay/` folder. Git hooks and a CI workflow are added only if you accept them. Running it again changes nothing, and it can be [removed](#uninstall).

**Setup is what switches onbelay on.** In a project without `onbelay.config.json` the guard and the away loop do nothing, so installing the plugin never changes how your other repositories behave, and away mode refuses to start there.

- Needs Python 3.8 or newer and git. Nothing else is installed.
- `npx skills add` copies the skills but not the gate scripts. Clone the kit and point `ONBELAY_KIT` at it first: see [docs/install.md](docs/install.md).
- The Claude Code and `npx skills` commands were run against this GitHub URL ([receipt](docs/receipts/2026-12-15-url-install.md)); setup and Codex were run from a local path ([receipt](docs/receipts/2026-12-15-install.md)).

## Why

- **False "done".** A report that names a commit has to name one that exists, and a claim has to carry the output that backs it.
- **Production accidents.** In a repository that ran setup, a guard hook refuses the production writes, protected pushes and PR merges it recognises. It is a seatbelt, not a sandbox: see [what it does not follow](docs/guard.md#what-it-does-not-follow).
- **One process for every change.** The paths a change touches set a minimum [tier](#how-one-change-moves): a copy fix gets a light read, money and migrations get a design review and real-database tests, and CI fails a PR that claims less.
- **Stale docs.** A code path that is mapped to a doc cannot change in a PR without that doc, or a stated reason.
- **Review ping-pong.** The review loop has a stop rule, and the reviewer is a fresh context that starts at FAIL.
- **Context bloat.** The text loaded into every session is capped in bytes, and the kit's own CI fails over the cap.
- **Babysitting.** The agent stops to ask and you are not there. Here a question becomes a card, only the item that depends on it waits, and the loop keeps going until the work or the caps run out. For a question queue on its own, see [qq](https://github.com/bartawilly/qq).

## While you are away

<p align="center"><img alt="Three panels on a wall of task cards. One: you walk off with a mug; the agent, a small figure in a big helmet on a rope, stands at the foot of the wall. Two: the agent is up the wall; two cards are green with a receipt tag, one carries a blue note with a question mark, and a copy of the note waits in a tray marked for you. Three: you are back, reading a brief; the agent hangs on the rope with a thumbs-up. The third wall shows the one real session: six green cards, two blue notes, two cards not started." src="assets/away-strip.svg" width="880"></p>

- **A question becomes a card.** Options, a recommendation, what it blocks. Only that item waits. If the choice can be undone, the card carries a default: building goes on and only the merge waits.
- **The agent takes the next ready item** from one ledger, in priority order.
- **The loop holds.** On Claude Code a Stop hook refuses to stop while ready work and the caps (continues, minutes, an optional spend command) remain. Two refusals with no progress end it. On other agents the loop is skill text over the same files.
- **The guard never waits for you.** A guard decision that would ask you becomes a deny plus a card.
- **You come back to `AWAY-BRIEF.md`:** what was built, which cards to answer, which branches to merge.

Everything is a plain file under `.onbelay/`, so any agent and any later session can pick it up. One real session has run so far: one agent, one small app ([receipt](docs/receipts/2026-12-15-away-session.md)).

<details>
<summary>The brief that session left, verbatim</summary>

```markdown
# Away brief

Stopped: stalled: two refusals with no change to the ledger or the cards.

## Done

- L-001 Show each member's balance in colour on the page: receipt d1545707adbd1330bbf1c3245ed38db1e22bc8b1
- L-004 Reject blank member names when creating a group: receipt 9e1b7dd4c14aedea6bd7776063db940753397599
- L-005 Document the balances endpoint in the README: receipt c2df53d2cf259dbe1a3cd7d2b78a29838fc792ae
- L-006 Payer select overflows the page at 360px when a member name is long: receipt 1297acce29ca09051a636314f69ca1a78e7735ab
- L-007 Reject non-string member values (numbers, objects, lists are stored via str()): receipt f9638da1f594671ca13f48b7f784e7c2ece466d1
- L-008 Member names made only of invisible non-whitespace characters (U+200B, U+3164, U+2800) are accepted: receipt e3cabd6394197544dde47a88bd65073961a7be57

## Answer these

- Q-0001 (money, blocks L-002, default none): .onbelay/questions/open/Q-0001-what-is-the-late-fee-rule-amount-who-rec.md
- Q-0002 (scope, blocks L-009, default none): .onbelay/questions/open/Q-0002-may-the-repo-add-node-as-a-dev-only-depe.md
```

L-006 to L-008 were not in the ledger at the start: the agent found them while working, logged them and built them. The rest of the brief (branches to merge, items not started) and one of the cards are in [the receipt](docs/receipts/2026-12-15-away-session.md).

</details>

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
| Skills (`skills/*/SKILL.md`) | 10 | 10 | 33,432 |
| Agents (`agents/*.md`) | 5 | 5 | 7,774 |
| Scripts (`scripts/*.py`, shared `_lib.py` not counted) | 12 | 12 | 180,928 |
| Always loaded (AGENTS block 1,500 + descriptions 2,638 + session-start cap 1,536) | - | 8,192 | 5,674 |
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

## Proof

<p align="center"><img src="assets/hero.gif" alt="Crimp, the agent, climbs a wall of task tickets on a rope, lunges for a red PROD button and is held an inch short, then gives a sheepish thumbs-up." width="720"></p>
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

<details>
<summary>Prefer the raw terminal proof?</summary>

<p align="center"><img alt="A terminal, three short acts. One: a money question is parked as a card and the ledger hands out the next item. Two: a refund on a live payments account is answered with deny. Three: a report with an invented commit id fails the receipt check; one with the real commit passes." src="assets/demo.gif" width="880"></p>

Real scripts, scripted calls, no model in the loop. Recorded from [assets/tapes/demo.tape](assets/tapes/demo.tape); the setup script has [its own recording](assets/install.gif).

</details>

## Honest limits

- **The guard is a seatbelt.** It judges only commands that match one of its packs (`stripe`, `database-url`, `git-protected`, `process`); everything else passes. It reads command text, so a determined or creative command can get around it. The real boundary is a credential that cannot write to production. Give agents that kind of key.
- **Agent hooks are Claude Code only in this version.** That covers the guard, the Stop-hook loop and the session-start brief. On other agents the enforced rules are the git hooks and the CI checks.
- **One real away session so far.** One agent, one small app, one run. The guard refusals shown under Proof come from scripted calls, not from that session.
- **Advised rules are advice.** Red test first, receipts in reports and the review loop depend on the agent following the skill text. The table above says which rules those are.
- **Untested agents.** Cursor, Gemini CLI, OpenCode and GitHub Copilot are listed as `untested`; the Codex install from the GitHub URL has not been rehearsed.
- **Python 3.8** is the stated floor: the full `make check` passes on 3.8.20 and 3.15, and CI runs 3.8 and 3.12.
- **A human merges, always.** There is no delegated merge in this version. Windows means WSL.
- **No benchmark.** Nothing here measures how much faster or safer your agents get. `make prove` shows that the gates refuse what they say they refuse.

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

**Does it replace the skills I already use?**
No. It adds the unattended loop, the gates and the tiers, and leaves method skills such as TDD or design to the companions above or to your own.

**Will it keep an agent out of production?**
It refuses the commands it recognises, and the tests list them. It is not a sandbox. Use a credential that cannot write to production and treat the guard as the second line.

**What does it cost in context?**
The always-loaded part is the `AGENTS.md` block, the skill and agent descriptions and the session-start brief. Its size and cap are in [What's inside](#whats-inside). Skill bodies load on demand.

**Can agents merge?**
No. Builders hold at READY-TO-PUSH, the guard refuses merge commands it recognises, and the merge is a person's. Delegated merge is on the [roadmap](docs/roadmap.md).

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

`remove` takes out the blocks, `.onbelay/bin/`, `.onbelay/hooks/`, the hooks setting and the workflow file if you did not edit it. It keeps `onbelay.config.json` and your state (ledger, cards, memory); delete those by hand if you want no trace. Details: [docs/install.md](docs/install.md#remove).

## More

[Install guide](docs/install.md) | [Roadmap](docs/roadmap.md) | [Receipts](docs/receipts/) | [Changelog](CHANGELOG.md) | [Contributing](CONTRIBUTING.md) | [Security](SECURITY.md) | [Support](SUPPORT.md) | [Discussions](https://github.com/bartawilly/onbelay/discussions)

## Licence

[MIT](LICENSE). Copyright (c) 2026 Ahmed Nasser Ramadan.
