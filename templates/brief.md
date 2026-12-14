# Brief: L-NNN TITLE

Saved at `.onbelay/briefs/L-NNN.md` so it can be sent again after a crash or a pause.

## 1. Item

- Ledger: L-NNN
- Request, quoted in full:

> TEXT

- Done means: OUTCOME A PERSON COULD CHECK

## 2. Load first

`grounding`, then: SKILLS

Paths, for agents that read skills as files: `PATH/skills/grounding/SKILL.md`, ...

## 3. Read

- PATH#HEADING
- PATH (lines or symbol)

## 4. Scope

- In: WHAT
- Out: WHAT
- Chosen not to build: CASE -> left to MECHANISM

## 5. Tier and base

- Tier: LIGHT | UI | STANDARD | DEEP (floor from `tier.py floor`: TIER)
- Model: CLASS EFFORT (from `tier.py model TIER`)
- Lane: NAME, branch `lane/NAME`
- Base SHA: SHA (the work starts here; confirm with `git rev-parse HEAD`)

## 6. Gates

| Command | Must |
|---|---|
| COMMAND | exit 0 |

## 7. Report

- Commit, then hold at READY-TO-PUSH. Do not push, open a PR or merge.
- Detail in the lane's `READY.md`.
- Report of 1 KB or less; line 1 is `HEAD: <sha>` pasted from `git rev-parse HEAD`.
- End with `LESSON: <one line>` or `LESSON: none`.
- Rulings arrive in the lane's `RULINGS.md`; ack each one there.
