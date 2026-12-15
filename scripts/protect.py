#!/usr/bin/env python3
"""protect: judge a shell command or MCP tool call against provider packs.

Usage:
  protect.py --hook              PreToolUse JSON on stdin; deny or ask JSON on stdout; allow = silence
  protect.py check -- CMD        prints `allow|ask|deny PACK ENV CLASS`; exit 0 allow, 1 deny, 3 ask
  protect.py pre-push [REMOTE URL]  git pre-push: exit 1 on a protected remote ref
                                 unless the human set ONBELAY_ALLOW_PUSH=1

A project without onbelay.config.json is left alone; a config that does not load or validate
refuses every judged call. Only commands that hit a pack trigger are judged; everything else
passes. Inside a pack an unknown environment counts as production, an unknown verb as a write,
and input that will not parse is denied. Text fed to a shell (-c, eval, here-strings, heredocs,
substitutions) is judged as commands. Commands over 64 KiB are not judged: they ask. Away mode
(away.json or ONBELAY_AWAY=1) turns ask into deny plus a guard card.
This is a seatbelt against accidents, not a sandbox: a scoped, read-only production credential
is the real boundary.
"""
import argparse
import bisect
import fnmatch
import hashlib
import json
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _lib  # noqa: E402

try:
    from urllib.parse import unquote
except ImportError:  # pragma: no cover
    from urllib import unquote

PACK_DIR = os.path.join(_lib.HERE, "packs")
ALLOW_PUSH = _lib.ENV_PREFIX + "_ALLOW_PUSH"
SEVERITY = {"allow": 0, "ask": 1, "deny": 2}
ENV_RANK = {"local": 0, "test": 0, "staging": 1, "config-file": 1.5, "production": 2, "unknown": 2}
MATRIX = {
    "local": {"read": "allow", "write": "allow"},
    "test": {"read": "allow", "write": "allow"},
    "staging": {"read": "allow", "write": "ask"},
    "production": {"read": "ask", "write": "deny"},
    "unknown": {"read": "ask", "write": "deny"},
}
MAX_DEPTH = 8
MAX_CMDS = 1000
MAX_BYTES = 64 * 1024
SHELL_TOOLS = ("Bash", "Monitor")


class ParseError(Exception):
    pass


# ---------- packs ----------

class Pack:
    def __init__(self, data):
        self.name = data["name"]
        self.triggers = data["triggers"]
        match = data.get("match", {})
        self.argv0 = set(a.lower() for a in match.get("argv0", []))
        self.text = [re.compile(r, re.I) for r in match.get("text", [])]
        self.mcp = match.get("mcp", [])
        env = data.get("env", {})
        self.extract = env.get("extract")
        self.vars = env.get("vars", [])
        self.rules = [(r["is"], [re.compile(x) for x in r.get("any", [])]) for r in env.get("rules", [])]
        self.read = [re.compile(r) for r in data.get("read", [])]
        self.secrets = [re.compile(r) for r in data.get("secrets", [])]
        self.deny = [re.compile(r) for r in data.get("deny", [])]
        self.mcp_read = data.get("mcp_read", [])
        self.builtin = False
        # variables whose value is a secret: the pack's vars plus names its secrets rules spell out
        names = set(v for v in self.vars if re.search(r"KEY|SECRET|PASSWORD|TOKEN|URL|DSN", v))
        for rx in data.get("secrets", []):
            names.update(re.findall(r"[A-Z][A-Z0-9]*_[A-Z0-9_]+|PG[A-Z]+", rx))
        self.secret_names = sorted(names)


ORIGINAL_PACKS = ["stripe", "database-url", "git-protected", "process"]
ADDED_PACKS = ["infra"]
MAX_FILE = 256 * 1024
_CTX = {"cwd": None, "files": {}, "follows": 0}


class FollowError(Exception):
    """More scripts or recipes than the guard follows in one call."""
MAX_FOLLOWS = 200


def follow_budget():
    """Each script or recipe followed costs one; a line that needs more is not followed further."""
    _CTX["follows"] += 1
    if _CTX["follows"] > MAX_FOLLOWS:
        raise FollowError("too many scripts and recipes to follow")


def project_file(*names):
    """Text of the first file found (relative to the judged command's folder), read once per call."""
    for name in names:
        path = os.path.join(_CTX["cwd"] or os.getcwd(), name)
        if path not in _CTX["files"]:
            text = None
            if os.path.isfile(path) and os.path.getsize(path) > MAX_FILE:
                raise FollowError("%s is over %d KiB" % (name, MAX_FILE // 1024))
            try:
                if os.path.isfile(path):
                    with open(path, encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
            except OSError:
                text = None
            _CTX["files"][path] = text
        if _CTX["files"][path] is not None:
            return _CTX["files"][path]
    return None


def project_dotenv(name):
    """Values of name in the project's .env.local and .env (all found); a value with an expansion is unknown."""
    values = []
    for fname in (".env.local", ".env"):
        text = project_file(fname)
        for line in (text or "").splitlines():
            m = re.match(r"^\s*(?:export\s+)?([_A-Za-z][_0-9A-Za-z]*)\s*=\s*(.*)$", line)
            if not m or m.group(1) != name:
                continue
            val = m.group(2).strip()
            if val[:1] in ("'", '"') and val[-1:] == val[:1] and len(val) > 1:
                val = val[1:-1]
            else:
                val = val.split(" #")[0].strip()
            values.append(UNKNOWN_VALUE if "${" in val or "$(" in val else val)
    return values


def pack_names(config):
    """The configured packs. The original default list also turns on packs added since it was written."""
    names = list(config["protect"].get("packs", []))
    if names in (ORIGINAL_PACKS, list(_lib.DEFAULTS["protect"]["packs"])):
        names += [p for p in ADDED_PACKS if p not in names]
    return names


def load_packs(config, root):
    packs = []
    for name in pack_names(config):
        path = os.path.join(PACK_DIR, name + ".json")
        if not os.path.isfile(path):
            sys.stderr.write("protect: no pack %s\n" % name)
            continue
        pack = Pack(_lib.read_json(path))
        pack.builtin = True
        packs.append(pack)
    for extra in config["protect"].get("extra_packs", []):
        path = extra if os.path.isabs(extra) else os.path.join(root or os.getcwd(), extra)
        packs.append(Pack(_lib.read_json(path)))
    return packs


def triggered(text, packs):
    low = text.lower()
    return any(t.lower() in low for p in packs for t in p.triggers)


def gate(text, packs):
    """A trigger in the text, also once quotes and backslashes are taken out (g''it is git)."""
    text = re.sub(r"[;&|()<>`\n]", " ", text) + " "
    return triggered(text, packs) or triggered(re.sub(r"[\\'\"]", "", text), packs) or \
        triggered(re.sub(r"[\\'\",\[\]{}]", " ", text), packs)


_WORD_GATES = {}


def gate_words(text, packs):
    """Like gate, but a trigger must stand as its own word: digits and github do not name git."""
    key = tuple(id(p) for p in packs)
    rx = _WORD_GATES.get(key)
    if rx is None:
        parts = []
        names = {t.strip().lower() for p in packs for t in p.triggers} | {a for p in packs for a in p.argv0}
        for t in sorted(n for n in names if n):
            left = r"(?<![\w])" if re.match(r"\w", t) else ""
            right = r"(?![\w])" if re.search(r"\w$", t) else ""
            parts.append(left + re.escape(t) + right)
        rx = re.compile("|".join(parts) or r"(?!x)x", re.I)
        _WORD_GATES[key] = rx
    return bool(rx.search(text) or rx.search(re.sub(r"[\\'\"]", "", text)))


def ansi_c(body):
    try:
        return body.encode("latin-1", "backslashreplace").decode("unicode_escape")
    except (UnicodeDecodeError, ValueError):
        raise ParseError("bad $'' string")


# ---------- lexer ----------

class Exp(str):
    """A word part that the shell expands ($NAME, ${..}, $(..), backticks)."""


class Word:
    def __init__(self, text=None):
        self.parts = [] if text is None else [text]
        self.literal = True
        self.subs = []

    @property
    def value(self):
        return "".join(self.parts)


class Seg:
    """One simple command: its words, substitution bodies, the text fed to its stdin, its pipe."""

    def __init__(self):
        self.words = []
        self.subs = []
        self.stdin = None
        self.heredoc = False
        self.prev = None
        self.redirects = []
        self.piped_out = False


OPERATORS = ("&&", "||", "|&", ";;", "|", "&", ";")
REDIRECT = re.compile(r"&>>?|<<<|<<-?|<>|>>|>&|<&|>\||[<>]")
HEREDOC = re.compile(r"[ \t]*(\\?)(['\"]?)([^\s'\"<>|&;()]+)\2")
VARNAME = re.compile(r"[_A-Za-z][_0-9A-Za-z]*|[0-9@*#?$!-]")


def read_heredoc(text, pos, delim):
    """Return (index after the closing line, body)."""
    lines = []
    while True:
        if pos >= len(text):
            raise ParseError("heredoc %s not closed" % delim)
        end = text.find("\n", pos)
        line = text[pos:] if end == -1 else text[pos:end]
        pos = len(text) if end == -1 else end + 1
        if line.lstrip("\t") == delim:
            return pos, "\n".join(lines) + "\n"
        lines.append(line)


def body_subs(body):
    """$(...) and backtick bodies inside an unquoted heredoc body: the shell runs them."""
    subs, j, n = [], 0, len(body)
    while j < n:
        ch = body[j]
        if ch == "\\":
            j += 2
        elif ch == "$" and body.startswith("$(", j):
            j, inner = scan_paren(body, j + 2)
            subs.append(inner)
        elif ch == "`":
            j, inner = scan_until(body, j + 1, "`")
            subs.append(inner)
        else:
            j += 1
    return subs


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
                heredocs.append(match.group(3))
                j = match.end()
                continue
        elif ch == "\n" and heredocs:
            j += 1
            for delim in heredocs:
                j, _ = read_heredoc(text, j, delim)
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
    """Split shell text into Segs (simple commands)."""
    segments = []
    st = {"word": None, "target": None, "seg": Seg()}
    pending = []
    quote = None
    i, n = 0, len(text)

    def word():
        if st["word"] is None:
            st["word"] = Word()
        return st["word"]

    def flush():
        cur = st["word"]
        if cur is None:
            return
        st["word"] = None
        seg = st["seg"]
        target, st["target"] = st["target"], None
        if isinstance(target, tuple):
            seg.redirects.append((target[1], cur.value))
            seg.subs.extend(cur.subs)
        elif target == "skip":
            seg.subs.extend(cur.subs)
        elif target == "herestring":
            seg.stdin = (seg.stdin or "") + cur.value + "\n"
            seg.subs.extend(cur.subs)
        else:
            seg.words.append(cur)

    def end_segment(piped=False):
        flush()
        seg = st["seg"]
        last = None
        if seg.words or seg.subs or seg.heredoc or seg.stdin is not None:
            segments.append(seg)
            last = seg
        st["seg"] = Seg()
        if piped:
            st["seg"].prev = last
            if last is not None:
                last.piped_out = True

    def dollar(pos):
        """Handle $( ${ $VAR at pos; return the new index or None when the $ is literal."""
        nxt = text[pos + 1] if pos + 1 < n else ""
        if nxt == "(":
            end, body = scan_paren(text, pos + 2)
            cur = word()
            cur.parts.append(Exp(text[pos:end]))
            cur.literal = False
            cur.subs.append(body)
            return end
        if nxt == "{":
            end, _ = scan_brace(text, pos + 2)
            cur = word()
            cur.parts.append(Exp(text[pos:end]))
            cur.literal = False
            return end
        match = VARNAME.match(text, pos + 1)
        if match:
            cur = word()
            cur.parts.append(Exp("$" + match.group(0)))
            cur.literal = False
            return match.end()
        return None

    def backtick(pos):
        end, body = scan_until(text, pos + 1, "`")
        cur = word()
        cur.parts.append(Exp(text[pos:end]))
        cur.literal = False
        cur.subs.append(body)
        return end

    while i < n:
        ch = text[i]
        if quote == "'":
            end = text.find("'", i)
            if end == -1:
                raise ParseError("unterminated quote")
            word().parts.append(text[i:end])
            quote = None
            i = end + 1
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
                i = backtick(i)
            else:
                word().parts.append(ch)
                i += 1
            continue
        # unquoted
        if ch == "$" and text.startswith("$'", i):
            j = i + 2
            while j < n and text[j] != "'":
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                raise ParseError("unterminated $''")
            word().parts.append(ansi_c(text[i + 2:j]))
            i = j + 1
            continue
        if ch == "$" and text.startswith('$"', i):
            i += 1
            continue
        if ch in " \t":
            flush()
            i += 1
        elif ch == "\n":
            end_segment()
            i += 1
            for delim, quoted, seg in pending:
                i, body = read_heredoc(text, i, delim)
                seg.stdin = (seg.stdin or "") + body
                if not quoted:
                    seg.subs.extend(body_subs(body))
            pending = []
        elif ch == "#" and st["word"] is None:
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
            i = backtick(i)
        elif ch in "<>" and i + 1 < n and text[i + 1] == "(":
            end, body = scan_paren(text, i + 2)
            cur = word()
            cur.parts.append(text[i:end])
            cur.literal = False
            cur.subs.append(body)
            i = end
        elif ch in "<>" or (ch == "&" and text.startswith("&>", i)):
            cur = st["word"]
            if cur is not None and cur.literal and cur.value.isdigit():
                st["word"] = None
            else:
                flush()
            op = REDIRECT.match(text, i).group(0)
            i += len(op)
            if op in ("<<", "<<-"):
                match = HEREDOC.match(text, i)
                if not match:
                    raise ParseError("bad heredoc")
                st["seg"].heredoc = True
                pending.append((match.group(3), bool(match.group(1) or match.group(2)), st["seg"]))
                i = match.end()
            elif op == "<<<":
                st["target"] = "herestring"
            elif op in (">&", "<&"):
                match = re.compile(r"[ \t]*([0-9]+-?|-)").match(text, i)
                if match:
                    i = match.end()
                else:
                    st["target"] = "skip"
            else:
                st["target"] = ("redirect", op)
        elif ch in ";&|":
            op = next(o for o in OPERATORS if text.startswith(o, i))
            end_segment(piped=op in ("|", "|&"))
            i += len(op)
        elif ch in "()":
            end_segment()
            i += 1
        else:
            word().parts.append(ch)
            i += 1
    if quote:
        raise ParseError("unterminated quote")
    if pending:
        raise ParseError("heredoc not closed")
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
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
# wrapper -> its options that take a separate value
PLAIN_WRAPPERS = {"nohup": set(), "command": set(), "exec": {"-a"}, "builtin": set(), "doas": {"-u", "-C"},
                  "stdbuf": {"-i", "-o", "-e"}, "chronic": set(), "unbuffer": set(), "setsid": set()}
DUMPERS = {"env", "printenv", "export", "declare", "typeset", "set", "compgen"}
UNKNOWN_VALUE = "$(unknown)"
INTERPRETERS = re.compile(r"^(python[0-9.]*|node|nodejs|perl[0-9.]*|ruby[0-9.]*|php[0-9.]*|deno|bun)$")


def inline_code(name, args):
    """The code string of python -c, node -e, perl -ne, ruby -e, php -r and the like; None if none."""
    if name.startswith("python"):
        letters = "c"
    elif name.startswith("php"):
        letters = "r"
    elif name.startswith(("perl", "ruby")):
        letters = "eE"
    else:
        letters = "ep"
    for idx, word in enumerate(args):
        val = word.value
        if val in ("--eval", "--print") and idx + 1 < len(args):
            return args[idx + 1].value
        if val.startswith("--"):
            continue
        if val.startswith("-") and len(val) > 1:
            for pos in range(1, len(val)):
                if val[pos] in letters:
                    rest = val[pos + 1:]
                    return rest or (args[idx + 1].value if idx + 1 < len(args) else "")
            continue
        return None
    return None


class Cmd:
    def __init__(self, words, overlay, ssh_host, nonliteral=False, opaque=False, xargs=False, piped_from=None,
                 code=None, words_view=None):
        self.code = code  # an opaque command's own code text, when it is known
        self.words_view = words_view if words_view is not None else overlay
        self.words = words
        self.overlay = overlay
        self.ssh_host = ssh_host
        self.nonliteral = nonliteral
        self.opaque = opaque
        self.xargs = xargs
        self.piped_from = piped_from

    @property
    def env_items(self):
        """(name, value) for variables the program sees or the command names, set or inherited."""
        cached = getattr(self, "_env_items", None)
        if cached is None:
            names = self.overlay.process_env() if isinstance(self.overlay, View) else set()
            names.update(m.group(1) for m in VAR_REF.finditer(self.text))
            cached = []
            for name in sorted(names):
                val = var_value(name, self.overlay)
                if val:
                    cached.append((name, val))
            self._env_items = cached
        return cached

    def resolved(self, current):
        """A copy whose words have every resolvable expansion replaced by its value."""
        words = []
        for w in self.words:
            if w.literal:
                words.append(w)
                continue
            val, complete = word_value(w, self.words_view, current)
            words.append(Word(val) if complete else w)
        out = Cmd(words, self.overlay, self.ssh_host, self.nonliteral, self.opaque, self.xargs, self.piped_from,
                  self.code, self.words_view)
        out.redirects = getattr(self, "redirects", [])
        out.piped_out = getattr(self, "piped_out", False)
        out._env_items = self.env_items
        return out

    @property
    def argv(self):
        return [w.value for w in self.words]

    @property
    def argv0(self):
        return os.path.basename(self.words[0].value).lower() if self.words else ""

    @property
    def text(self):
        """argv joined, with the program name reduced to its lower-case base name."""
        return " ".join([self.argv0] + [w.value for w in self.words[1:]])


MAX_EXPORTS = 256
STATIC_INTEREST = (r"KEY|SECRET|TOKEN|PASS|PWD|URL|URI|DSN|HOST|DATABASE|DB|SERVICE|PG[A-Z]|GIT_|MYSQL|REDIS|"
                   r"MONGO|://|_live_|_test_|@")
_INTEREST = [re.compile(STATIC_INTEREST, re.I)]


def set_interest(packs):
    """Exported names a pack could care about: the static list, plus every pack's variables and triggers."""
    extra = [re.escape(v) for p in packs for v in p.vars] + [re.escape(t.strip()) for p in packs for t in p.triggers]
    _INTEREST[0] = re.compile("|".join([STATIC_INTEREST] + [e for e in extra if e]), re.I)


class Scope:
    """Assignments made on one line, kept once with a version each; a View reads them as of a point."""

    def __init__(self, parent=None):
        self.parent = parent
        self.hist = {}
        self.version = 0
        self.export_versions = []
        self.export_names = []
        self.tainted_at = None

    def taint(self):
        """From here on the line may have changed the environment: inherited values are unknown."""
        self.version += 1
        if self.tainted_at is None:
            self.tainted_at = self.version

    def set(self, name, value, export=False):
        prev = self.entry(name, self.version)
        exported = export or (prev is not None and prev[1])
        self.version += 1
        versions, values = self.hist.setdefault(name, ([], []))
        versions.append(self.version)
        values.append((value, exported))
        if exported and _INTEREST[0].search("%s=%s" % (name, value or "")):
            # only exports a pack could match reach each command's text; bounded so lines stay linear
            if len(self.export_names) >= MAX_EXPORTS:
                raise ParseError("too many exported variables")
            self.export_versions.append(self.version)
            self.export_names.append(name)

    def entry(self, name, version):
        found = self.hist.get(name)
        if found:
            idx = bisect.bisect_right(found[0], version)
            if idx:
                return found[1][idx - 1]
        return self.parent.entry(name) if self.parent is not None else None

    def view(self):
        return View(self, self.version)


class View:
    def __init__(self, scope=None, version=0, local=None):
        self.scope = scope
        self.version = version
        self.local = local or {}

    def entry(self, name):
        if name in self.local:
            return (self.local[name], True)
        return self.scope.entry(name, self.version) if self.scope is not None else None

    def get(self, name, default=None):
        found = self.entry(name)
        return default if found is None or found[0] is None else found[0]

    def __contains__(self, name):
        found = self.entry(name)
        return found is not None and found[0] is not None

    def __getitem__(self, name):
        found = self.entry(name)
        if found is None or found[0] is None:
            raise KeyError(name)
        return found[0]

    def tainted(self):
        view = self
        while view is not None and view.scope is not None:
            if view.scope.tainted_at is not None and view.scope.tainted_at <= view.version:
                return True
            view = view.scope.parent
        return False

    def with_var(self, name, value):
        local = dict(self.local)
        local[name] = value
        return View(self.scope, self.version, local)

    def process_env(self):
        """Names set on the line that reach the program: exported earlier, or given before it."""
        names = set(self.local)
        view = self
        while view is not None and view.scope is not None:
            scope = view.scope
            upto = bisect.bisect_right(scope.export_versions, view.version)
            names.update(scope.export_names[:upto])
            view = scope.parent
            if view is not None:
                names.update(view.local)
        return names


BRANCH_QUERY = re.compile(r"^git\s+(rev-parse\s+--abbrev-ref\s+HEAD|branch\s+--show-current|"
                          r"symbolic-ref\s+(-q\s+)?--short\s+HEAD|symbolic-ref\s+--short\s+(-q\s+)?HEAD)$")
SIMPLE_REF = re.compile(r"^\$(?:\{([_A-Za-z][_0-9A-Za-z]*)\}|([_A-Za-z][_0-9A-Za-z]*))$")


def var_value(name, overlay):
    """A variable: set earlier on the line (unset = empty), else the hook's own environment, else None."""
    found = overlay.entry(name) if overlay is not None else None
    if found is not None:
        return "" if found[0] is None else found[0]
    if overlay is not None and overlay.tainted():
        return None
    return os.environ.get(name)


def assigned_value(word, overlay):
    """The value an assignment word gives: its expansions resolved like any word, else the raw text."""
    name, raw = assignment(word)
    if word.literal:
        return raw
    parts, skip = [], len(name) + 1
    for part in word.parts:
        if skip and not isinstance(part, Exp):
            if len(part) <= skip:
                skip -= len(part)
                continue
            part, skip = part[skip:], 0
        parts.append(part)
    rhs = Word()
    rhs.parts, rhs.literal = parts, False
    value, complete = word_value(rhs, overlay)
    return value if complete else raw


def branch_query(text, current):
    """The current branch when text is a command that prints it, else None."""
    if current and text.startswith("$(") and text.endswith(")") and BRANCH_QUERY.match(text[2:-1].strip()):
        return current
    if current and text.startswith("`") and text.endswith("`") and BRANCH_QUERY.match(text[1:-1].strip()):
        return current
    return None


MAX_VALUE = 4096


def word_parts(word, overlay, current=None):
    """[(text, known)] for each part of a word: literal text, or what an expansion resolves to.

    A word longer than MAX_VALUE once resolved is unknown from that point, so values that grow
    on every assignment (a=$a$a) cost no more than the cap."""
    out, total = [], 0
    for part in word.parts:
        if total > MAX_VALUE:
            out.append(("", False))
            continue
        if not isinstance(part, Exp):
            out.append((part, True))
            total += len(part)
            continue
        value = branch_query(part, current)
        if value is None:
            ref = SIMPLE_REF.match(part)
            if ref:
                value = var_value(ref.group(1) or ref.group(2), overlay)
                if value is not None and ("$" in value or "`" in value):
                    value = branch_query(value, current)
        if value is not None and total + len(value) > MAX_VALUE:
            value, total = None, MAX_VALUE + 1
        out.append((value, True) if value is not None else ("", False))
        if value is not None:
            total += len(value)
    return out


def word_value(word, overlay, current=None):
    """(value, complete): the word with every expansion resolved; unresolved parts left out."""
    if word.literal:
        return word.value, True
    parts = word_parts(word, overlay, current)
    return "".join(p for p, _ in parts), all(k for _, k in parts)


def word_could_be(word, overlay, verbs):
    """True when an unresolved part could complete the word to one of verbs."""
    parts = word_parts(word, overlay)
    if all(k for _, k in parts):
        return False
    rx = re.compile("".join(re.escape(p) if k else ".*" for p, k in parts) + r"\Z", re.I | re.S)
    return any(rx.match(v) for v in verbs)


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


def resolve(word, overlay):
    """The word's value when every expansion in it resolves; else None."""
    value, complete = word_value(word, overlay)
    return value if complete else None


def first_name(seg):
    if seg is None:
        return None
    for w in seg.words:
        if not assignment(w):
            return os.path.basename(w.value).lower()
    return None


def expand(text, overlay, ssh_host, depth):
    """Return Cmds for every simple command in text, substitutions first."""
    if depth > MAX_DEPTH:
        raise ParseError("nesting too deep")
    out = []
    scope = Scope(overlay if isinstance(overlay, View) else None)
    for seg in lex(text):
        for body in seg.subs:
            out.extend(expand(body, scope.view(), ssh_host, depth + 1))
        for w in seg.words:
            for body in w.subs:
                out.extend(expand(body, scope.view(), ssh_host, depth + 1))
        words = seg.words
        if not words:
            continue
        head = words[0].value
        if head in KEYWORDS_SKIP:
            if head in ("for", "select") and len(words) > 1:
                # the loop variable takes the listed words; a kill $p then sees where they came from
                rest = [w.value for w in words[3:]] if len(words) > 2 and words[2].value == "in" else []
                scope.set(words[1].value, " ".join(rest) or UNKNOWN_VALUE)
            continue
        lead_words = list(words)
        while lead_words and lead_words[0].literal and lead_words[0].value in KEYWORDS_DROP:
            lead_words.pop(0)  # if/then/do/else/{ ...: the command behind them still runs here
        lead = lead_words[0].value if lead_words and lead_words[0].literal else ""
        if lead and (
                lead in ("source", ".", "eval") or
                (lead == "set" and any(re.match(r"^-[A-Za-z]*a", w.value) or w.value == "allexport"
                                       for w in lead_words[1:])) or
                (lead in ("export", "declare", "typeset") and
                 any(w.subs or (not w.literal and not assignment(w)) for w in lead_words[1:]))):
            scope.taint()
        dump = lead in ("export", "declare", "typeset") and all(
            w.literal and w.value in ("-p", "-x", "-px", "-xp") for w in lead_words[1:])
        if lead in ("export", "readonly", "declare", "typeset", "local") and not dump:
            export = lead == "export" or any(w.value.startswith("-") and "x" in w.value for w in lead_words[1:])
            for w in lead_words[1:]:
                pair = assignment(w)
                if pair:
                    scope.set(pair[0], assigned_value(w, scope.view()), export)
                elif export and VARNAME.fullmatch(w.value):
                    found = scope.entry(w.value, scope.version)
                    if found:
                        value = found[0]
                    elif scope.view().tainted():
                        value = UNKNOWN_VALUE  # the load may have set it
                    else:
                        value = os.environ.get(w.value)
                    scope.set(w.value, value, True)
            continue
        if head == "unset" and words[0].literal:
            for w in words[1:]:
                scope.set(w.value, UNKNOWN_VALUE)
            continue
        if all(assignment(w) for w in words):
            for w in words:
                scope.set(assignment(w)[0], assigned_value(w, scope.view()))
            continue
        core = list(words)
        while core and core[0].value in KEYWORDS_DROP:
            core.pop(0)
        if core and core[0].value == "read" and core[0].literal:
            for w in core[1:]:
                if not w.value.startswith("-"):
                    scope.set(w.value, "$(read)")
        piped = first_name(seg.prev)
        out.extend(unwrap(list(words), scope.view(), ssh_host, depth, seg, piped))
    return out


PM_BUILTINS = {"install", "i", "add", "remove", "rm", "update", "up", "upgrade", "exec", "dlx", "x", "run",
               "run-script", "create", "init", "link", "unlink", "publish", "pack", "audit", "outdated", "list",
               "ls", "why", "store", "config", "set", "get", "cache", "help", "version", "login", "logout", "import",
               "prune", "rebuild", "env", "patch", "dedupe", "fetch", "setup", "workspace", "workspaces", "global",
               "info", "view", "show", "ci", "uninstall", "bin", "root", "prefix", "doctor", "pm"}
PM_FOLDER = {"--prefix", "-C", "--dir", "--cwd"}
PM_ONE_PACKAGE = {"--filter", "-F", "--workspace", "-w", "--workspaces", "-ws", "--recursive", "-r"}
PM_VALUE = {"--loglevel", "--reporter", "--userconfig", "--registry", "--cache", "--globalconfig", "--mutex"}
NPM_SHORT = {"test": "test", "t": "test", "start": "start", "stop": "stop", "restart": "restart"}


def package_script(pm, words):
    """The script lines `npm run X`, `pnpm X`, `yarn X` and `bun run X` run, with pre/post hooks, or None."""
    args = [w.value for w in words[1:]]
    folder, idx = ".", 0
    while idx < len(args) and args[idx].startswith("-") and args[idx] != "--":
        key, eq, value = args[idx].partition("=")
        idx += 1
        if key in PM_ONE_PACKAGE:
            return None  # --filter and --workspace pick packages the guard does not resolve
        if key in PM_FOLDER:
            if not eq:
                value = args[idx] if idx < len(args) else "."
                idx += 1
            folder = value
        elif key in PM_VALUE and not eq:
            idx += 1
    args = args[idx:]
    if not args or args[0].startswith("-"):
        return None
    name, extra = None, []
    if args[0] in ("run", "run-script") and len(args) > 1 and not args[1].startswith("-"):
        name, extra = args[1], args[2:]
    elif pm == "npm" and args[0] in NPM_SHORT:
        name, extra = NPM_SHORT[args[0]], args[1:]
    elif pm in ("pnpm", "yarn") and args[0] not in PM_BUILTINS:
        name, extra = args[0], args[1:]
    elif pm in ("pnpm", "yarn") and args[0] in ("test", "start"):
        name, extra = args[0], args[1:]
    if name is None:
        return None
    try:
        scripts = json.loads(project_file(os.path.join(folder, "package.json")) or "{}").get("scripts", {})
    except ValueError:
        return None
    if not isinstance(scripts, dict) or name not in scripts:
        return None
    follow_budget()
    if extra[:1] == ["--"]:
        extra = extra[1:]
    lines = []
    for key in ("pre" + name, name, "post" + name):
        if isinstance(scripts.get(key), str):
            line = scripts[key][:MAX_VALUE]
            if key == name and extra:
                line += " " + " ".join(shlex.quote(a) for a in extra)
            lines.append(line)
    return lines


MAKE_VAR = re.compile(r"\$[({]([_A-Za-z][_0-9A-Za-z]*)[)}]")


def make_rules(text):
    """{target: (prerequisites, recipe lines)}, the first ordinary target, and simple variables."""
    rules, first, current, variables = {}, None, None, {}
    for line in text.splitlines()[:5000]:
        if line.startswith("\t"):
            if current:
                for target in current:
                    rules[target][1].append(line[1:])
            continue
        current = None
        bare = line.split("#")[0].rstrip()
        assign = re.match(r"^([_A-Za-z][_0-9A-Za-z]*)\s*(\?=|:=|::=|\+=|=)\s*(.*)$", bare)
        if assign:
            key, op, value = assign.groups()
            if op == "?=":
                variables.setdefault(key, value)  # only when not set before
            elif op == "+=":
                variables[key] = (variables.get(key, "") + " " + value).strip()
            else:
                variables[key] = value  # the last = or := wins
            continue
        rule = re.match(r"^([^:=\s][^:=]*?)\s*::?(?!=)\s*(.*)$", bare)
        if rule:
            targets = rule.group(1).split()
            deps = rule.group(2).split(";")[0].split()
            for target in targets:
                rules[target] = (deps, [])
                if first is None and not target.startswith("."):
                    first = target
            current = targets
    return rules, first, variables


def make_line(line, variables):
    """A recipe line as the shell sees it: make variables filled in, automatic ones blanked."""
    line = line.lstrip("@-+ \t")
    for _ in range(3):
        line = MAKE_VAR.sub(lambda m: variables.get(m.group(1), "$" + m.group(1))
                            if m.group(1) not in ("MAKE", "CURDIR", "SHELL") else m.group(1).lower(), line)
    line = re.sub(r"\$[@<^?*|+]", "x", line)
    return line.replace("$$", "$")[:MAX_VALUE]


def make_cmds(words, overlay, ssh_host, depth):
    """The recipes `make [targets]` runs, prerequisites first; dry runs run nothing."""
    args, idx, folder, files, targets = [w.value for w in words[1:]], 0, ".", [], []
    while idx < len(args):
        arg = args[idx]
        idx += 1
        if arg in ("-n", "--dry-run", "--just-print", "--recon", "-q", "--question"):
            return []
        if arg in ("-C", "--directory") and idx < len(args):
            folder = args[idx]
            idx += 1
        elif arg in ("-f", "--file", "--makefile") and idx < len(args):
            files.append(args[idx])
            idx += 1
        elif arg in ("-j", "-l", "-o", "-W", "-I"):
            idx += 1
        elif arg.startswith("-"):
            continue
        elif "=" in arg:
            key, _, value = arg.partition("=")
            overlay = overlay.with_var(key, value)
        else:
            targets.append(arg)
    names = [os.path.join(folder, f) for f in files] or \
        [os.path.join(folder, f) for f in ("GNUmakefile", "makefile", "Makefile")]
    text = project_file(*names)
    if text is None:
        return []
    follow_budget()
    rules, first, variables = make_rules(text)
    for key in list(variables):
        found = overlay.get(key) if isinstance(overlay, View) else None
        if found is not None:
            variables[key] = found
    order, seen = [], set()

    def visit(target, level):
        if target in seen or target not in rules:
            return
        if level > MAX_DEPTH or len(seen) >= 50:
            raise FollowError("make prerequisites go past %d levels or 50 targets" % MAX_DEPTH)
        seen.add(target)
        for dep in rules[target][0]:
            visit(dep, level + 1)
        order.extend(rules[target][1])

    for target in targets or ([first] if first else []):
        visit(target, 0)
    out = []
    for line in order:
        out.extend(expand(make_line(line, variables), overlay, ssh_host, depth + 1))
    return out


DOCKER_GLOBAL = {"--context", "-c", "-H", "--host", "--config", "-l", "--log-level", "--tlscacert", "--tlscert",
                 "--tlskey"}
COMPOSE_GLOBAL = {"-f", "--file", "-p", "--project-name", "--profile", "--project-directory", "--env-file",
                  "--ansi", "--progress", "--parallel"}
CONTAINER_VALUE = {"-u", "--user", "-e", "--env", "-w", "--workdir", "--index", "--name", "-v", "--volume",
                   "-p", "--publish", "--entrypoint", "-l", "--label", "--env-file", "--network", "--platform",
                   "--mount", "--detach-keys", "--cidfile", "-h", "--hostname", "--add-host", "--pull",
                   "--restart", "-m", "--memory", "--cpus", "--gpus", "--ulimit", "--log-driver"}


def container_cmd(name, words):
    """(command words run inside the container, [(NAME, value)] set with -e), or (None, []) if none is run."""
    args = list(words[1:])
    context = None
    while args and args[0].value.startswith("-") and name != "docker-compose":
        opt = args.pop(0).value
        key, eq, value = opt.partition("=")
        if key in DOCKER_GLOBAL and not eq and args:
            value = args.pop(0).value
        if key in ("--context", "-c", "-H", "--host") and value:
            context = value
    compose = name == "docker-compose"
    if not compose and args and args[0].value == "compose":
        compose, args = True, args[1:]
    if compose:
        while args and args[0].value.startswith("-"):
            opt = args.pop(0).value
            if opt in COMPOSE_GLOBAL and args:
                args.pop(0)
    if not args or args[0].value not in ("exec", "run"):
        return None, [], context
    args.pop(0)
    extra = []
    while args and args[0].value.startswith("-") and args[0].value != "--":
        opt = args.pop(0).value
        key = opt.split("=", 1)[0]
        value = opt.split("=", 1)[1] if "=" in opt else None
        if key in CONTAINER_VALUE and value is None and args:
            value = args.pop(0).value
        if key in ("-e", "--env") and value and "=" in value:
            extra.append(tuple(value.split("=", 1)))
    if args and args[0].value == "--":
        args.pop(0)
    if not args:
        return None, [], context
    return list(args[1:]), extra, context


RUNNERS = {"bundle": ("exec",), "poetry": ("run",), "uv": ("run",), "pipenv": ("run",), "pdm": ("run",)}
RUNNER_ARG = {"--with", "--python", "-p", "--project", "--directory", "--env-file", "--group", "--extra",
              "--gemfile", "--package", "--frozen"}


def loaded(overlay):
    """The view after a wrapper loads an environment file: inherited values become unknown."""
    scope = Scope(overlay)
    scope.taint()
    return scope.view()


def unwrap(words, overlay, ssh_host, depth, seg, piped):
    xargs = False
    base = overlay  # the command's own words expand before its NAME=value prefixes apply

    def cmd(**kw):
        found = Cmd(words, overlay, ssh_host, xargs=xargs, piped_from=piped, words_view=base, **kw)
        found.redirects = seg.redirects if seg is not None else []
        found.piped_out = bool(seg is not None and seg.piped_out)
        return found

    while words:
        pair = assignment(words[0])
        if pair:
            overlay = overlay.with_var(pair[0], assigned_value(words[0], base))
            words.pop(0)
            continue
        first = words[0]
        if not first.literal:
            name = resolve(first, base)
            if name is None:
                return [cmd(nonliteral=True)]
            words[0:1] = [Word(part) for part in name.split()] or [Word("")]
            continue
        name = os.path.basename(first.value).lower()
        if name in KEYWORDS_DROP:
            words.pop(0)
            if name == "time":
                skip_options(words, {"-o", "-f", "--output", "--format"})
            continue
        if name == "sudo":
            words.pop(0)
            skip_options(words, SUDO_ARG)
            continue
        if name == "env" and all(w.value.startswith("-") for w in words[1:]):
            return [cmd()]  # no command: env prints the whole environment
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
                    overlay = overlay.with_var(pair[0], assigned_value(words[0], base))
                    words.pop(0)
                    continue
                break
            continue
        if name in PLAIN_WRAPPERS:
            words.pop(0)
            skip_options(words, PLAIN_WRAPPERS[name])
            continue
        if name == "nice":
            words.pop(0)
            skip_options(words, {"-n", "--adjustment"})
            continue
        if name == "caffeinate":
            words.pop(0)
            skip_options(words, {"-t", "-w"})
            continue
        if name == "ionice":
            words.pop(0)
            skip_options(words, {"-c", "-n", "-p", "-P", "-u", "--class", "--classdata", "--pid", "--pgid", "--uid"})
            continue
        if name in ("timeout", "gtimeout"):
            words.pop(0)
            skip_options(words, {"-s", "-k", "--signal", "--kill-after"})
            if words:
                words.pop(0)
            continue
        if name == "watch":
            words.pop(0)
            skip_options(words, {"-n", "--interval", "-q", "--equexit"})
            return expand(" ".join(w.value for w in words), overlay, ssh_host, depth + 1)
        if name == "find":
            # -exec/-execdir/-ok/-okdir run the words up to ; or + as a command
            inner, run = [], None
            for w in words[1:]:
                if run is None:
                    if w.value in ("-exec", "-execdir", "-ok", "-okdir"):
                        run = []
                elif w.value in (";", "+"):
                    inner.append(" ".join(run))
                    run = None
                else:
                    run.append(shlex.quote(w.value).replace("{}", UNKNOWN_VALUE))
            if run:
                inner.append(" ".join(run))
            out = []
            for text in inner:
                out.extend(expand(text, overlay, ssh_host, depth + 1))
            return out
        if name == "xargs":
            words.pop(0)
            replace = None
            while words and words[0].value.startswith("-") and words[0].value != "-":
                opt = words.pop(0).value
                if opt in ("-I", "-J") and words:
                    replace = words.pop(0).value
                elif opt.startswith(("-I", "-J")) and len(opt) > 2:
                    replace = opt[2:]
                elif opt in ("-i", "--replace"):
                    replace = "{}"
                elif opt.startswith(("-i", "--replace=")):
                    replace = opt.split("=", 1)[1] if "=" in opt else opt[2:]
                elif opt in XARGS_ARG and words:
                    words.pop(0)
            if replace:
                words[:] = [Word(w.value.replace(replace, UNKNOWN_VALUE)) if replace in w.value else w
                            for w in words]
            xargs = True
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
        if name in ("npm", "pnpm", "yarn", "bun"):
            script = package_script(name, words)
            if script is not None:
                if depth + 1 > MAX_DEPTH:
                    raise FollowError("scripts nest deeper than %d" % MAX_DEPTH)
                out = []
                for text in script:
                    out.extend(expand(text, overlay, ssh_host, depth + 1))
                return out
        if name == "make" or name == "gmake":
            return make_cmds(words, overlay, ssh_host, depth)
        if name in ("docker", "podman", "docker-compose"):
            inner, extra, context = container_cmd(name, words)
            if inner is None:
                return [cmd()]
            for key, value in extra:
                overlay = overlay.with_var(key, value)
            if not context:
                context = var_value("DOCKER_HOST", overlay)  # set on the line, else inherited
            if context:
                ssh_host = "docker:" + context  # a named docker context or host is where the command runs
            words[:] = inner
            if not words:
                return []
            continue
        if name == "railway" and len(words) > 1 and words[1].value == "run":
            del words[:2]
            skip_options(words, {"-e", "--environment", "-s", "--service"})
            overlay = loaded(overlay)
            continue
        if name in ("pnpm", "yarn", "bun") and len(words) > 1 and \
                os.path.basename(words[1].value).lower() in MIGRATION_CLIS:
            words.pop(0)  # `pnpm prisma ...` runs the package's own binary
            continue
        if name in RUNNERS and len(words) > 1 and words[1].value in RUNNERS[name]:
            del words[:2]
            loads = any(w.value.startswith("--env-file") for w in words if w.value.startswith("-"))
            skip_options(words, RUNNER_ARG)
            if loads:
                overlay = loaded(overlay)
            continue
        if name in ("dotenv", "env-cmd"):
            # these load an environment file, then run the command after their options (or after --)
            words.pop(0)
            while words and words[0].value.startswith("-"):
                opt = words.pop(0).value
                if opt == "--":
                    break
                if opt in ("-e", "-f", "-c", "-v", "-p", "--file", "--environments") and words:
                    words.pop(0)
            overlay = loaded(overlay)
            continue
        if name in SHELLS:
            rest = words[1:]
            script, stdin = None, False
            while rest and rest[0].value[:1] in "-+" and rest[0].value not in ("-", "--", "+"):
                opt = rest.pop(0).value
                if opt.startswith("--"):
                    if opt in ("--rcfile", "--init-file") and rest:
                        rest.pop(0)
                    continue
                if opt[0] == "-" and "c" in opt[1:]:
                    if not rest:
                        raise ParseError("%s -c without a command" % name)
                    script = rest.pop(0)
                    break
                if "s" in opt[1:]:
                    stdin = True
                if ("o" in opt[1:] or "O" in opt[1:]) and rest:
                    rest.pop(0)
            if rest and rest[0].value in ("-", "--"):
                stdin = stdin or rest[0].value == "-"
                rest.pop(0)
            if xargs and (script is None or not script.literal or script.value.split()[:1] == [UNKNOWN_VALUE]):
                return [cmd(opaque=True)]
            if script is None:
                if rest and not stdin:
                    # a script file is not read; a <(...) script is output the guard cannot see
                    return [cmd(opaque=not rest[0].literal)]
                if seg is not None and seg.stdin is not None:
                    return expand(seg.stdin, overlay, ssh_host, depth + 1)
                return [cmd(opaque=True)]
            if not script.literal and not script.subs and "$" in script.value:
                return [cmd(nonliteral=True)]
            return expand(script.value, overlay, ssh_host, depth + 1)
        if name in ("source", ".") and len(words) > 1:
            return [cmd(opaque=not words[1].literal)]
        if INTERPRETERS.match(name):
            if name.startswith("python") and len(words) > 2 and words[1].value == "-m":
                del words[:2]  # python -m alembic runs the module as a program
                continue
            script = next((i for i, w in enumerate(words[1:], 1) if not w.value.startswith("-")), None)
            if script is not None and os.path.basename(words[script].value) == "manage.py":
                del words[:script]  # python manage.py flush: judged as Django's own command
                continue
            code = inline_code(name, words[1:])
            if code is None and seg is not None and seg.stdin is not None:
                positional = [w.value for w in words[1:] if not w.value.startswith("-") or w.value == "-"]
                if not positional or positional[0] == "-":
                    code = seg.stdin
            if code is not None:
                found = cmd(opaque=True, code=code)
                found.interp = True
                return [found]
            return [cmd()]
        if name == "eval":
            if xargs:
                return [cmd(opaque=True)]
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
    if xargs and all(w.value.startswith("-") for w in words[1:]):
        return [cmd(opaque=True, code=" ".join(w.value for w in words))]
    return [cmd()]


# ---------- environment: database targets ----------

DB_URL = re.compile(r"(?i)\b(?:postgres|postgresql|mysql|mongodb|mongodb\+srv|redis|rediss)://([^\s'\"]*)")
CONNINFO = re.compile(r"(?i)(?:^|\s)(host|hostaddr|service)[ \t]*=[ \t]*('[^']*'|[^\s'\"]+)")
PG_HOST_VARS = ("PGHOST", "PGHOSTADDR")


def parse_uri(rest, hosts, services, dbs=None):
    cut = len(rest)
    for ch in "/?#":
        pos = rest.find(ch)
        if pos != -1:
            cut = min(cut, pos)
    netloc, tail = rest[:cut], rest[cut:]
    if "@" in netloc:
        netloc = netloc.rsplit("@", 1)[1]
    for host in netloc.split(","):
        host = unquote(host)
        if host.startswith("["):
            host = host[1:host.find("]")] if "]" in host else host[1:]
        else:
            host = re.sub(r":[0-9]*$", "", host)
        hosts.append(host)
    if dbs is not None:
        path = unquote(tail.split("?")[0].split("#")[0].strip("/"))
        if path and "/" not in path:
            dbs.append(path)
    qpos = tail.find("?")
    if qpos != -1:
        for pair in tail[qpos + 1:].split("#")[0].split("&"):
            key, _, val = pair.partition("=")
            key, val = key.lower(), unquote(val)
            if key in ("host", "hostaddr"):
                hosts.extend(val.split(","))
            elif key == "service":
                services.append(val)
            elif key == "dbname" and dbs is not None:
                dbs.append(val)


DBNAME = re.compile(r"(?i)(?:^|\s)dbname[ \t]*=[ \t]*('[^']*'|[^\s'\"]+)")


def scan_conn(value, hosts, services, dbs=None):
    for match in DB_URL.finditer(value):
        parse_uri(match.group(1), hosts, services, dbs)
    if dbs is not None:
        dbs.extend(m.group(1).strip("'") for m in DBNAME.finditer(value))
    for match in CONNINFO.finditer(value):
        key, val = match.group(1).lower(), match.group(2).strip("'")
        if key == "service":
            services.append(val)
        else:
            hosts.extend(val.split(","))


def env_value(cmd, name, real):
    if name in cmd.overlay:
        return cmd.overlay[name]
    if real and cmd.overlay.tainted():
        return UNKNOWN_VALUE
    return os.environ.get(name) if real else None


def service_hosts(name, cmd):
    """Hosts of a libpq service from the service files; ['?'] when it cannot be found."""
    files = [env_value(cmd, "PGSERVICEFILE", True), os.path.join(os.path.expanduser("~"), ".pg_service.conf")]
    sysconf = env_value(cmd, "PGSYSCONFDIR", True)
    if sysconf:
        files.append(os.path.join(sysconf, "pg_service.conf"))
    for path in files:
        if not path or not os.path.isfile(path):
            continue
        try:
            text = _lib.read_text(path)
        except (OSError, ValueError):
            return ["?"]
        section, found, hosts = None, False, []
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip()
                found = found or section == name
                continue
            if section == name and "=" in line:
                key, _, val = line.partition("=")
                if key.strip().lower() in ("host", "hostaddr"):
                    hosts.extend(val.strip().split(","))
        if found:
            return hosts or [""]
    return ["?"]


def host_entry(entry):
    """(host glob, database glob or None) for a hosts entry: "host", "host/db" or {"host", "db"}."""
    if isinstance(entry, dict):
        return str(entry.get("host", "")).lower(), str(entry.get("db", "")).lower()
    entry = str(entry).lower()
    if "/" in entry:
        host, _, db = entry.partition("/")
        return host, db
    return entry, None


def classify_host(host, config, over_ssh, dbs=None):
    host = host.lower().strip().strip("[]")
    hosts = config["protect"].get("hosts", {})
    order = ("production", "staging", "test", "local")
    if dbs:
        # a pair names one database on a host; it outranks the host's own entry
        for env in order:
            for entry in hosts.get(env, []):
                glob, db = host_entry(entry)
                if db is not None and fnmatch.fnmatchcase(host, glob) and \
                        all(fnmatch.fnmatchcase(d.lower(), db) for d in dbs):
                    return "unknown" if over_ssh and env == "local" else env
    for env in ("production", "staging", "test"):
        if any(host_entry(g)[1] is None and fnmatch.fnmatchcase(host, host_entry(g)[0]) for g in hosts.get(env, [])):
            return env
    local = [host_entry(g)[0] for g in hosts.get("local", []) if host_entry(g)[1] is None] + \
        _lib.ALWAYS_LOCAL_HOSTS
    if host == "" or host.startswith("/") or host.startswith("@") or \
            any(fnmatch.fnmatchcase(host, g.lower()) for g in local):
        return remote_env(over_ssh, config) if over_ssh else "local"
    return "unknown"


def worst(envs):
    return max(envs, key=lambda e: ENV_RANK[e])


DB_VALUE_OPTS = {"-c", "--command", "-e", "--execute", "-f", "--file", "--eval", "-v", "--set", "--variable",
                 "-o", "--output", "-L", "--log-file", "-P", "--pset", "-U", "--username", "-p", "--port",
                 "--user", "--password", "-a", "--pass", "-n", "-r", "-i", "--init-command", "-t", "--table",
                 "-T", "--exclude-table", "-N", "--exclude-schema", "--schema", "-F", "--format", "-j", "--jobs",
                 "-Z", "--compress", "-E", "--encoding", "-I", "--index", "-P", "--function", "--role"}
DB_TARGET_OPTS = {"-h", "--host", "-d", "--dbname", "--uri", "--url", "-S", "--socket"}


def unresolved_targets(cmd):
    """True when a word that names a database target is left unresolved."""
    words = cmd.words[1:]
    redis = cmd.argv0 == "redis-cli"
    if cmd.argv0 == "pg_restore":
        # its positional is a dump file; only -d names a database
        words = [w for i, w in enumerate(words) if w.value.startswith("-") or
                 (i and words[i - 1].value in DB_TARGET_OPTS | DB_VALUE_OPTS)]
    named = False  # once a database is named literally, later positionals are tables, users or files
    idx = 0
    while idx < len(words):
        w = words[idx]
        idx += 1
        val = w.value
        if val.startswith("-") and len(val) > 1:
            opt = val.split("=", 1)[0]
            if "=" in val:
                if not w.literal and (opt in DB_TARGET_OPTS or (redis and opt == "-u")):
                    return True
                continue
            target = opt in DB_TARGET_OPTS or (redis and opt == "-u")
            if (target or opt in DB_VALUE_OPTS) and idx < len(words):
                if target and not words[idx].literal:
                    return True
                if opt in ("-d", "--dbname"):
                    named = True
                idx += 1
            continue
        if not w.literal and not named:
            return True
        if redis:
            return False
        named = True
    return False


DB_NAME_FLAGS = {"-d", "--dbname", "-D", "--database"}


def db_names(cmd):
    """Database names a client is given: -d/--dbname/-D, or its first plain positional argument."""
    names, words, idx = [], cmd.words[1:], 0
    takes = SQL_CLIENTS.get(cmd.argv0, SQL_CLIENTS["psql"])[3]
    positional = None
    while idx < len(words):
        val = words[idx].value
        idx += 1
        if val.startswith("--"):
            name, eq, rest = val.partition("=")
            if name in DB_NAME_FLAGS:
                names.append(rest if eq else (words[idx].value if idx < len(words) else ""))
                idx += 0 if eq else 1
            elif not eq and name in ("--host", "--port", "--username", "--command", "--file", "--set",
                                     "--variable", "--execute", "--user", "--socket", "--output"):
                idx += 1
            continue
        if val.startswith("-") and len(val) > 1:
            flag = val[1]
            if "-" + flag in DB_NAME_FLAGS:
                names.append(val[2:] or (words[idx].value if idx < len(words) else ""))
                idx += 0 if val[2:] else 1
            elif flag in takes and not val[2:]:
                idx += 1
            continue
        if positional is None and "://" not in val and "=" not in val:
            positional = val
    if positional is not None and cmd.argv0 in ("psql", "mysql", "mariadb", "pg_dump", "mysqldump"):
        names.append(positional)
    return [n for n in names if n]


def url_host_env(pack, cmd, by_argv0, config):
    hosts, services, dbs = [], [], []
    for val in cmd.argv:
        scan_conn(val, hosts, services, dbs)
    if by_argv0:
        dbs.extend(db_names(cmd))
    if by_argv0 and unresolved_targets(cmd):
        hosts.append("?")
    if by_argv0:
        argv = cmd.argv
        for idx, arg in enumerate(argv[1:], 1):
            if arg in ("-h", "--host") and idx + 1 < len(argv):
                hosts.append(argv[idx + 1])
            elif arg.startswith("--host="):
                hosts.append(arg.split("=", 1)[1])
            elif arg.startswith("-") and not arg.startswith("--") and len(arg) > 1:
                # walk a short-option cluster: -Xh HOST, -hHOST; a letter that takes a value ends it
                takes = SQL_CLIENTS.get(cmd.argv0, SQL_CLIENTS["psql"])[3]
                for pos in range(1, len(arg)):
                    if arg[pos] == "h":
                        rest = arg[pos + 1:]
                        if rest:
                            hosts.append(rest)
                        elif idx + 1 < len(argv):
                            hosts.append(argv[idx + 1])
                        break
                    if arg[pos] in takes:
                        break
    # a target named on the command outranks inherited values the line may have changed
    explicit = bool(hosts or services)
    for _, val in cmd.env_items:
        scan_conn(val, hosts, services, dbs)
    for var in list(pack.vars) + [v for v in PG_HOST_VARS + ("PGDATABASE",) if v not in pack.vars]:
        val = env_value(cmd, var, by_argv0)
        if not val or (explicit and val == UNKNOWN_VALUE):
            continue
        if "://" in val or "=" in val:
            scan_conn(val, hosts, services, dbs)
        elif var == "PGDATABASE":
            if val != UNKNOWN_VALUE:
                dbs.append(val)
        else:
            hosts.extend(val.split(","))
    service = env_value(cmd, "PGSERVICE", by_argv0)
    if service == UNKNOWN_VALUE:
        if not explicit:
            hosts.append("?")
    elif service:
        services.append(service)
    for name in services:
        hosts.extend(service_hosts(name, cmd))
    hosts = [h for h in hosts if h.strip()]
    if not hosts:
        return remote_env(cmd.ssh_host, config) if cmd.ssh_host else "local"
    return worst([classify_host(h, config, cmd.ssh_host, dbs) for h in hosts])


# ---------- SQL and HTTP verbs ----------

SQL_CLIENTS = {
    # client: (command flags, file flags, write flags, short options that take a value, long ones)
    "psql": ({"-c", "--command"}, {"-f", "--file"}, set(), set("cdfFhLoPpRTUv"),
             {"--command", "--dbname", "--file", "--field-separator", "--host", "--log-file", "--output",
              "--port", "--pset", "--record-separator", "--table-attr", "--username", "--set", "--variable"}),
    "mysql": ({"-e", "--execute"}, set(), {"--init-command"}, set("eDhPSu"),
              {"--execute", "--database", "--host", "--port", "--socket", "--user"}),
}
SQL_CLIENTS["mariadb"] = SQL_CLIENTS["mysql"]
SQL_READ_FIRST = {"select", "show", "explain", "table", "values", "with", "describe", "desc"}
SQL_WRITE_WORD = re.compile(
    r"(?i)\b(insert|update|delete|merge|upsert|truncate|drop|alter|create|grant|revoke|copy|call|do|"
    r"vacuum|reindex|cluster|refresh|reassign|into|lock|notify|prepare|execute|discard|checkpoint|import|"
    r"security)\b")
SQL_WRITE_FUNC = re.compile(
    r"(?i)\b(pg_terminate_backend|pg_cancel_backend|setval|nextval|lo_[a-z_]+|dblink[a-z_]*|pg_reload_conf|"
    r"pg_rotate_logfile|pg_switch_wal|pg_promote|pg_create_[a-z_]+|pg_drop_[a-z_]+|pg_replication_[a-z_]+|"
    r"pg_file_[a-z_]+|pg_read_file|pg_read_binary_file|pg_ls_[a-z_]+|pg_stat_reset[a-z_]*|set_config|"
    r"pg_advisory_[a-z_]+|pg_logical_[a-z_]+|query_to_xml[a-z_]*|table_to_xml[a-z_]*)\s*\(")
PSQL_READ_META = re.compile(r"^(d[A-Za-z]*\+?|l\+?|list\+?|x|timing|conninfo|echo|qecho|q|quit|\?|h|help|"
                            r"pset|encoding|errverbose|sf\+?|sv\+?|z|a|t|H)$")


def strip_sql(sql):
    """Blank out string literals, quoted names and comments; None if one never closes."""
    out, j, n = [], 0, len(sql)
    while j < n:
        ch = sql[j]
        if ch in "'\"`":
            end = j + 1
            while True:
                end = sql.find(ch, end)
                if end == -1:
                    return None
                if sql.startswith(ch * 2, end):
                    end += 2
                    continue
                break
            out.append(" ")
            j = end + 1
        elif sql.startswith("--", j) or ch == "#":
            end = sql.find("\n", j)
            j = n if end == -1 else end
        elif sql.startswith("/*", j):
            end = sql.find("*/", j + 2)
            if end == -1:
                return None
            out.append(" ")
            j = end + 2
        elif ch == "$":
            match = re.compile(r"\$([_A-Za-z][_0-9A-Za-z]*)?\$").match(sql, j)
            if not match:
                out.append(ch)
                j += 1
                continue
            end = sql.find(match.group(0), match.end())
            if end == -1:
                return None
            out.append(" ")
            j = end + len(match.group(0))
        else:
            out.append(ch)
            j += 1
    return "".join(out)


def psql_meta_is_read(text):
    for chunk in text.split("\\")[1:]:
        parts = chunk.split()
        name = parts[0] if parts else ""
        if name == "copy":
            args = " ".join(parts[1:]).lower()
            if " to " not in " %s " % args or re.search(r"\b(from|program)\b", args):
                return False
            continue
        if not PSQL_READ_META.match(name):
            return False
    return True


def sql_is_read(text, client):
    text = text.strip()
    if not text:
        return True
    if text.startswith("\\"):
        return client == "psql" and psql_meta_is_read(text)
    body = strip_sql(text)
    if body is None or "\\" in body:
        return False
    for stmt in body.split(";"):
        stmt = stmt.strip()
        if not stmt:
            continue
        if stmt.split()[0].lower().strip("(") not in SQL_READ_FIRST:
            return False
        if SQL_WRITE_WORD.search(stmt) or SQL_WRITE_FUNC.search(stmt):
            return False
    return True


def sql_cls(cmd):
    """read only when every command string the client is given is read-only SQL."""
    client = cmd.argv0
    cmd_flags, file_flags, write_flags, short_val, long_val = SQL_CLIENTS[client]
    argv, scripts, i = cmd.argv[1:], [], 0
    while i < len(argv):
        arg = argv[i]
        i += 1
        if arg.startswith("--"):
            name, eq, val = arg.partition("=")
            if name in file_flags or name in write_flags:
                return "write"
            if name in cmd_flags:
                if not eq:
                    if i >= len(argv):
                        return "write"
                    val, i = argv[i], i + 1
                scripts.append(val)
            elif name in long_val and not eq:
                i += 1
            continue
        if arg.startswith("-") and len(arg) > 1:
            for j in range(1, len(arg)):
                flag = arg[j]
                if client != "psql" and flag == "p":
                    break
                if flag in short_val:
                    val = arg[j + 1:]
                    if not val and i < len(argv):
                        val, i = argv[i], i + 1
                    if "-" + flag in file_flags:
                        return "write"
                    if "-" + flag in cmd_flags:
                        scripts.append(val)
                    break
    if not scripts:
        return "write"
    return "read" if all(sql_is_read(s, "psql" if client == "psql" else "mysql") for s in scripts) else "write"


CURL_WRITE_SHORT = set("dFTK")
CURL_VALUE_SHORT = set("AbcCdDeEFHKmoPQrtTuUwxXyYz")
CURL_WRITE_LONG = re.compile(r"^--(data(-[a-z]+)?|json|form(-string)?|upload-file|config)$")


def curl_is_read(cmd):
    argv, i = cmd.argv[1:], 0
    while i < len(argv):
        arg = argv[i]
        i += 1
        if arg.startswith("--"):
            name, eq, val = arg.partition("=")
            if CURL_WRITE_LONG.match(name):
                return False
            if name == "--request":
                if not eq:
                    val = argv[i] if i < len(argv) else ""
                    i += 1
                if val.upper() not in ("GET", "HEAD"):
                    return False
            continue
        if arg.startswith("-") and len(arg) > 1:
            for j in range(1, len(arg)):
                flag = arg[j]
                if flag in CURL_WRITE_SHORT:
                    return False
                if flag in CURL_VALUE_SHORT:
                    val = arg[j + 1:]
                    if not val:
                        val = argv[i] if i < len(argv) else ""
                        i += 1
                    if flag == "X" and val.upper() not in ("GET", "HEAD"):
                        return False
                    break
    return True


# ---------- git and forges ----------

GIT_GLOBAL_ARG = {"-C", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--exec-path"}
PUSH_ARG = {"--repo", "-o", "--push-option", "--receive-pack", "--exec"}
KNOWN_GIT = set("""add am annotate apply archive bisect blame branch bundle cat-file check-ignore checkout
cherry cherry-pick citool clean clone commit config count-objects describe diff difftool fetch filter-branch
for-each-ref format-patch fsck gc grep gui help init instaweb log ls-files ls-remote ls-tree maintenance merge
merge-base mergetool mv notes prune pull push range-diff send-pack rebase reflog remote repack replace request-pull reset
restore rev-list rev-parse revert rm send-email shortlog show show-branch show-ref sparse-checkout stash status
submodule switch symbolic-ref tag update-index update-ref verify-commit version whatchanged worktree
write-tree""".split())


def current_branch(cwd):
    rc, out = _lib.git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd)
    if rc != 0 or not out or out == "HEAD":
        return None
    return out


def git_resolve(cmd, state):
    """Return (sub, args, conf, shell): the verb after global options and aliases; shell = a ! alias."""
    words, conf = list(cmd.words[1:]), {}
    overlay = cmd.overlay
    try:
        for idx in range(int(overlay.get("GIT_CONFIG_COUNT", "0") or "0")):
            key = overlay.get("GIT_CONFIG_KEY_%d" % idx)
            if key:
                conf[key.lower()] = overlay.get("GIT_CONFIG_VALUE_%d" % idx, UNKNOWN_VALUE)
    except ValueError:
        conf["?"] = UNKNOWN_VALUE
    if "GIT_CONFIG_PARAMETERS" in overlay:
        conf["?"] = UNKNOWN_VALUE
    repo = state["cwd"]
    for var in ("GIT_DIR", "GIT_WORK_TREE"):
        if var in overlay:
            repo = None
    while words and words[0].value.startswith("-"):
        opt = words.pop(0).value
        if opt == "-C" and words:
            target = words.pop(0)
            if repo is not None and target.literal:
                repo = os.path.normpath(os.path.join(repo, target.value))
            else:
                repo = None
        elif opt.startswith(("--git-dir", "--work-tree")):
            repo = None
            if "=" not in opt and words:
                words.pop(0)
        elif opt == "-c" and words:
            key, _, val = words.pop(0).value.partition("=")
            conf[key.lower()] = val
        elif opt.startswith("--config-env"):
            spec = opt.split("=", 1)[1] if "=" in opt else (words.pop(0).value if words else "")
            key, _, var = spec.partition("=")
            conf[key.lower()] = overlay.get(var, UNKNOWN_VALUE)
        elif opt in GIT_GLOBAL_ARG and words:
            words.pop(0)
    conf["@repo"] = repo
    if not words:
        return None, [], conf, None
    sub, args = words[0].value.lower(), words[1:]
    seen = set()
    while sub not in KNOWN_GIT and sub not in seen:
        seen.add(sub)
        key = "alias." + sub
        if key in conf:
            val = conf[key]
        elif sub in state["aliases"]:
            val = state["aliases"][sub]
        elif "?" in conf:
            val = UNKNOWN_VALUE
        elif repo is None:
            val = None
        else:
            val = repo_aliases(state, repo).get(sub)
        if val is None:
            break
        if val == UNKNOWN_VALUE:
            return "?", args, conf, None
        if val.startswith("!"):
            return None, args, conf, val[1:] + "".join(" " + w.value for w in args)
        parts = val.split()
        if not parts:
            break
        sub, args = parts[0].lower(), [Word(p) for p in parts[1:]] + args
    return sub, args, conf, None


def repo_aliases(state, repo):
    """The repository's aliases, read once per directory and judged command."""
    cache = state.setdefault("repo_aliases", {})
    if repo not in cache:
        found = {}
        if os.path.isdir(repo):
            rc, out = _lib.git(["config", "--get-regexp", r"^alias\."], cwd=repo)
            for line in (out or "").splitlines() if rc == 0 else []:
                key, _, val = line.partition(" ")
                found[key[6:].lower()] = val
        cache[repo] = found
    return cache[repo]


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


def config_alias(args):
    """`git config [opts] alias.X VALUE` -> (X, VALUE) or None."""
    pos = []
    words = [w.value for w in args]
    while words:
        val = words.pop(0)
        if val in ("-f", "--file", "--blob", "--type") and words:
            words.pop(0)
        elif not val.startswith("-"):
            pos.append(val)
    if pos[:1] in (["set"], ["--add"]):
        pos = pos[1:]
    if len(pos) >= 2 and pos[0].lower().startswith("alias."):
        return pos[0][6:].lower(), pos[1]
    return None


def push_targets(args, current):
    """Return a list of target branch names (None = unknown), 'all' for --mirror/--all, or 'bare'."""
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
        return "bare"
    targets = []
    for w in refspecs:
        if not w.literal or "$(" in w.value or "`" in w.value:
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
        if dst and "@{" in dst:
            dst = None
        targets.append(dst)
    return targets


def protected(branch, config):
    globs = config.get("protected_branches", [])
    if "*" in branch or "?" in branch or "[" in branch:
        # a wildcard refspec reaches a protected branch when it matches one of them
        samples = [g.replace("**", "x").replace("*", "x") for g in globs]
        if branch.startswith("refs/"):
            samples = ["refs/heads/" + s for s in samples]
        return any(fnmatch.fnmatchcase(s, branch) for s in samples)
    if branch.startswith("refs/"):
        return False
    return any(_lib.glob_match(g, branch) for g in globs)


def git_ref_env(cmd, config, state):
    if cmd.argv0 != "git":
        return "local"
    sub, args, conf, _ = git_resolve(cmd, state)
    if sub == "?" or (sub is None and cmd.xargs):
        return "unknown"
    if sub not in ("push", "send-pack"):
        return "local"
    repo = conf.get("@repo")
    if repo == state["cwd"]:
        current = state["current"]
    else:
        current = current_branch(repo) if repo and os.path.isdir(repo) else None
    targets = push_targets(args, current)
    if targets == "all":
        return "production"
    if targets == "bare":
        targets = [current]
        if any(k.startswith(("push.", "remote.", "branch.")) or k == "?" for k in conf):
            targets.append(None)
    if cmd.xargs:
        targets = list(targets) + [None]
    envs = []
    for target in targets:
        if target is None:
            envs.append("unknown")
        elif protected(target, config):
            envs.append("production")
        else:
            envs.append("local")
    return worst(envs) if envs else "local"


FORGE_VALUE = {"-R", "--repo", "--hostname", "-X", "--method", "-H", "--header", "-f", "--raw-field", "-F",
               "--field", "--input", "-q", "--jq", "-t", "--template", "-p", "--preview", "--cache", "-b",
               "--body", "-B", "--base", "--head", "-T", "--title", "-m", "-A", "--assignee", "-l", "--label",
               "-s", "--state", "-L", "--limit", "--author", "--body-file", "--subject"}
FORGE_ADMIN = (["release", "delete"], ["repo", "delete"], ["repo", "archive"], ["secret", "set"],
               ["secret", "delete"], ["secret", "remove"], ["variable", "set"], ["variable", "delete"],
               ["variable", "remove"], ["ruleset", "delete"])
FORGE_FIELD = re.compile(r"^(-[fF]|--field|--raw-field|--input)")
FORGE_MERGE_ENDPOINT = re.compile(r"(^|/)(pulls/[^/]+/merge|merges|merge_requests/[^/]+/merge)/?$")
FORGE_MERGE_GRAPHQL = re.compile(r"mergepullrequest|enablepullrequestautomerge|mergebranch|mergequeue")


def forge_merge(cmd, config):
    """True when a gh or glab call merges a pull/merge request or moves a protected branch."""
    words = cmd.words[1:]
    pos, methods, fields, i = [], [], False, 0
    while i < len(words):
        val = words[i].value
        i += 1
        if val == "--":
            pos.extend(w.value for w in words[i:])
            break
        if val.startswith("-") and len(val) > 1:
            name = val.split("=", 1)[0]
            fields = fields or bool(FORGE_FIELD.match(val))
            if name in ("-X", "--method") or (val.startswith("-X") and not val.startswith("--")):
                if "=" in val:
                    methods.append(val.split("=", 1)[1])
                elif len(val) > 2 and not val.startswith("--"):
                    methods.append(val[2:])
                elif i < len(words):
                    methods.append(words[i].value)
                    i += 1
                continue
            if "=" not in val and name in FORGE_VALUE and i < len(words):
                i += 1
            continue
        pos.append(val)
    low = [p.lower() for p in pos]
    if low[:2] in (["pr", "merge"], ["mr", "merge"], ["mr", "accept"]) or low[:2] in FORGE_ADMIN:
        return True
    if low[:1] != ["api"] or len(low) < 2:
        return False
    endpoint = low[1].split("?")[0]
    if endpoint.strip("/") == "graphql":
        return bool(FORGE_MERGE_GRAPHQL.search(cmd.text.lower()))
    method = methods[-1].upper() if methods else ("POST" if fields else "GET")
    if method in ("GET", "HEAD"):
        return False
    if FORGE_MERGE_ENDPOINT.search(endpoint):
        return True
    ref = re.search(r"(^|/)git/refs/heads/(.+?)/?$", endpoint)
    return bool(ref and protected(ref.group(2), config))


# ---------- judging ----------

VAR_REF = re.compile(r"\$\{?([_A-Za-z][_0-9A-Za-z]*)\}?")


def expanded(cmd):
    """argv text with $VAR replaced by values set earlier in the same command line."""
    return VAR_REF.sub(lambda m: cmd.overlay.get(m.group(1), m.group(0)), cmd.text)


def pack_text(pack, cmd, by_argv0):
    lines = [cmd.text]
    lines.extend("%s=%s" % kv for kv in cmd.env_items)
    if by_argv0:
        for var in pack.vars:
            if var not in cmd.overlay and os.environ.get(var):
                lines.append("%s=%s" % (var, os.environ[var]))
    return "\n".join(lines)


def pack_env(pack, cmd, text, by_argv0, config, state):
    for env, regexes in pack.rules:
        if any(rx.search(text) for rx in regexes):
            return env
    if pack.extract == "url-host":
        return url_host_env(pack, cmd, by_argv0, config)
    if pack.extract == "git-ref":
        return git_ref_env(cmd, config, state)
    return "unknown"


def prints_secret(cmd, pack):
    """printenv NAME, echo $NAME, or an environment dump piped into a filter that names NAME."""
    names = pack.secret_names
    if not names:
        return False
    argv0, args = cmd.argv0, cmd.argv[1:]
    if argv0 == "printenv" and any(a in names for a in args):
        return True
    if argv0 in ("echo", "printf") and any(m.group(1) in names for m in VAR_REF.finditer(cmd.text)):
        return True
    if cmd.piped_from in DUMPERS:
        low = cmd.text.lower()
        return any(n.lower() in low for n in names)
    return False


MIGRATION_CLIS = {"supabase", "prisma", "drizzle-kit", "knex", "sequelize", "sequelize-cli", "alembic", "flyway",
                  "rails", "rake", "goose", "migrate", "dbmate", "atlas", "sqlx", "manage.py"}
GOOSE_DRIVERS = {"postgres", "mysql", "sqlite3", "sqlite", "mssql", "redshift", "tidb", "clickhouse", "vertica",
                 "ydb", "turso", "starrocks"}
RAILS_WIPE = {"db:drop", "db:reset", "db:schema:load", "db:structure:load", "db:purge", "db:truncate_all",
              "db:setup", "db:drop:all", "db:reset:all"}
MIGRATION_VALUE_FLAGS = {"--db-url", "--url", "--from-url", "--to-url", "--file", "-f", "--schema", "--env",
                         "--status", "--project-ref", "--project-id", "--name", "--config", "-c", "--workdir",
                         "--password", "-p", "-x", "-m", "--message", "-n", "--to", "--from", "--knexfile",
                         "--migrations-path", "--seeders-path", "--options-path", "--url-env", "--output", "-o",
                         "-database", "-path", "-source", "--database-url", "-D", "--dev-url", "--migrations-dir",
                         "-e", "--environment", "--settings", "-u", "--source", "--dir", "-dir", "-table",
                         "-certfile", "-ssl-cert", "-ssl-key", "-timeout", "-env", "-d", "-s", "--schema-file",
                         "--migrations-table", "--wait-timeout", "--env-file", "--database", "-environment"}
SUPABASE_REMOTE = {("db", "push"), ("db", "dump"), ("db", "pull"), ("migration", "repair"), ("migration", "list")}
SUPABASE_WRITE = {("db", "push"), ("db", "reset"), ("db", "execute"), ("db", "query"), ("migration", "up"),
                  ("migration", "down"), ("migration", "repair"), ("migration", "squash")}
SUPABASE_READ = {("db", "dump"), ("db", "pull"), ("db", "lint"), ("db", "diff"), ("migration", "list")}
RAILS_READ = {"db:migrate:status", "db:version", "db:schema:dump", "db:structure:dump", "db:schema:cache:dump"}


def cli_args(cmd):
    """(positional words, flags {name: (value, known)}, KEY=VALUE arguments {key: (value, known)})."""
    pos, flags, assigns = [], {}, {}
    words = cmd.words[1:]
    idx = 0
    while idx < len(words):
        w = words[idx]
        idx += 1
        val = w.value
        if val.startswith("-") and len(val) > 1:
            name, eq, rest = val.partition("=")
            if eq:
                flags[name] = (rest, w.literal)
            elif name in MIGRATION_VALUE_FLAGS and idx < len(words):
                flags[name] = (words[idx].value, words[idx].literal)
                idx += 1
            else:
                flags[name] = (None, True)
            continue
        pair = ASSIGN.match(val)
        if pair and not val.startswith("db:"):
            assigns[pair.group(1)] = (pair.group(2), w.literal)
            continue
        pos.append(w)
    return pos, flags, assigns


def target_env(value, cmd, config):
    """The environment of a database URL or conninfo; unknown when no host can be read from it."""
    low = value.strip().lower()
    if low.startswith(("file:", "sqlite:")):
        return "local"
    hosts, services = [], []
    scan_conn(value, hosts, services)
    for name in services:
        hosts.extend(service_hosts(name, cmd))
    hosts = [h for h in hosts if h.strip()]
    if not hosts:
        return "unknown"
    return worst([classify_host(h, config, cmd.ssh_host) for h in hosts])


def migration_target(cmd, flags, url_flags, env_names, config, default="unknown", dotenv=False):
    """A flag naming the database wins, then a variable (line, then the hook's environment), then (for a
    tool that loads it) the project's .env, else default."""
    for name in url_flags:
        if name in flags:
            value, known = flags[name]
            if not known or not value:
                return "unknown"
            return target_env(value, cmd, config)
    for name in env_names:
        value = env_value(cmd, name, True)
        if not value:
            continue
        if value == UNKNOWN_VALUE or "$" in value or "`" in value:
            return "unknown"
        return target_env(value, cmd, config)
    if dotenv:
        for name in env_names:
            values = project_dotenv(name)
            if values:
                return worst(["unknown" if v == UNKNOWN_VALUE else target_env(v, cmd, config) for v in values])
    return default


def named_env(value):
    """An environment named by --env or RAILS_ENV: production and staging count; unknown if unresolved."""
    if value is None:
        return None
    if value == UNKNOWN_VALUE or "$" in value or "`" in value:
        return "unknown"
    low = value.lower()
    if low in ("production", "prod", "live"):
        return "production"
    if low in ("staging", "stage"):
        return "staging"
    return "local"


NO_DB = {
    "supabase": {"start", "stop", "status", "init", "link", "unlink", "login", "logout", "functions", "secrets",
                 "orgs", "help", "completion", "bootstrap", "services", "migration new", "projects list"},
    "prisma": {"generate", "format", "validate", "init", "version", "debug", "migrate diff"},
    "drizzle-kit": {"generate", "check", "up", "export"},
    "knex": {"migrate:make", "seed:make", "init"},
    "sequelize": {"migration:generate", "migration:create", "model:generate", "model:create", "seed:generate",
                  "seed:create", "init", "init:config", "init:migrations", "init:models", "init:seeders"},
    "alembic": {"revision", "history", "heads", "branches", "show", "init", "list_templates", "edit", "merge"},
    "rails": {"generate", "g", "new", "server", "s", "routes", "test", "t", "destroy", "d", "about", "stats",
              "notes", "middleware", "secret", "assets:precompile", "assets:clean", "log:clear", "tmp:clear",
              "zeitwerk:check", "credentials:show", "credentials:edit", "test:system"},
    "goose": {"create", "fix", "validate"},
    "dbmate": {"new", "wait", "help"},
    "atlas": {"migrate diff", "migrate new", "migrate hash", "migrate lint", "migrate validate", "schema diff",
              "schema fmt", "version", "login", "license"},
    "sqlx": {"migrate add", "prepare", "migrate build-script"},
    "manage.py": {"runserver", "makemigrations", "startapp", "startproject", "collectstatic", "test", "check",
                  "help", "version", "compilemessages", "makemessages", "findstatic", "diffsettings",
                  "sqlmigrate"},
}
NO_DB["sequelize-cli"] = NO_DB["sequelize"]
NO_DB["rake"] = NO_DB["rails"]


def no_db_call(cmd):
    """True for a verb of a migration CLI known to touch no database (or no verb at all)."""
    if cmd.argv0 == "migrate" and "-database" not in cli_args(cmd)[1]:
        return True  # another program called migrate; golang-migrate always names -database
    verbs = [w.value for w in cli_args(cmd)[0]]
    if not verbs:
        return True
    table = NO_DB.get(cmd.argv0, set())
    return verbs[0] in table or " ".join(verbs[:2]) in table


ENV_MARKERS = ("NODE_ENV", "RAILS_ENV", "RACK_ENV", "APP_ENV", "FLASK_ENV", "ENVIRONMENT", "STAGE")
PROD_SETTINGS = re.compile(r"(?i)\.(production|prod)$")


def prod_signal(cmd, config):
    """True when the line or the environment says the command runs against production: a remote host that is
    not provably local (ssh, docker --context/-H), an environment marker, or a production flag."""
    where = cmd.ssh_host
    if where:
        if where.startswith("docker:"):
            if remote_env(where, config) not in ("local", "test"):
                return True
        elif classify_host(where.split("@")[-1], config, None) not in ("local", "test"):
            return True
    for name in ENV_MARKERS:
        value = env_value(cmd, name, True)
        if value and named_env(value) == "production":
            return True
    settings = env_value(cmd, "DJANGO_SETTINGS_MODULE", True) or ""
    if PROD_SETTINGS.search(settings):
        return True
    _, flags, assigns = cli_args(cmd)
    for flag in ("--env", "-e", "--environment", "-environment", "--database"):
        if flag in flags and flags[flag][1] and named_env(flags[flag][0]) == "production":
            return True
    for flag in ("-c", "--config"):
        if flag in flags and flags[flag][1] and name_env(flags[flag][0] or "", config) == "production":
            return True
    if "-x" in flags and flags["-x"][1] and named_env((flags["-x"][0] or "").partition("=")[2]) == "production":
        return True
    if "--settings" in flags and flags["--settings"][1] and PROD_SETTINGS.search(flags["--settings"][0] or ""):
        return True
    return any(named_env(assigns[k][0]) == "production" for k in ENV_MARKERS if k in assigns and assigns[k][1])


def config_file_env(config):
    """Where a database named only in a config file the guard does not read counts."""
    return "local" if (config.get("guard") or {}).get("config_file_databases") == "local" else "config-file"


def migration_verdict(cmd, config):
    """(env, cls) for a migration or admin CLI call that touches a database, else None."""
    pos, flags, assigns = cli_args(cmd)
    tool = cmd.argv0
    if any(not w.literal for w in pos[:2]):
        return ("unknown", "write")
    verbs = [w.value for w in pos]
    first = verbs[0] if verbs else ""
    second = verbs[1] if len(verbs) > 1 else ""
    if tool == "supabase":
        if first == "projects":
            return ("production", "write") if second == "delete" else None
        pair = (first, second)
        if first == "inspect":
            cls, remote = "read", True
        elif pair in SUPABASE_WRITE or first == "seed":
            cls, remote = "write", pair in SUPABASE_REMOTE
        elif pair in SUPABASE_READ or first == "gen":
            cls, remote = "read", pair in SUPABASE_REMOTE
        else:
            return None
        if "--db-url" in flags:
            return migration_target(cmd, flags, ["--db-url"], [], config), cls
        if any(f in flags for f in ("--linked", "--project-id", "--project-ref")):
            return "unknown", cls
        if "--local" in flags:
            return "local", cls
        return ("unknown" if remote else "local"), cls
    if tool == "prisma":
        if first == "migrate":
            cls = {"deploy": "write", "reset": "write", "dev": "write", "resolve": "write", "status": "read"}.get(second)
            if second == "diff" and any(f in flags for f in ("--from-url", "--to-url")):
                cls = "read"
        elif first == "db":
            cls = {"push": "write", "execute": "write", "seed": "write", "pull": "read"}.get(second)
        elif first == "studio":
            cls = "read"
        else:
            cls = None
        if cls is None:
            return None
        return migration_target(cmd, flags, ["--url", "--from-url", "--to-url"], ["DATABASE_URL"], config,
                                dotenv=True), cls
    if tool == "drizzle-kit":
        cls = {"push": "write", "migrate": "write", "drop": "write", "pull": "read", "introspect": "read",
               "studio": "read"}.get(first)
        if cls is None:
            return None
        return migration_target(cmd, flags, ["--url"], ["DATABASE_URL"], config, dotenv=True), cls
    if tool in ("knex", "sequelize", "sequelize-cli"):
        if tool == "knex":
            if first in ("migrate:status", "migrate:list", "migrate:currentVersion"):
                cls = "read"
            elif (first.startswith("migrate:") and first != "migrate:make") or first == "seed:run":
                cls = "write"
            else:
                return None
        else:
            if first == "db:migrate:status":
                cls = "read"
            elif first.startswith("db:"):
                cls = "write"
            else:
                return None
        env = migration_target(cmd, flags, ["--url"], ["DATABASE_URL"], config, default="config-file")
        named = named_env(flags["--env"][0] if "--env" in flags and flags["--env"][1] else
                          (UNKNOWN_VALUE if "--env" in flags else None))
        return (worst([env, named]) if named and named != "local" else env), cls
    if tool == "alembic":
        if first in ("upgrade", "downgrade", "stamp"):
            cls = "write"
        elif first in ("current", "check") or (first == "revision" and "--autogenerate" in flags):
            cls = "read"
        else:
            return None
        return migration_target(cmd, flags, [], ["DATABASE_URL"], config, default="config-file", dotenv=True), cls
    if tool == "flyway":
        verb = next((v for v in verbs if not v.startswith("-")), "")
        cls = {"migrate": "write", "clean": "write", "repair": "write", "baseline": "write", "undo": "write",
               "info": "read", "validate": "read"}.get(verb)
        if cls is None:
            return None
        return migration_target(cmd, flags, ["-url"], ["FLYWAY_URL"], config, default="config-file"), cls
    if tool == "goose":
        if first in GOOSE_DRIVERS:
            dsn = pos[1] if len(pos) > 1 else None
            verb = verbs[2] if len(verbs) > 2 else ""
            if first in ("sqlite3", "sqlite"):
                target = "local"
            elif dsn is None or not dsn.literal:
                target = "unknown"
            else:
                target = target_env(dsn.value, cmd, config)
        else:
            verb = first
            driver = env_value(cmd, "GOOSE_DRIVER", True) or ""
            target = "local" if driver in ("sqlite3", "sqlite") else \
                migration_target(cmd, flags, [], ["GOOSE_DBSTRING"], config)
        if verb in ("status", "version"):
            return target, "read"
        if verb.startswith(("up", "down")) or verb in ("redo", "reset"):
            return target, "write"
        return None
    if tool == "migrate":
        if "-database" not in flags:
            return None
        verb = next((v for v in verbs if v in ("up", "down", "drop", "force", "goto", "version")), None)
        if verb is None:
            return None
        return migration_target(cmd, flags, ["-database"], [], config), ("read" if verb == "version" else "write")
    if tool == "dbmate":
        cls = {"up": "write", "migrate": "write", "down": "write", "rollback": "write", "drop": "write",
               "create": "write", "load": "write", "dump": "read", "status": "read"}.get(first)
        if cls is None:
            return None
        var = flags.get("--env", flags.get("-e", ("DATABASE_URL", True)))[0] or "DATABASE_URL"
        return migration_target(cmd, flags, ["--url", "-u"], [var], config, dotenv=True), cls
    if tool == "atlas":
        cls = {("schema", "apply"): "write", ("schema", "clean"): "write", ("migrate", "apply"): "write",
               ("migrate", "down"): "write", ("migrate", "set"): "write", ("schema", "inspect"): "read",
               ("migrate", "status"): "read"}.get((first, second))
        if cls is None:
            return None
        return migration_target(cmd, flags, ["--url", "-u"], [], config), cls
    if tool == "sqlx":
        cls = {("migrate", "run"): "write", ("migrate", "revert"): "write", ("database", "create"): "write",
               ("database", "drop"): "write", ("database", "reset"): "write", ("database", "setup"): "write",
               ("migrate", "info"): "read"}.get((first, second))
        if cls is None:
            return None
        return migration_target(cmd, flags, ["--database-url", "-D"], ["DATABASE_URL"], config, dotenv=True), cls
    if tool == "manage.py":
        cls = {"flush": "write", "reset_db": "write", "migrate": "write", "dbshell": "write", "loaddata": "write",
               "sqlflush": "read", "dumpdata": "read", "inspectdb": "read", "showmigrations": "read"}.get(first)
        if cls is None:
            return None
        settings = flags.get("--settings", (None, True))[0] or env_value(cmd, "DJANGO_SETTINGS_MODULE", True) or ""
        named = "production" if re.search(r"(?i)prod", settings) else None
        env = migration_target(cmd, flags, [], ["DATABASE_URL"], config, default="config-file")
        return (worst([env, named]) if named else env), cls
    if tool in ("rails", "rake"):
        tasks = [v for v in verbs if v.startswith("db:")]
        console = tool == "rails" and first in ("console", "c", "dbconsole", "db", "runner", "r")
        if not tasks and not console:
            return None
        cls = "read" if tasks and all(t in RAILS_READ for t in tasks) else "write"
        envs = []
        if "DATABASE_URL" in assigns:
            value, known = assigns["DATABASE_URL"]
            envs.append(target_env(value, cmd, config) if known else "unknown")
        else:
            envs.append(migration_target(cmd, flags, [], ["DATABASE_URL"], config, default="local"))
        for name in ("RAILS_ENV", "RACK_ENV"):
            if name in assigns:
                value, known = assigns[name]
                envs.append(named_env(value if known else UNKNOWN_VALUE))
            else:
                envs.append(named_env(env_value(cmd, name, True)) or "local")
        for flag in ("-e", "--environment"):
            if flag in flags:
                value, known = flags[flag]
                envs.append(named_env(value if known and value else UNKNOWN_VALUE))
        if any(t in RAILS_WIPE for t in tasks) and envs[0] == "local" and "DATABASE_URL" not in assigns and \
                not env_value(cmd, "DATABASE_URL", True):
            # database.yml is not read, so a wipe is local only when DATABASE_URL shows it
            envs.append("config-file")
        return worst(envs), cls
    return None


INFRA_CLIS = {"kubectl", "helm", "terraform", "tofu", "pulumi", "vercel", "netlify", "fly", "flyctl", "railway"}
KUBE_WRITE = {"apply", "create", "delete", "replace", "patch", "edit", "scale", "autoscale", "rollout", "exec",
              "run", "expose", "set", "label", "annotate", "drain", "cordon", "uncordon", "taint", "cp", "attach",
              "debug"}
KUBE_VALUE = {"--context", "-n", "--namespace", "--kubeconfig", "-s", "--server", "--cluster", "--user",
              "--kube-context", "-f", "--filename", "-l", "--selector", "-o", "--output", "-c", "--container",
              "--stack", "--cwd", "-C", "-a", "--app", "-e", "--environment", "--target", "--scope", "-t", "--token"}
LOCAL_CONTEXT = re.compile(r"(?i)^(kind-.*|minikube|docker-desktop|docker-for-desktop|rancher-desktop|k3d-.*|"
                           r"orbstack|colima.*|.*local.*|default|desktop-linux|unix:///var/run/docker\.sock)$")


def remote_env(where, config):
    """The environment of a local-looking host reached elsewhere: a docker context by its name, else unknown."""
    if isinstance(where, str) and where.startswith("docker:"):
        name = where[len("docker:"):]
        if name.startswith("unix://"):
            return "local"  # a socket on this machine
        if "://" in name:
            host = re.sub(r":[0-9]+$", "", name.split("://", 1)[1].split("/")[0].split("@")[-1]).strip("[]")
            if host.lower() in ("localhost", "127.0.0.1", "::1"):
                return "local"
            return name_env(host, config)
        return name_env(name, config)
    return "unknown"


def name_env(name, config):
    """The environment a context, stack, workspace or app name says; unknown when it says none."""
    if not name or name == UNKNOWN_VALUE or "$" in name:
        return "unknown"
    low = name.lower()
    hosts = config["protect"].get("hosts", {})
    for env in ("production", "staging", "test", "local"):
        if any(host_entry(g)[1] is None and fnmatch.fnmatchcase(low, host_entry(g)[0]) for g in hosts.get(env, [])):
            return env
    if LOCAL_CONTEXT.match(low):
        return "local"
    tokens = set(re.split(r"[^a-z0-9]+", low))
    if tokens & {"prod", "production", "live", "prd"}:
        return "production"
    if tokens & {"staging", "stage", "stg"}:
        return "staging"
    if tokens & {"dev", "development", "test", "testing", "sandbox", "preview", "qa", "ci"}:
        return "test"
    return "unknown"


def kube_context(flags, cmd):
    if "--context" in flags or "--kube-context" in flags:
        value, known = flags.get("--context", flags.get("--kube-context"))
        return value if known else UNKNOWN_VALUE
    path = (env_value(cmd, "KUBECONFIG", True) or os.path.expanduser("~/.kube/config")).split(os.pathsep)[0]
    if path == UNKNOWN_VALUE:
        return UNKNOWN_VALUE
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            m = re.search(r"(?m)^current-context:\s*['\"]?([^'\"\s]+)", fh.read(MAX_FILE))
    except OSError:
        return None
    return m.group(1) if m else None


def infra_args(cmd):
    pos, flags, idx, words = [], {}, 0, cmd.words[1:]
    while idx < len(words):
        w = words[idx]
        idx += 1
        val = w.value
        if val == "--":
            break
        if val.startswith("-") and len(val) > 1:
            name, eq, rest = val.partition("=")
            if eq:
                flags[name] = (rest, w.literal)
            elif name in KUBE_VALUE and idx < len(words):
                flags[name] = (words[idx].value, words[idx].literal)
                idx += 1
            else:
                flags[name] = (None, True)
            continue
        pos.append(val)
    return pos, flags


def infra_verdict(cmd, config):
    """(env, cls) for a deploy or cluster CLI call that changes something, else None (allowed)."""
    tool = cmd.argv0
    pos, flags = infra_args(cmd)
    first = pos[0] if pos else ""
    second = pos[1] if len(pos) > 1 else ""
    if tool in ("kubectl", "helm"):
        if tool == "kubectl":
            write = first in KUBE_WRITE and not (first == "rollout" and second in ("status", "history"))
        else:
            write = first in ("install", "upgrade", "uninstall", "delete", "rollback")
        if not write:
            return None
        env = name_env(kube_context(flags, cmd), config)
        namespace = flags.get("-n", flags.get("--namespace", (None, True)))
        if namespace[0] and name_env(namespace[0], config) == "production":
            env = "production"
        return env, "write"
    if tool in ("terraform", "tofu"):
        if first not in ("apply", "destroy", "import", "taint", "untaint", "force-unlock") and \
                not (first == "state" and second in ("rm", "mv", "push", "replace-provider")) and \
                not (first == "workspace" and second == "delete"):
            return None
        workspace = env_value(cmd, "TF_WORKSPACE", True) or (project_file(".terraform/environment") or "").strip()
        if workspace and workspace != "default":
            return name_env(workspace, config), "write"
        places = [v for k, (v, known) in flags.items() if k in ("-chdir", "-var-file") and known and v]
        envs = [name_env(p, config) for p in places]
        known = [e for e in envs if e != "unknown"]
        return (worst(known) if known else "unknown"), "write"
    if tool == "pulumi":
        if first not in ("up", "update", "destroy", "refresh", "import", "cancel") and \
                not (first == "stack" and second == "rm") and not (first == "state" and second == "delete"):
            return None
        stack = flags.get("--stack", flags.get("-s", (None, True)))
        name = (stack[0] if stack[1] else UNKNOWN_VALUE) if stack[0] else env_value(cmd, "PULUMI_STACK", True)
        return name_env(name, config), "write"
    if tool == "vercel":
        if "--prod" in flags or flags.get("--target", (None, True))[0] == "production" or \
                first in ("promote", "rollback", "remove", "rm") or (first == "alias" and second == "set"):
            return "production", "write"
        if first == "env" and second in ("add", "rm", "remove", "update"):
            return "unknown", "write"
        return None
    if tool == "netlify":
        if first == "deploy" and ("--prod" in flags or "--prod-if-unlocked" in flags):
            return "production", "write"
        if first in ("sites:delete", "env:set", "env:unset", "env:import"):
            return "production" if first == "sites:delete" else "unknown", "write"
        return None
    if tool in ("fly", "flyctl"):
        if first in ("deploy", "destroy", "scale", "console") or (first, second) in (
                ("apps", "destroy"), ("secrets", "set"), ("secrets", "unset"), ("machine", "destroy"),
                ("machines", "destroy"), ("ssh", "console"), ("postgres", "connect")):
            app = flags.get("-a", flags.get("--app", (None, True)))
            return (name_env(app[0], config) if app[0] and app[1] else "unknown"), "write"
        return None
    if tool == "railway":
        if first in ("up", "deploy", "down", "redeploy", "delete") or (first == "variables" and (
                "--set" in flags or second in ("set", "delete"))):
            envname = flags.get("-e", flags.get("--environment", (None, True)))
            return (name_env(envname[0], config) if envname[0] and envname[1] else "unknown"), "write"
        return None
    return None


VERB_WORDS = {"git": (("push", "send-pack"), 1, GIT_GLOBAL_ARG | {"-c"}),
              "gh": (("pr", "merge", "api"), 2, FORGE_VALUE),
              "glab": (("mr", "merge", "accept", "api"), 2, FORGE_VALUE)}
HTTP_CLIENTS = {"curl", "wget", "http", "https", "xh", "xhs", "httpie"}
MERGE_URL = re.compile(r"(?i)/(pulls|merge_requests)/[^/\s]+/merge\b")
EXEC_CALL = re.compile(r"\b(system|popen|exec[A-Za-z_]*|spawn[A-Za-z_]*|subprocess|check_output|check_call|"
                       r"Popen|shell_exec|passthru|proc_open|Open3|child_process|Command)\b|`|%x")
NET_CALL = re.compile(r"\b(urlopen|requests\.|fetch\s*\(|http\.client|axios|https?\.request|Net::HTTP|"
                      r"curl_exec|file_get_contents|LWP|HTTP::Tiny|httpx|aiohttp)")
STR_LIT = re.compile(r"'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"|`([^`]*)`")
LIST_LIT = re.compile(r"\[([^\[\]]*)\]")


def verb_unknown(cmd):
    """True when a verb position holds a word with an unresolved part that could make it a guarded verb."""
    spec = VERB_WORDS.get(cmd.argv0)
    if not spec:
        return False
    verbs, count, with_arg = spec
    words, seen = list(cmd.words[1:]), 0
    while words and seen < count:
        w = words.pop(0)
        if w.literal and w.value.startswith("-"):
            if w.value in with_arg and words:
                words.pop(0)
            continue
        seen += 1
        if not w.literal and word_could_be(w, cmd.words_view, verbs):
            return True
    return False


def http_is_write(cmd):
    """An HTTP client call that sends a body or a method other than GET or HEAD."""
    if cmd.argv0 == "curl":
        return not curl_is_read(cmd)
    args = cmd.argv[1:]
    if cmd.argv0 == "wget":
        for idx, arg in enumerate(args):
            if arg.startswith(("--post-data", "--post-file", "--body-data", "--body-file")):
                return True
            if arg.startswith("--method"):
                method = arg.split("=", 1)[1] if "=" in arg else (args[idx + 1] if idx + 1 < len(args) else "")
                if method.upper() not in ("GET", "HEAD"):
                    return True
        return False
    positional = [a for a in args if not a.startswith("-")]
    if positional and positional[0].upper() in ("POST", "PUT", "PATCH", "DELETE"):
        return True
    return any(re.match(r"^[^=:/@]+(:=|=|@)", a) and "==" not in a for a in positional[1:])


def code_strings(code):
    """String literals in interpreter code, and list literals of strings joined as a command line."""
    out = []
    for m in STR_LIT.finditer(code):
        out.append(next((g for g in m.groups() if g is not None), ""))
    for m in LIST_LIT.finditer(code):
        parts = [next((g for g in groups if g), "") for groups in STR_LIT.findall(m.group(1))]
        rest = STR_LIT.sub("", m.group(1))
        if parts and not rest.strip(" ,\t\n"):
            out.append(" ".join(shlex.quote(p) for p in parts))
    return out[:200]


def judge_code(cmd, packs):
    """Interpreter code: the strings it hands to a process call are judged as commands."""
    code = cmd.code
    if not EXEC_CALL.search(code):
        if NET_CALL.search(code) and gate_words(code, packs):
            return [("ask", "-", "unknown", "code")], []
        return [], []
    more = []
    for text in code_strings(code):
        if gate_words(text, packs):
            try:
                more.extend(expand(text, cmd.overlay, cmd.ssh_host, 1))
            except ParseError:
                pass
    found = [("ask", "-", "unknown", "code")] if gate_words(code, packs) else []
    return found, more


ENV_FILE = re.compile(r"^\.env(\.[^/]+)?$")
ENV_TEMPLATE = re.compile(r"\.(example|sample|template|dist|defaults|schema)$")
FILE_READERS = {"cat", "less", "more", "head", "tail", "bat", "batcat", "nl", "tac", "strings", "xxd", "od",
                "hexdump", "view", "sed", "awk", "gawk", "grep", "egrep", "fgrep", "rg", "ag", "sort", "uniq",
                "column", "jq", "yq", "dotenv", "base64", "cut", "paste", "tee", "diff", "cmp", "vimdiff"}
GREP_LIKE = {"grep", "egrep", "fgrep", "rg", "ag"}
DUMP_FILTERS = GREP_LIKE | {"wc"}
GUARD_FILE = "onbelay.config.json"


def env_file(path):
    base = os.path.basename(path.rstrip("/"))
    return bool(ENV_FILE.match(base)) and not ENV_TEMPLATE.search(base)


def names_only(cmd):
    """cut -d= -f1, or a grep that prints counts or file names: no values reach the screen."""
    args = cmd.argv[1:]
    if cmd.argv0 == "cut":
        joined = " ".join(args).replace(" ", "")
        return "-d=" in joined and re.search(r"-f1(\b|$)", joined) is not None and "-f1-" not in joined
    if cmd.argv0 in GREP_LIKE:
        flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
        return any(f in flags for f in "clLq") or any(a in ("--count", "--files-with-matches", "--quiet")
                                                      for a in args)
    return cmd.argv0 == "wc"


def guard_path(path):
    """onbelay.config.json, or the packs the guard reads."""
    norm = os.path.normpath(path).replace("\\", "/")
    parts = norm.split("/")
    if parts[-1] == GUARD_FILE:
        return True
    if ".onbelay" in parts and "bin" in parts:
        return True
    for idx, part in enumerate(parts):
        if part == "packs" and idx and parts[idx - 1] in ("bin", "scripts"):
            return True
    return False


def operands(cmd):
    return [w.value for w in cmd.words[1:] if not (w.literal and w.value.startswith("-") and w.value != "-")]


def core_checks(cmd, state):
    """Verdicts every project gets, whatever its packs: guard integrity, secrets on screen, wiping state."""
    out, name, ops = [], cmd.argv0, operands(cmd)
    # 1. turning the guard off
    targets = []
    if name in ("rm", "unlink", "shred", "truncate"):
        targets = ops
    elif name == "mv":
        targets = ops[:-1]
    targets += [t for op, t in getattr(cmd, "redirects", []) if op in (">", ">|", "&>")]
    if any(guard_path(t) for t in targets):
        out.append(("deny", "core", "local", "guard-off"))
    # 2. secrets printed to the screen
    if name in FILE_READERS and any(env_file(t) for t in ops):
        quiet = names_only(cmd) or (name == "sed" and any(a.startswith("-i") for a in cmd.argv[1:]))
        to_file = any(op in (">", ">>", ">|") for op, _ in getattr(cmd, "redirects", []))
        if not quiet and not to_file:
            out.append(("deny", "core", "unknown", "secrets"))
    dumper = (name in ("env", "printenv") and not ops) or \
        (name in ("export", "declare", "typeset") and all(a in ("-p", "-x", "-px", "-xp") for a in cmd.argv[1:])) or \
        (name == "set" and not cmd.argv[1:]) or (name == "compgen" and "-v" in cmd.argv[1:])
    if dumper and not getattr(cmd, "piped_out", False) and \
            not any(op in (">", ">>", ">|") for op, _ in getattr(cmd, "redirects", [])):
        out.append(("deny", "core", "unknown", "secrets"))
    if cmd.piped_from in DUMPERS and not names_only(cmd) and name not in DUMP_FILTERS:
        out.append(("deny", "core", "unknown", "secrets"))
    # 3. wiping the repository, its history or onbelay's state: ask
    if name == "rm" and any(re.match(r"^-[A-Za-z]*[rR]", a) or a == "--recursive" for a in cmd.argv[1:]):
        home = os.path.expanduser("~")
        cwd = state.get("cwd") or os.getcwd()
        for word in cmd.words[1:]:
            val = word.value
            if word.literal and val.startswith("-"):
                continue
            if not word.literal:
                out.append(("ask", "core", "unknown", "wipe"))
                break
            full = os.path.normpath(os.path.join(cwd, os.path.expanduser(val)))
            base = os.path.basename(full)
            if val in ("*", "./*") or full in ("/", home, cwd) or base in (".git", ".onbelay") or \
                    (full == os.path.dirname(cwd)):
                out.append(("ask", "core", "local", "wipe"))
                break
    return out


def git_wipe(sub, args):
    """git clean with -x (it would delete .onbelay), and git reset --hard to a remote branch: ask."""
    vals = [w.value for w in args]
    if sub == "clean":
        letters = "".join(v[1:] for v in vals if v.startswith("-") and not v.startswith("--"))
        forced = "f" in letters or "--force" in vals
        return forced and ("x" in letters or "X" in letters)
    if sub == "reset" and "--hard" in vals:
        refs = [v for v in vals if not v.startswith("-")]
        return any(v.startswith(("origin/", "upstream/")) or "@{u" in v for v in refs)
    return False


def judge_cmd(cmd, packs, config, state, raw):
    """Return ([(decision, pack, env, cls)], more Cmds to judge) for one simple command."""
    if cmd.opaque:
        if cmd.code is not None and getattr(cmd, "interp", False):
            return judge_code(cmd, packs)
        if gate_words(raw if cmd.code is None else cmd.code, packs):
            return [("deny", "-", "unknown", "opaque")], []
        return [], []
    orig = cmd
    env_text = "\n".join("%s=%s" % kv for kv in cmd.env_items)
    if cmd.nonliteral:
        if gate(cmd.text + "\n" + env_text, packs):
            return [("deny", "-", "unknown", "non-literal")], []
        first = cmd.words[0] if cmd.words else None
        if first is not None and any(p for p, k in word_parts(first, cmd.words_view) if k) and \
                word_could_be(first, cmd.words_view, sorted({a for p in packs for a in p.argv0})):
            return [("ask", "-", "unknown", "non-literal-verb")], []
        return [], []
    cmd = cmd.resolved(state["current"])
    argv_text = cmd.text
    plain = argv_text + "\n" + orig.text + "\n" + env_text
    out = core_checks(cmd, state)
    if verb_unknown(cmd):
        out.append(("ask", "-", "unknown", "non-literal-verb"))
    more = []
    if cmd.argv0 == "git":
        sub, args, _, shell = git_resolve(cmd, state)
        if git_wipe(sub, args):
            out.append(("ask", "core", "local", "wipe"))
        if sub == "rm" and any(guard_path(w.value) for w in args if not w.value.startswith("-")):
            out.append(("deny", "core", "local", "guard-off"))
        if shell is not None:
            more = expand(shell, cmd.overlay, cmd.ssh_host, 1)
        elif sub in ("checkout", "switch"):
            switched, target = checkout_target(args)
            if switched:
                state["current"] = target
        elif sub == "config":
            alias = config_alias(args)
            if alias:
                state["aliases"][alias[0]] = alias[1]
    wide = expanded(orig)
    for pack in packs:
        by_argv0 = cmd.argv0 in pack.argv0
        if prints_secret(orig, pack):
            out.append(("deny", pack.name, "unknown", "secrets"))
            continue
        if not by_argv0 and not any(rx.search(plain) for rx in pack.text):
            continue
        text = pack_text(pack, cmd, by_argv0)
        env = pack_env(pack, cmd, text, by_argv0, config, state)
        if any(rx.search(text) or rx.search(wide) or rx.search(orig.text) for rx in pack.secrets):
            out.append(("deny", pack.name, env, "secrets"))
            continue
        merge = pack.extract == "git-ref" and (
            (cmd.argv0 in ("gh", "glab") and forge_merge(cmd, config)) or
            (cmd.argv0 in HTTP_CLIENTS and MERGE_URL.search(argv_text) and http_is_write(cmd)))
        if any(rx.search(text) or rx.search(wide) for rx in pack.deny) or merge:
            out.append(("deny", pack.name, env, "deny-rule"))
            continue
        if by_argv0 and cmd.argv0 in INFRA_CLIS:
            found = infra_verdict(cmd, config)
            if found:
                out.append((MATRIX[found[0]][found[1]], pack.name, found[0], found[1]))
            continue
        if by_argv0 and cmd.argv0 in MIGRATION_CLIS:
            found = migration_verdict(cmd, config)
            if found:
                env, cls = found
                if env == "config-file":
                    # a production signal outranks a local declaration of config-file databases
                    env = "production" if prod_signal(cmd, config) else config_file_env(config)
                if env == "config-file":
                    out.append(("ask", pack.name, "config-file", cls))
                else:
                    out.append((MATRIX[env][cls], pack.name, env, cls))
                continue
            if no_db_call(cmd):
                continue
            # a verb the table does not know: the generic target rule below judges it
        cls = "read" if any(rx.search(argv_text) for rx in pack.read) else "write"
        if cls == "read" and cmd.argv0 in SQL_CLIENTS:
            cls = sql_cls(cmd)
        elif cls == "read" and cmd.argv0 == "curl" and not curl_is_read(cmd):
            cls = "write"
        out.append((MATRIX[env][cls], pack.name, env, cls))
    return out, more


# commands that run text from elsewhere (scripts, recipes, containers) or are checked for every project
FOLLOW = re.compile(r"(?i)(^|[\s;&|(])(npm|pnpm|yarn|bun|make|gmake|docker|docker-compose|podman|rm|unlink|"
                    r"shred|truncate|mv|cat|less|more|head|tail|bat|batcat|nl|tac|strings|xxd|od|sed|awk|grep|"
                    r"egrep|fgrep|rg|ag|sort|cut|env|printenv|export|declare|typeset|set|compgen|manage\.py|"
                    r"python[0-9.]*)(\s|$)|>|onbelay\.config\.json|\.env")


def judge(command, config, cwd):
    """Return (decision, pack, env, cls) for a shell command."""
    if len(command.encode("utf-8", "replace")) > MAX_BYTES:
        return ("ask", "-", "unknown", "too-long")
    packs = load_packs(config, cwd)
    set_interest(packs)
    _CTX["cwd"], _CTX["files"], _CTX["follows"] = cwd, {}, 0
    hit = gate(command, packs)
    if not hit and "$" not in command and "`" not in command and not FOLLOW.search(command):
        return ("allow", "-", "-", "-")
    try:
        queue = expand(command, {}, None, 0)
        state = {"current": current_branch(cwd), "aliases": {}, "cwd": cwd}
        verdicts, seen = [], 0
        while queue:
            seen += 1
            if seen > MAX_CMDS:
                raise ParseError("too many commands")
            found, more = judge_cmd(queue.pop(0), packs, config, state, command)
            verdicts.extend(found)
            queue[0:0] = more
    except FollowError:
        return ("ask", "-", "unknown", "too-many-follows")
    except ParseError:
        return ("deny", "-", "unknown", "unparsed") if hit else ("allow", "-", "-", "-")
    if not verdicts:
        return ("allow", "-", "-", "-")
    return max(verdicts, key=lambda v: SEVERITY[v[0]])


MCP_FAMILIES = (
    ("tracker", ("linear", "jira", "clickup", "atlassian", "asana", "notion", "trello", "monday", "confluence")),
    ("payments", ("stripe",)),
    ("forge", ("github", "gitlab")),
    ("db", ("supabase", "neon", "planetscale", "postgres", "postgresql", "mysql", "mongodb", "turso", "cockroach",
            "cockroachdb", "database")),
    ("infra", ("vercel", "netlify", "railway", "fly", "flyio", "render", "aws", "gcp", "azure", "cloudflare",
               "heroku", "digitalocean", "kubernetes")),
)
MCP_READ = {"list", "get", "retrieve", "search", "describe", "fetch", "read", "find", "show", "count", "explain",
            "inspect", "check", "whoami", "view", "resolve", "download", "export", "diff", "compare", "lookup",
            "preview", "status", "logs", "query_logs", "aggregate", "analyze", "validate", "estimate"}
MCP_SQL = {"execute_sql", "run_sql", "query", "execute_query", "run_query", "sql", "db_query", "run_sql_transaction",
           "execute"}
TESTY = re.compile(r"(?i)(^|[^a-z])(test|testing|dev|development|preview|staging|stage|feat|feature|sandbox|ci|pr)"
                   r"([^a-z]|$)")


def mcp_split(tool):
    """(server tokens, verb in snake case) for mcp__<server>__<verb>."""
    parts = tool.split("__")
    server = "__".join(parts[1:-1]) if len(parts) > 2 else (parts[1] if len(parts) > 1 else "")
    verb = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", parts[-1]).lower().replace("-", "_")
    return [t for t in re.split(r"[^a-z0-9]+", server.lower()) if t], verb


def mcp_family(tokens):
    for family, names in MCP_FAMILIES:
        for name in names:
            if name in tokens:
                return family, name
    return None, None


def mcp_strings(value, out):
    """Every string in a tool input, nested lists and objects included."""
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for item in value.values():
            mcp_strings(item, out)
    elif isinstance(value, list):
        for item in value:
            mcp_strings(item, out)
    return out


def mcp_arg(args, *names):
    if not isinstance(args, dict):
        return None
    for key, value in args.items():
        if re.sub(r"[^a-z]", "", key.lower()) in names and isinstance(value, (str, bool)):
            return value
    return None


def mcp_verdict(tool, args, config):
    """(decision, family, env, cls) for a connector tool of a known family, else None."""
    tokens, verb = mcp_split(tool)
    family, name = mcp_family(tokens)
    if family is None:
        return None
    if family == "tracker":
        return ("allow", family, "-", "-")
    words = verb.split("_")
    configured = config["protect"].get("mcp_env", {})
    override = configured.get(name) or configured.get(family)
    read = (words[0] in MCP_READ or verb in MCP_READ) and not verb.startswith("get_or_create")
    if family == "forge":
        branch = mcp_arg(args, "branch", "ref", "head")
        if words[0] in ("merge", "accept") or verb in ("enable_auto_merge", "enable_pull_request_auto_merge"):
            env, cls = "production", "write"
        elif "delete" in words and any(w in words for w in ("repository", "repo")):
            env, cls = "production", "write"
        elif verb in ("push_files", "create_or_update_file", "delete_file", "delete_branch", "update_ref"):
            target = branch if isinstance(branch, str) else None
            env = "production" if target is None or protected(target, config) else "local"
            cls = "write"
        else:
            return ("allow", family, "-", "-")
        env = override or env
        return (MATRIX[env][cls], family, env, cls)
    sql_verb = verb in MCP_SQL or (any(w in ("query", "sql") for w in words) and verb not in MCP_READ)
    if family == "db" and sql_verb:
        texts = [v for k, v in (args or {}).items() if isinstance(v, str) and
                 re.sub(r"[^a-z]", "", k.lower()) in ("query", "sql", "statement", "sqls", "queries")]
        if not texts and verb in MCP_SQL:
            texts = mcp_strings(args or {}, [])
        if texts:
            cls = "read" if all(sql_is_read(t, "psql") for t in texts) else "write"
        else:
            cls = "read" if read else "write"
    elif family == "db" and "branch" in words and words[0] == "create":
        return ("allow", family, "test", "write")
    elif read:
        if family == "infra":
            return ("allow", family, "-", "read")
        cls = "read"
    else:
        cls = "write"
    if override:
        env = override
    elif family == "payments":
        text = json.dumps(args or {})
        env = "test" if re.search(r"\b[sr]k_test_|\"livemode\":\s*false", text) else "production"
    elif family == "db":
        branch = mcp_arg(args, "branch", "branchid", "branchname", "branchref")
        env = "test" if isinstance(branch, str) and TESTY.search(branch) else "production"
        if "merge" in words or "promote" in words:
            env = "production"
    else:
        target = mcp_arg(args, "target", "environment", "env", "environmentname", "prod", "production")
        if target is True or (isinstance(target, str) and target.lower() in ("production", "prod")):
            env = "production"
        elif isinstance(target, str) and target.lower() in ("staging", "stage"):
            env = "staging"
        elif isinstance(target, str) and TESTY.search(target):
            env = "test"
        else:
            env = "unknown"
    return (MATRIX[env][cls], family, env, cls)


def judge_mcp(tool, config, cwd, args=None):
    best = ("allow", "-", "-", "-")
    family = mcp_verdict(tool, args, config)
    if family is not None:
        best = family
    low = tool.lower()
    for pack in load_packs(config, cwd):
        if family is not None and pack.builtin:
            continue  # the family rules above already judged this connector
        if not any(fnmatch.fnmatchcase(low, g.lower()) for g in pack.mcp):
            continue
        cls = "read" if any(fnmatch.fnmatchcase(low, g.lower()) for g in pack.mcp_read) else "write"
        env = config["protect"].get("mcp_env", {}).get(pack.name, "production")
        verdict = (MATRIX[env][cls], pack.name, env, cls)
        if SEVERITY[verdict[0]] > SEVERITY[best[0]]:
            best = verdict
    return best


# ---------- config ----------

def project_config(start):
    """(root, config, error). No config file: root None, nothing is judged."""
    root = _lib.find_root(start=start)
    if not root:
        return None, None, None
    try:
        return root, _lib.load_config(root), None
    except Exception as exc:  # a config that exists but does not load fails closed
        return root, None, str(exc) or exc.__class__.__name__


# ---------- hook ----------

HINTS = {
    "unparsed": "The command did not parse after a guarded word was seen; rewrite it plainly.",
    "non-literal": "The program name is computed at run time, so it cannot be judged; spell it out.",
    "opaque": "A shell or eval would read its code from input the guard cannot see; run the commands directly.",
    "too-long": "The command is over 64 KiB, so it was not judged; split it or put it in a reviewed script.",
    "secrets": "This prints or reads stored credentials; agents never do that.",
    "deny-rule": "Merges, protected pushes and pattern kills are the human's; park a card and move on.",
    "guard-off": "This would delete or empty the guard's own config or packs; a human changes those.",
    "wipe": "This would delete the repository, its history or onbelay's state; a human confirms that.",
    "guard-edit": "This edits the guard's own config, packs or hooks; a human confirms that.",
    "config-file": "The database is named only in a config file the guard does not read; a human confirms it, "
                   "or set guard.config_file_databases to local.",
    "too-many-follows": "The scripts or recipes this runs go deeper than the guard follows; run the steps directly.",
    "code": "Code here starts a process or a network call that names a guarded tool; a human confirms it.",
}


def reason_for(verdict, what):
    decision, pack, env, cls = verdict
    head = "%s protect: %s (%s, env %s, %s)" % (_lib.KIT, decision, pack, env, cls)
    if cls in HINTS:
        hint = HINTS[cls]
    elif decision == "deny":
        hint = "Writes to production (or an unknown environment) are the human's call; park a card and move on."
    else:
        hint = "This needs a human yes."
    return "%s: %s %s" % (head, _lib.redact(what)[:200], hint)


def config_reason(error):
    return ("%s protect: deny: %s does not load (%s). Every shell and MCP call is refused until the file "
            "is fixed; edit it, then run validate.py config." % (_lib.KIT, _lib.CONFIG_NAME, _lib.redact(error)[:300]))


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


def cmd_hook():
    data, raw = _lib.read_hook_input()
    if data is None:
        root, config, error = project_config(os.getcwd())
        if root and (error or triggered(raw, load_packs(config, root))):
            _lib.emit_json(deny_json("%s protect: hook input did not parse; denied." % _lib.KIT))
        return 0
    try:
        return hook_body(data)
    except Exception as exc:  # fail closed when a guarded word is present
        sys.stderr.write("protect: %s\n" % exc)
        try:
            root, config, error = project_config(data.get("cwd") or os.getcwd())
            if not root:
                return 0
            guarded = error or triggered(raw, load_packs(config, root))
        except Exception:
            guarded = True
        if guarded:
            _lib.emit_json(deny_json("%s protect: internal error; denied to be safe." % _lib.KIT))
        return 0


FILE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")


def hook_path(path):
    """Files that wire the guard in: hook settings and git hooks."""
    norm = path.replace("\\", "/")
    return os.path.basename(norm) == "hooks.json" or "/.git/hooks/" in "/" + norm or \
        "/onbelay-hooks/" in "/" + norm or \
        norm.endswith((".claude/settings.json", ".claude/settings.local.json"))


def judge_file(tool, payload):
    """Edits to the guard's config, packs or hooks ask; reading an environment file is refused."""
    payload = payload if isinstance(payload, dict) else {}
    path = payload.get("file_path") or payload.get("notebook_path") or payload.get("path") or ""
    if not isinstance(path, str) or not path:
        return ("allow", "-", "-", "-"), path
    if tool == "Read":
        return (("deny", "core", "unknown", "secrets") if env_file(path) else ("allow", "-", "-", "-")), path
    if guard_path(path) or hook_path(path):
        return ("ask", "core", "local", "guard-edit"), path
    return ("allow", "-", "-", "-"), path


def hook_body(data):
    cwd = data.get("cwd") or os.getcwd()
    tool = data.get("tool_name") or ""
    if tool not in SHELL_TOOLS and tool not in FILE_TOOLS and tool != "Read" and not tool.startswith("mcp__"):
        return 0
    root, config, error = project_config(cwd)
    if not root:
        return 0
    if error and (tool in FILE_TOOLS or tool == "Read"):
        return 0  # the editor stays free so a broken config can be fixed
    if error:
        _lib.emit_json(deny_json(config_reason(error)))
        return 0
    if tool in SHELL_TOOLS:
        payload = data.get("tool_input")
        what = payload.get("command", "") if isinstance(payload, dict) else ""
        what = what if isinstance(what, str) else json.dumps(what)
        verdict = judge(what, config, cwd)
    elif tool in FILE_TOOLS or tool == "Read":
        verdict, what = judge_file(tool, data.get("tool_input"))
        what = "%s %s" % (tool, what)
    else:
        what = tool
        verdict = judge_mcp(tool, config, cwd, data.get("tool_input"))
    decision = verdict[0]
    if decision == "allow":
        return 0
    reason = reason_for(verdict, what)
    state = _lib.state_dir(root)
    if decision == "ask" and _lib.away_active(state):
        card = away_card(root, verdict, what)
        decision = "deny"
        where = os.path.relpath(card, root) if card else "no card"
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
    root, config, error = project_config(os.getcwd())
    if not root:
        print("allow - - no-config")
        return 0
    if error:
        sys.stderr.write("protect: %s\n" % error)
        print("deny - - config-invalid")
        return 1
    verdict = judge(command, config, os.getcwd())
    decision = verdict[0]
    if decision == "ask" and _lib.away_active(_lib.state_dir(root)):
        decision = "deny"
    print("%s %s %s %s" % (decision, verdict[1], verdict[2], verdict[3]))
    return {"allow": 0, "deny": 1, "ask": 3}[decision]


def cmd_pre_push():
    if os.environ.get(ALLOW_PUSH) == "1":
        return 0
    root, config, error = project_config(os.getcwd())
    if not root:
        return 0
    if error:
        sys.stderr.write("%s protect: %s does not load (%s); push refused.\n" % (_lib.KIT, _lib.CONFIG_NAME, error))
        return 1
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
