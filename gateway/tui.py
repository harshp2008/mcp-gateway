#!/usr/bin/env python3
"""Questions in the terminal for `mcp-gateway setup` (stdlib only, so the 32-bit ARM hub needs nothing extra).

Three ways to answer, checked in this order for every question:
  1. an answer given up front: a command-line flag (`--name hub1`), `--set key=value`, or a line in an answers
     file (`--answers FILE`, see load_answers). It is used as is and printed, never asked again;
  2. no terminal, or `--yes` / `--non-interactive`: the question's default (printed). A question with no default
     (for example a pairing code) stops with AnswerError naming the flag that gives it;
  3. a terminal: an arrow-key menu (Up/Down or j/k, a digit to jump, Enter to choose) drawn in place with plain
     ANSI codes in cbreak mode, or, where the terminal cannot do that (TERM=dumb, no termios, MCPGW_PLAIN=1), a
     numbered list and a typed choice. Text questions are ordinary line prompts; Enter takes the default.

Prompts and keys go through /dev/tty, not stdin/stdout, so `curl ... | bash` (stdin = the script) and
`mcp-gateway setup > log` still ask on the terminal. Over `ssh host mcp-gateway setup hub` without -t there is no
/dev/tty: that counts as "no terminal".

Ctrl-C or Ctrl-D in a question raises Abort (setup then says what is kept and how to go on).
"""
import json
import os
import re
import sys

try:
    import termios
    import tty as _ttymod
    import select
except ImportError:          # not a POSIX terminal (Windows): the numbered fallback is used
    termios = None


class Abort(Exception):
    """The person stopped setup (Ctrl-C / Ctrl-D in a question)."""


class AnswerError(Exception):
    """A non-interactive answer is missing or not one of the allowed values."""


TRUE = {"y", "yes", "true", "1", "on"}
FALSE = {"n", "no", "false", "0", "off"}


# An answer key in one form (--add-laptop and add_laptop are the same).
def norm_key(k):
    return re.sub(r"[^a-z0-9]+", "_", str(k).strip().lower()).strip("_")


def load_answers(path, role=None):
    """Answers file -> {key: value-as-text}.

    Two formats, chosen by the first character:
      JSON:  {"name": "hub1", "access": "tailnet", "laptop": {"code": "ABCD-EFGH"}}
      lines: `key = value` (or `key: value`), `#` comments, optional `[hub]` / `[laptop]` / `[app]` sections.
    Keys in a section (or a nested JSON object) named after a role apply only to that role and win over the top
    level. Keys are case-insensitive; `-` and `_` are the same.
    """
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    out, scoped = {}, {}
    if raw.lstrip().startswith("{"):
        try:
            data = json.loads(raw)
        except ValueError as e:
            raise AnswerError(f"answers file {path}: not valid JSON ({e})")
        if not isinstance(data, dict):
            raise AnswerError(f"answers file {path}: must be a JSON object")
        for k, v in data.items():
            if isinstance(v, dict):
                scoped.setdefault(norm_key(k), {}).update({norm_key(a): _text(b) for a, b in v.items()})
            else:
                out[norm_key(k)] = _text(v)
    else:
        section = None
        for n, line in enumerate(raw.splitlines(), 1):
            line = line.strip()
            if not line or line.startswith(("#", ";")):
                continue
            m = re.fullmatch(r"\[([A-Za-z0-9_-]+)\]", line)
            if m:
                section = norm_key(m.group(1))
                continue
            m = re.fullmatch(r"([A-Za-z0-9_.-]+)\s*[=:]\s*(.*)", line)
            if not m:
                raise AnswerError(f"answers file {path}, line {n}: expected `key = value`, got {line[:60]!r}")
            v = m.group(2).strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            (scoped.setdefault(section, {}) if section else out)[norm_key(m.group(1))] = v
    if role and norm_key(role) in scoped:
        out.update(scoped[norm_key(role)])
    return out


def _text(v):
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, list):
        return ",".join(_text(x) for x in v)
    return "" if v is None else str(v)


# One choice in a menu.
class Option:
    def __init__(self, value, label, detail=""):
        self.value, self.label, self.detail = value, label, detail

    # A choice from an Option, a tuple or a plain value.
    @classmethod
    def of(cls, x):
        if isinstance(x, Option):
            return x
        if isinstance(x, (tuple, list)):
            return cls(*x)
        return cls(x, str(x))


class Terminal:
    """/dev/tty for reading keys and writing prompts."""

    def __init__(self, fin, fout):
        self.fin, self.fout = fin, fout

    # The controlling terminal, if there is one (works under `curl | bash`).
    @classmethod
    def open(cls):
        if os.environ.get("MCPGW_NO_TTY"):
            return None
        try:
            fin = open("/dev/tty", "rb", buffering=0)
            fout = open("/dev/tty", "w", encoding="utf-8", errors="replace")
        except OSError:
            return None
        return cls(fin, fout)

    # Can the arrow-key menus be drawn here?
    def can_draw(self):
        if termios is None or os.environ.get("MCPGW_PLAIN") or os.environ.get("TERM", "") in ("", "dumb"):
            return False
        try:
            termios.tcgetattr(self.fin.fileno())
            return True
        except (termios.error, OSError, ValueError):
            return False

    def width(self):
        """Columns of the terminal; a terminal that reports no size (0, as some pseudo-terminals do) counts as 80."""
        try:
            cols = os.get_terminal_size(self.fout.fileno()).columns
        except (OSError, ValueError):
            cols = 0
        if not cols:
            try:
                cols = int(os.environ.get("COLUMNS") or 0)
            except ValueError:
                cols = 0
        return max(20, cols or 80)

    # Write to the terminal.
    def write(self, s):
        self.fout.write(s)
        self.fout.flush()

    def readline(self):
        """A line typed at the terminal (cooked mode); EOF (Ctrl-D) -> Abort."""
        buf = b""
        while True:
            try:
                c = self.fin.read(1)
            except KeyboardInterrupt:
                raise Abort()
            if not c:
                if buf:
                    break
                raise Abort()
            if c == b"\n":
                break
            buf += c
        return buf.decode("utf-8", errors="replace").rstrip("\r")

    # Read a line without echoing it.
    def read_secret(self, prompt):
        fd = self.fin.fileno()
        self.write(prompt)
        old = None
        if termios is not None:
            try:
                old = termios.tcgetattr(fd)
                new = termios.tcgetattr(fd)
                new[3] &= ~termios.ECHO
                termios.tcsetattr(fd, termios.TCSADRAIN, new)
            except (termios.error, OSError):
                old = None
        try:
            return self.readline()
        finally:
            if old is not None:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)
            self.write("\n")

    def keys(self):
        """Context manager: cbreak mode without echo; yields a function that returns one key name."""
        term = self

        class _Keys:
            def __enter__(self_k):
                fd = term.fin.fileno()
                self_k.fd = fd
                self_k.old = termios.tcgetattr(fd)
                _ttymod.setcbreak(fd)
                new = termios.tcgetattr(fd)
                new[3] &= ~(termios.ECHO | termios.ISIG)    # Ctrl-C arrives as a key: the menu ends cleanly (Abort)
                termios.tcsetattr(fd, termios.TCSADRAIN, new)
                term.write("\x1b[?25l")          # hide the cursor while the menu is up
                return self_k.read

            def read(self_k):
                fd = self_k.fd
                c = os.read(fd, 1)
                if not c or c == b"\x04":
                    return "eof"
                if c == b"\x03":
                    return "interrupt"
                if c in (b"\r", b"\n"):
                    return "enter"
                if c == b" ":
                    return "space"
                if c == b"\x1b":
                    seq = b""
                    while select.select([fd], [], [], 0.05)[0]:
                        seq += os.read(fd, 1)
                        if len(seq) >= 2 and (seq[-1:].isalpha() or seq[-1:] == b"~"):
                            break
                    return {b"[A": "up", b"OA": "up", b"[B": "down", b"OB": "down", b"[H": "home", b"OH": "home",
                            b"[F": "end", b"OF": "end", b"[1~": "home", b"[4~": "end"}.get(seq, "esc")
                try:
                    return c.decode()
                except UnicodeDecodeError:
                    return "?"

            def __exit__(self_k, *exc):
                termios.tcsetattr(self_k.fd, termios.TCSADRAIN, self_k.old)
                term.write("\x1b[?25h")
                return False

        return _Keys()


class UI:
    """All questions and messages of a setup run."""

    def __init__(self, answers=None, interactive=None, out=None, term=None, color=None):
        self.answers = {norm_key(k): v for k, v in (answers or {}).items()}
        self.used = set()
        self.out = out or sys.stdout
        if term is None and interactive is not False:
            term = Terminal.open()
        self.term = term
        self.interactive = bool(term) if interactive is None else (bool(interactive) and term is not None)
        if color is None:
            color = (hasattr(self.out, "isatty") and self.out.isatty() and not os.environ.get("NO_COLOR")
                     and os.environ.get("TERM", "") not in ("", "dumb"))
        self.color = color
        enc = (getattr(self.out, "encoding", "") or "").lower()
        self.fancy = "utf" in enc

    # ------------------------------------------------------------------ output
    def _c(self, code, s):
        return f"\x1b[{code}m{s}\x1b[0m" if self.color else s

    # Print a line.
    def say(self, s=""):
        print(s, file=self.out, flush=True)

    # A heading for a whole task.
    def title(self, s):
        self.say("")
        self.say(self._c("1", s))

    # A heading for one step.
    def step(self, s):
        self.say("")
        self.say(self._c("1;36", ("── " if self.fancy else "-- ") + s))

    # Something that worked.
    def ok(self, s):
        self.say(self._c("32", "  ✓ " if self.fancy else "  ok ") + s)

    # Something to look at.
    def warn(self, s):
        self.say(self._c("33", "  ! " if self.fancy else "  warn ") + s)

    # Something that failed.
    def bad(self, s):
        self.say(self._c("31", "  ✗ " if self.fancy else "  FAIL ") + s)

    # Indented explanation.
    def note(self, s):
        for line in s.splitlines() or [""]:
            self.say("    " + line)

    def _echo_answer(self, question, shown, source):
        self.say(f"  {question}: {self._c('1', shown)}" + (f"  ({source})" if source else ""))

    # ------------------------------------------------------------------ answers given up front
    # The answer supplied on the command line or in an answers file, if any.
    def given(self, key):
        k = norm_key(key)
        if k in self.answers:
            self.used.add(k)
            return self.answers[k]
        return None

    # Supplied answers that no question asked for.
    def unused(self):
        return sorted(set(self.answers) - self.used)

    # ------------------------------------------------------------------ questions
    def choose(self, key, question, options, default=None):
        """One of options (values, (value, label[, detail]) or Option). Returns the value."""
        opts = [Option.of(o) for o in options]
        if not opts:
            raise ValueError("no options")
        g = self.given(key)
        if g is not None:
            o = self._match(opts, g)
            if o is None:
                raise AnswerError(f"{key}={g!r} is not one of: {', '.join(str(x.value) for x in opts)}")
            self._echo_answer(question, o.label, "given")
            return o.value
        di = next((i for i, o in enumerate(opts) if o.value == default), None)
        if not self.interactive:
            if di is None:
                raise AnswerError(f"no answer for {key!r} ({question}). Give it with --{key.replace('_', '-')} "
                                  f"VALUE (one of: {', '.join(str(x.value) for x in opts)})")
            self._echo_answer(question, opts[di].label, "default")
            return opts[di].value
        if di is None:
            di = 0
        if self.term.can_draw():
            i = self._menu(question, opts, di)
        else:
            i = self._numbered(question, opts, di)
        return opts[i].value

    @staticmethod
    def _match(opts, g):
        t = str(g).strip().lower()
        for o in opts:
            if str(o.value).lower() == t:
                return o
        if t.isdigit() and 1 <= int(t) <= len(opts):
            return opts[int(t) - 1]
        hits = [o for o in opts if o.label.lower().startswith(t)] if t else []
        return hits[0] if len(hits) == 1 else None

    def _fit(self, s):
        w = self.term.width() - 1
        return s if len(s) <= w else s[:max(1, w - 1)] + ("…" if self.fancy else ">")

    def _menu_lines(self, question, opts, cur, checked=None):
        arrow = "❯" if self.fancy else ">"
        lines = [self._c("1", "? " + question)]
        for i, o in enumerate(opts):
            box = ""
            if checked is not None:
                box = ("[x] " if o.value in checked else "[ ] ")
            text = self._fit(f"  {arrow if i == cur else ' '} {box}{o.label}" + (f"  - {o.detail}" if o.detail else ""))
            lines.append(self._c("7" if i == cur else "0", text) if self.color else text)
        hint = ("Up/Down to move, Space to tick, Enter when done" if checked is not None
                else "Up/Down to move, Enter to choose")
        lines.append(self._c("2", "  " + hint))
        return lines

    def _draw(self, lines, prev):
        if prev:
            self.term.write(f"\x1b[{prev}F\x1b[J")
        self.term.write("\n".join(lines) + "\n")
        return len(lines)

    def _menu(self, question, opts, cur, checked=None):
        prev = 0
        try:
            with self.term.keys() as key:
                while True:
                    prev = self._draw(self._menu_lines(question, opts, cur, checked), prev)
                    k = key()
                    if k in ("up", "k"):
                        cur = (cur - 1) % len(opts)
                    elif k in ("down", "j", "\t"):
                        cur = (cur + 1) % len(opts)
                    elif k == "home":
                        cur = 0
                    elif k == "end":
                        cur = len(opts) - 1
                    elif k.isdigit() and 1 <= int(k) <= min(9, len(opts)):
                        cur = int(k) - 1
                        if checked is None:
                            break
                    elif k == "space" and checked is not None:
                        v = opts[cur].value
                        checked.symmetric_difference_update({v})
                    elif k == "enter":
                        break
                    elif k in ("eof", "interrupt"):
                        raise Abort()
        except KeyboardInterrupt:
            raise Abort()
        finally:
            if prev:
                self.term.write(f"\x1b[{prev}F\x1b[J")
        if checked is None:
            self.term.write(f"{self._c('1', '? ' + question)} {opts[cur].label}\n")
        else:
            shown = ", ".join(o.label for o in opts if o.value in checked) or "none"
            self.term.write(f"{self._c('1', '? ' + question)} {shown}\n")
        return cur

    def _numbered(self, question, opts, cur):
        self.term.write(f"? {question}\n")
        for i, o in enumerate(opts, 1):
            self.term.write(f"  {i}) {o.label}" + (f"  - {o.detail}" if o.detail else "") + "\n")
        while True:
            self.term.write(f"Choose 1-{len(opts)} [{cur + 1}]: ")
            a = self.term.readline().strip()
            if not a:
                return cur
            o = self._match(opts, a)
            if o is not None:
                return opts.index(o)
            self.term.write(f"  Please type a number from 1 to {len(opts)}.\n")

    # A yes/no question.
    def confirm(self, key, question, default=False):
        g = self.given(key)
        if g is not None:
            t = str(g).strip().lower()
            if t not in TRUE | FALSE:
                raise AnswerError(f"{key}={g!r}: expected yes or no")
            self._echo_answer(question, "yes" if t in TRUE else "no", "given")
            return t in TRUE
        if not self.interactive:
            self._echo_answer(question, "yes" if default else "no", "default")
            return default
        while True:
            self.term.write(f"{self._c('1', '? ' + question)} [{'Y/n' if default else 'y/N'}] ")
            try:
                a = self.term.readline().strip().lower()
            except KeyboardInterrupt:
                raise Abort()
            if not a:
                return default
            if a in TRUE:
                return True
            if a in FALSE:
                return False
            self.term.write("  Please answer y or n.\n")

    def text(self, key, question, default="", validate=None, secret=False, required=True, transform=None):
        """A typed answer. validate(value) returns None when fine, else the reason (asked again / AnswerError)."""
        g = self.given(key)

        def check(v):
            v = transform(v) if transform else v
            if not v and required:
                return v, "an answer is needed"
            if v and validate:
                why = validate(v)
                if why:
                    return v, why
            return v, None

        if g is not None:
            v, why = check(str(g).strip())
            if why:
                raise AnswerError(f"{key}: {why}")
            self._echo_answer(question, "(hidden)" if secret else (v or "(none)"), "given")
            return v
        if not self.interactive:
            if default or not required:
                v, why = check(default)
                if why:
                    raise AnswerError(f"{key}: {why}")
                self._echo_answer(question, "(hidden)" if secret else (v or "(none)"), "default")
                return v
            raise AnswerError(f"no answer for {key!r} ({question}). Give it with --{key.replace('_', '-')} VALUE")
        while True:
            shown = f" [{default}]" if default and not secret else ""
            prompt = f"{self._c('1', '? ' + question)}{shown}: "
            try:
                a = self.term.read_secret(prompt) if secret else (self.term.write(prompt) or self.term.readline())
            except KeyboardInterrupt:
                raise Abort()
            a = a.strip() or default
            v, why = check(a)
            if not why:
                return v
            self.term.write(f"  {why}. Please try again (Ctrl-C stops setup).\n")

    def checklist(self, key, question, options, checked=()):
        """Several of options. Given answer: comma-separated values, or `none`. Returns a list (option order)."""
        opts = [Option.of(o) for o in options]
        chk = set(checked)
        g = self.given(key)
        if g is not None:
            t = str(g).strip().lower()
            want = set()
            if t not in ("", "none", "no"):
                for part in re.split(r"[,\s]+", t):
                    o = self._match(opts, part) if part else None
                    if o is None:
                        raise AnswerError(f"{key}: {part!r} is not one of: {', '.join(str(x.value) for x in opts)}")
                    want.add(o.value)
            res = [o.value for o in opts if o.value in want]
            self._echo_answer(question, ", ".join(o.label for o in opts if o.value in want) or "none", "given")
            return res
        if not self.interactive or not opts:
            self._echo_answer(question, ", ".join(o.label for o in opts if o.value in chk) or "none",
                              "default" if opts else "")
            return [o.value for o in opts if o.value in chk]
        if self.term.can_draw():
            self._menu(question, opts, 0, checked=chk)
            return [o.value for o in opts if o.value in chk]
        while True:
            self.term.write(f"? {question}\n")
            for i, o in enumerate(opts, 1):
                self.term.write(f"  {i}) [{'x' if o.value in chk else ' '}] {o.label}"
                                + (f"  - {o.detail}" if o.detail else "") + "\n")
            self.term.write("Type numbers to tick/untick (e.g. 2 3), Enter when done: ")
            a = self.term.readline().strip()
            if not a:
                return [o.value for o in opts if o.value in chk]
            for part in re.split(r"[,\s]+", a):
                if part.isdigit() and 1 <= int(part) <= len(opts):
                    chk.symmetric_difference_update({opts[int(part) - 1].value})
                else:
                    self.term.write(f"  {part!r} is not a number from 1 to {len(opts)}.\n")
