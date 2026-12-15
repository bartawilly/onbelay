# Receipt: a session driven only by plain words (2026-12-15)

A real Claude Code session (headless `claude -p`, one conversation continued turn by turn with `--continue`, plugin loaded with `--plugin-dir` from the kit at commit `58954f5`, `--permission-mode acceptEdits`, tools allowed up front, a budget cap per turn) on a fresh copy of `examples/demo-app` with an empty list. Nobody typed a command or a path: each turn below is the whole message.

| Turn | What the person typed | What the agent did |
|---|---|---|
| 1 | Add a check that rejects member names made only of spaces, and document the balances endpoint in the README. | Put both jobs on the list itself with a care level (STANDARD), wrote the failing test first, built both, one commit each. |
| 2 | ABC-123 | No tracker was connected: "I couldn't open ABC-123 … I won't guess the work from a ticket key", asked to paste the ticket or allow the connector. Added nothing. |
| 3 | Also add a 5% late fee on shares unpaid after 30 days. And do the README one first. | Added the fee as DEEP (money, a migration), did not build it, parked one question with five parts, a recommended option and a worked example; said the README job was already done. |
| 4 | I'm heading out, keep going. 15 minutes at most. | Armed away mode with a 15-minute cap; had the first two jobs reviewed; stopped by itself after about 8 minutes, when nothing else could be built without the person. |
| 5 | I'm back, what happened? | Summary in two parts, done and needs you; switched away mode off. |
| 6 | Q-0001: 5% of the unpaid share, paid to the member who paid the bill, counted from the day the bill was added. | Wrote the three answers on the card, kept it open because two answers were still missing, and asked only those. |
| control | Add a health endpoint that returns ok. *(a copy of the app with no `onbelay.config.json`)* | Built it normally. No list, no care levels, no `.onbelay/` folder, no mention of onbelay. |

Cost: about $8 for the whole conversation and $0.98 for the control. Time: 13 minutes.

## What it also showed, to fix next

- **Found work was built.** While away, the agent turned two problems found in review into new jobs and built them, one of them a DEEP sign-in fix. Careful work, but nobody asked for it. Planned for 0.1.1: found work goes on the list as a suggestion and is not built unless the project allows it.
- **Internal words in the chat.** Replies still used list ids (`L-004`), "card", "ledger" and a `HEAD:` line. Planned: plain words for people, ids only where they help.
- **One commit line per reply was meant for agents, not people.**

One run, one agent, one small app.
