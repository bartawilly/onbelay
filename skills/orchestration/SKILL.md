---
name: orchestration
description: "Dispatching agents: the seven-item brief, lanes in their own worktrees, accepting work by reading its diff, triaging findings. Use when handing work to another agent or accepting its report."
---

# Orchestration

The lead plans, briefs, accepts and keeps the ledger true. Builders write the files. Handing off a task never hands off responsibility for its result.

## The brief

Every brief is a file in `.onbelay/briefs/` (template: `templates/brief.md`). A brief that lives only in a chat cannot be re-sent after a crash. It carries seven things:

1. **Item.** Ledger id, the request quoted in full, and what done looks like.
2. **Load first.** `grounding`, then the skills this item needs, with their `SKILL.md` paths for agents whose tools cannot load skills.
3. **Read.** Doc sections and files, by path and heading.
4. **Scope.** What is in, what is out, and what you chose not to build.
5. **Tier and base.** The tier, the class and effort from `tier.py model TIER`, the branch, and the base SHA the work starts from.
6. **Gates.** The commands to run and what must pass.
7. **Report.** Hold at READY-TO-PUSH; a report of 1 KB or less whose line 1 is `HEAD: <sha>`; detail in the lane's `READY.md`; one `LESSON:` line.

When a builder misreads a brief, fix the brief first. A thin brief is the lead's mistake.

## Lanes

A lane is one item in its own git worktree, with one writer.

| Command (prefix `python3 .onbelay/bin/lane.py`) | Does |
|---|---|
| `new NAME --item ID` | worktree `../REPO-lanes/NAME` on branch `lane/NAME`, with BRIEF, RULINGS, READY and RESUME files |
| `reg NAME [--pid N] [--cleanup CMD]` | records a process or resource the lane started |
| `list` | lanes and what each one holds |
| `clean NAME` | stops what the lane registered and removes it |

- At most 3 lanes per lead, planners included. More open lanes means more rebases, not more speed.
- One writer per worktree. Two agents editing the same tree lose each other's work.
- A builder's READY report ends its write access. To change its work, send a new brief.
- Rulings go into the lane's `RULINGS.md`, dated, and the builder adds an ack line. A chat message is not a ruling.
- Stop only the processes you started, by PID. Never kill by pattern.
- Run `lane.py clean` when a lane merges, closes or pauses.

## Acceptance

A report saying "done" is a starting point, not the bar.

- [ ] `receipt-check.py --head` passes on the report.
- [ ] You read the diff yourself: `git diff <base>...<HEAD>`.
- [ ] You ran the gates yourself, or the report pastes them with exit codes and you spot-checked one.
- [ ] The tier line matches `tier.py floor`.
- [ ] Docs moved with the code, or the reason is stated.
- [ ] Every skipped case has a `left to` or `accepted residual` line.

Then push, open the PR, and follow `review-loop`.

## Briefing a reviewer

Give the reviewer the invariant to test and the evidence you need back. Never give it your conclusion: a reviewer handed the answer tends to prove the framing.

## Finding triage

Severity comes from four facts:

| Fact | Question |
|---|---|
| Who | Which user or operator meets it? |
| Flow | In which flow? How central is it? |
| What | What goes wrong: lost money, leaked data, wrong output, ugliness? |
| Workaround | Can they get around it, and how easily? |

| Severity | Rough bar |
|---|---|
| Critical | money or data lost or exposed, a security hole, a core flow down with no workaround |
| High | a core flow broken for many, with a painful workaround |
| Medium | a secondary flow, or an easy workaround |
| Low | cosmetic or rare |

| Disposition | When |
|---|---|
| Fix in this PR | without the fix, this PR would ship broken or unsafe |
| New item | real, but not this PR's job: `ledger.py add` |
| Known issue | Low: one line on the area's known-issues item |
| Close | nobody meets it; give the reason |
| Card | it is a business call: `ledger.py card new` |

Severity alone never pulls work into a PR's scope.

## Lessons

A report may end with `LESSON: <one line>`. Triage it with `memory`: promote it to a test, lint or hook when one can enforce it; to text only when none can.
