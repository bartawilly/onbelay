---
name: memory
description: "Project memory as small files plus a pointer index, with a promotion path into skills, docs and gates. Use when something learned is worth keeping, or when memory needs pruning."
---

# Memory

Memory holds what the code and docs cannot say: a rule learned the hard way, a fact about the setup, a pointer to a reference. It stays small, because it loads into every session.

## Layout

```
.onbelay/memory/
  INDEX.md        pointers only
  SLUG.md         one fact per file
```

`INDEX.md` has two sections, and each line is a pointer of at most 120 characters:

```
## Always
- [SLUG](SLUG.md) one-line hook saying when it applies
## On demand
- [SLUG](SLUG.md) one-line hook
```

At most 80 lines in total and at most 15 under `## Always`. No status, dates or urgency in the index.

## Entry

Template: `templates/memory-entry.md`. Frontmatter:

| Field | Value |
|---|---|
| `name` | the slug, equal to the file name |
| `description` | one line; it is how the entry is found |
| `type` | `rule`, `fact` or `reference` |
| `load` | `always` or `on-demand` |
| `status` | `active` or `retired` |
| `supersedes` | the slug it replaces, or empty |

Body: the rule or fact; **Why**, the reason in one or two lines; **How to apply**, when and where it bites.

## What goes where

| Kind | Home |
|---|---|
| Current work, heads, waits | `STATE.md` only, replaced at each pause |
| Open work | `ledger.md` |
| Questions for the human | the cards |
| How the system behaves | the project docs |
| A lasting rule or fact | memory |

Why: an index that also tracks status grows until it no longer loads.

## Promotion

A lesson climbs as far as it can:

1. memory entry;
2. a skill or doc line, when it is a stable rule of the craft or the system;
3. a gate (a test, a lint or a hook), when a check can enforce it.

Promotion deletes the lower copy. Add text only when no gate can enforce the rule, and remove at least as much as you add.

## Retiring

When an entry is wrong or replaced, set `status: retired`, point the new entry's `supersedes` at it, and drop it from the index. Same-day duplicates are merged, not stacked.

## Gate

`python3 .onbelay/bin/memory-lint.py` checks the index format, the caps, the frontmatter and that every link resolves. It runs before each commit and in CI.
