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
ENV_RANK = {"local": 0, "test": 0, "staging": 1, "production": 2, "unknown": 2}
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
        # variables whose value is a secret: the pack's vars plus names its secrets rules spell out
        names = set(v for v in self.vars if re.search(r"KEY|SECRET|PASSWORD|TOKEN|URL|DSN", v))
        for rx in data.get("secrets", []):
            names.update(re.findall(r"[A-Z][A-Z0-9]*_[A-Z0-9_]+|PG[A-Z]+", rx))
        self.secret_names = sorted(names)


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
        if target == "skip":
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
                st["target"] = "skip"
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
        if lead in ("export", "readonly", "declare", "typeset", "local"):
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
        return Cmd(words, overlay, ssh_host, xargs=xargs, piped_from=piped, words_view=base, **kw)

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


def parse_uri(rest, hosts, services):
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
    qpos = tail.find("?")
    if qpos != -1:
        for pair in tail[qpos + 1:].split("#")[0].split("&"):
            key, _, val = pair.partition("=")
            key, val = key.lower(), unquote(val)
            if key in ("host", "hostaddr"):
                hosts.extend(val.split(","))
            elif key == "service":
                services.append(val)


def scan_conn(value, hosts, services):
    for match in DB_URL.finditer(value):
        parse_uri(match.group(1), hosts, services)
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


def classify_host(host, config, over_ssh):
    host = host.lower().strip().strip("[]")
    hosts = config["protect"].get("hosts", {})
    for env in ("production", "staging"):
        if any(fnmatch.fnmatchcase(host, g.lower()) for g in hosts.get(env, [])):
            return env
    local = list(hosts.get("local", [])) + _lib.ALWAYS_LOCAL_HOSTS
    if host == "" or host.startswith("/") or host.startswith("@") or \
            any(fnmatch.fnmatchcase(host, g.lower()) for g in local):
        return "unknown" if over_ssh else "local"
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


def url_host_env(pack, cmd, by_argv0, config):
    hosts, services = [], []
    for val in cmd.argv:
        scan_conn(val, hosts, services)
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
        scan_conn(val, hosts, services)
    for var in list(pack.vars) + [v for v in PG_HOST_VARS + ("PGDATABASE",) if v not in pack.vars]:
        val = env_value(cmd, var, by_argv0)
        if not val or (explicit and val == UNKNOWN_VALUE):
            continue
        if "://" in val or "=" in val:
            scan_conn(val, hosts, services)
        elif var != "PGDATABASE":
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
        return "unknown" if cmd.ssh_host else "local"
    return worst([classify_host(h, config, bool(cmd.ssh_host)) for h in hosts])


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
    if low[:2] in (["pr", "merge"], ["mr", "merge"], ["mr", "accept"]):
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
                  "rails", "rake"}
MIGRATION_VALUE_FLAGS = {"--db-url", "--url", "--from-url", "--to-url", "--file", "-f", "--schema", "--env",
                         "--status", "--project-ref", "--project-id", "--name", "--config", "-c", "--workdir",
                         "--password", "-p", "-x", "-m", "--message", "-n", "--to", "--from", "--knexfile",
                         "--migrations-path", "--seeders-path", "--options-path", "--url-env", "--output", "-o"}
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
    return worst([classify_host(h, config, bool(cmd.ssh_host)) for h in hosts])


def migration_target(cmd, flags, url_flags, env_names, config, default="unknown"):
    """A flag naming the database wins, then a variable (line, then the hook's environment), else default."""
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
    return default


def named_env(value):
    """An environment named by --env or RAILS_ENV: production and staging count; unknown if unresolved."""
    if value is None:
        return None
    if value == UNKNOWN_VALUE or "$" in value or "`" in value:
        return "unknown"
    low = value.lower()
    if low in ("production", "prod"):
        return "production"
    if low in ("staging", "stage"):
        return "staging"
    return "local"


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
        return migration_target(cmd, flags, ["--url", "--from-url", "--to-url"], ["DATABASE_URL"], config), cls
    if tool == "drizzle-kit":
        cls = {"push": "write", "migrate": "write", "drop": "write", "pull": "read", "introspect": "read",
               "studio": "read"}.get(first)
        if cls is None:
            return None
        return migration_target(cmd, flags, ["--url"], ["DATABASE_URL"], config), cls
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
        env = migration_target(cmd, flags, ["--url"], ["DATABASE_URL"], config)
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
        return migration_target(cmd, flags, [], ["DATABASE_URL"], config), cls
    if tool == "flyway":
        verb = next((v for v in verbs if not v.startswith("-")), "")
        cls = {"migrate": "write", "clean": "write", "repair": "write", "baseline": "write", "undo": "write",
               "info": "read", "validate": "read"}.get(verb)
        if cls is None:
            return None
        return migration_target(cmd, flags, ["-url"], ["FLYWAY_URL"], config), cls
    if tool in ("rails", "rake"):
        tasks = [v for v in verbs if v.startswith("db:")]
        if not tasks:
            return None
        cls = "read" if all(t in RAILS_READ for t in tasks) else "write"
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
        return worst(envs), cls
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
    out = []
    if verb_unknown(cmd):
        out.append(("ask", "-", "unknown", "non-literal-verb"))
    more = []
    if cmd.argv0 == "git":
        sub, args, _, shell = git_resolve(cmd, state)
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
        if by_argv0 and cmd.argv0 in MIGRATION_CLIS:
            found = migration_verdict(cmd, config)
            if found:
                out.append((MATRIX[found[0]][found[1]], pack.name, found[0], found[1]))
            continue
        cls = "read" if any(rx.search(argv_text) for rx in pack.read) else "write"
        if cls == "read" and cmd.argv0 in SQL_CLIENTS:
            cls = sql_cls(cmd)
        elif cls == "read" and cmd.argv0 == "curl" and not curl_is_read(cmd):
            cls = "write"
        out.append((MATRIX[env][cls], pack.name, env, cls))
    return out, more


def judge(command, config, cwd):
    """Return (decision, pack, env, cls) for a shell command."""
    if len(command.encode("utf-8", "replace")) > MAX_BYTES:
        return ("ask", "-", "unknown", "too-long")
    packs = load_packs(config, cwd)
    set_interest(packs)
    hit = gate(command, packs)
    if not hit and "$" not in command and "`" not in command:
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
    except ParseError:
        return ("deny", "-", "unknown", "unparsed") if hit else ("allow", "-", "-", "-")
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


def hook_body(data):
    cwd = data.get("cwd") or os.getcwd()
    tool = data.get("tool_name") or ""
    if tool not in SHELL_TOOLS and not tool.startswith("mcp__"):
        return 0
    root, config, error = project_config(cwd)
    if not root:
        return 0
    if error:
        _lib.emit_json(deny_json(config_reason(error)))
        return 0
    if tool in SHELL_TOOLS:
        payload = data.get("tool_input")
        what = payload.get("command", "") if isinstance(payload, dict) else ""
        what = what if isinstance(what, str) else json.dumps(what)
        verdict = judge(what, config, cwd)
    else:
        what = tool
        verdict = judge_mcp(tool, config, cwd)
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
