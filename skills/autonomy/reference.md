# Autonomy reference

Lookups for the `autonomy` skill. `SKILL.md` holds the rules and is loaded with the skill; this file is read only when a step needs it. Commands are run from the project root as `python3 .onbelay/bin/NAME.py`.

Contents: [Files](#files) | [The list](#the-list) | [Changing the list](#changing-the-list) | [Questions](#questions) | [Recording an answer](#recording-an-answer) | [Checks](#checks) | [Pause and resume](#pause-and-resume) | [Working alone](#working-alone) | [Input shapes](#input-shapes) | [When something will not open](#when-something-will-not-open) | [One job as a trial](#one-job-as-a-trial) | [Draft PRs](#draft-prs) | [More words](#more-words)

## Files

Everything is under `.onbelay/` in the main worktree. Git ignores the state files.

| File | Holds | Written by |
|---|---|---|
| `ledger.md` | every job, in the order it is worked | `ledger.py` |
| `questions/open/`, `questions/closed/` | one file per question for the person | `ledger.py card` |
| `STATE.md` | what is happening now, dated checks, next steps | you, replaced whole at each pause |
| `briefs/` | every brief you sent to another agent | you |
| `away.json` | the counters of a run in progress | `keep-going.py` only |
| `AWAY-BRIEF.md` | the summary a finished run left | `keep-going.py` only |

There is one list. Keep no second list of open work.

## The list

One line per job:

`- [STATE] L-NNN TITLE | tier:T | deps:IDS|- | branch:B|- | card:Q|- | receipt:SHA|-`

| State | Meaning | Say to the person |
|---|---|---|
| `ready` | can be worked now | not started yet, or in progress |
| `held` | waits on a question that has a default; build on the default, only the merge waits | built on my best guess, waiting for your answer |
| `blocked` | waits on a question with no default; nothing to build until it is answered | waiting for your answer |
| `suggested` | work you found yourself; never handed out by `next`, takes no question and no commit until the person says yes | found, not started |
| `done` | built; `receipt` is a commit that resolves | done, with the commit |

Commands (prefix `python3 .onbelay/bin/ledger.py`):

| Command | Does |
|---|---|
| `next` | prints the next job as `ID<TAB>TIER<TAB>TITLE`: the first `ready` or `held` line with no commit whose `deps` all have one. Exit 3 when there is none |
| `list [--json]` | the whole list; suggestions come last under "Found, not started". An empty list prints "The list is empty." |
| `add "TITLE" --tier T [--deps IDS] [--suggested]` | adds a line at the end and prints its id. Tier names are capitals. `--suggested` is for work nobody asked for |
| `set ID [--state S] [--branch B] [--receipt SHA]` | updates a line. The commit is the full 40-character id from `git rev-parse HEAD`. `--state ready` on a suggestion is the person's yes |
| `card new --blocks ID --kind K --title T [--default LETTER]` | creates a question file and prints its path |
| `card close Q` | moves the question to `closed/`: a blocked job turns ready; a held job turns done if it was built, else ready |
| `check` | fails on a bad line, an unknown dependency, a missing question file or a commit that does not resolve |

A suggestion is refused a commit, a question and every state but `ready` until it is promoted. If the config sets `away.build_found_work` to true, `--suggested` is stored as `ready` and the run builds it in turn.

## Changing the list

New work is `add`. No command removes or moves a job: edit `.onbelay/ledger.md` by hand (one line per job, worked top to bottom), then run `ledger.py check`.

| The person says | You do | Then say |
|---|---|---|
| "also do X" | `add`; move its line up if it should not be last | where it sits: "Added as job 5, after the report. Still on job 3." |
| "do Y first" | Finish or park the step you are in cleanly, move Y's line to the top | what got bumped |
| "drop that one" | Delete its line, take its id out of every other `deps`, close its question if it had one | that it is off the list. If it was already built or half built: keep the branch and ask whether to delete it |
| "merge the last two", "split that" | Edit the lines by hand | the new list |

`add` numbers from the highest id on the list. A dropped job's branch stays until the person says to delete it.

## Questions

A question goes to the person only when the call is theirs. `--kind` is `business`, `money`, `scope` or `permission`; `guard` is the kind the guard raises while you work alone.

`card new` creates a file with these sections. Fill every one:

| Section | Holds |
|---|---|
| Question | one sentence they can answer without opening the code |
| Blocks | which jobs wait, and what keeps moving meanwhile |
| Example | one concrete case with real numbers, showing what each option would do |
| Options | lettered: what happens, cost, risk |
| Recommendation | your pick, why, and what would change it |
| Default | the option work goes ahead on if it can be undone later; `none` when it cannot |
| Answer | their words, as they gave them |
| Applied | what changed after the answer: a commit, a list update, or "default kept" |

In chat, put a question so it can be answered from a phone: one sentence, lettered options, your pick first. "Checkout: charge (a) monthly, (b) yearly or (c) both? I would go with (c), monthly by default." Accept "c", "both" or a full sentence. With more than three open, ask them one at a time.

A hold stops a merge, never a build. A `held` job is built to ready for review on its default; work that depends on it stacks on its branch.

## Recording an answer

1. Find the question. One open: that is it. Several: match by subject and say which one you took the answer for.
2. Write their words under `## Answer` in the file. `card close` does not read the answer, so the file is the only record.
3. If a held job was built on a different option, change the build first.
4. Not every part answered: keep the question open and ask only for what is missing.
5. `ledger.py card close Q`, fill in `## Applied`, then tell them in one line what happens now: "Got it: both, monthly by default. Building checkout now."

## Checks

Anything you wait on (CI, a review, a subagent, a deploy) gets a dated line in `STATE.md` under `## Checks`:

`- [ ] 2026-01-12T15:00Z WHAT -> THEN`

Then do other work, and tick the line when you act on it. A session start lists every unticked check that is past due. "I am waiting" with no check means nobody looks again.

## Pause and resume

Pause, in order: `keep-going.py disarm`; replace `STATE.md` in full (what is happening now, the checks, the next steps); save every live brief to `briefs/`; stop the processes you started, by PID, never by name or pattern; leave half-done work committed on its own branch, never on a protected one. Lanes stay; `lane.py list` shows them later.

Resume, in order: read `STATE.md`; run `git status` and `git log -1`; check that each commit `STATE.md` names still resolves; run `ledger.py list`; send unfinished lanes their saved briefs again. Then say in one line what you are picking up: "Picking up job 3, the report query; the tests were half written."

## Working alone

`keep-going.py arm` prints the limits in one line, built from the real numbers:

`Working alone for up to 2 hours or 25 steps, whichever comes first. Say 'I'm back' or 'stop' any time.`

The defaults are 120 minutes and 25 steps (`away.max_minutes`, `away.max_continues` in the config). A limit the person names wins: "back by three" or "an hour at most" becomes `--max-minutes`. A spend limit works only when the config has `away.spend_cmd` and `away.max_spend`.

In Claude Code the Stop hook lets a stop through, and ends the run, when:

- nothing is left that you can build without the person (only suggestions and blocked jobs remain);
- the step or minute limit is reached, or the spend command reports the limit;
- the list and the open questions are unchanged across two refused stops in a row;
- a background task is still running (the stop passes; the run stays on).

At the end it saves `AWAY-BRIEF.md`; its last line says why it stopped. `keep-going.py brief` prints the same four sections at any time and changes nothing. `keep-going.py disarm` ends a run and is safe when none is on.

The guard: while you work alone, a decision that would ask the person becomes a refusal plus a `guard` question. Read the reason, take `ledger.py next`, move on. Never retry the refused command in another form.

Permission prompts are the agent's own, not onbelay's. Interactive Claude Code sessions start in auto mode (version 2.1.283 or newer), so no flag is needed. Auto mode pauses after 3 blocked actions in a row or 20 in total and then waits for a person; whether a guard refusal counts toward that is not documented, so do not probe a refusal. A headless run uses `claude -p "..." --permission-mode auto`.

Agents without hooks: nothing holds the loop. Follow the same rules yourself: take `next` until one of the endings above is true, then run `keep-going.py brief` and stop.

## Input shapes

"Connector" means an MCP server or a signed-in CLI (`gh`, a tracker's CLI). GitHub needs only `gh`.

| What arrives | Likely meaning | You do |
|---|---|---|
| a bare issue link, or a ticket key | do this | Open it. A clear task: take it in, say it back, start. A discussion or an epic: one question. A key that matches a job already on the list is a question about that job |
| a bare pull request link | unclear | Read it, then one question with the likely choices: fix the checks, answer the comments, or review it |
| a board, sprint, list or filter link | work through these | Count and group first. Up to about 10: say the list back and start. More: propose a first batch and wait |
| a design frame link | build this, or make ours match | Open it; with no words, one question: a new screen, or change an existing one? No connector: ask for a screenshot |
| a spec document | build what it describes | Split into jobs that can each be shown working; set aside what the document leaves open |
| a chat thread link | fix what they complain about | Restate the problem in one line; several problems: list them. Titles come from the problem, never from a person's name |
| an error-tracker link, or a pasted stack trace | make this stop | A trace alone is a clear ask. Find the frame in this repository, reproduce it with a failing test, then fix |
| a screenshot with "fix this" or "build this" | the visible problem or design | Say in one line what you see; find the screen in the code. Cannot tell which screen: one question |
| a long paragraph with several tasks | several jobs | Split them, keep their words, start the clear ones, ask only about the vague one |
| "continue", "go" | carry on | Read the saved state, say what you are resuming, do it |
| "status", "?" | where are we, and do you need me? | Four lines from the files: done, in progress, waiting on you, not started |
| "why did you skip that?" | I expected it done | From the list and the questions: it waits on an answer, on another job, a limit was reached, or the guard refused |
| "I'm heading out" with an empty list | keep going | Say there is nothing on the list and ask what to work on; do not start a run with nothing to do |
| any of these in another language | the same | Match by meaning, answer in their language, keep ids and code as they are |

Titles: the ticket key if there is one, then the outcome in the person's own words, about eight words at most. The person never names a title or a care level.

## When something will not open

One message, no internal words, and always say that nothing was started:

- No connection: "I can't open that Jira link from here: there is no Jira connection in this session. Paste the ticket text, or connect Jira and send the link again. I haven't started anything."
- Signed out or private: "I get a sign-in page, so I can't see it."
- Not found: "That link says the page doesn't exist. Is the key right?"
- No permission: "Jira says I'm not allowed to read PAY-88."

## One job as a trial

"Try onbelay on this one task: <task>. Don't start anything else."

1. No config yet: load the `setup` skill and follow it, with its one confirmation.
2. Take in that one job. Add nothing else; anything you notice goes in as `--suggested`.
3. Build it on its own branch. Do not arm unless the person says they are leaving.
4. End with the summary: what changed, the branch, the commit, what you found and did not start, and that nothing is merged.

## Draft PRs

Offer them at the end of a summary, once, and only when both are true: `git remote` lists a remote, and `gh auth status` exits 0. Without both, say the branches are ready for review locally and stop there.

On a yes, for each finished branch:

1. `git push -u origin BRANCH`. Never a protected branch; the guard and the pre-push hook refuse those.
2. `gh pr create --draft --base BASE --head BRANCH --title "..." --body-file FILE`, with `BASE` from `base_branch` in the config and the body from the kit's `templates/pr-body.md`.
3. Keep the `Tier:` line and the `HEAD:` line in the body: CI reads them. Add the plain meaning once for reviewers who never installed onbelay: `Tier: DEEP (careful change: touches payments)`.

A draft PR is not a merge. Never mark it ready, never merge it, never push to the base branch. A builder you dispatched still stops at READY-TO-PUSH; the agent that talks to the person does the push, after the yes.

## More words

Beyond the table in `SKILL.md`:

| Internal word | Say to the person |
|---|---|
| floor | the least care this part of the code needs |
| park, parked | set aside |
| default (on a question) | what I'll assume until you say otherwise |
| lane | its own branch, a separate working copy |
| brief (the saved one) | summary |
| arm, disarm | I'll keep working on my own / I've stopped |
| continues | steps |
| stalled | I stopped because I was no longer getting anywhere |
| gate | check |
| guard, deny | safety stop: I did not run ... |
| env unknown | I could not tell whether that database is a test one, so I treated it as production |
| Doc-Impact, accepted residual | docs: no change needed, because ... / known gap, tracked as ... |
| STATE.md | my notes |
| attestation, rulings, dispatch, lead, builder | never shown: agent-to-agent only |
