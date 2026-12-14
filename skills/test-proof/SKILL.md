---
name: test-proof
description: "Tests that discriminate: red before green, invariant proofs by breaking the code, real databases for data paths. Use when writing tests or fixing a bug."
---

# Test proof

A test earns its place by failing when the code is wrong. One that passes with and without your change pins down behaviour, but proves nothing about the change.

## Red first

1. Write the test for the behaviour you want, or for the bug you are fixing.
2. Run it. It must fail, and for the reason you expect. Paste that failure.
3. Write the smallest change that makes it pass. Run it again; paste the pass.
4. Run the wider suite (`commands.test` in `onbelay.config.json`).

Bug fixes start by reproducing the bug in a test. No reproduction means no fix yet: keep looking for the cause.

## Invariant proofs

For DEEP work, pick the core rules the change must keep (at most 5 per PR; more means split the PR). For each one:

1. Break the code on purpose: drop the check, flip the comparison, skip the lock.
2. Run the test. It must fail.
3. Restore the code. It must pass.

Record each proof as `invariant | the break you made | fail output | pass output`.

## Real databases

- Data paths are tested against a real engine of the same kind as production. A mock of the database tests the mock.
- Point tests only at a database you created for the run. Never at someone's dev database, never at a shared one.
- Each test sets up and cleans up its own rows, or runs in a transaction it rolls back.
- Migrations are tested by replaying them on an empty database.

## Habits

| Habit | Why |
|---|---|
| Assert outcomes, not calls. | Call-count tests break on every refactor and miss wrong results. |
| One reason to fail per test. | A failure should point at one cause. |
| A flaky test is a bug. Find it; do not retry it. | Retries hide race conditions that ship. |
| Name the test after the rule it guards. | The name is the first line of the failure report. |
| Run the type checker too, if the stack has one. | Many test runners skip type errors. |

## Receipt

Paste the red run, the green run and the suite summary line, each with its exit code (see `evidence`).
