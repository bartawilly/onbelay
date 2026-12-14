---
name: review-loop
description: "Drives a pull request to a clean stop: read every review, verify its facts, fix in one push per round, walk the PR's own preview, then leave the merge to a human. Use when a PR is opened or pushed."
---

# Review loop

Run this after you open a PR and after every push to it. The loop ends at the stop rule, never at "looks good".

## Each round

1. **Assert the tip.** `git rev-parse HEAD` matches the PR head. A commit you did not make means another writer: stop and find out who before anything else.
2. **Run reviews beside CI.** Start reviewers when you push; do not wait for CI to finish first.
3. **Read every review in full**, inline comments included.
4. **Verify each finding's facts** before acting: reproduce it, read the code, check that a cited version or API exists. Then look for the same flaw in sibling code.
5. **Decide each finding** (triage table in `orchestration`): fix, explain with evidence, new item, or close with a reason.
6. **One push per round**, with every fix batched. Each push restarts CI and reviews.
7. **Reply to each finding** with the commit that fixed it or the evidence for not changing it.

Why one push: each small push costs a full CI cycle, and a later push usually cancels reviews still running on the earlier head.

## Round 2 and later

Check only the fixes and their callers. New scope found in round 2 becomes a new item unless the PR is unsafe without it. After two rounds that do not converge, rethink the approach instead of patching again.

## Verify on the PR's own preview

If the project deploys a preview per PR, walk that preview at the final head, not shared staging and not your laptop. Confirm the preview was built from the head SHA before trusting it. Paste the URL, the SHA and what you walked. For UI, run the `design-gate` walk there.

## Stop rule

Stop when all of these hold at the current head:

- [ ] Every required check is green.
- [ ] No open finding at or above the tier's bar: Critical for LIGHT and UI; Critical or High for STANDARD and DEEP.
- [ ] Every other finding has a written disposition.
- [ ] The preview, if there is one, was walked at this head.
- [ ] The PR body has `Tier:`, `Doc-Impact:` (when docs did not change) and the receipts.

Then post a short summary: head SHA, checks, findings and their dispositions, what was walked. A "ready" posted before the checks finished is not final.

## Never

- Merge. The human merges, every time.
- Push to a protected branch or force-push a shared one.
- Mark a finding resolved without a commit or evidence.
- Treat a green bot review as coverage. Bots miss what nobody asked them to look for.
