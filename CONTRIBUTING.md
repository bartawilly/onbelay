# Contributing to onbelay

Thanks for looking. The kit is small on purpose, so the most useful contributions are receipts from agents nobody has tested, guard gaps with a reproducing case, and fixes. Questions go to [Discussions](https://github.com/bartawilly/onbelay/discussions); security reports follow [SECURITY.md](SECURITY.md).

## Set up

You need Python 3.8 or newer, git and make. There is nothing to install.

```
git clone https://github.com/bartawilly/onbelay
cd onbelay
make check
```

`make check` is the gate, and the kit's CI runs the same command. It runs all five targets below, `make facts` included. On a pull request, CI also measures the change against the caps in the base branch's `kit.json`, so a PR that raises a cap fails that step until the cap change has landed on its own:

| Target | Runs |
|---|---|
| `make test` | unit tests for the scripts, the setup script and the demo app |
| `make validate` | `scripts/validate.py kit`: names, versions, frontmatter, JSON, packs, hooks |
| `make budget` | `scripts/budget-check.py`: the caps in `kit.json` |
| `make prove` | the scripted scenarios in `examples/prove/run.py` |
| `make facts` | the README's generated tables equal the tree |

Run one test module with `python3 -B -m unittest discover -s scripts/tests -p 'test_protect.py'`.

## Ground rules

- **Standard library only.** No dependencies, no network calls in the gate scripts, Python 3.8 syntax.
- **Tests first.** A fix starts with a test that fails without it. Paste the failing line and the passing line in the PR.
- **Stay inside the caps.** `kit.json` caps the number of skills, agents and scripts, and the bytes loaded into every session. A change that needs a cap raised is a discussion first, not a PR.
- **No claim without a receipt.** A row in `capabilities.json` moves from `untested` only with a dated file in `docs/receipts/` that shows the commands and their output.
- **Numbers are generated.** Do not type counts or sizes into the README. Edit the tree or the data file, then run `python3 scripts/validate.py facts --write`.
- **ASCII, plain words.** Skills and docs are read by agents and by people in a hurry.
- **Nothing vendored.** Third-party skills and plugins are listed in `companions.json` with their licence and credit; their files are never copied in.

## Add or change a provider pack

A pack tells the guard which commands belong to a provider, how to work out the environment, and what counts as a read. Packs live in `scripts/packs/NAME.json`; `scripts/packs/process.json` is the shortest example.

1. Write the cases first. Add rows to `scripts/tests/cases/must-block.tsv` (`deny` or `ask`, a tab, the command) and `scripts/tests/cases/must-allow.tsv` (`allow`, a tab, the command). Use the placeholders from `scripts/tests/_support.py` (`{LK}`, `{TK}`, `{PU}` and so on) for keys and hosts; never write a real key or a real host.
2. Run `python3 -B -m unittest discover -s scripts/tests -p 'test_protect.py'` and watch the new rows fail.
3. Write the pack: `name`, `version`, `triggers`, `match` (`argv0`, `text`, `mcp`), `env` (`extract`, `vars`, `rules`), `read`, `secrets`, `deny`, `mcp_read`. Inside a pack an unknown environment is treated as production and an unknown verb as a write, so list reads explicitly.
4. Include everyday commands that must still pass. A guard that blocks `grep` gets switched off.
5. Add the pack's name to the default list in `scripts/_lib.py` only if every project should load it. Otherwise document it: projects load their own packs through `protect.extra_packs` in `onbelay.config.json`.
6. `make check`.

## Add or change a skill or an agent

- A skill is `skills/NAME/SKILL.md` with `name` (equal to the folder) and a `description` that says what it does and keeps a "Use when" clause. Descriptions are always loaded, so every character counts against the budget.
- An agent is `agents/NAME.md` with `name`, `description`, `model`, `effort` and, for restricted agents, `tools`.
- Say why, not only what. One reason per rule is enough.
- No model ids in skills; tiers map to model classes in the config.
- Run `make validate budget`, then `python3 scripts/validate.py facts --write` so the README's sizes follow.

## Brand assets and recordings

- The pictures are plain SVG with no build step, edited as text: `assets/logo-*.svg` (the wordmark is drawn in strokes, with no font), `assets/lifecycle.svg`, `assets/away-strip.svg` and the tier icons in `assets/icons/`. Each sits on its own solid card, so it reads on a light and a dark page.
- The cast is two figures, the same two as in the hero film (`assets/video/`), kept as a still in `assets/src/cast.svg`: the agent is a navy pebble under a helmet that is too big for it, on a rope; the human wears a blue hoodie. The agent is the user's agent; onbelay is the rope and the bolt ring. Reuse the figures as they are; do not add other characters or props.
- Colours mean one thing each: green is done and carries an amber receipt tag, blue is yours to answer, the rope is amber with blue flecks.
- Motion in an SVG is a few CSS keyframes and is switched off under `prefers-reduced-motion`. A picture must still make sense as a still.
- `assets/social-card.png` (1280x640) is drawn with the film's rig from `assets/video/boards/social-card.html`: rebuild it with `bash assets/video/render.sh card`. Keep the character and the slogan inside a centred 640x640 area, because chat apps crop the preview to a square. `assets/icon.png` is a screenshot of `assets/src/icon.html` (512x512, transparent background) from a headless Chromium at device scale factor 1.
- `assets/demo.gif` and `assets/install.gif` are recorded with [vhs](https://github.com/charmbracelet/vhs) and encoded with [gifski](https://gif.ski), from the kit root: `bash assets/tapes/render.sh demo` and `bash assets/tapes/render.sh install`. Without gifski, `vhs assets/tapes/demo.tape` alone still writes a GIF. The tapes source `assets/tapes/stage.sh`, which builds a throwaway copy under a fresh home, so no local path or user name reaches the screen. The inputs the demo feeds to the gates live in `assets/tapes/payloads/`, not in the tape.
- After recording, look at the frames before committing. Text inside an image is invisible to every scanner.
- `assets/hero.*` and `assets/video/` belong to the motion hero and have their own source and render script there.

## Commits and pull requests

- One logical change per commit. Subject in the imperative, about 72 characters or fewer, for example `protect: treat an unreadable key as an unknown environment`.
- No tool-generated co-author trailers.
- Branch from `main`; never push to it. A maintainer merges.
- The PR template asks for a `Tier:` line, receipts and a `Doc-Impact:` line. They are the same fields the kit asks of the projects that use it:
  - `Tier:` LIGHT for docs and copy, STANDARD for scripts and tests, DEEP for anything in `scripts/protect.py`, `scripts/packs/` or `scripts/keep-going.py`.
  - Receipts: the `HEAD:` line from `git rev-parse HEAD`, and the summary line of each command you ran.
  - `Doc-Impact:` name the docs you changed, or write `none - <reason>`.

### PR checklist

- [ ] `make check` passes, and its last lines are pasted in the PR
- [ ] new behaviour has a test that failed first
- [ ] README numbers regenerated (`make facts` passes)
- [ ] no new dependency, no network call, Python 3.8 syntax
- [ ] no real keys, hosts, user names or local paths in files, fixtures or recordings
- [ ] `CHANGELOG.md` has a line under Unreleased for anything a user would notice

## Reporting what you tested

If you ran onbelay on an agent or a platform the matrix calls `untested`, open an issue with the commands and their output. That is how a row earns a receipt.

By contributing you agree that your work is released under the [MIT licence](LICENSE), and you agree to follow the [code of conduct](CODE_OF_CONDUCT.md).
