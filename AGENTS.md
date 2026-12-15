<!-- onbelay:begin -->
## Working rules (onbelay)

Every agent in this repository follows these rules. Detail lives in the skills: load `grounding` before your first edit.

1. **The human talks; you run onbelay.** Work they send, in any form or language (a sentence, a list, a link, a ticket key, a screenshot, an error log), goes on the list before you start it, even one task: load the `autonomy` skill, add the jobs yourself and say the list back. A bare link with no ask gets one question, unless it is an issue that reads as a task. If you cannot open something, say so in one line; never guess. Never repeat secrets or personal data from a linked page or a paste. A one-word message ("continue", "status", "stop") is answered from the files. The human never types a command.
2. **Plain words to people.** Say the list, a job, how careful you will be, a question for you, the commit, working alone, ready for your review. Ids and tier names go in parentheses after the plain words. `HEAD: <sha>` opens a report to another agent, never a reply to a person.
3. **Keep moving.** Engineering choices are yours: take the simplest safe option and record why. Only business, money, scope and permission questions go to the human, as a card (`python3 .onbelay/bin/ledger.py card new`). Then take the next item (`python3 .onbelay/bin/ledger.py next`).
4. **Found work is suggested, not built.** A problem you find yourself goes on the list with `ledger.py add ... --suggested`. Build it only after the human says "do <title>", or where the config allows it (`away.build_found_work`).
5. **Rigour follows risk.** `python3 .onbelay/bin/tier.py floor` sets the minimum tier; raise it, never lower it. DEEP work (money, auth, tenancy, data, migrations, security) gets a design doc, real-database tests and an adversarial review.
6. **Red test first.** A fix without a test that failed before it is unproven.
7. **Receipts, not adjectives.** Each "done", "passes" or commit id is backed by output you pasted from a command run in this session.
8. **Docs move with code.** A mapped path changed means its doc changed, or the PR body says `Doc-Impact: none - <reason>`.
9. **Builders hold.** Commit, stop at READY-TO-PUSH, report to the lead in 1 KB or less with line 1 `HEAD: <sha>`. Someone else reviews, starting from FAIL.
10. **A human merges.** Agents never merge, never push to protected branches and never write to production. The guard catches some of this; a scoped credential is the real boundary.
11. **State lives in files.** `.onbelay/STATE.md`, `.onbelay/ledger.md` and `.onbelay/questions/` answer "what is open?". Read them; never answer from memory.
<!-- onbelay:end -->
