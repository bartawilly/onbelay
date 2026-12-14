# Roadmap

Version 0.1.0 is deliberately small: one person or one lead with a few lanes, full support on Claude Code, skills plus git and CI gates elsewhere. This page lists what was left out on purpose and what is still unproven. Nothing here has a date. An item moves into a release when it has tests and, where it claims something about an agent, a dated receipt in [`docs/receipts/`](receipts/).

## Receipts still owed

These are not features. They are claims the kit cannot make yet because nobody has run them.

| Claim | State today | What would close it |
|---|---|---|
| The away loop on a large, real codebase | one run of one agent on the demo app ([receipt](receipts/2026-12-15-away-session.md)) | more sessions, on other projects, with their briefs |
| Cursor, Gemini CLI, OpenCode, GitHub Copilot | `untested` in [`capabilities.json`](../capabilities.json) | the install commands and a skill being picked up, with output |
| Installs from the GitHub URL | rehearsed from a local path only ([receipt](receipts/2026-12-15-install.md)) | the same commands against the published repository |
| Python 3.8 | parse-checked on the build machine; CI is set to run it | a green CI run on 3.8 |
| Windows | not tried; the docs say WSL | a run of `make check` under WSL |

If you can run one of these, the [feature form](https://github.com/bartawilly/onbelay/issues/new/choose) has a field for the commands and their output.

## Cut from 0.1.0, for a later version

Each of these was left out for a reason, given in the right-hand column.

| Item | What it would add | Why it waited |
|---|---|---|
| Fleet level | several leads working at once, with a shared board and a rule for who owns which lane | 0.1.0 covers one lead with lanes; coordination between leads needs real use first |
| Delegated merge | a person may hand the merge of low-risk tiers to a lead, under stated conditions | it can only be tested against a live repository with branch protection; until then a human merges, always |
| Mention-triggered bot workflow | a review bot that starts work when it is named in a PR comment | it writes to branches, so it needs the delegated-merge rules and a live repository |
| Release pipeline | cutting a release, release notes and environment promotion as a skill with gates | depends on a project's deploy setup; no shape fits every stack yet |
| Stack presets | ready-made tier globs, doc maps and guard packs for common stacks | the `setup` skill detects and asks instead; presets need more than one real project per stack |
| Hook wrappers for other agents | the guard, the stop loop and the session brief on agents other than Claude Code | each agent's hook interface has to be tested on that agent, with a receipt |
| The guard as a PATH shim | the guard in front of commands for agents with no hook interface | a shim changes how every command resolves; it needs its own threat model and tests |
| More provider packs | cloud CLIs, other payment providers, hosting and DNS tools | a pack is only as good as its must-block and must-allow cases; contributions welcome, see [CONTRIBUTING.md](../CONTRIBUTING.md#add-or-change-a-provider-pack) |
| Headless runner | one command that starts an away session with caps, outside an interactive agent | the first real session was started by hand; the runner should be shaped by a few more |
| `bench/` | the same tasks with and without the kit, with numbers | honest numbers need many runs and a fixed task set; until then the README says "no benchmark" |
| npm CLI | `npx onbelay ...` for setup and checks | the kit is Python standard library with nothing to install; a second runtime has to earn its place |
| LLM doc judge | a model reads a diff and says whether the mapped doc really describes it | the current check is deterministic (path maps and a `Doc-Impact:` line); a judge adds cost and a network call |

## Not planned

- **A sandbox.** The guard reads command text and refuses what its packs recognise. Isolation belongs to the credential and the runtime, not to this kit.
- **A dashboard or any UI.** State is plain files under `.onbelay/` so any agent, editor or script can read it.
- **Vendored skills.** Method skills such as TDD or design stay with their authors and are listed in [`companions.json`](../companions.json).

## How to influence this

Open a thread in [Discussions](https://github.com/bartawilly/onbelay/discussions) with the case you hit. A concrete failure, with output, moves an item faster than a vote.
