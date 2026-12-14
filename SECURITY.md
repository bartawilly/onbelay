# Security policy

## Report a vulnerability

Please report privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability**, or go straight to [a new security advisory](https://github.com/bartawilly/onbelay/security/advisories/new). Do not open a public issue for something that can be exploited.

Include:

- the onbelay version (`kit.json`) and how it was installed (plugin, `npx skills`, a clone)
- the agent and its version, the operating system and the Python version
- the exact command or payload, what you expected and what happened
- for a guard report, the output of `python3 .onbelay/bin/protect.py check -- <command>` with every key and host replaced by a placeholder

Never paste a real key, token, connection string or host name. Placeholders are enough to reproduce a parsing problem.

This is a personal open-source project, so there is no response-time guarantee. Reports are read, acknowledged in the advisory thread, and fixed in the next release when confirmed. Credit is given in the changelog unless you ask otherwise.

## Supported versions

Only the latest release receives fixes.

## What counts

In scope:

- **Guard bypasses.** A command that one of the shipped packs (`stripe`, `database-url`, `git-protected`, `process`) should deny or ask about, and that `protect.py` allows. Wrappers, quoting, environment prefixes and compound commands are all fair game.
- **Secrets exposure.** A script that prints or stores a key, for example in a card, a brief, a log line or a hook reason.
- **Unsafe execution.** A script that runs text from a file it should only read, writes outside the project or `.onbelay/`, or follows a path out of the repository.
- **The setup script.** `apply.py` overwriting or deleting files it did not create, or `remove` failing to restore them.
- **Hook behaviour.** A hook that can be made to hang a session, or an away loop that ignores its caps.
- **Recordings and fixtures** in this repository that reveal a real path, user, host or key.

Out of scope:

- A command that matches no pack. The guard judges only commands a pack recognises; that is its design, and the README says so.
- Anything that needs the agent to already hold a production credential. The guard is a seatbelt; the boundary is a credential that cannot write to production.
- Advised rules (skill text) that a model does not follow.
- Vulnerabilities in the agents themselves or in companion projects; report those upstream.

If you have found a guard gap that is not exploitable as a vulnerability, for example a missing provider or a false positive on an everyday command, the public **Guard gap** issue form is the right place.

## For projects that use onbelay

- Give agents credentials scoped to test and staging. Keep production write keys out of their environment.
- Turn on branch protection for the branches in `protected_branches`. The pre-push hook is local and can be skipped by anyone with shell access.
- Review `protect.extra_packs` and `away.spend_cmd` in `onbelay.config.json` like code: they are project-owned settings that the scripts load or run.
