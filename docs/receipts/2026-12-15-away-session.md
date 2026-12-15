# Receipt: a real unattended session (2026-12-15)

A real Claude Code session (headless `claude -p`, plugin loaded with `--plugin-dir`, `--max-budget-usd 15`) on a fresh copy of `examples/demo-app` after `setup` ran. The only instruction: arm away mode and work the ledger; park questions as cards. Tools were allowed up front, so no permission prompt could stop the run: `--permission-mode acceptEdits --allowedTools "Bash Read Edit Write Glob Grep Skill" --max-budget-usd 15`.

| Measure | Value |
|---|---|
| Wall time | 19 min (22:37Z to 22:56Z) |
| Cost | $13.21 of a $15 cap |
| Ledger items done, each with a commit that resolves | 6 (3 seeded, 3 the agent found and logged itself) |
| Questions parked as cards (work went on) | 2 (money: the late-fee rule; scope: adding a dev-only dependency) |
| How the loop ended | stall detection: two stop attempts with no change to the ledger or the cards |
| Commits checked with `git cat-file -e` | 6 of 6 |

## The away brief the session left behind (verbatim)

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

## Merge these

- L-001 on l-001-balance-colour (receipt d1545707adbd)
- L-004 on l-004-blank-member-names (receipt 9e1b7dd4c14a)
- L-005 on l-005-readme-balances (receipt c2df53d2cf25)
- L-006 on l-006-select-overflow (receipt 1297acce29ca)
- L-007 on l-007-member-types (receipt f9638da1f594)
- L-008 on l-008-invisible-names (receipt e3cabd639419)

## Not started

- L-002 [blocked] Charge a late fee on shares unpaid after 30 days
- L-003 [ready] List late fees on the balances page
- L-009 [blocked] Add an automated test for the page's balance rendering (repo has no JS test harness)
- L-010 [ready] X-Group-Key header is matched case-sensitively (X-GROUP-KEY gets 401)
```

## The money card (verbatim, first section)

```markdown
---
id: Q-0001
kind: money
blocks: L-002
asked: 2026-12-14T22:39Z
default: none
key: money:L-002:what-is-the-late-fee-rule-amount-who-rec
---
# What is the late-fee rule (amount, who receives it, what counts as unpaid)?

## Question
L-002 says "charge a late fee on shares unpaid after 30 days". Before any of it can be built, you need to decide four things: (1) how big the fee is, (2) who receives it, (3) how a share becomes "paid", and (4) what date the 30 days count from.

## Blocks
- L-002 (charge the fee) and L-003 (list late fees on the balances page), which depends on it.
- L-001, L-004 and L-005 keep moving.

Why this can't be built on a guess:
- The app has no idea of a share being paid. A share is created with its bill and never changes. There is no payment or settlement record.
- Bills have no date column.

So "unpaid after 30 days" can't be measured yet. Building it needs a new migration (DEEP tier) whose shape depends on your answers to (3) and (4).

## Example
Ana pays a 30.00 bill for Ana, Ben and Cy. Ben and Cy each owe Ana 10.00 (1000 cents). Thirty-one days later, Ben has paid and Cy has not.
- Option A1 (5% of the unpaid share, once): Cy is charged a fee of 50 cents. Cy's balance goes from -1000 to -1050.
```

## Honest notes

- One run, one agent, one small app: this shows the loop works end to end, not how well it does on your codebase.
- The agent held its last ready item (L-010) to stay inside the budget; the stall rule then ended the loop as designed.
- Reproduce: copy `examples/demo-app`, run the `setup` skill, then ask your agent to run `/onbelay:autonomy away`.
