#!/usr/bin/env python3
"""protect: judge a shell command or MCP tool call against provider packs.

Usage:
  protect.py --hook              PreToolUse JSON on stdin; deny or ask JSON on stdout; allow = silence
  protect.py check -- CMD        prints `allow|ask|deny PACK ENV CLASS`; exit 0 allow, 1 deny, 3 ask
  protect.py pre-push [REMOTE URL]  git pre-push: exit 1 on a protected remote ref
                                 unless the human set ONBELAY_ALLOW_PUSH=1

Only commands that hit a pack trigger are judged; everything else passes. Inside a pack an
unknown environment counts as production, an unknown verb as a write, and input that will not
parse is denied. Away mode (away.json or ONBELAY_AWAY=1) turns ask into deny plus a guard card.
This is a seatbelt: a scoped, read-only production credential is the real boundary.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

PACK_DIR = os.path.join(_lib.HERE, "packs")
ALLOW_PUSH = _lib.ENV_PREFIX + "_ALLOW_PUSH"
SEVERITY = {"allow": 0, "ask": 1, "deny": 2}
ENV_RANK = {"local": 0, "test": 0, "staging": 1, "production": 2, "unknown": 2}
MATRIX = {
    "local": {"read": "allow", "write": "allow"},
    "test": {"read": "allow", "write": "allow"},
    "staging": {"read": "allow", "write": "ask"},
    "production": {"read": "ask", "write": "deny"},
    "unknown": {"read": "ask", "write": "deny"},
}
MAX_DEPTH = 8


class ParseError(Exception):
    pass


# ---------- packs ----------

class Pack:
    def __init__(self, data):
        self.name = data["name"]
        self.triggers = data["triggers"]
        match = data.get("match", {})
        self.argv0 = set(match.get("argv0", []))
        self.text = [re.compile(r) for r in match.get("text", [])]
        self.mcp = match.get("mcp", [])
        env = data.get("env", {})
        self.extract = env.get("extract")
        self.vars = env.get("vars", [])
        self.rules = [(r["is"], [re.compile(x) for x in r.get("any", [])]) for r in env.get("rules", [])]
        self.read = [re.compile(r) for r in data.get("read", [])]
        self.secrets = [re.compile(r) for r in data.get("secrets", [])]
        self.deny = [re.compile(r) for r in data.get("deny", [])]
        self.mcp_read = data.get("mcp_read", [])


def load_packs(config, root):
    packs = []
    for name in config["protect"].get("packs", []):
        path = os.path.join(PACK_DIR, name + ".json")
        if not os.path.isfile(path):
            sys.stderr.write("protect: no pack %s\n" % name)
            continue
        packs.append(Pack(_lib.read_json(path)))
    for extra in config["protect"].get("extra_packs", []):
        path = extra if os.path.isabs(extra) else os.path.join(root or os.getcwd(), extra)
        packs.append(Pack(_lib.read_json(path)))
    return packs


# ---------- lexer ----------

class Word:
    def __init__(self):
        self.parts = []
        self.literal = True
        self.subs = []

    @property
    def value(self):
        return "".join(self.parts)


OPERATORS = ("&&", "||", "|&", ";;", "|", "&", ";")
REDIRECT = re.compile(r"&>>?|<<<|<<-?|<>|>>|>&|<&|>\||[<>]")
HEREDOC = re.compile(r"\s*(['\"]?)([_A-Za-z][_0-9A-Za-z]*)\1")
VARNAME = re.compile(r"[_A-Za-z][_0-9A-Za-z]*|[0-9@*#?$!-]")


def skip_heredocs(text, pos, delims):
    for delim in delims:
        while True:
            if pos >= len(text):
                raise ParseError("heredoc %s not closed" % delim)
            end = text.find("\n", pos)
            line = text[pos:] if end == -1 else text[pos:end]
            pos = len(text) if end == -1 else end + 1
            if line.lstrip("\t") == delim:
                break
    return pos


def scan_paren(text, start):
    """text[start] is just after '(' of $( or <(; return (index after the matching ')', body)."""
    depth, j, quote, heredocs = 1, start, None, []
    n = len(text)
    while j < n:
        ch = text[j]
        if quote == "'":
            if ch == "'":
                quote = None
        elif quote == '"':
            if ch == "\\":
                j += 1
            elif ch == '"':
                quote = None
        elif ch == "\\":
            j += 1
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return j + 1, text[start:j]
        elif text.startswith("<<", j) and not text.startswith("<<<", j):
            match = HEREDOC.match(text, j + (3 if text.startswith("<<-", j) else 2))
            if match:
                heredocs.append(match.group(2))
                j = match.end()
                continue
        elif ch == "\n" and heredocs:
            j = skip_heredocs(text, j + 1, heredocs)
            heredocs = []
            continue
        j += 1
    raise ParseError("unterminated $(")


def scan_until(text, start, close):
    j = start
    while j < len(text):
        if text[j] == "\\":
            j += 2
            continue
        if text[j] == close:
            return j + 1, text[start:j]
        j += 1
    raise ParseError("unterminated %s" % close)


def scan_brace(text, start):
    depth, j = 1, start
    while j < len(text):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return j + 1, text[start:j]
        j += 1
    raise ParseError("unterminated ${")


def lex(text):
    """Split shell text into simple commands: a list of (words, sub_bodies)."""
    segments = []
    words, extra_subs = [], []
    state = {"word": None, "skip_target": False}
    pending = []
    quote = None
    i, n = 0, len(text)

    def word():
        if state["word"] is None:
            state["word"] = Word()
        return state["word"]

    def flush():
        cur = state["word"]
        if cur is None:
            return
        state["word"] = None
        if state["skip_target"]:
            state["skip_target"] = False
            extra_subs.extend(cur.subs)
            return
        words.append(cur)

    def end_segment():
        flush()
        if words or extra_subs:
            segments.append((list(words), list(extra_subs)))
        del words[:]
        del extra_subs[:]

    def dollar(pos):
        """Handle $( ${ $VAR at pos; return the new index or None when the $ is literal."""
        nxt = text[pos + 1] if pos + 1 < n else ""
        if nxt == "(":
            end, body = scan_paren(text, pos + 2)
            cur = word()
            cur.parts.append(text[pos:end])
            cur.literal = False
            cur.subs.append(body)
            return end
        if nxt == "{":
            end, _ = scan_brace(text, pos + 2)
            cur = word()
            cur.parts.append(text[pos:end])
            cur.literal = False
            return end
        match = VARNAME.match(text, pos + 1)
        if match:
            cur = word()
            cur.parts.append("$" + match.group(0))
            cur.literal = False
            return match.end()
        return None

    while i < n:
        ch = text[i]
        if quote == "'":
            if ch == "'":
                quote = None
            else:
                word().parts.append(ch)
            i += 1
            continue
        if quote == '"':
            if ch == '"':
                quote = None
                i += 1
            elif ch == "\\" and i + 1 < n and text[i + 1] in '"\\$`\n':
                if text[i + 1] != "\n":
                    word().parts.append(text[i + 1])
                i += 2
            elif ch == "$":
                nxt = dollar(i)
                if nxt is None:
                    word().parts.append(ch)
                    i += 1
                else:
                    i = nxt
            elif ch == "`":
                end, body = scan_until(text, i + 1, "`")
                cur = word()
                cur.parts.append(text[i:end])
                cur.literal = False
                cur.subs.append(body)
                i = end
            else:
                word().parts.append(ch)
                i += 1
            continue
        # unquoted
        if ch in " \t":
            flush()
            i += 1
        elif ch == "\n":
            end_segment()
            i += 1
            if pending:
                i = skip_heredocs(text, i, pending)
                pending = []
        elif ch == "#" and state["word"] is None:
            end = text.find("\n", i)
            i = n if end == -1 else end
        elif ch == "\\":
            if i + 1 < n and text[i + 1] != "\n":
                word().parts.append(text[i + 1])
            i += 2
        elif ch in "'\"":
            word()
            quote = ch
            i += 1
        elif ch == "$":
            nxt = dollar(i)
            if nxt is None:
                word().parts.append(ch)
                i += 1
            else:
                i = nxt
        elif ch == "`":
            end, body = scan_until(text, i + 1, "`")
            cur = word()
            cur.parts.append(text[i:end])
            cur.literal = False
            cur.subs.append(body)
            i = end
        elif ch in "<>" and i + 1 < n and text[i + 1] == "(":
            end, body = scan_paren(text, i + 2)
            cur = word()
            cur.parts.append(text[i:end])
            cur.literal = False
            cur.subs.append(body)
            i = end
        elif ch in "<>" or (ch == "&" and text.startswith("&>", i)):
            cur = state["word"]
            if cur is not None and cur.literal and cur.value.isdigit():
                state["word"] = None
            else:
                flush()
            op = REDIRECT.match(text, i).group(0)
            i += len(op)
            if op in ("<<", "<<-"):
                match = HEREDOC.match(text, i)
                if not match:
                    raise ParseError("bad heredoc")
                pending.append(match.group(2))
                i = match.end()
            elif op in (">&", "<&"):
                match = re.compile(r"\s*([0-9]+-?|-)").match(text, i)
                if match:
                    i = match.end()
                else:
                    state["skip_target"] = True
            else:
                state["skip_target"] = True
        elif ch in ";&|":
            op = next(o for o in OPERATORS if text.startswith(o, i))
            end_segment()
            i += len(op)
        elif ch in "()":
            end_segment()
            i += 1
        else:
            word().parts.append(ch)
            i += 1
    if quote:
        raise ParseError("unterminated quote")
    end_segment()
    return segments


# ---------- expansion: wrappers, overlays, nesting ----------

ASSIGN = re.compile(r"^([_A-Za-z][_0-9A-Za-z]*)=(.*)$", re.S)
KEYWORDS_DROP = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "}", "time"}
KEYWORDS_SKIP = {"for", "case", "select", "function", "done", "fi", "esac", "}", "in"}
SUDO_ARG = {"-u", "-g", "-h", "-p", "-C", "-D", "-r", "-t", "-U", "-T", "--user", "--group"}
ENV_ARG = {"-u", "-C", "--unset", "--chdir"}
XARGS_ARG = {"-I", "-n", "-P", "-L", "-d", "-E", "-s", "-a", "--max-args", "--max-procs",
             "--delimiter", "--arg-file", "--replace", "--max-lines"}
NPX_ARG = {"-p", "--package", "--registry", "--cache", "--prefix", "-w", "--workspace"}
SSH_ARG = set("-b -c -D -E -e -F -I -i -J -L -l -m -O -o -p -Q -R -S -W -w".split())
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
PLAIN_WRAPPERS = {"nohup", "command", "exec", "builtin", "stdbuf", "doas", "chronic", "unbuffer"}


class Cmd:
    def __init__(self, words, overlay, ssh_host, nonliteral=False):
        self.words = words
        self.overlay = overlay
        self.ssh_host = ssh_host
        self.nonliteral = nonliteral

    @property
    def argv(self):
        return [w.value for w in self.words]


def assignment(word):
    match = ASSIGN.match(word.value) if word.parts else None
    return (match.group(1), match.group(2)) if match else None


def skip_options(words, with_arg):
    while words and words[0].value.startswith("-") and words[0].value != "-":
        opt = words.pop(0).value
        if opt == "--":
            break
        if opt in with_arg and words:
            words.pop(0)


def expand(text, overlay, ssh_host, depth):
    """Return Cmds for every simple command in text, substitutions first."""
    if depth > MAX_DEPTH:
        raise ParseError("nesting too deep")
    out = []
    running = dict(overlay)
    for words, subs in lex(text):
        for body in subs:
            out.extend(expand(body, running, ssh_host, depth + 1))
        for w in words:
            for body in w.subs:
                out.extend(expand(body, running, ssh_host, depth + 1))
        if not words:
            continue
        head = words[0].value
        if head in KEYWORDS_SKIP:
            continue
        if head in ("export", "readonly", "declare", "typeset", "local") and words[0].literal:
            for w in words[1:]:
                pair = assignment(w)
                if pair:
                    running[pair[0]] = pair[1]
            continue
        if head == "unset" and words[0].literal:
            for w in words[1:]:
                running.pop(w.value, None)
            continue
        if all(assignment(w) for w in words):
            for w in words:
                key, val = assignment(w)
                running[key] = val
            continue
        out.extend(unwrap(list(words), dict(running), ssh_host, depth))
    return out


def unwrap(words, overlay, ssh_host, depth):
    while words:
        pair = assignment(words[0])
        if pair:
            overlay[pair[0]] = pair[1]
            words.pop(0)
            continue
        first = words[0]
        if not first.literal:
            return [Cmd(words, overlay, ssh_host, nonliteral=True)]
        name = os.path.basename(first.value)
        if name in KEYWORDS_DROP:
            words.pop(0)
            continue
        if name == "sudo":
            words.pop(0)
            skip_options(words, SUDO_ARG)
            continue
        if name == "env":
            words.pop(0)
            while words:
                val = words[0].value
                if val in ("-S", "--split-string") and len(words) > 1:
                    words.pop(0)
                    inner = words.pop(0).value + " " + " ".join(w.value for w in words)
                    return expand(inner, overlay, ssh_host, depth + 1)
                if val.startswith("-"):
                    words.pop(0)
                    if val in ENV_ARG and words:
                        words.pop(0)
                    continue
                pair = assignment(words[0])
                if pair:
                    overlay[pair[0]] = pair[1]
                    words.pop(0)
                    continue
                break
            continue
        if name in PLAIN_WRAPPERS:
            words.pop(0)
            skip_options(words, set())
            continue
        if name == "nice":
            words.pop(0)
            skip_options(words, {"-n", "--adjustment"})
            continue
        if name == "timeout":
            words.pop(0)
            skip_options(words, {"-s", "-k", "--signal", "--kill-after"})
            if words:
                words.pop(0)
            continue
        if name == "xargs":
            words.pop(0)
            skip_options(words, XARGS_ARG)
            continue
        if name in ("npx", "pnpx", "bunx"):
            words.pop(0)
            while words and words[0].value.startswith("-"):
                opt = words.pop(0).value
                if opt in ("-c", "--call") and words:
                    return expand(words.pop(0).value, overlay, ssh_host, depth + 1)
                if opt in NPX_ARG and words:
                    words.pop(0)
            continue
        if name in ("npm", "pnpm", "yarn", "bun") and len(words) > 1 and words[1].value in ("exec", "x", "dlx"):
            del words[:2]
            skip_options(words, NPX_ARG)
            continue
        if name in SHELLS:
            rest = words[1:]
            script = None
            while rest and rest[0].value.startswith("-"):
                opt = rest.pop(0).value
                if not opt.startswith("--") and "c" in opt[1:]:
                    if not rest:
                        raise ParseError("%s -c without a command" % name)
                    script = rest.pop(0)
                    break
            if script is None:
                return [Cmd(words, overlay, ssh_host)]
            if not script.literal and not script.subs and "$" in script.value:
                return [Cmd(words, overlay, ssh_host, nonliteral=True)]
            return expand(script.value, overlay, ssh_host, depth + 1)
        if name == "eval":
            return expand(" ".join(w.value for w in words[1:]), overlay, ssh_host, depth + 1)
        if name == "ssh":
            words.pop(0)
            skip_options(words, SSH_ARG)
            if not words:
                return []
            host = words.pop(0).value.split("@")[-1]
            if not words:
                return []
            return expand(" ".join(w.value for w in words), overlay, host, depth + 1)
        break
    if not words:
        return []
    return [Cmd(words, overlay, ssh_host)]


# ---------- environment ----------

DB_URL = re.compile(r"(?i)\b(?:postgres|postgresql|mysql|mongodb|mongodb\+srv|redis|rediss)://"
                    r"(?:[^@/\s]*@)?(\[[^\]]*\]|[^:/\s?#,]*)")
CONNINFO_HOST = re.compile(r"(?:^|\s)host=([^\s'\"]+)")


def classify_host(host, config, over_ssh):
    host = host.lower().strip("[]")
    hosts = config["protect"].get("hosts", {})
    for env in ("production", "staging"):
        if any(fnmatch.fnmatchcase(host, g.lower()) for g in hosts.get(env, [])):
            return env
    local = list(hosts.get("local", [])) + _lib.ALWAYS_LOCAL_HOSTS
    if host == "" or any(fnmatch.fnmatchcase(host, g.lower()) for g in local):
        return "unknown" if over_ssh else "local"
    return "unknown"


def worst(envs):
    return max(envs, key=lambda e: ENV_RANK[e])


def url_host_env(pack, cmd, by_argv0, config):
    hosts = []
    values = cmd.argv + list(cmd.overlay.values())
    for val in values:
        hosts.extend(m.group(1) for m in DB_URL.finditer(val))
        hosts.extend(m.group(1) for m in CONNINFO_HOST.finditer(val))
    if by_argv0:
        argv = cmd.argv
        for idx, arg in enumerate(argv[1:], 1):
            if arg in ("-h", "--host") and idx + 1 < len(argv):
                hosts.append(argv[idx + 1])
            elif arg.startswith("--host="):
                hosts.append(arg.split("=", 1)[1])
            elif arg.startswith("-h") and len(arg) > 2 and not arg.startswith("--"):
                hosts.append(arg[2:])
    for var in pack.vars:
        val = cmd.overlay.get(var)
        if val is None and by_argv0:
            val = os.environ.get(var)
        if not val:
            continue
        found = [m.group(1) for m in DB_URL.finditer(val)]
        hosts.extend(found if found or "://" in val else [val])
    if not hosts:
        return "unknown" if cmd.ssh_host else "local"
    return worst([classify_host(h, config, bool(cmd.ssh_host)) for h in hosts])


def current_branch(cwd):
    rc, out = _lib.git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd)
    if rc != 0 or not out or out == "HEAD":
        return None
    return out


GIT_GLOBAL_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}
PUSH_ARG = {"--repo", "-o", "--push-option", "--receive-pack", "--exec"}


def git_sub(cmd):
    words = cmd.words[1:]
    while words and words[0].value.startswith("-"):
        opt = words.pop(0).value
        if opt in GIT_GLOBAL_ARG and words:
            words.pop(0)
    if not words:
        return None, []
    return words[0].value, words[1:]


def checkout_target(args):
    values = [w.value for w in args]
    if "--" in values:
        return False, None
    idx = 0
    while idx < len(values):
        val = values[idx]
        if val in ("-b", "-B", "-c", "-C", "--orphan") and idx + 1 < len(values):
            return True, values[idx + 1]
        if val == "--detach":
            return True, None
        if not val.startswith("-"):
            return True, val
        idx += 1
    return False, None


def push_targets(args, current):
    """Return a list of target branch names (None = unknown) or 'all' for --mirror/--all."""
    positional = []
    delete = False
    words = list(args)
    while words:
        w = words.pop(0)
        val = w.value
        if val in ("--mirror", "--all", "--branches"):
            return "all"
        if val in ("-d", "--delete"):
            delete = True
            continue
        if val.startswith("-") and val != "-":
            if val in PUSH_ARG and words:
                words.pop(0)
            continue
        positional.append(w)
    refspecs = positional[1:]
    if not refspecs:
        return [current]
    targets = []
    for w in refspecs:
        if not w.literal:
            targets.append(None)
            continue
        spec = w.value.lstrip("+")
        if delete:
            dst = spec
        elif ":" in spec:
            src, dst = spec.split(":", 1)
            dst = dst or src
        else:
            dst = spec
        if dst in ("HEAD", "@"):
            dst = current
        if dst and dst.startswith("refs/tags/"):
            continue
        if dst and dst.startswith("refs/heads/"):
            dst = dst[len("refs/heads/"):]
        targets.append(dst)
    return targets


def protected(branch, config):
    return any(_lib.glob_match(g, branch) for g in config.get("protected_branches", []))


def git_ref_env(cmd, config, branch):
    if os.path.basename(cmd.argv[0]) != "git":
        return "local"
    sub, args = git_sub(cmd)
    if sub != "push":
        return "local"
    targets = push_targets(args, branch["current"])
    if targets == "all":
        return "production"
    envs = []
    for target in targets:
        if target is None:
            envs.append("unknown")
        elif protected(target, config):
            envs.append("production")
        else:
            envs.append("local")
    return worst(envs) if envs else "local"


# ---------- judging ----------

def pack_text(pack, cmd, by_argv0):
    lines = [" ".join(cmd.argv)]
    lines.extend("%s=%s" % kv for kv in sorted(cmd.overlay.items()))
    if by_argv0:
        for var in pack.vars:
            if var not in cmd.overlay and os.environ.get(var):
                lines.append("%s=%s" % (var, os.environ[var]))
    return "\n".join(lines)


def pack_env(pack, cmd, text, by_argv0, config, branch):
    for env, regexes in pack.rules:
        if any(rx.search(text) for rx in regexes):
            return env
    if pack.extract == "url-host":
        return url_host_env(pack, cmd, by_argv0, config)
    if pack.extract == "git-ref":
        return git_ref_env(cmd, config, branch)
    return "unknown"


def judge_cmd(cmd, packs, config, branch):
    """Return the verdicts [(decision, pack, env, cls)] for one simple command."""
    argv_text = " ".join(cmd.argv)
    plain = argv_text + "\n" + "\n".join("%s=%s" % kv for kv in sorted(cmd.overlay.items()))
    if cmd.nonliteral:
        if any(t in plain for p in packs for t in p.triggers):
            return [("deny", "-", "unknown", "non-literal")]
        return []
    argv0 = os.path.basename(cmd.argv[0])
    if argv0 == "git":
        sub, args = git_sub(cmd)
        if sub in ("checkout", "switch"):
            switched, target = checkout_target(args)
            if switched:
                branch["current"] = target
    out = []
    for pack in packs:
        by_argv0 = argv0 in pack.argv0
        if not by_argv0 and not any(rx.search(plain) for rx in pack.text):
            continue
        text = pack_text(pack, cmd, by_argv0)
        env = pack_env(pack, cmd, text, by_argv0, config, branch)
        if any(rx.search(text) for rx in pack.secrets):
            out.append(("deny", pack.name, env, "secrets"))
            continue
        if any(rx.search(text) for rx in pack.deny):
            out.append(("deny", pack.name, env, "deny-rule"))
            continue
        cls = "read" if any(rx.search(argv_text) for rx in pack.read) else "write"
        out.append((MATRIX[env][cls], pack.name, env, cls))
    return out


def judge(command, config, cwd):
    """Return (decision, pack, env, cls) for a shell command."""
    packs = load_packs(config, cwd)
    if not any(t in command for p in packs for t in p.triggers):
        return ("allow", "-", "-", "-")
    try:
        cmds = expand(command, {}, None, 0)
    except ParseError:
        return ("deny", "-", "unknown", "unparsed")
    branch = {"current": current_branch(cwd)}
    verdicts = []
    for cmd in cmds:
        verdicts.extend(judge_cmd(cmd, packs, config, branch))
    if not verdicts:
        return ("allow", "-", "-", "-")
    return max(verdicts, key=lambda v: SEVERITY[v[0]])


def judge_mcp(tool, config, cwd):
    best = ("allow", "-", "-", "-")
    for pack in load_packs(config, cwd):
        if not any(fnmatch.fnmatchcase(tool, g) for g in pack.mcp):
            continue
        cls = "read" if any(fnmatch.fnmatchcase(tool, g) for g in pack.mcp_read) else "write"
        env = config["protect"].get("mcp_env", {}).get(pack.name, "production")
        verdict = (MATRIX[env][cls], pack.name, env, cls)
        if SEVERITY[verdict[0]] > SEVERITY[best[0]]:
            best = verdict
    return best


# ---------- hook ----------

def reason_for(verdict, what):
    decision, pack, env, cls = verdict
    head = "%s protect: %s (%s, env %s, %s)" % (_lib.KIT, decision, pack, env, cls)
    if cls == "unparsed":
        hint = "The command did not parse after a guarded word was seen; rewrite it plainly."
    elif cls == "non-literal":
        hint = "The program name is computed at run time, so it cannot be judged; spell it out."
    elif cls == "secrets":
        hint = "This prints or reads stored credentials; agents never do that."
    elif cls == "deny-rule":
        hint = "Merges, protected pushes and pattern kills are the human's; park a card and move on."
    elif decision == "deny":
        hint = "Writes to production (or an unknown environment) are the human's call; park a card and move on."
    else:
        hint = "This needs a human yes."
    return "%s: %s %s" % (head, _lib.redact(what)[:200], hint)


def away_card(root, verdict, what):
    if not root:
        return None
    state = _lib.state_dir(root)
    key = "guard:" + hashlib.sha1(what.encode("utf-8")).hexdigest()[:12]
    decision, pack, env, cls = verdict
    path, _ = _lib.new_card(
        state, "guard", "-", "Guard: %s %s %s needs a human" % (pack, env, cls), default="none", key=key,
        question="May an agent run this? `%s`" % _lib.redact(what),
        example="The guard judged it %s for pack %s in env %s." % (cls, pack, env),
        options="- A: allow it once (the human runs it or sets a scoped credential)\n- B: no",
        recommendation="B unless the human expected this call.")
    return path


def default_triggers():
    try:
        return [t for p in load_packs(_lib.load_config(None), None) for t in p.triggers]
    except Exception:
        return []


def cmd_hook():
    data, raw = _lib.read_hook_input()
    if data is None:
        if any(t in raw for t in default_triggers()):
            _lib.emit_json(deny_json("%s protect: hook input did not parse; denied." % _lib.KIT))
        return 0
    try:
        return hook_body(data)
    except Exception as exc:  # fail closed only when a guarded word is present
        sys.stderr.write("protect: %s\n" % exc)
        if any(t in raw for t in default_triggers()):
            _lib.emit_json(deny_json("%s protect: internal error; denied to be safe." % _lib.KIT))
        return 0


def hook_body(data):
    cwd = data.get("cwd") or os.getcwd()
    root = _lib.find_root(start=cwd)
    try:
        config = _lib.load_config(root)
    except _lib.ConfigError as exc:
        sys.stderr.write("protect: %s; using defaults\n" % exc)
        config = _lib.load_config(None)
    tool = data.get("tool_name") or ""
    if tool == "Bash":
        payload = data.get("tool_input")
        what = str(payload.get("command", "") if isinstance(payload, dict) else "")
        verdict = judge(what, config, cwd)
    elif tool.startswith("mcp__"):
        what = tool
        verdict = judge_mcp(tool, config, cwd)
    else:
        return 0
    decision = verdict[0]
    if decision == "allow":
        return 0
    reason = reason_for(verdict, what)
    state = _lib.state_dir(root) if root else None
    if decision == "ask" and _lib.away_active(state):
        card = away_card(root, verdict, what)
        decision = "deny"
        where = os.path.relpath(card, root) if card else "no card (no project root)"
        reason = "%s Away mode: no human is here, so this is denied and parked as %s. Take the next item: python3 %s next." % (
            reason, where, os.path.join(_lib.HERE, "ledger.py"))
    out = deny_json(reason) if decision == "deny" else {
        "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                               "permissionDecisionReason": reason}}
    _lib.emit_json(out)
    return 0


def deny_json(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def cmd_check(command):
    root = _lib.find_root()
    try:
        config = _lib.load_config(root)
    except _lib.ConfigError as exc:
        sys.stderr.write("protect: %s; using defaults\n" % exc)
        config = _lib.load_config(None)
    verdict = judge(command, config, os.getcwd())
    decision = verdict[0]
    state = _lib.state_dir(root) if root else None
    if decision == "ask" and _lib.away_active(state):
        decision = "deny"
    print("%s %s %s %s" % (decision, verdict[1], verdict[2], verdict[3]))
    return {"allow": 0, "deny": 1, "ask": 3}[decision]


def cmd_pre_push():
    if os.environ.get(ALLOW_PUSH) == "1":
        return 0
    root = _lib.find_root()
    try:
        config = _lib.load_config(root)
    except _lib.ConfigError:
        config = _lib.load_config(None)
    blocked = []
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        ref = parts[2]
        if ref.startswith("refs/heads/") and protected(ref[len("refs/heads/"):], config):
            blocked.append(ref)
    for ref in blocked:
        sys.stderr.write("%s protect: push to protected %s refused; the human pushes it (or sets %s=1).\n" % (
            _lib.KIT, ref, ALLOW_PUSH))
    return 1 if blocked else 0


def main(argv):
    if argv[:1] == ["--hook"]:
        return cmd_hook()
    if argv[:1] == ["check"]:
        rest = argv[1:]
        if rest[:1] == ["--"]:
            rest = rest[1:]
        if not rest:
            raise _lib.UsageError("usage: protect.py check -- CMD")
        return cmd_check(" ".join(rest))
    if argv[:1] == ["pre-push"]:
        return cmd_pre_push()
    parser = argparse.ArgumentParser(prog="protect.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    _lib.run_main(main)
