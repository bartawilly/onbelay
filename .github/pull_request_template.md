## Summary

<!-- What changes for someone who uses the kit, in two or three lines. Link the issue if there is one. -->

Tier: STANDARD
<!-- LIGHT: docs, copy. STANDARD: scripts, tests, skills. DEEP: scripts/protect.py, scripts/packs/, scripts/keep-going.py. -->

## Receipts

HEAD: <!-- paste the output of: git rev-parse HEAD -->

| Command | Exit | Summary line |
|---|---|---|
| `make check` |  |  |

<!-- For a fix: the failing line before the change, then the passing line after it. -->

## Docs

Doc-Impact: none - <!-- reason; or delete this line and list the docs you changed -->

## Checklist

- [ ] `make check` passes and its last lines are pasted above
- [ ] new behaviour has a test that failed first
- [ ] guard changes add rows to `scripts/tests/cases/must-block.tsv` and `must-allow.tsv`
- [ ] `make facts` passes (README numbers are generated, not typed)
- [ ] standard library only, no network call, Python 3.8 syntax
- [ ] no real keys, hosts, user names or local paths in files, fixtures or recordings
- [ ] `CHANGELOG.md` updated under Unreleased, if a user would notice

## Not handled

<!-- Cases you left out on purpose, and why. -->

A human merges this PR.
