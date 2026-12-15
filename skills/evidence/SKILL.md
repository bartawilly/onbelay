---
name: evidence
description: "Rules for claims: every done, pass, count or commit id carries output pasted from a command run this session. Use when about to say something is done, fixed, verified or passing."
---

# Evidence

A claim without output is a guess. These rules keep reports checkable by someone who was not there.

## Claim rules

| Rule | Why |
|---|---|
| Paste the command, its exit code and its summary line. Do not paraphrase it. | A paraphrase drops the part that was wrong. |
| Copy every SHA, count and size from output produced in this session, or write "not measured". | Invented commit ids look exactly like real ones. |
| Name the scope of a search: which paths, which pattern, which branch. | "No hits" means nothing without the place you looked. |
| A blank result in one layer says nothing about the others. | An empty log does not mean the request never ran. |
| A claim you inherited (from a brief, a past report, another agent or a reviewer) is unchecked until you test it against code or a run. | Repeating a claim does not make it true. |
| Re-reading the doc that made a claim does not test the claim. | It confirms the copy, not the system. |
| Label each statement: measured, read in a file, or inferred. | The reader decides how far to trust it. |
| List your own gaps first. | A gap you report helps; a gap someone else finds costs a round. |
| "Recorded" means a file exists. Give its path. | Promises to record are forgotten. |
| Verify the running thing, not the source. | Code that exists can still be unreachable. |

Words that need output beside them: done, fixed, passes, verified, works, no regressions, clean.

## Receipt format

This format is for reports between agents and for receipts: a builder's report to its lead, a PR body, a receipt file. It opens with the commit it stands on:

```
HEAD: <40-hex from git rev-parse HEAD>
```

Then a gate table:

| Command | Exit | Summary line |
|---|---|---|
| `python3 -m unittest` | 0 | `Ran 42 tests ... OK` |

Then: what changed (paths), what was not done and why, docs updated, one `LESSON:` line or `LESSON: none`.

`python3 .onbelay/bin/receipt-check.py --head REPORT.md` fails when line 1 is not a `HEAD:` id, or when any hex id in the file does not resolve with `git cat-file -e`. CI runs it on the PR body.

### To a person

A reply to a person never opens with `HEAD:`, and carries no gate table unless they ask for one. Say what changed for someone using the product, then the proof in plain words: "tests pass, 42 ran", the branch, "commit `d154570`" (the first 7 characters). The claim rules still hold: every number and id is copied from output of this session.

## Before you send

- [ ] Every number and id in the report was copied from output.
- [ ] Each "passes" has its command and exit code beside it.
- [ ] Searches name their scope.
- [ ] Inherited claims are marked checked or unchecked.
- [ ] Gaps come before successes.
- [ ] A reply to a person opens with what changed, in plain words, not with `HEAD:`.
