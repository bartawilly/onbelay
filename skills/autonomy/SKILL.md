---
name: autonomy
description: "Unattended work loop: park human questions as cards, take the next ledger item, arm away mode, pause and resume from files. Use when about to stop, ask the human, or wait on something."
---

# Autonomy

The goal: work continues while the human is away, and stops only at decisions that belong to them. Everything lives in plain files under `.onbelay/`, so any agent and any session can pick up where the last one left off.

## Files

| File | Holds | Written by |
|---|---|---|
| `ledger.md` | every work item, in priority order | `ledger.py` |
| `questions/open/`, `questions/closed/` | one card per question for the human | `ledger.py card` |
| `STATE.md` | what is happening now, dated checks, next steps | you, replaced whole at each pause |
| `briefs/` | every brief you dispatched | you |
| `away.json`, `AWAY-BRIEF.md` | away-mode counters; the summary at the end | `keep-going.py` only |

## Verbs

Run as `/onbelay:autonomy VERB`. Outside Claude Code, do the same steps by hand.

| Verb | Do this |
|---|---|
| `away` | `python3 .onbelay/bin/keep-going.py arm [--max-continues N] [--max-minutes M]`, then `ledger.py next` and start the item it prints. |
| `back` | `keep-going.py disarm`, then `keep-going.py brief`; show the brief: done with receipts, cards to answer, PRs to merge, items not started. |
| `pause` | Replace `STATE.md` in full; save every live brief to `briefs/`; stop the processes you started, by PID. Lanes stay; `lane.py list` shows them on resume. |
| `resume` | Read `STATE.md`; run `git status` and `git log -1`; check each SHA it names still resolves; run `ledger.py list`; re-dispatch unfinished lanes from their saved briefs. |
| `status` | Answer from `ledger.py list`, the open cards and the checks in `STATE.md`. Name the files you read. Never answer from memory. |

Why `status` reads files: a summary from memory says "nothing needed" while a card has waited for days.

## Ledger

One line per item, in priority order:

`- [STATE] L-NNN TITLE | tier:T | deps:IDS|- | branch:B|- | card:Q|- | receipt:SHA|-`

| State | Meaning |
|---|---|
| `ready` | can be worked now |
| `held` | waiting on a card that has a default; keep building on the default, only the merge waits |
| `blocked` | waiting on a card with no default; nothing to build until it is answered |
| `done` | built; `receipt` is a commit that resolves |

Commands (prefix `python3 .onbelay/bin/ledger.py`):

- `next` prints the next item (ID, tier, title). It skips items with a receipt and items whose deps lack one.
- `list [--json]`, `add TITLE --tier T [--deps IDS]`, `set ID [--state S] [--branch B] [--receipt SHA]`, `check`.
- `card new --blocks ID --kind K --title T [--default X]` prints the new card's path.
- `card close Q` moves the card to `closed/`: a blocked item turns ready; a held item turns done if it was built, else ready.

There is one ledger. Do not keep a second list of open work anywhere else.

## Questions

Ask the human only when the call is theirs: `kind` is `business`, `money`, `scope`, `permission`, or `guard` (raised by the guard in away mode). Engineering choices you make yourself, with the reason written down.

A card answers, in its sections: the question; what it blocks; a worked example; the options; your recommendation and what would change it; the default, if the choice can be undone later. Template: `templates/question-card.md`.

- With a default: the item turns `held`. Build on the default.
- Without one: the item turns `blocked`. Take `ledger.py next` and keep working.
- One card per question. Check `questions/open/` first so you never ask twice.

Why: a question should stop one item, never the whole session.

## Holds

A hold stops a merge, never a build. A `held` item keeps moving to READY-TO-PUSH; work that depends on it stacks on its branch. When the card is answered, adjust if the answer differs from the default.

## Waiting is not a state

Anything you wait on (CI, a review, a subagent, a deploy) gets a dated check in `STATE.md` under `## Checks`:

`- [ ] 2026-01-12T15:00Z WHAT -> THEN`

Then do other work. Tick it when you act on it. Session start lists every unticked check that is past due.

Why: "I am waiting" with no check means nobody looks again.

## Away mode

In Claude Code, a Stop hook enforces the loop. While `away.json` exists it refuses a stop when the ledger has a next item and the caps hold, and its reason names that item. It lets the stop through when:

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
