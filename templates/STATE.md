# STATE
updated: 2026-01-12T15:00Z
head: main @ SHA

Replace this whole file at each pause; never append history. Session start reads it.

## Now

- What is in progress, one line per item, with its ledger id.

## Checks

Everything being waited on, with a time to look again. Tick a check when you act on it.

- [ ] 2026-01-12T15:00Z CI on PR 12 -> read failures, fix in one push

## Next

- The next items to take, in order, if `ledger.py next` is not enough.

## Agents

- NAME: lane `lane/NAME`, item L-NNN, brief `.onbelay/briefs/L-NNN.md`, state READY | building | stopped
