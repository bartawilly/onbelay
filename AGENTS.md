<!-- onbelay:begin -->
## Working rules (onbelay)

Every agent in this repository follows these rules. Detail lives in the skills: load `grounding` before your first edit.

1. **Keep moving.** Engineering choices are yours: take the simplest safe option and record why. Only business, money, scope and permission questions go to the human, as a card (`python3 .onbelay/bin/ledger.py card new`). Then take the next item (`python3 .onbelay/bin/ledger.py next`).
2. **Rigour follows risk.** `python3 .onbelay/bin/tier.py floor` sets the minimum tier; raise it, never lower it. DEEP work (money, auth, tenancy, data, migrations, security) gets a design doc, real-database tests and an adversarial review.
3. **Red test first.** A fix without a test that failed before it is unproven.
4. **Receipts, not adjectives.** Each "done", "passes" or commit id is backed by output you pasted from a command run in this session.
5. **Docs move with code.** A mapped path changed means its doc changed, or the PR body says `Doc-Impact: none - <reason>`.
6. **Builders hold.** Commit, stop at READY-TO-PUSH, report in 1 KB or less with line 1 `HEAD: <sha>`. Someone else reviews, starting from FAIL.
7. **A human merges.** Agents never merge, never push to protected branches and never write to production. The guard catches some of this; a scoped credential is the real boundary.
8. **State lives in files.** `.onbelay/STATE.md`, `.onbelay/ledger.md` and `.onbelay/questions/` answer "what is open?". Read them; never answer from memory.
<!-- onbelay:end -->
