---
name: risk
description: "Extra rules for money, auth, tenancy and data: a design doc first, integer minor units, state that moves once, forward-only migrations, up to 5 invariant proofs. Use when a change touches one of them."
---

# Risk

These areas are always DEEP, whatever the diff size, because a mistake costs money, leaks data or cannot be undone. The tier floor in `onbelay.config.json` should map their paths to DEEP.

## Design doc first

Before any code, the `planner` writes a design doc from `templates/design-doc.md` and one reviewer reads it. It holds:

- the problem and the chosen approach, in plain prose, about 15 KB at most;
- a writer/reader table: every place that writes the data, every place that reads it;
- the invariants (at most 5) and the test that proves each one;
- a not-handled list, each line `left to <mechanism>` or `accepted residual -> <ledger id>`.

Why: in these areas the expensive bug is a reader nobody listed.

## Money

| Rule | Why |
|---|---|
| Store and compute amounts as integers in minor units (cents), with the currency beside each amount. | Floats drift; an amount without a currency is ambiguous. |
| Round once, at a named step, with a stated rule. | Rounding in several places makes totals disagree. |
| Every charge, refund and payout carries an idempotency key. | Retries and double clicks must not pay twice. |
| A payment state moves forward once: a guarded update (`where state = old`) or a lock. | Two workers racing on one row is the classic double charge. |
| Ledger rows are appended, never edited. Corrections are new rows. | History must reconcile. |
| Totals are checked against their parts in a test. | Drift between a sum and its lines is silent until audit. |
| Test against the payment provider's test mode only. | The guard refuses live keys; keep it that way. |

## Auth

| Rule | Why |
|---|---|
| Check permission before any side effect. | A write that happens before the check has already happened. |
| Deny by default; allow by explicit rule. | A forgotten route should fail closed. |
| Check ownership of the object, not only that a user is signed in. | Signed-in users can guess other ids. |
| Never put tokens or secrets in URLs, logs or error text. | Those places are copied and shared. |

## Tenancy

| Rule | Why |
|---|---|
| Take the tenant from the server-side session, never from request input. | Input is attacker-controlled. |
| Scope every query by tenant, reads included. | One unscoped read is a data leak. |
| Key caches and files by tenant too. | A shared cache key serves one tenant's data to another. |
| Test with two tenants and assert each cannot see the other. | A one-tenant test cannot fail this way. |

## Data and migrations

| Rule | Why |
|---|---|
| Schema changes only through the project's migrator, forward-only. Never hand-run DDL. | A change without its migration record leaves the database un-migratable. |
| CI replays every migration on an empty database. | Proves a fresh environment can be built. |
| Rename or drop in steps: add, backfill, switch readers, then remove. | Running code still reads the old shape during deploy. |
| Backfills are idempotent and batched. | They get re-run and they lock tables. |
| Update seeds and fixtures in the same change. | Stale seeds break every other environment. |

## Proofs and review

- Up to 5 invariant proofs per PR, by breaking the code (see `test-proof`). More than 5 means the PR should be split.
- Tests run on a real database you created for the run.
- One design review before building, one whole-branch adversarial review after. Later rounds check fixes and their callers. Critical and High block.
- Production is the human's: agents never write to it, and each read needs its own yes.
