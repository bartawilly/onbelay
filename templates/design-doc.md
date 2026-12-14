# Design: TITLE

- Item: L-NNN
- Tier: DEEP
- Base: BRANCH @ SHA
- Author: planner
- Reviewed by: (reviewer, design mode)

## Problem

What is wrong or missing, who meets it, and in which flow. Two paragraphs at most.

## Approach

The chosen design in plain prose. Name each option you rejected and the reason.

## Writers and readers

Every code path that writes the affected data, and every one that reads it. Paste the searches that found them.

| Data | Writer (path:symbol) | Reader (path:symbol) | Changes? |
|---|---|---|---|
| | | | |

Search: `COMMAND` (exit N, M hits)

## Invariants

At most 5. Each needs a test that fails when the rule is broken.

| # | Invariant | Proving test | Break that must fail it |
|---|---|---|---|
| 1 | | | |

## Test list

Red first, on a real database created for the run.

- [ ] TEST NAME: what it asserts

## Migration and rollout

Forward-only steps through the migrator. For a rename or drop: add, backfill, switch readers, remove. Write "none" if the schema does not change.

## Not handled

Each line: `CASE: left to <mechanism>` or `CASE: accepted residual -> <ledger id>`.

-

## Open questions

Cards filed for business, money, scope or permission calls, with the default this design assumes.

- Q-NNNN: QUESTION (default: LETTER)
