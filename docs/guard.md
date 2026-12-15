# The guard

`scripts/protect.py` reads a command before an agent runs it and answers allow, ask or deny. It is a seatbelt against accidents, not a sandbox against a hostile agent: it reads text, and text can always be built in a way it does not follow. The boundary is a credential that cannot write to production.

## When it runs

- Claude Code calls it before every `Bash` and `Monitor` command and every MCP tool call (`hooks/claude/hooks.json`).
- It only acts in a project that has `onbelay.config.json`. Without one it prints nothing and allows everything, and so does the away loop's Stop hook.
- A config that exists but does not load or does not match the schema refuses every shell and MCP call, and the refusal quotes the error. Fix the file with the editor, then run `validate.py config`.
- A command over 64 KiB is not judged: it asks (and is denied in away mode).

## What it follows

A command is judged only when a pack trigger appears in it, also once quotes and backslashes are removed, or when it uses `$` or backticks. It then follows:

- wrappers: `sudo`, `env`, `nohup`, `timeout`, `nice`, `watch`, `xargs`, `npx` and friends, `find -exec`, `ssh` (a local host over ssh counts as unknown). Arguments that `xargs` or `find` fill in (`{}`, input lines) count as unknown, and `xargs` naming only a program (`... | xargs git`) is judged as code it cannot read;
- text that becomes commands: `sh -c`, `bash -c`, `eval`, here-strings and heredocs fed to a shell, `$(...)` and backticks (also inside an unquoted heredoc), `bash <(...)`, and inline code in `python -c`, `node -e`, `perl -e`, `ruby -e`, `php -r`. Code it cannot follow is refused only when a guarded program name stands in it as a word;
- variables set earlier on the same line, `export`, `for` and `read` loop variables, and a program name built from them;
- program names in any letter case and by path (`GIT`, `/usr/bin/psql`);
- git global options (`-c`, `-C`, `--git-dir`, `GIT_DIR`), inline, same-line and repository aliases, `GIT_CONFIG_*` variables, and refspecs that reach a protected branch (`+main`, `:main`, `HEAD:main`, `refs/*:refs/*`). After `-C dir` the current branch is read in that directory; after `--git-dir` or `GIT_DIR` it is unknown;
- `gh` and `glab` with flags anywhere, their `api` calls by method and endpoint, and HTTP clients sent to a merge endpoint;
- database targets from URLs (including `?host=`, `?hostaddr=` and `?service=`), conninfo strings, `-h` (also inside `-Xh`), `PGHOST`, `PGHOSTADDR`, `PGDATABASE`, `PGSERVICE` and the service files. A target counts as local only when it provably is: `localhost`, `127.0.0.1`, `::1`, a socket path, or no host and no service;
- SQL by statement: a read is `select`, `show`, `explain`, `table`, `values` or `with` with no writing keyword, no `into` and no known side-effect function. `\i`, `\copy ... from`, `\!`, `-f` and stdin count as writes;
- `curl` by method and data flags (also in short-flag clusters), so a data upload is never mistaken for a read.

Each case is a row in `scripts/tests/cases/must-block.tsv` or `must-allow.tsv`, and `make check` runs every row.

## What it does not follow

- The contents of script files (`bash deploy.sh`, `source env.sh`), aliases and functions from shell start-up files, and repo-level git config other than aliases.
- Output piped into a shell (`curl ... | sh`, `... | base64 -d | sh`) unless a trigger appears in the line itself.
- A `select` that calls a function with side effects outside the known list.
- Programs that read their own configuration, such as a migration tool that takes its database from a file.
- Printing secrets in ways other than `printenv NAME`, `echo $NAME` or an environment dump filtered by name: a bare `env` or `printenv`, a dump sorted before the filter, and `cat .env` are not judged.

Report a command that should be refused and is not through the process in `SECURITY.md`.
