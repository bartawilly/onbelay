# Getting started

From nothing to a first unattended run, then what you say day to day. You talk to the agent in your own words; it runs onbelay's scripts. Each step below gives what you say first, then what the agent runs for you, so you can check its work or do a step by hand.

How this page was checked: every script command on it was run before it was written down, against the kit's demo app or a fresh empty project, and the lines quoted from scripts are what they printed. The slash commands are the verbs in [`skills/autonomy/SKILL.md`](../skills/autonomy/SKILL.md). The plain-language phrases are picked up from that skill's text, which the agent is asked to follow. One session driven only by plain words is on record ([receipt](receipts/2026-12-15-plain-words-session.md)); it ran before the 0.1.1 wording (found work listed and not built, plain words in replies, one job as a trial, draft pull requests), which no recorded session has exercised yet. If your agent misses a phrase, the slash command next to it is the sure route on Claude Code.

Three things to know first:

- **Nothing is active until you run setup in a project.** Installing the plugin changes no repository.
- **Your work list is local.** The list, the questions and the summary live in `.onbelay/` and are ignored by git. The gate scripts make no network calls.
- **Your agent's own permission prompts still apply.** onbelay does not change them. See [Leaving without permission prompts](#leaving-without-permission-prompts).

## 1. Install

Needs Python 3.8 or newer and git.

```
# Claude Code, inside a session: skills, agents and hooks
/plugin marketplace add bartawilly/onbelay
/plugin install onbelay@onbelay
```

Codex CLI, other agents and the skills-only route are in the [install guide](install.md). Only Claude Code gets the hooks (the guard, the loop that keeps a session going, the note at session start); elsewhere you get the skills plus the git and CI gates.

## 2. Set up one project

Open your agent in the project and say:

```
Set up onbelay in this project.
```

On Claude Code, `/onbelay:setup` does the same. The agent reads the project, shows what it would set up in plain words, and asks once: "OK, or what should change?". A short "OK" works.

| It shows you | It writes |
|---|---|
| Your test, lint, typecheck and build commands | `commands` in the config |
| Your main branch and the branches only you push to | `base_branch` and `protected_branches` |
| The folders that always get the most careful review (money, sign-in, data, migrations) | `tiers.floor`: changes there are `DEEP` |
| Which database hosts are staging and which are production | `protect.hosts`; a host it does not know is treated as production |
| Git hooks and a CI workflow, offered and never forced | pre-commit and pre-push gates; `.github/workflows/onbelay-gates.yml` |

What appears in the project:

- `onbelay.config.json`: the settings above. Edit it by hand any time.
- a short marked block in `AGENTS.md` (text outside the markers is not touched), and an `@AGENTS.md` import in `CLAUDE.md`.
- `.onbelay/`: the gate scripts in `bin/`, an empty `ledger.md` (the list), a memory index, and a `.gitignore` for local state.

The agent checks its own work and shows you the result of:

```
python3 .onbelay/bin/validate.py config
python3 .onbelay/bin/session-start.py --text
```

The first prints `validate config: PASS` and the path. The second prints what a new session is told first: the next job and any open questions.

## 3. Give it work

Say what you want built. One sentence is enough, and so is a list:

```
Add login with email and password.
```

```
Integrate Stripe checkout for the Pro plan.
```

```
Here are 6 Jira tickets: <links, keys or pasted text>. Work through them.
```

You can also send the thing itself instead of describing it, in any language:

| You send | What happens |
|---|---|
| a screenshot or a pasted error with "fix this" | The agent says in one line what it sees, then treats it as a job |
| a ticket link or a key such as `ABC-123` | It opens the ticket if it can. If it cannot, it says so in one line, asks you to paste the text or connect the tracker, and starts nothing |
| a link with no words (a pull request, a doc) | One short question: what do you want done with it? An issue that reads as a task is just started |
| a board or a filter with many tickets | Above about ten, it proposes a first batch and waits for your yes |

More on tickets: [Start from your tracker](#start-from-your-tracker).

What the agent does with it:

1. It splits the work into jobs that can each be built and checked alone. A single task stays a single job.
2. It decides how careful to be with each job: a quick fix, an on-screen change, a normal change, or a careful change for money, sign-in and stored data. The kit calls these tiers (`LIGHT`, `UI`, `STANDARD`, `DEEP`). The level comes from the files the job will touch and the `tiers.floor` globs in your config. When the change becomes a PR, the paths it really touched set the minimum, and the CI check fails a PR that claims less.
3. It adds the jobs to the list, in the order to work them. A job that needs another one waits for it.
4. It sets a question aside, instead of guessing, when a job is too vague to build.
5. It says the list back in a few plain lines, then starts the first job.

A say-back looks like this (an illustration, not a recording):

> Three jobs:
> 1. Add the users table. Careful work: it stores sign-in data.
> 2. Sign in with email and password. Careful work: it is sign-in. Waits for job 1.
> 3. The sign-in form. An on-screen change. Waits for job 2.
>
> One question set aside: how long must a password be? I'll build on 8 characters until you say otherwise.

Read it before you leave. If it split the work in a way you do not want, say so: "merge the last two", "do the form first", "drop the docs one".

What it ran, for the login example:

```
python3 .onbelay/bin/tier.py floor --files-from FILE
python3 .onbelay/bin/ledger.py add "Add the users table" --tier DEEP
python3 .onbelay/bin/ledger.py add "Sign in with email and password" --tier DEEP --deps L-001
python3 .onbelay/bin/ledger.py add "Sign-in form" --tier UI --deps L-002
python3 .onbelay/bin/ledger.py card new --blocks L-002 --kind scope --title "Minimum password length?" --default A
python3 .onbelay/bin/ledger.py list
```

- `FILE` lists the paths a job is expected to touch, one per line; `tier.py floor` prints the lowest tier those paths allow.
- Each `add` prints the new id (`L-001`, `L-002`, ...). **Order is priority:** jobs are taken top to bottom.
- `--deps` takes ids that already exist. A job is not started until the jobs it depends on are built.
- A title cannot contain ` | `.
- `card new` prints the path of the new question file. With a default (here option A, which the agent wrote in the file) the job is built on the agent's best guess and only its merge waits for your answer; the list shows it as `held`. Without a default the job waits for your answer (`blocked`), and the agent moves to the next job that does not depend on it.

### Work the agent finds itself

While it works, the agent may notice other problems: a bug next to the one it is fixing, a gap a reviewer points out. It puts them on the list as suggestions and does not build them. They show in the summary under "Found, not started", and you start one by saying "do" and its title.

```
python3 .onbelay/bin/ledger.py add "Sign-in form accepts an empty password" --tier DEEP --suggested
python3 .onbelay/bin/ledger.py set L-006 --state ready
```

The first line is what the agent runs when it finds something; the second is what it runs after your yes. Until then the loop never hands the suggestion out. To let unattended runs build what they find, set `"away": {"build_found_work": true}` in `onbelay.config.json`. Listing instead of building is skill text plus this state on the list: an agent that ignores the skill could still add found work as ordinary work, so read the summary.

### Try it on one job first

To see onbelay work before you hand it a backlog, say:

```
Try onbelay on this one task: <task>. Don't start anything else.
```

The agent sets onbelay up if the project has no config yet (with the one confirmation from step 2), adds that one job, builds it on its own branch and ends with the summary. Anything else it notices is listed, not built. It does not keep working alone unless you say you are leaving.

## 4. Walk away

Say:

```
I'm heading out, keep going.
```

On Claude Code, `/onbelay:autonomy away` does the same. The agent tells you the limits before it goes, in the line the script prints:

```
Working alone for up to 2 hours or 25 steps, whichever comes first. Say 'I'm back' or 'stop' any time.
```

It also says what it will not do: merge, touch production, or build work it finds on the way. Then it starts the first job. On Claude Code a Stop hook refuses to let the session end while work remains. The run ends when one of these is true:

- nothing is left that it can build without you;
- a limit is reached;
- two attempts to stop in a row changed neither the list nor the open questions (it is stuck).

**Limits.** Away up to 2 hours unless you say otherwise: the defaults are 120 minutes and 25 steps, and the `away` section of `onbelay.config.json` changes them. For one run, say it ("keep going, an hour at most"), and the agent runs:

```
python3 .onbelay/bin/keep-going.py arm --max-minutes 60
```

For a money limit, set `away.spend_cmd` to a command that prints the amount spent so far as the first thing on its output, and `away.max_spend` to the limit, before you start.

**Checking in.** "How's it going?" gets a short answer (done, in progress, waiting on you, not started) and the work carries on. Only "stop" or "I'm back", in any wording, ends the run.

If you stay at the keyboard, say "work through these" instead: the agent takes the jobs in the same order without starting an unattended run, so it can stop when you ask.

On agents without hooks, nothing forces the loop: the agent follows the same skill text over the same files, and is told to print the summary before it stops.

### Leaving without permission prompts

An unattended run waits for you whenever the agent stops to ask whether it may run a command.

- **Interactive Claude Code sessions start in auto mode** (version 2.1.283 or newer), where a classifier reviews each action instead of asking you. There, "I'm heading out" needs nothing more.
- **Auto mode can still pause.** After 3 blocked actions in a row, or 20 in total, it goes back to asking and waits for a person. Whether a refusal from onbelay's guard counts toward those numbers is not documented, and nobody has tested it here.
- **Headless or scripted runs** pass the mode on the command line:

  ```
  claude -p "Run /onbelay:autonomy away and work the ledger until it is done." --permission-mode auto --max-budget-usd 15
  ```

  The prompt is the one the recorded session used; `--max-budget-usd` is Claude Code's own spend cap for headless runs.

- **The guard is a seatbelt, not a sandbox.** Use a repository you can reset and a credential that cannot write to production.

The two recorded sessions did not run this way. They ran headless with `--permission-mode acceptEdits` and the tools allowed up front (`--allowedTools "Bash Read Edit Write Glob Grep Skill"`), which lets the agent run any shell command, judged only by the guard ([receipt](receipts/2026-12-15-away-session.md)). No away run under auto mode is on record yet.

## 5. Come back

Say:

```
I'm back, what happened?
```

On Claude Code, `/onbelay:autonomy back` does the same. The agent ends the run and gives you the summary, in four parts:

- **Done**: each finished job, what changed, its branch and its commit.
- **Needs you**: the questions waiting for your answer, and what each one holds up.
- **Found, not started**: problems the agent noticed and did not build. Say "do" and the title to start one.
- **Not started**: what is left, and why.

It runs:

```
python3 .onbelay/bin/keep-going.py disarm
python3 .onbelay/bin/keep-going.py brief
```

The script prints the skeleton below, and the agent adds what changed for a user and the test and review results in its own words. The lines are in the script's own format, from a scratch copy of the demo app, trimmed to one job per part; `<commit>` stands for the first seven characters of a commit id, and the last line has the form a run prints when it ends on its own (the 41 minutes are an example):

```
# While you were away

## Done

- Reject blank member names when creating a group: branch blank-names, commit <commit> (L-004)

## Needs you

- Late fee: percent or flat? (Q-0001). Holds up: Charge a late fee on shares unpaid after 30 days (L-002).

## Found, not started

Say "do <title>" to start one.
- Sign-in form accepts an empty password (L-006)

## Not started

- Charge a late fee on shares unpaid after 30 days: waiting on your answer (L-002, Q-0001)
- List late fees on the balances page: waits for Charge a late fee on shares unpaid after 30 days (L-003)

Stopped after 41 minutes: nothing left I can build without you.
```

A run that ended on its own has already saved this as `.onbelay/AWAY-BRIEF.md`. Its last line gives the reason it stopped.

**Answer a question.** Answer in the chat, in your own words: "eight characters is fine", "both", "go with option B". With several questions open, the agent says which one it took your answer for. Each question has an example, the options and a recommendation, and is a file in `.onbelay/questions/open/` if you would rather read it there. The agent writes your words under `## Answer` in the file, then closes it:

```
python3 .onbelay/bin/ledger.py card close Q-0001
```

Closing frees the job that waited. Closing does not read the answer, which is why the agent writes it down first.

**Draft pull requests.** If the repository has a remote and the GitHub CLI (`gh`) is signed in, the agent offers draft pull requests for the finished branches at the end of the summary. It pushes those branches and opens the drafts only after you say yes. A draft is not a merge, and nothing goes to a protected branch. Without a remote or without `gh`, the branches stay local and the agent says they are ready for your review.

**Merge.** Review the branches and merge them yourself. Agents do not merge.

## Everyday use

| Say | Or type (Claude Code) | What happens |
|---|---|---|
| "Add login with email and password", "fix this" with a screenshot or a pasted error, a ticket link or key | - | The agent adds the work to the list, says the list back and starts |
| "Try onbelay on this one task: ... Don't start anything else." | - | One job, built on its own branch; nothing else is started |
| "I'm heading out, keep going" | `/onbelay:autonomy away` | An unattended run starts, for up to 2 hours unless you name a limit |
| "How's it going?", "status", "?" | `/onbelay:autonomy status` | A short answer read from the list, the questions and `STATE.md`; the run carries on |
| "I'm back, what happened?" | `/onbelay:autonomy back` | The run ends and you get the summary |
| "Also do X", "do Y first", "drop that one" | - | The list changes; the rest carries on |
| "Do" and the title of something it found | - | The suggestion becomes a job and takes its turn |
| "Both", "go with option B" | - | Your answer is written on the question and the job it held up is freed |
| "Stop", "that's enough for today" | `/onbelay:autonomy pause` | The run ends at once; the agent writes down where it is, and tells you what is done and what is half done |
| "Continue", "pick up where we left off" | `/onbelay:autonomy resume` | A later session reads those files and carries on |
| "Set up onbelay again" (after upgrading the kit) | `/onbelay:setup` | The scripts and the `AGENTS.md` block are refreshed |
| "Remove onbelay from this project" | - | See [Remove](install.md#remove) |

The slash commands belong to Claude Code. On another agent, the phrases are the way in; no hook runs there, so the loop is the agent following the skill.

### Change the plan mid-run

Tell the agent: "also add rate limiting", "do the form first", "drop the docs one". New work is added to the list and the agent says where it now sits. To move or drop a job the agent edits `.onbelay/ledger.md`, because no command does either: one line per job, worked top to bottom. Moving a line changes its turn; deleting a line drops the job, its id has to come out of any other line's `deps`, and a question it had is closed. Then it runs `python3 .onbelay/bin/ledger.py check`, which fails on a dependency that no longer exists. If a dropped job was already built or half built, the agent keeps its branch and asks whether to delete it.

"Stop" ends the run at once: the agent does not finish the job first. It writes where it is to `.onbelay/STATE.md` and tells you what is done and what is half done.

### What the agent runs for you

You do not need these. They are here so you can see what happens, or do a step by hand. Run from the project root.

| Step | Command |
|---|---|
| Decide how careful a job is, from the paths it will touch | `python3 .onbelay/bin/tier.py floor --files-from FILE` |
| Add a job | `python3 .onbelay/bin/ledger.py add "TITLE" --tier TIER [--deps L-001,L-002]` |
| Add something it found, as a suggestion | `python3 .onbelay/bin/ledger.py add "TITLE" --tier TIER --suggested` |
| Turn a suggestion into a job, after your yes | `python3 .onbelay/bin/ledger.py set L-006 --state ready` |
| See the list | `python3 .onbelay/bin/ledger.py list` |
| See the next job | `python3 .onbelay/bin/ledger.py next` |
| Set a question aside on a job | `python3 .onbelay/bin/ledger.py card new --blocks L-001 --kind scope --title "QUESTION"` |
| Close an answered question | `python3 .onbelay/bin/ledger.py card close Q-0001` |
| Start an unattended run | `python3 .onbelay/bin/keep-going.py arm [--max-continues N] [--max-minutes M]` |
| End it | `python3 .onbelay/bin/keep-going.py disarm` |
| Print the summary | `python3 .onbelay/bin/keep-going.py brief` |
| Check the list | `python3 .onbelay/bin/ledger.py check` |
| Check the config | `python3 .onbelay/bin/validate.py config` |
| Remove onbelay from the project | see [Remove](install.md#remove) |

In the scripts, the list is the ledger, a job is an item, a question is a card and the care level is a tier, written in capitals. A question's `--kind` is `business`, `money`, `scope` or `permission`; `guard` is the kind the guard raises during an unattended run.

## Start from your tracker

Jira, ClickUp, Linear, GitHub Issues: onbelay has no sync with any of them and never writes to them on its own. The agent reads your tickets and puts them on its list, and you ask it to report back at the end.

**1. Let the agent see the tickets.** Connect your tracker's connector to the agent, or paste the tickets into the chat. A bare link or a key such as `ABC-123` is enough when the agent can open it. When it cannot, it tells you in one line, asks you to paste the ticket or connect the tracker, and starts nothing; it does not guess what a ticket says from its URL. It does not repeat secrets or personal data from a ticket into the chat, a title or a commit. None of the shipped guard packs covers a tracker, so the guard does not judge those calls: your tracker permissions are the boundary.

**2. Say what to take.** For example:

```
Take my open tickets on the Payments board, at most 10, smallest first.
Show me the list before you start. If a ticket is vague, ask me instead of guessing.
```

Or just: "ABC-123 and ABC-131, work through them."

The agent adds one job per ticket:

- The ticket key starts the title, so the summary and the branch can be traced back to it.
- How careful it is comes from the files the ticket will touch and `tiers.floor` in your config. When it is unsure between two levels, it takes the higher.
- A ticket that needs another one first goes after it and depends on it.
- A vague ticket is added with a question. It waits for your answer; the rest goes ahead.
- For a board, list or filter with more than about ten tickets, it proposes a first batch of the smallest ones that depend on nothing and waits for a yes.

Read the list before you leave.

**3. Walk away.** "Looks right. I'm heading out, keep going." As in step 4 above.

**4. Report back to the tracker.** When you are back, say:

```
Comment on each finished ticket with its branch and commit id.
For each open question, comment on its ticket with the question.
Change no ticket status and close nothing.
```

The agent reads `.onbelay/AWAY-BRIEF.md` and the list to find them. The tracker changes only when you ask like this. Moving tickets to done is yours, after the merge.

**For a first run:**

- 5 to 10 small, clearly written tickets.
- A repository that is not critical, with a test command that works.
- A short limit, such as 60 minutes.
- Expect to pay for it. The one recorded session cost $13.21 of a $15 cap for six items in 19 minutes on a small demo app ([receipt](receipts/2026-12-15-away-session.md)); the plain-words session cost about $8 for a 13-minute conversation ([receipt](receipts/2026-12-15-plain-words-session.md)). Your cost will differ with the model, the codebase and the tickets.

## Try it on the demo app first

The kit ships a small bill-splitting app with a config and a seeded list, so you can watch a run without touching your own code:

```
git clone https://github.com/bartawilly/onbelay
cp -R onbelay/examples/demo-app onbelay-demo
cd onbelay-demo
git init -b main
```

Open your agent there and say "set up onbelay in this project" (`/onbelay:setup`). Commit the result (`git add -A && git commit -m "demo app"`), then say "I'm heading out, keep going" (`/onbelay:autonomy away`). The recorded session ran on a fresh copy of this app, started with the slash command.

To see the gates alone, with no agent and no cost, run `make prove` in the kit: it feeds scripted calls to the real gate scripts in a temp folder.

## If something is off

| You see | Do |
|---|---|
| The agent starts building without saying a list back | Say "put that on the onbelay list first and show me the list", or load the skill by name: "use the onbelay autonomy skill". |
| "I'm heading out" did not start a run | Type `/onbelay:autonomy away` on Claude Code, or say "use the onbelay autonomy skill: away". |
| The agent sits on a permission prompt | Answer it. Auto mode went back to asking after repeated blocks: see [Leaving without permission prompts](#leaving-without-permission-prompts). |
| The agent built something you did not ask for | Say "only what I asked for". Found work belongs under "Found, not started"; check that `away.build_found_work` is not set in the config. |
| The replies are full of ids and internal words | Say "plain words, please". The skills ask for plain words; an agent can still slip. |
| `no onbelay.config.json in this folder or above; run setup first` | Run setup in this project (step 2). |
| Every shell command is refused, quoting a config error | The config exists but is broken. Fix it in an editor, then `python3 .onbelay/bin/validate.py config`. |
| `tier must be one of LIGHT, UI, STANDARD, DEEP` | Tiers are written in capitals. |
| `unknown dep L-00N` | The job it depends on is not on the list: add that one first, or take the id out of `deps`. |
| The guard refused a command you wanted | Read [what the guard follows](guard.md). In an unattended run a refusal that would have asked you becomes a question for you. |
| The run stopped early | Open `.onbelay/AWAY-BRIEF.md`: its last line gives the reason. |
