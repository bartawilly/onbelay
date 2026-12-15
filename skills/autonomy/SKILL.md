---
name: autonomy
description: "Runs the ledger, cards and away mode so the human only talks. Use when they hand you work (a task, a list, a ticket link or key, fix this), leave or return (heading out, keep going, overnight, I'm back, what happened, where are we), change the plan mid-run, or you are about to stop, ask or wait."
---

# Autonomy

The goal: work continues while the human is away, and stops only at decisions that belong to them. Everything lives in plain files under `.onbelay/`, so any agent or later session can pick it up.

## The human talks; you run the commands

The human never runs `ledger.py` or `keep-going.py`: you do. Turn what they say into these commands and answer in plain sentences, not pasted output. No `onbelay.config.json` here or above: none of this applies. Work as usual; mention setup only if they ask for onbelay or to leave a run going.

| The human says or sends | You do |
|---|---|
| work: "add login", a task list, a ticket link, a key like `ABC-123`, a screenshot or stack trace with "fix this" | Take it in (below), then `ledger.py next` and start. Do not arm. |
| "I'm heading out", "keep going", "overnight" | Take in any new work, then `away`. "Two hours at most" is `--max-minutes 120`. |
| "I'm back", "what happened?" | `back` |
| "where are we?", "anything for me?" | `status` |
| "continue", "pick up where we left off" | `resume` |
| "also do X", "do Y first", "drop that one" | Change the list (below). |
| "stop", "that's it for today" | `pause`, then tell them what `keep-going.py brief` prints. |
| an answer to a card | Record it (below). |

### Taking in work

1. Get the text. Open a link or key with the tracker's connector or CLI. If it will not open, say so in one line and ask them to paste it or connect the tracker; never guess from a URL or key. A link with no ask (a PR, a doc): ask what they want, in one line. Never repeat a secret from a linked page.
2. `ledger.py list`. `add` does not catch duplicates: skip what is already there.
3. Split the work into items that can each be built and proved alone. One task is still one item. A board, list or filter is many: above about 10, give the count in one line and wait for a yes.
4. Tier each item from the paths it will touch: write them to a file, one per line, and run `tier.py floor --files-from FILE`. Raise it when the work is harder than its paths; when unsure, go higher.
5. `ledger.py add "TITLE" --tier T [--deps IDS]`, in working order. A ticket's key starts its title; no ` | ` in it. An item that needs another comes after it, with `--deps`.
6. A vague item is added too, then parked: `card new --blocks ID --kind scope`.
7. Say the list back in plain words: each item, its tier, what waits on what, what you parked. Then start, or arm away, as asked.

### Changing the list

No command removes or moves an item. Edit `.onbelay/ledger.md` (one line per item, worked top to bottom): move a line to change its turn; delete a line to drop it, take its id out of other `deps` and close its card. Then `ledger.py check`. New work is `add`; move its line up if it goes first.

### Recording an answer

Write the human's words under `## Answer` in the card file. If a held item was built on another option, change the build first. Then `ledger.py card close Q`: close does not read the answer.

## Files

| File | Holds | Written by |
|---|---|---|
| `ledger.md` | every work item, in priority order | `ledger.py` |
| `questions/open/`, `questions/closed/` | one card per question for the human | `ledger.py card` |
| `STATE.md` | what is happening now, dated checks, next steps | you, replaced whole at each pause |
| `briefs/` | every brief you dispatched | you |
| `away.json`, `AWAY-BRIEF.md` | away-mode counters; the summary at the end | `keep-going.py` only |

## Verbs

Run on the human's words (table above) or `/onbelay:autonomy VERB`.

| Verb | Do this |
|---|---|
| `away` | `python3 .onbelay/bin/keep-going.py arm [--max-continues N] [--max-minutes M]`, then `ledger.py next` and start the item it prints. |
| `back` | `keep-going.py disarm`; read `AWAY-BRIEF.md` if the loop left one (it says why it stopped); `keep-going.py brief`. Tell the human: done with receipts, cards to answer, branches to merge, items not started. |
| `pause` | `keep-going.py disarm`; replace `STATE.md` in full; save every live brief to `briefs/`; stop the processes you started, by PID. Lanes stay; `lane.py list` shows them on resume. |
| `resume` | Read `STATE.md`; run `git status` and `git log -1`; check each SHA it names still resolves; run `ledger.py list`; re-dispatch unfinished lanes from their saved briefs. |
| `status` | Answer from `ledger.py list`, the open cards and the checks in `STATE.md`. Name the files you read. Never answer from memory. |

Why `status` reads files: a summary from memory says "nothing needed" while a card has waited for days.

## Ledger

One line per item:

`- [STATE] L-NNN TITLE | tier:T | deps:IDS|- | branch:B|- | card:Q|- | receipt:SHA|-`

| State | Meaning |
|---|---|
| `ready` | can be worked now |
| `held` | waiting on a card with a default; build on the default, only the merge waits |
| `blocked` | waiting on a card with no default; nothing to build until it is answered |
| `done` | built; `receipt` is a commit that resolves |

Commands (prefix `python3 .onbelay/bin/ledger.py`):

- `next` prints the next item (ID, tier, title). It skips items with a receipt and items whose deps lack one.
- `list [--json]`, `add TITLE --tier T [--deps IDS]`, `set ID [--state S] [--branch B] [--receipt SHA]`, `check`.
- `card new --blocks ID --kind K --title T [--default X]` prints the new card's path.
- `card close Q` moves the card to `closed/`: a blocked item turns ready; a held item turns done if it was built, else ready.

There is one ledger. Keep no second list of open work.

## Questions

Ask the human only when the call is theirs: `kind` is `business`, `money`, `scope`, `permission`, or `guard` (raised by the guard in away mode). Engineering choices you make yourself, with the reason written down.

A card answers, in its sections: the question; what it blocks; a worked example; the options; your recommendation and what would change it; the default, if the choice can be undone later.

- With a default: the item turns `held`. Build on the default.
- Without one: the item turns `blocked`. Take `ledger.py next` and keep working.
- One card per question. Check `questions/open/` first so you never ask twice.

Why: a question should stop one item, never the whole session.

## Holds

A hold stops a merge, never a build. A `held` item keeps moving to READY-TO-PUSH; work that depends on it stacks on its branch.

## Waiting is not a state

Anything you wait on (CI, a review, a subagent, a deploy) gets a dated check in `STATE.md` under `## Checks`:

`- [ ] 2026-01-12T15:00Z WHAT -> THEN`

Then do other work. Tick it when you act on it. Session start lists every unticked check that is past due.

Why: "I am waiting" with no check means nobody looks again.

## Away mode

In Claude Code, a Stop hook enforces the loop. While `away.json` exists it refuses a stop when the ledger has a next item and the caps hold. It lets the stop through when:

- no item is left;
- `max_continues` or `max_minutes` is reached, or `spend_cmd` reports at least `max_spend`;
- the ledger and open cards stay unchanged across two refusals in a row (stalled);
- a background task is still running.

At the end it writes `AWAY-BRIEF.md` and removes `away.json`.

In other agents no hook runs: follow these rules yourself and run `keep-going.py brief` before you stop.

Also in away mode, a guard decision of `ask` becomes `deny` plus a `guard` card. Read the reason, take `ledger.py next`, and move on. Never retry the refused command another way.

## Before you stop

- [ ] `ledger.py next` prints nothing, or every remaining item is blocked by a card.
- [ ] Each item you finished has a receipt (`ledger.py set ID --receipt SHA`).
- [ ] Every wait has a dated check in `STATE.md`.
- [ ] `STATE.md` describes the present, not the morning.
- [ ] Your own processes are stopped.
