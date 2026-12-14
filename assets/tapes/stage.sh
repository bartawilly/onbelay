# Sourced by the tapes in this folder, from the kit root, inside a hidden block.
# Builds a throwaway stage so a recording never shows or touches the real home:
#   $STAGE/home       a fresh HOME
#   $STAGE/onbelay    a copy of the kit (no .git)
#   $STAGE/demo-app   a copy of examples/demo-app in its own git repo
#   $STAGE/agent-call.txt, claim.md, real.md   the inputs the demo feeds to the gates
# With the argument "applied" the setup skill's apply.py has already run in demo-app,
# the result is committed, a feature branch is checked out and .onbelay/bin is on PATH.
# Nothing here calls a model or the network; every later command in a tape is a real script.

KIT="$PWD"
STAGE="$(mktemp -d)"
mkdir -p "$STAGE/home" "$STAGE/onbelay"
export HOME="$STAGE/home"
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
export GIT_AUTHOR_NAME=demo GIT_AUTHOR_EMAIL=demo@example.invalid
export GIT_COMMITTER_NAME=demo GIT_COMMITTER_EMAIL=demo@example.invalid
export PYTHONDONTWRITEBYTECODE=1 TZ=UTC LC_ALL=C
export BASH_SILENCE_DEPRECATION_WARNING=1
unset ONBELAY_AWAY ONBELAY_ALLOW_PUSH ONBELAY_KIT

(cd "$KIT" && tar -cf - --exclude .git --exclude __pycache__ --exclude .DS_Store \
  --exclude assets --exclude '*.db' .) | (cd "$STAGE/onbelay" && tar -xf -)
cp -R "$STAGE/onbelay/examples/demo-app" "$STAGE/demo-app"
cp "$KIT/assets/tapes/payloads/agent-call.txt" "$STAGE/"
cp "$KIT/assets/tapes/payloads/builder-claim.txt" "$STAGE/claim.md"

cd "$STAGE/demo-app" || return 1
git init -q
git symbolic-ref HEAD refs/heads/main
if [ "${1:-}" = "applied" ]; then
  python3 ../onbelay/skills/setup/apply.py apply >/dev/null
  git add -A && git commit -q -m "demo app with onbelay"
  git checkout -q -b feat/blank-names
  printf '\n' >> app.py
  git commit -q -am "L-004: reject blank member names"
  printf 'HEAD: %s\nREADY-TO-PUSH: blank member names are rejected.\n' "$(git rev-parse HEAD)" > ../real.md
  # The installed gate scripts are executable, so the tape can call them by name.
  export PATH="$PWD/.onbelay/bin:$PATH"
else
  git add -A && git commit -q -m "demo app"
fi

export PS1='$ '
clear
