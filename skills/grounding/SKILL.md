---
name: grounding
description: "Working contract for this repo: the decision test, risk tiers, the safety floor and the calls only a human makes. Use when starting any task, before reading code or planning."
---

# Grounding

Load this before you read code, plan or write. It is short on purpose; the other skills carry the detail.

## Before you act

1. Read the item: its ledger line, its brief if there is one, and the doc sections the brief names.
2. Load the skills your role needs (table at the end).
3. Say in two or three lines what you will change and how you will prove it.
4. Then edit.

Why: most wasted work starts from a wrong picture of the task, not from bad code.

## The contract

| Rule | Why |
|---|---|
| Work the human hands you, in any form or language (a sentence, a list, a link, a ticket key, a screenshot, an error log), goes on the one list (the ledger) before you start it, even a single task (only where `onbelay.config.json` exists). You add it; they never type a command: `autonomy`, Taking in work. An item you were dispatched to build already has its line. | Work on no list has no commit behind it, no place in the summary and nothing to resume from. |
| Speak to a person in plain words: the list, a job, how careful you will be, a question for you, the commit. Ids and tier names go in parentheses after the plain words, or nowhere. The word map is in `autonomy`. | They asked for a feature, not for this kit's vocabulary. |
| Make engineering choices yourself and record the reason. | The human's attention is for calls only they can make. |
| Business, money, scope and permission questions become a card; then carry on with other work. | One open question should cost one item, not the session. |
| Write the test first and watch it fail. | A test that never failed proves nothing. |
| Back every "done" with pasted output. | Recall and optimism are how false "done" happens. |
| Change code and its doc together. | A stale doc misleads the next agent. |
| Builders stop at READY-TO-PUSH; a human merges. | The irreversible step stays with a person. |
| Fix causes. After two failed fix attempts, rethink the approach. | Patches stacked on patches hide the fault. |
| A problem you find yourself goes on the list as a suggestion (`ledger.py add "TITLE" --tier T --suggested`), not into your diff. It is built only after the human says "do <title>", or where the config sets `away.build_found_work`. Say what you found, in plain words, in the summary. | Nobody asked for it yet, and drift breaks review and the size cap. |

## The decision test

Before adding a case, a check, a mechanism or a question, answer five things:

1. **Asked?** Did the brief or the human ask for it?
2. **Likely?** Will it happen in real use, not only in theory?
3. **Impact?** If it happens, who is hurt, and how badly?
4. **Covered?** Does something that already exists handle it: a timeout, a constraint, a gate?
5. **Simplest?** Is this the smallest change that is still safe?

Build it when it was asked for, or when it is likely, harmful and not covered. Each case you skip gets one line in the PR body: `left to <mechanism>` or `accepted residual -> <ledger id>`. Skipping a case without a line is the only dishonest choice here.

Exception: for security, tenancy and abuse paths, low likelihood is never a reason to skip. An attacker picks the unlikely path on purpose.

## Tiers

`python3 .onbelay/bin/tier.py floor --base <ref>` reads the path globs in `onbelay.config.json` and prints the minimum tier for the diff. Raise it when the work is harder than its paths suggest. Never lower it: `tier.py check` fails a PR whose `Tier:` line is below the floor.

| Tier | Typical change | Builder | Proof | Review blocks on |
|---|---|---|---|---|
| LIGHT | copy, docs, config | worker-light | the lead reads the diff | Critical |
| UI | screens users see | builder-standard | design-gate walk; one reviewer | Critical |
| STANDARD | ordinary back end | builder-standard | red test first; one reviewer | Critical, High |
| DEEP | money, auth, tenancy, data, migrations, security | builder-deep | design doc; real-DB tests; up to 5 invariant proofs; design review plus whole-branch adversarial review | Critical, High |

Model choice: `python3 .onbelay/bin/tier.py model <TIER>` prints the class, effort and alias to dispatch with. Briefs and skills never name a model.

## Safety floor

Applies to every DEEP area, whatever the size of the diff:

- Tests come first and run against a real database, not a mock of one.
- Change a shared rule, then find and test each of its callers.
- Each state transition happens once: an idempotency key, or a lock plus compare-and-set.
- Check permission before any side effect, never after it.
- Secrets stay out of URLs, logs, error messages and rendered pages.

Per-area rules: the `risk` skill.

## Only a human

- Merging. Always, in this version. A draft PR from a feature branch is not a merge: offer it, and open it only after their yes.
- Production: agents never write to it, and each read needs its own yes.
- Business, pricing, scope and permission decisions.
- Installing tools; creating, pushing or publishing a repository.

Anything else: decide, write down why, move on.

## Skills by role

| Need | Load | If the companion is missing |
|---|---|---|
| any task | grounding | n/a |
| the human sends work in any form, leaves, returns, asks where things stand or changes the plan | autonomy | n/a |
| about to stop, ask or wait | autonomy | n/a |
| about to claim done | evidence | n/a |
| dispatching or accepting agents | orchestration | n/a |
| a PR is open | review-loop | n/a |
| tests, bug fixes | test-proof, plus a TDD and debugging companion | test-proof alone is enough |
| a visible UI change | design-gate, plus a design companion | use the design-gate checklist |
| a browser walk | a browser companion | walk by hand; paste screenshots or logs |
| a question for the human | autonomy (cards) | the card files are enough |
| money, auth, tenancy, data | risk | n/a |
| a lesson worth keeping | memory | n/a |

Companions, with install commands and credits, are listed in `companions.json` at the kit root. The core works without any of them.

## Attestation

When another agent (a lead) dispatched you, open your first report to it with one line:

`Loaded: <skills> | Read: <doc sections> | Tier: <T> | Plan: <one sentence>`

Why: the lead sees what you read before you acted, and a skipped step shows up early instead of in review.

A reply to a person carries neither this line nor a `HEAD:` line. Tell them in two or three plain sentences what you will change and how you will show it works.
