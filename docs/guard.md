# The guard

`scripts/protect.py` reads a command before an agent runs it and answers allow, ask or deny. It is a seatbelt against accidents, not a sandbox against a hostile agent: it reads text, and text can always be built in a way it does not follow. The boundary is a credential that cannot write to production.

## When it runs

- Claude Code calls it before every `Bash` and `Monitor` command and every MCP tool call (`hooks/claude/hooks.json`).
- It only acts in a project that has `onbelay.config.json`. Without one it prints nothing and allows everything, and so does the away loop's Stop hook.
- A config that exists but does not load or does not match the schema refuses every shell and MCP call, and the refusal quotes the error. Fix the file with the editor, then run `validate.py config`.
- A command over 64 KiB is not judged: it asks (and is denied in away mode).

## What it follows

A command is judged only when a pack trigger appears in it, also once quotes and backslashes are removed, or when it uses `$` or backticks. It then follows:

- wrappers, and only these: `sudo`, `doas`, `env` (also `env -S`), `command`, `builtin`, `exec`, `nohup`, `setsid`, `time`, `timeout`, `gtimeout`, `nice`, `ionice`, `stdbuf`, `caffeinate`, `chronic`, `unbuffer`, `watch`, `xargs`, `find -exec`/`-execdir`/`-ok`, `npx`, `pnpx`, `bunx`, `npm|pnpm|yarn|bun exec`, and `ssh` (a local host over ssh counts as unknown). Arguments that `xargs` or `find` fill in (`{}`, input lines) count as unknown, and `xargs` naming only a program (`... | xargs git`) is judged as code it cannot read. Any other program that runs a command it is given is not followed;
- text that becomes commands: `sh -c`, `bash -c`, `eval`, here-strings and heredocs fed to a shell, `$(...)` and backticks (also inside an unquoted heredoc), `bash <(...)`. Code it cannot read is refused only when a guarded program name stands in it as a word;
- interpreter code in `python -c`, `node -e`, `perl -e`, `ruby -e`, `php -r`, and code fed on stdin (`python3 - <<EOF`). Only code that calls out to a process (`os.system`, `subprocess`, `exec*`, `spawn*`, `child_process`, backticks) is judged: each string it holds, and each list of strings joined as a command line, is judged as a command, and the call asks when it names a guarded program. Code that only names one, without a process or network call, is allowed;
- variables: a `$NAME` is read from an assignment or `export` earlier on the same line, else from the environment the hook runs in, else it is unknown. `for` and `read` loop variables, a program name built from variables, and `$(git rev-parse --abbrev-ref HEAD)` or `$(git branch --show-current)` (the real current branch) resolve too. Any other `$(...)` is unknown. `NAME=value cmd` values resolve the same way, and the command's own words expand before its prefix applies (`X=a cmd "$X"` reads the earlier `X`). Once the line runs `source`, `.`, `eval`, `set -a` or an `export` fed by a substitution, every value it would take from the hook's environment is unknown, and `unset NAME` makes that name unknown; a database target named on the command itself still counts. A load behind `if`, `while`, `until`, `case`, `{ }` or `( )` counts the same, and a bare `export NAME` after it makes NAME unknown. A value longer than 4 KiB once resolved is unknown. After a line loads an environment file, a database write needs an explicit local target (`-h localhost`) or the load on its own line; otherwise it is refused;
- an unknown value never counts as local: an unknown database target denies a write and asks for a read, an unknown push target denies, and a verb word with an unknown part that could spell a guarded verb (`gh pr$u merge`) asks (denied in away mode);
- a live payment key or a production database URL given to any program as a variable (`NAME=value cmd`, or exported earlier) is judged like that program's own client;
- program names in any letter case and by path (`GIT`, `/usr/bin/psql`);
- git global options (`-c`, `-C`, `--git-dir`, `GIT_DIR`), inline, same-line and repository aliases, `GIT_CONFIG_*` variables, and refspecs that reach a protected branch (`+main`, `:main`, `HEAD:main`, `refs/*:refs/*`). After `-C dir` the current branch is read in that directory; after `--git-dir` or `GIT_DIR` it is unknown;
- `gh` and `glab` with flags anywhere, their `api` calls by method and endpoint, and HTTP clients sending a write (not a GET) to a merge endpoint;
- database targets from URLs (including `?host=`, `?hostaddr=` and `?service=`), conninfo strings, `-h` (also inside `-Xh`), `PGHOST`, `PGHOSTADDR`, `PGDATABASE`, `PGSERVICE` and the service files. A target counts as local only when it provably is: `localhost`, `127.0.0.1`, `::1`, a socket path, or no host and no service;
- SQL by statement: a read is `select`, `show`, `explain`, `table`, `values` or `with` with no writing keyword, no `into` and no known side-effect function. `\i`, `\copy ... from`, `\!`, `-f` and stdin count as writes;
- `curl` by method and data flags (also in short-flag clusters), so a data upload is never mistaken for a read;
- migration and admin CLIs, by verb and target (the `database-url` pack): `supabase`, `prisma`, `drizzle-kit`, `knex`, `sequelize`/`sequelize-cli`, `alembic`, `flyway`, `rails`/`rake db:*`, also through `npx`, `pnpm exec|dlx`, `pnpm|yarn|bun <cli>`, `bunx`, `bundle exec`, `poetry|uv|pipenv|pdm run` and `python -m`. The target is a URL flag (`--db-url`, `--url`, `-url=`), else `DATABASE_URL` (`FLYWAY_URL` for flyway), resolved like any other value. When neither names it, the CLI reads it from a config file the guard does not open, so it is unknown: a write is refused, a read asks. Exceptions: Supabase works on its local stack unless the call says `--linked`, `--project-ref`, `--project-id` or `--db-url`, or the verb defaults to the linked project (`db push`, `db dump`, `db pull`, `migration repair`, `migration list`); `supabase projects delete` counts as production. Rails without `DATABASE_URL` follows `RAILS_ENV`/`RACK_ENV` (development and test are local). `--env production` (knex, sequelize) counts as production. Verbs that touch no database (`supabase start`, `migration new`, `prisma generate`, `drizzle-kit generate`, `alembic revision`) pass. `dotenv`, `env-cmd` and `--env-file` load an environment file, so values after them are unknown;

Each case is a row in `scripts/tests/cases/must-block.tsv` or `must-allow.tsv`, and `make check` runs every row.

## What it does not follow

- The contents of script files (`bash deploy.sh`, `source env.sh`), aliases and functions from shell start-up files, and repo-level git config other than aliases.
- Output piped into a shell (`curl ... | sh`, `... | base64 -d | sh`) unless a trigger appears in the line itself.
- A `select` that calls a function with side effects outside the known list.
- Interpreter code that builds its command at run time (from variables, files or input), and network calls in code that names no guarded service.
- More than 256 exported variables that a pack could match on one line: the line is refused when it names a guarded program.
- Package scripts: `pnpm run db:push`, `npm run migrate` or `yarn db:migrate` run whatever `package.json` says, which the guard does not read, so they pass. Call the CLI directly (`pnpm exec prisma migrate deploy`) to have it judged.
- Programs that read their own configuration and are not in the list above, and a database other than the one in `DATABASE_URL` named by a Prisma schema or Drizzle config.
- Printing secrets in ways other than `printenv NAME`, `echo $NAME` or an environment dump filtered by name: a bare `env` or `printenv`, a dump sorted before the filter, and `cat .env` are not judged.

Report a command that should be refused and is not through the process in `SECURITY.md`.
