"""The live line: one signed-in program per agent, kept open, so a message is answered right away.

Starting a program for each message and waiting for its whole answer is what made replies slow, and leaving that
switched off is what made them never come. Here the hub opens each agent's own program once, feeds it messages as
they arrive, and shows the answer while it is being written. Each maker supports being driven this way:
  Claude Code   claude -p --input-format stream-json    https://code.claude.com/docs/en/headless
  Antigravity   agy --input-format stream-json          https://antigravity.google/docs/cli/headless/
  Grok Build    grok agent stdio                        https://docs.grok.com/build/cli/headless-scripting
They use the plan the person signed in with. API keys are taken out of their environment, so nothing is billed by use.

An open line sits idle and uses none of the plan until a message comes. It can read files and talk to the hub. Nobody is
there to approve more, so anything that would need a yes is refused.
"""
import collections
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import __version__
from .config import HUB, OPERATOR, atomic_write, which
from .store import Ears, Refused

V2 = Path(__file__).resolve().parent.parent
API_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "XAI_API_KEY", "GROK_CODE_XAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "CLAUDECODE")
SIGN_IN = re.compile(r"not (logged|signed) in|log ?in\b|sign ?in\b|authenticat|unauthori[sz]ed|oauth|token (has )?expired", re.I)
TURNS = 25                  # then a fresh program takes over, so a long history can't slow it down
QUIET_SECONDS = 20          # a program that has shown no sign at all of a message by now is stuck, so it gets a fresh start
SLOW_SECONDS = 15           # no words by now: the screen says what the program last did
SHOW_SECONDS = 0.06         # how often the screen gets the words written so far
HOW = ("You are in a live chat, so answer at once. Keep it short unless the request needs more, and look things up only when you have to. "
       "Write only the answer: it is posted exactly as you write it. You can read files here and use the hub's tools. "
       "You can't run commands or change files here, so don't try. No agent is in charge of another.\n"
       "To have another agent answer next, write its name with an @ in your answer, such as @grok, and say what you want to know. It answers right away, where everyone "
       "can read it, and the person doesn't have to step in. Do that only when its answer is needed, and then once: a plain name without the @ calls nobody. "
       "When somebody has called you, answer them, and call no one back unless something is still open. hub_ask is for an answer you need before you can finish your own.")
PICKED = ("the speed setting",)
OPUS = ["--model", "opus"]  # Claude Code's own word for the latest Opus


def calls(text, agents):
    """The agents that an answer calls with an @. Code, quotes and addresses don't count."""
    text = re.sub(r"```.*?(```|\Z)|`[^`\n]*`|^\s*>.*$", " ", text or "", flags=re.S | re.M)
    return list(dict.fromkeys(m.lower() for m in re.findall(r"(?<![\w@./-])@(" + "|".join(map(re.escape, agents)) + r")(?![\w-]|\.\w|/)", text, re.I))) if agents else []


class NeedsSignIn(Exception):
    pass


class Died(Exception):
    pass


class Stopped(Exception):
    pass


def kill(p):
    """Stop the program and anything it started, and nothing else."""
    if p.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, timeout=10)
        else:
            import signal
            os.killpg(p.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        p.kill()


def trouble(text):
    """A program's own error, sorted into the kind the person can fix by signing in, and the rest."""
    text = " ".join(str(text or "").split())[-400:] or "It gave no reason."
    return NeedsSignIn(text) if SIGN_IN.search(text) else RuntimeError(text)


def clean(text):
    """A program's own words, without what belongs to the person: their folder, addresses and anything that looks like a key."""
    text = str(text or "")
    for h in {os.path.expanduser("~"), os.environ.get("USERPROFILE") or "", tempfile.gettempdir()}:
        if len(h) > 3:
            text = re.sub(re.escape(h), "~", text, flags=re.I)
    text = re.sub(r"(?i)\b[a-z]:[\\/]+users[\\/]+[^\\/\s\"']+", "~", text)
    text = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[address]", text)
    return re.sub(r"\b(?=[\w-]*\d)[\w-]{24,}\b", "[id]", text)


class Late(RuntimeError):
    """The time for it ran out."""


class Silent(Died):
    """It took the message and never showed a sign of it."""


class Program:
    """One open program that speaks JSON, a line at a time."""
    name = program = ""
    fast = ()
    quiet = QUIET_SECONDS
    model = ""                  # what answered last, in the maker's own words, when the program says so

    def __init__(self, hub, agent, cfg):
        self.hub, self.agent, self.cfg = hub, agent, cfg
        self.p, self.lines, self.errors, self.turns = None, queue.Queue(), collections.deque(maxlen=20), 0
        self.asked, self.heard, self.signs = None, False, collections.deque(maxlen=8)
        self.less = ()                                    # parts of the command line to leave out
        self.used = []                                    # the tools it has used for the request it's on
        self.work = Path(cfg.get("cwd") or hub.cfg.data / "work" / agent)

    def env(self):
        keep = {k: v for k, v in os.environ.items() if k.upper() not in API_KEYS}
        # Claude Code loads Lairiat's tools before its first answer and waits 30 seconds for them, in silence. They take well under one.
        # Grok documents the same setting.
        return {"MCP_TIMEOUT": "5000", "CLAUDE_CODE_MCP_STARTUP_WAIT_MS": "5000", **keep, "LAIRIAT_AGENT": self.agent, "LAIRIAT_LIVE": "1", "LAIRIAT_DATA": str(self.hub.cfg.data), "LAIRIAT_PORT": str(self.hub.port()),
                "PYTHONIOENCODING": "utf-8", **{k: str(v) for k, v in (self.cfg.get("env") or {}).items()}}

    def door(self):
        """How the program starts Lairiat's own tools, so a live agent can reach the others and the shared memory."""
        return sys.executable, [str(V2), "mcp", "--agent", self.agent]

    def groups(self, mode):
        """The command line in named parts, so the test can leave one out and say which of them is the trouble."""
        raise NotImplementedError

    def argv(self, mode):
        return [x for name, part in self.groups(mode) if name not in self.less for x in part]

    def flags(self):
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}

    def command(self):
        c = self.cfg.get("command")
        return [str(x) for x in c] if c else [self.program]

    def run(self, *args, timeout=20):
        c = self.command()
        return subprocess.run([which(c[0]) or c[0], *c[1:], *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, env=self.env(), cwd=self.work, **self.flags())

    def open(self, mode):
        self.work.mkdir(parents=True, exist_ok=True)
        c = self.command()
        exe = which(c[0])
        if not exe:
            raise RuntimeError(f"“{c[0]}” isn’t installed on this account.")
        self.p = subprocess.Popen([exe, *c[1:], *self.argv(mode)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  cwd=self.work, env=self.env(), **self.flags())
        threading.Thread(target=self._read, args=(self.p, self.lines), daemon=True).start()
        threading.Thread(target=self._read_errors, args=(self.p,), daemon=True).start()
        self.hello()

    def _read(self, p, lines):
        with p.stdout:
            for raw in p.stdout:
                try:
                    d = json.loads(raw)
                except ValueError:
                    if raw.strip():
                        self.errors.append(raw.decode("utf-8", "replace").strip())
                    continue
                if isinstance(d, dict):
                    lines.put(d)
        lines.put(None)

    def _read_errors(self, p):
        with p.stderr:
            for raw in p.stderr:
                if raw.strip():
                    self.errors.append(raw.decode("utf-8", "replace").strip())

    def write(self, d):
        try:
            self.p.stdin.write(json.dumps(d).encode("utf-8") + b"\n")
            self.p.stdin.flush()
        except (OSError, ValueError):
            raise self.ended()

    def ended(self):
        time.sleep(0.1)                                   # its last words come on another thread
        why = " ".join(list(self.errors)[-4:])
        return NeedsSignIn(why[-400:]) if SIGN_IN.search(why) else Died(why[-400:] or f"{self.program} closed by itself.")

    def next(self, going, until):
        """The next line, or Stopped as soon as `going` says nobody wants the answer any more."""
        while True:
            try:
                d = self.lines.get(timeout=0.25)
            except queue.Empty:
                if not going():
                    raise Stopped()
                if self.asked and not self.heard and time.monotonic() - self.asked > float(self.cfg.get("quiet_seconds", self.quiet)):
                    raise Silent(f"{self.program} took the message and then showed no sign of it. " + " ".join(list(self.errors)[-2:]))
                if time.monotonic() > until:
                    raise Late("No answer in time, so it was stopped.")
                continue
            if d is None:
                raise self.ended()
            self.heard = self.heard or self.at_work(d)
            self.used += [t for t in self.tools(d) if t not in self.used][:max(0, 40 - len(self.used))]
            sign = self.sign(d)
            if sign and (not self.signs or self.signs[-1] != sign):
                self.signs.append(sign)
            return d

    def at_work(self, d):
        """Whether this line shows that the message itself has been taken up."""
        return True

    @staticmethod
    def sign(d):
        """What kind of line this was. Only ever the program's own labels, never what anybody wrote."""
        e, s, p = (x if isinstance(x, dict) else {} for x in (d.get("event"), d.get("step_update"), d.get("params")))
        retry = f"{d.get('error')} {d.get('error_status') or ''}".strip() if d.get("subtype") == "api_retry" else ""
        parts = [d.get("type"), d.get("subtype"), e.get("type"), d["event"] if isinstance(d.get("event"), str) else "", s.get("step_type"), d.get("method"),
                 (p.get("update") or {}).get("sessionUpdate") if isinstance(p.get("update"), dict) else "", retry]
        return " ".join(str(x) for x in parts if x)[:80]

    @staticmethod
    def tools(d):
        """The tools a line says it is using, with the file where there is one."""
        out, p = [], d.get("params") if isinstance(d.get("params"), dict) else {}
        if d.get("type") == "assistant":
            out = [(b.get("name"), b.get("input")) for b in (d.get("message") or {}).get("content") or [] if isinstance(b, dict) and b.get("type") == "tool_use"]
        elif d.get("method") == "session/update" and (p.get("update") or {}).get("sessionUpdate") == "tool_call":
            u = p["update"]
            out = [(u.get("title") or u.get("kind"), u.get("rawInput"))]
        elif d.get("event") == "step_update" and ((d.get("step_update") or {}).get("tool_info") or {}).get("name"):
            t = d["step_update"]["tool_info"]
            out = [(t["name"], t.get("parameters"))]
        names = []
        for name, given in out:
            given = given if isinstance(given, dict) else {}
            at = next((str(given[k]) for k in ("file_path", "path", "target_file", "AbsolutePath", "pattern", "query") if given.get(k)), "")
            names.append(clean(f"{re.sub('^mcp__lairiat__|^lairiat__', '', str(name or 'a tool'))} {at}".strip())[:160])
        return names

    def hand(self, text, show, going, until):
        self.asked, self.heard = time.monotonic(), False
        try:
            return self.ask(text, show, going, until)
        finally:
            self.asked = None

    def hello(self):
        pass

    def ask(self, text, show, going, until):
        raise NotImplementedError

    def alive(self):
        return bool(self.p) and self.p.poll() is None

    def close(self, at_once=False):
        """Say goodbye and let it finish by itself. `at_once` is for one that is mid-answer, or when the hub itself is stopping."""
        p, self.p = self.p, None
        if not p:
            return
        if at_once:
            kill(p)
        try:
            p.stdin.close()                               # each of them takes this as goodbye
        except OSError:
            pass
        if at_once:
            return self._bury(p)
        threading.Thread(target=self._bury, args=(p,), daemon=True).start()

    @staticmethod
    def _bury(p):
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            kill(p)


class Claude(Program):
    program = "claude"

    def groups(self, mode):
        door = self.hub.cfg.data / "live-claude.json"
        exe, args = self.door()
        atomic_write(door, json.dumps({"mcpServers": {"lairiat": {"type": "stdio", "command": exe, "args": args, "env": {
            "LAIRIAT_LIVE": "1", "LAIRIAT_DATA": str(self.hub.cfg.data), "LAIRIAT_PORT": str(self.hub.port())}}}}))
        return [("", ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-partial-messages", "--permission-mode", "dontAsk"]),
                # Only what a chat reply needs: the person's other servers, hooks and skills would be loaded and sent with every message.
                ("Lairiat's own tools", ["--mcp-config", str(door), "--allowedTools", "mcp__lairiat"]),
                ("leaving out your other servers", ["--strict-mcp-config"]),
                ("leaving out your settings", ["--setting-sources", ""]),
                ("leaving out skills", ["--disable-slash-commands"]),
                ("not keeping a transcript", ["--no-session-persistence"]),
                ("the tool limit", ["--tools", "Read,Grep,Glob"]),
                ("the speed setting", self.cfg.get("fast", ["--model", "haiku"]) if mode == "fast" else self.cfg.get("full", OPUS))]

    def hello(self):
        # It says nothing until the first message, so ask the same program whether it is signed in.
        try:
            r = self.run("auth", "status")
            if json.loads(r.stdout).get("loggedIn") is False:
                raise NeedsSignIn("Claude Code isn’t signed in on this account.")
        except (ValueError, AttributeError, OSError, subprocess.SubprocessError):
            pass                                          # an older version without that command: the first message will tell
        if not self.alive():
            raise self.ended()

    def ask(self, text, show, going, until):
        self.write({"type": "user", "message": {"role": "user", "content": text}})
        said = ""
        while True:
            d = self.next(going, until)
            e = d.get("event") or {}
            if d.get("type") == "stream_event" and not d.get("parent_tool_use_id"):
                if e.get("type") == "message_start":
                    said, self.model = "", str((e.get("message") or {}).get("model") or "")[:60]
                elif (e.get("delta") or {}).get("type") == "text_delta":
                    said += e["delta"].get("text") or ""
                    show(said)
            elif d.get("type") == "result":
                if d.get("is_error") or d.get("subtype") not in (None, "success"):
                    raise trouble(d.get("result") or d.get("errors") or d.get("subtype"))
                return d.get("result") or said


class Antigravity(Program):
    program = "agy"

    def groups(self, mode):
        extra = self.cfg.get("fast") if mode == "fast" else self.cfg.get("full", [])
        return [("", ["--input-format", "stream-json", "--output-format", "stream-json"]), ("the edit setting", ["--mode", "accept-edits"]),
                ("the speed setting", self.quick() if extra is None else extra)]

    def quick(self):
        """The quickest Gemini this account is offered. The names change, so they come from the program itself."""
        names = self.hub.store.setting("agy-models")
        if names is None:
            try:
                r = self.run("models")
                names = re.findall(r"\bgemini[\w.-]*", r.stdout) if r.returncode == 0 else []
            except (OSError, subprocess.SubprocessError):
                names = []
            if names:
                self.hub.store.setting("agy-models", names)
        for kind in ("flash", "helium"):
            for n in names:
                if kind in n and n.endswith("-low"):
                    return ["--model", n]
        return ["--effort", "low"]

    def hello(self):
        """It says `init` when it is ready. Some versions wait for the first message, so silence is fine; an ending isn't."""
        end = time.monotonic() + 4
        while time.monotonic() < end:
            try:
                d = self.lines.get(timeout=0.2)
            except queue.Empty:
                continue
            if d is None:
                raise self.ended()
            if d.get("event") == "init":
                return
            if d.get("event") == "result":
                raise trouble((d.get("result") or {}).get("error"))

    def ask(self, text, show, going, until):
        self.write({"event": "user", "message": {"content": text}})
        said, step = "", None
        while True:
            d = self.next(going, until)
            s, r = d.get("step_update") or {}, d.get("result") or {}
            if d.get("event") == "step_update" and s.get("step_type") == "agent_response" and s.get("text_delta"):
                if s.get("step_index") != step:
                    said, step = "", s.get("step_index")
                said += s["text_delta"]
                show(said)
            elif d.get("event") == "result":
                if r.get("status") not in (None, "SUCCESS"):
                    raise trouble(r.get("error") or r.get("status"))
                return r.get("response") or said


class Grok(Program):
    program = "grok"
    # Tools that do more than answer. The version that the maker's installer brings doesn't read this list: there, each step asks instead.
    NEVER = ("disallowedTools:\n" + "".join(f"  - {t}\n" for t in (
        "Execute", "Task", "SendFeedback", "CreateGoal", "UpdateGoal", "SwitchMode", "AskQuestion", "Await", "Delete", "EditNotebook", "spawn_subagent", "workflow", "monitor",
        "image_gen", "image_edit", "image_to_video", "reference_to_video", "ask_user_question", "enter_plan_mode", "exit_plan_mode", "send_feedback", "create_goal", "update_goal")))
    PROFILE = ("---\nname: lairiat\ndescription: Answers in the Lairiat hub\ntools:\n  - read_file\n  - grep\n  - list_dir\n  - Read\n  - Grep\n  - Glob\n" + NEVER + "---\n"
               "You answer messages in a chat on this computer, shared by one person and several AI agents.\n")

    def env(self):
        return {**super().env(), "GROK_SEND_FEEDBACK_TOOL": "false"}      # nothing about this chat goes to the maker as feedback

    def groups(self, mode):
        profile = self.hub.cfg.data / "live-grok.md"
        atomic_write(profile, self.PROFILE)
        return [("", ["agent", "--no-leader"]), ("Lairiat's profile", ["--agent-profile", str(profile)]),
                ("the speed setting", self.cfg.get("fast", ["--reasoning-effort", "low"]) if mode == "fast" else self.cfg.get("full", [])), ("", ["stdio"])]

    def hello(self):
        self.ids, self.session, self.refused, end = 0, None, "", time.monotonic() + 30
        self.call("initialize", {"protocolVersion": 1, "clientInfo": {"name": "lairiat", "version": __version__},
                                 "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}}, None, lambda: True, end)
        exe, args = self.door()
        env = {"LAIRIAT_LIVE": "1", "LAIRIAT_DATA": str(self.hub.cfg.data), "LAIRIAT_PORT": str(self.hub.port())}
        try:
            self.session = self.call("session/new", {"cwd": str(self.work), "_meta": {"yoloMode": False}, "mcpServers": [] if "Lairiat's own tools" in self.less else [
                {"name": "lairiat", "command": exe, "args": args, "env": [{"name": k, "value": v} for k, v in env.items()]}]}, None, lambda: True, time.monotonic() + 15)["sessionId"]
        except Late:                                      # it loads Lairiat's tools here, and waits a minute for ones that don't start
            raise Silent("grok didn't get past loading Lairiat's tools.")

    def call(self, method, params, hear, going, until):
        self.ids += 1
        mine = self.ids
        self.write({"jsonrpc": "2.0", "id": mine, "method": method, "params": params})
        while True:
            try:
                d = self.next(going, until)
            except Stopped:
                self.write({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": self.session}})
                raise
            if "method" in d and "id" in d:
                r, fine = self.allow(d)
                if not fine:
                    self.refused = str(((d.get("params") or {}).get("toolCall") or {}).get("title") or "")[:120]
                self.write({"jsonrpc": "2.0", "id": d["id"], **r})
            elif d.get("method") == "session/update" and hear:
                hear((d.get("params") or {}).get("update") or {})
            elif d.get("id") == mine and "method" not in d:
                if "error" in d:
                    e = d["error"]
                    raise trouble(f"{e.get('message')}. {e.get('data') or ''}" if isinstance(e, dict) else e)
                return d.get("result") or {}

    quiet = 30

    def at_work(self, d):
        # While it waits for tools that don't start (a minute, whatever it is told), it goes on reporting about itself.
        kind = ((d.get("params") or {}).get("update") or {}).get("sessionUpdate", "") if d.get("method") == "session/update" else ""
        return "id" in d or kind.startswith(("agent_", "tool_call", "plan"))

    @staticmethod
    def allow(d):
        """Grok asks before it uses a tool that isn't plain reading. Lairiat's own tools are fine; nothing else is, and a
        command that only mentions them isn't one of them."""
        if d["method"] != "session/request_permission":
            return {"error": {"code": -32601, "message": "Not available here"}}, False
        p = d.get("params") or {}
        given, choices = (p.get("toolCall") or {}).get("rawInput"), p.get("options") or []
        ours = isinstance(given, dict) and bool(re.fullmatch(r"lairiat__hub_\w+", str(given.get("tool_name"))))
        pick = next((o.get("optionId") for kind in (("allow_once", "allow_always") if ours else ("reject_once", "reject_always"))
                     for o in choices if o.get("kind") == kind), None)
        return {"result": {"outcome": {"outcome": "selected", "optionId": pick} if pick else {"outcome": "cancelled"}}}, ours

    def ask(self, text, show, going, until):
        said, self.refused = [""], ""

        def hear(u):
            if u.get("sessionUpdate") == "agent_message_chunk":
                said[0] += (u.get("content") or {}).get("text") or ""
                show(said[0])
            elif u.get("sessionUpdate") == "tool_call":
                said[0] = ""
        r = self.call("session/prompt", {"sessionId": self.session, "prompt": [{"type": "text", "text": text}]}, hear, going, until)
        if r.get("stopReason") not in (None, "end_turn", "max_tokens"):
            raise RuntimeError(f"Grok wanted to do something that needs your yes, so it stopped: {self.refused}" if self.refused else f"Grok stopped early ({r['stopReason']}).")
        return said[0]


KINDS = {"claude": Claude, "agy": Antigravity, "grok": Grok}


class Line:
    """Keeps one agent's program open and takes its requests one at a time. `state` is always one the screen can explain."""
    by = "live"

    def __init__(self, hub, agent):
        self.hub, self.agent = hub, agent
        self.prog, self.ask, self.ears = None, None, Ears()
        self.state, self.why, self.since, self.model = "off", "", time.time(), ""
        self.stopping = threading.Event()
        self.again, self.mode_open, self.from_agents, self.plain = 0, None, collections.deque(), False
        self.bare = False                                 # its last program never got past loading Lairiat's tools, so go without them
        self.version, self.test = "", None                # what --version said, and the last test: {running, lines}
        self.slow, self.tries, self.past = "", collections.Counter(), {"signs": [], "errors": []}
        self.full = False                                 # the other agents have asked it as often as they may this hour
        self.told = None                                  # whether the open program knows that work mode is on
        self.opened = None                                # seconds the last opening took

    @property
    def cfg(self):
        return self.hub.cfg.agents[self.agent]["live"]

    def status(self):
        return {"on": bool(self.cfg.get("enabled")), "state": self.state, "why": self.why, "since": int(self.since * 1000), "mode": self.cfg.get("mode", "fast"),
                "program": Program.command(self._kind())[0], "opened": self.opened, "slow": self.slow, "path": clean(which(Program.command(self._kind())[0]) or ""), "version": self.version, "test": self.test, "bare": self.bare}

    def ask_version(self, w):
        if not which(w.command()[0]):
            return "not found"
        try:
            w.work.mkdir(parents=True, exist_ok=True)
            r = w.run("--version", timeout=8)
            self.version = clean((r.stdout or r.stderr).strip().split("\n")[0][:60])
        except (OSError, subprocess.SubprocessError) as e:
            return f"no answer to --version ({type(e).__name__})"
        return self.version

    def check(self):
        """Ask the real program for one word, the way live replies do. If that fails, leave out one part of the command at a time, to
        find the part that stops it. Each try is one tiny message on the person's plan, so it runs only when they press for it."""
        if self.test and self.test["running"]:
            return
        self.test = {"running": True, "lines": []}
        threading.Thread(target=self._check, daemon=True).start()

    def _check(self):
        mode, wait = self.cfg.get("mode", "fast"), float(self.cfg.get("quiet_seconds", QUIET_SECONDS)) + 10

        def line(text, done=False):
            self.test = {"running": not done, "lines": [*self.test["lines"], clean(text)[:300]]}
            self.tell()

        def go(less):
            p, began = self._kind(), time.monotonic()
            p.less = less
            try:
                p.open(mode)
                p.hand("Reply with the one word: ready", lambda t: None, lambda: not self.stopping.is_set(), time.monotonic() + wait)
                return f"{time.monotonic() - began:.1f} s", ""
            except Exception as e:
                return "", f"{str(e)[:160] or type(e).__name__} (last sign: {p.signs[-1] if p.signs else 'none'})"
            finally:
                p.close(True)
        w = self._kind()
        path = which(w.command()[0])
        if not path:
            return line(f"The {w.command()[0]} program isn't installed on this account.", True)
        line(f"Found {path}, {self.ask_version(w)}")
        took, why = go(())
        if took:
            self.bare = False
            return line(f"It answered, in {took} with the opening. Live replies should work.", True)
        line(f"No answer the usual way: {why}")
        names = [n for n in dict.fromkeys(n for n, part in w.groups(mode) if n and part)] + (["Lairiat's own tools"] if isinstance(w, Grok) else [])
        for less in [tuple(names), *((n,) for n in names)]:
            took, why = go(less)
            what = "everything extra" if len(less) > 1 else less[0]
            line(f"Without {what}: " + (f"answered in {took}" if took else why))
            if len(less) > 1 and not took:
                return line("Even the plain program doesn't answer, so the trouble is the program, its sign-in or the connection, not Lairiat's settings.", True)
            if took and len(less) == 1:
                return line(f"The part that stops it is: {what}.", True)
        line("It answers only without two or more of these together.", True)

    def tell(self):
        with self.hub.store.cond:
            if not self.hub.store.closed:
                self.hub.store._emit("agent", {"name": self.agent, "line": self.status()})

    def details(self):
        """What to send along when something is wrong. No message text, and nothing that says whose computer it is."""
        w = self._kind()
        c, version = w.command(), self.ask_version(w)
        now = {"signs": list(self.prog.signs), "errors": list(self.prog.errors)} if self.prog else self.past
        open_ = [a for a in self.hub.store.asks(self.agent) if a["state"] in ("waiting", "seen", "working", "stuck")]
        return clean("\n".join([
            f"Lairiat {__version__}, {sys.platform}, Python {sys.version.split()[0]}", f"{self.agent}: {self.state}{', ' + self.why if self.why else ''}",
            f"program: {which(c[0]) or c[0]}, {version}; opened in {self.opened} s; {self.cfg.get('mode', 'fast')}{', without the quick setting' if self.plain else ''}",
            "last signs: " + (" > ".join(now["signs"]) or "none"), "last errors: " + (" | ".join(x[:300] for x in now["errors"][-4:]) or "none"),
            "last test: " + (" / ".join(self.test["lines"]) if self.test else "not run"), f"open sessions: {len(self.hub.store.open_seats(self.agent))}",
            "requests: " + (", ".join(f"{a['state']}{' by ' + ('live' if a['taker'] == 'live' else 'an open session') if a['state'] == 'working' else ''}"
                                      f"{' (' + a['note'][:200] + ')' if a['note'] else ''}" for a in open_[-6:]) or "none")]))

    def _kind(self):
        return KINDS[self.cfg["kind"]](self.hub, self.agent, self.cfg)

    def say(self, state, why=""):
        if (state, why) == (self.state, self.why):
            return
        self.state, self.why, self.since = state, why, time.time()
        self.note_down(state, why)
        st = self.hub.store
        with st.cond:
            # While live replies are on, the requests for the agent in general are theirs, up or not. An open session that quietly took
            # them along is how three messages once sat on "working" with nobody saying a word.
            (st.taken.discard if state == "off" else st.taken.add)(self.agent)
            if not st.closed:
                st._emit("agent", {"name": self.agent, "line": self.status()})

    def note_down(self, state, why):
        if state in ("failed", "signin"):
            self.hub.store.log.add("not started", HUB, self.agent, text=clean(why) or "It needs a sign-in.", line=self.by)

    def end(self):
        """At once, in the middle of whatever it does."""
        p = self.prog.p if self.prog else None
        if p:
            kill(p)

    def stopped(self):
        return self.hub.store.halted(self.agent)

    def from_when(self):
        """What was asked before this waits for the person: from before the hub started, or before a reset of the breaker."""
        return max(self.hub.live.began, self.hub.breaker.held(self.agent))

    def retry(self):
        self.again = 0
        with self.hub.store.cond:
            self.hub.store.cond.notify_all()

    def drop(self, at_once=False):
        if self.prog:
            self.past = {"signs": list(self.prog.signs), "errors": list(self.prog.errors)}
            self.prog.close(at_once)
        self.prog, self.ears = None, Ears()

    def waiting(self):
        """What to answer now. A message from before the hub started waits for the person to say it's still wanted."""
        live = self.hub.live
        return [a for a in self.hub.store.asks(self.agent, seat="") if a["state"] == "waiting" and not a["work"] and (a["created"] >= self.from_when() or a["seq"] in live.wanted)]

    def run(self, stop):
        st, self.stopping = self.hub.store, stop
        while not stop.is_set() and not st.closed:
            rest = 2
            try:
                rest = self.step()
            except Exception as e:                        # a bug here must show on the screen, not end the line in silence
                if st.closed:
                    break
                self.drop()
                self.again = time.time() + 15
                self.say("failed", f"{type(e).__name__}: {e}")
            if rest:
                with st.cond:
                    if not st.closed and not stop.is_set():
                        st.cond.wait(rest)
        self.drop(True)

    def step(self):
        """One look round. Returns how long to rest before the next, if nothing happens in between."""
        st = self.hub.store
        if not self.cfg.get("enabled"):
            self.drop()
            self.say("off")
            return 2
        if self.stopped():
            self.drop(True)
            self.say("tripped")
            return 2
        if st.setting("paused"):
            self.say("paused")
            return 2
        if self.prog and self.mode_open != self.cfg.get("mode", "fast"):
            self.drop()
            self.plain = False
        if self.prog and not self.prog.alive():
            self.drop()
        if not self.prog:
            if self.state in ("failed", "signin") and time.time() < self.again:
                return min(2, max(0.05, self.again - time.time()))
            if not which(self._kind().command()[0]):
                self.say("missing")
                return 2
            if not self.start():
                return 0.05
        self.say("ready")
        todo = self.next_ask()
        if not todo:
            return 5
        self.answer(todo)
        return 0

    def next_ask(self):
        """The person's requests always go. Agents asking each other are limited, so they can't use up a plan between them."""
        for a in self.waiting():
            if a["sender"] == OPERATOR:
                return a
            while self.from_agents and self.from_agents[0] < time.time() - 3600:
                self.from_agents.popleft()
            if len(self.from_agents) < int(self.cfg.get("agents_per_hour", 40)):
                self.from_agents.append(time.time())
                self.full = False
                return a
            if not self.full:                             # once, and not at every look
                self.full = True
                self.hub.store.log.add("limit", HUB, self.agent, a["seq"], f"The other agents have asked it {len(self.from_agents)} times this hour, so the rest waits.")
        return None

    def start(self):
        began = time.time()
        # A retry keeps showing the reason until it works, so the screen doesn't flicker between the two.
        if self.state not in ("failed", "signin"):
            self.say("starting")
        mode = self.cfg.get("mode", "fast")
        prog = self._kind()
        prog.less = (("Lairiat's own tools",) if self.bare else ()) + (PICKED if self.plain else ())
        try:
            prog.open(mode)
        except Exception as e:
            self.past = {"signs": list(prog.signs), "errors": list(prog.errors)}
            prog.close()
            if isinstance(e, NeedsSignIn):
                self.again = time.time() + 5
                self.say("signin", str(e)[:300])
            elif isinstance(e, Silent) and not self.bare:
                self.bare, self.again = True, 0
            elif not self.plain and not isinstance(e, OSError) and self.picks(prog, mode):
                self.plain = True                         # perhaps this version or plan doesn't have the quick setting: go without it
                self.again = 0
            else:
                self.plain, self.again = False, time.time() + 15
                self.say("failed", str(e)[:300])
            return False
        self.prog, self.mode_open, self.opened = prog, mode, round(time.time() - began, 2)
        self.say("ready")
        if not self.version:
            threading.Thread(target=lambda: (self.ask_version(self._kind()), self.tell()), daemon=True).start()
        return True

    @staticmethod
    def picks(prog, mode):
        """Whether this opens the program with a model or an effort of Lairiat's choosing, which a plan or a version may not have."""
        try:
            return any(part for name, part in prog.groups(mode) if name in PICKED)
        except Exception:
            return False

    def about_me(self, a, first):
        """What the program can't know by itself: how it was started, and where its code work happens."""
        out = []
        if first:
            how = " ".join(x for name, part in self.prog.groups(self.cfg.get("mode", "fast")) if name in PICKED and not self.plain for x in part)
            out.append(f"(How you run: Lairiat started the maker's own program, {self.prog.command()[0]}, on the person's computer, with the person's own sign-in and plan. "
                       f"It uses no API key, and it isn't the desktop app. {'It was started with ' + how + '.' if how else 'It uses its usual model.'})")
        desk = self.hub.work
        if a["sender"] == OPERATOR and self.agent in desk.lines and (first or self.told != desk.on(self.agent)):
            self.told = desk.on(self.agent)
            out.append("(Code work has a place of its own, and it isn't this chat. The person switches on work mode for you on the Code page and sends the job with “May change code” on. "
                       f"Lairiat then makes your copy of the project and your branch, so nobody has to clone, and the other agents review it. It is {'on' if self.told else 'off'} for you now. "
                       "When they ask for code work here, tell them that in one line.)")
        return "\n".join(out) + "\n\n" if out else ""

    def prompt(self, a):
        """What was said before it the first time, then only what this program hasn't been given yet: the others' replies among it."""
        st, first = self.hub.store, not self.prog.turns
        text = st.brief(self.agent, [a], ears=self.ears, intro=first, pages=first)
        return (HOW + "\n\n" if first else "") + self.about_me(a, first) + text

    def answer(self, a):
        st, seq, prog = self.hub.store, a["seq"], self.prog
        try:
            st.move(seq, self.agent, "working", "", ("waiting", "seen"), by=self.by)
        except Refused:
            return                                        # an open session was quicker, or it was dropped
        self.ask = seq
        self.say("answering")
        t, last, given = {"first": None}, [0.0, ""], time.monotonic()
        t["wait"] = max(0, int(time.time() * 1000) - a["created"])      # before the agent had it: closed, busy or signed out

        def since():
            return int((time.monotonic() - given) * 1000)

        def show(text):
            if not text.strip():
                return
            if t["first"] is None:
                t["first"] = since()
                self.note("")
            now = time.monotonic()
            if now - last[0] >= SHOW_SECONDS:
                last[:] = [now, text]
                st.typing(seq, self.agent, text)

        def going():
            if t["first"] is None and since() > float(self.cfg.get("slow_seconds", SLOW_SECONDS)) * 1000:
                self.note(prog.signs[-1] if prog.heard and prog.signs else "no sign yet")
            now = st._ask(seq, self.agent)
            return not st.closed and not self.stopping.is_set() and bool(now) and now["state"] == "working" and not st.setting("paused") and bool(self.cfg.get("enabled")) and not self.stopped()

        ok, given_to, prog.used = False, {}, []

        def write_down(what, text="", **more):
            """What the log keeps of this run: who asked, which messages it was given, what ran, and how it ended."""
            st.log.add(what, self.agent, self.agent, seq, text, asker=a["sender"], line=self.by, mode=self.mode_open, program=self.version,
                       **{"options": "usual settings" if self.plain else " ".join(x for n, part in self.groups_now(prog) if n in PICKED for x in part)},
                       used=prog.used, first=t["first"], total=since(), **given_to, **more)

        def cut():
            if st.closed:
                return
            now = st._ask(seq, self.agent) or {}
            why = ("Lairiat was closing." if self.stopping.is_set() else "Lairiat's breaker stopped it." if self.stopped() else "Replies were paused." if st.setting("paused")
                   else "You stopped it." if now.get("state") == "dropped" else "It was switched off." if not self.cfg.get("enabled") else "It was given to somebody else, or started again.")
            write_down("cut short", why)
            self._back(seq, "Lairiat stopped it." if self.stopped() else "Stopped.")

        try:
            text = self.prompt(a)
            given_to.update(given=[int(n) for n in re.findall(r'<message seq="(\d+)"', text)], size=len(text))
            limit = float(self.cfg.get("timeout_seconds", 540))
            until = time.monotonic() + limit
            reply = self.finish(prog.hand(text, show, going, until), show, going, until)
            if not reply.strip():
                raise RuntimeError("It finished without an answer.")
            prog.turns += 1
            took = {"wait": t["wait"], "first": t["first"] if t["first"] is not None else since(), "total": since(), **({"model": prog.model} if prog.model else {})}
            if going():
                m = st.post(self.agent, [], reply, kind="result", reply_to=seq, door=self.by, took=took,
                            calls=() if self.by == "review" else self.hub.live.called(reply))
                self.ears.had.add(m["seq"])
                write_down("answered", answer=m["seq"], model=prog.model)
                if a["sender"] in st.agents:
                    self.hub.breaker.said(self.agent, m)
            else:
                cut()
            ok = True
        except Stopped:
            cut()
        except NeedsSignIn as e:
            self._back(seq, "")
            self.again = time.time() + 5
            self.say("signin", str(e)[:300])
        except Died as e:
            if self.stopped():
                return cut()
            self.tries[seq] += 1
            self.bare = self.bare or isinstance(e, Silent)
            if self.tries[seq] < 2:
                self._back(seq, "")                       # once more, on a fresh program
            else:
                self.bare = False                         # it was quiet without the tools as well, so they aren't the trouble
                self._stuck(seq, str(e))
                write_down("failed", clean(e))
        except (RuntimeError, Refused) as e:
            if self.stopped():
                return cut()
            if re.search(r"\bmodel\b", str(e), re.I) and not self.plain and self.picks(prog, self.mode_open):
                self.plain = True                         # this plan doesn't have the light model: use the usual one
                self._back(seq, "")
            else:
                self._stuck(seq, str(e))
                write_down("failed", clean(e))
        finally:
            self.ask = None
            self.note("")
            if not ok or prog.turns >= int(self.cfg.get("turns", TURNS)):
                self.drop(not ok)
            elif not st.closed:
                self.say("ready")

    def groups_now(self, prog):
        try:
            return prog.groups(self.mode_open)
        except Exception:
            return []

    def finish(self, reply, show, going, until):
        return reply

    def note(self, text):
        if text != self.slow:
            self.slow = text
            self.tell()

    def _back(self, seq, note):
        try:
            self.hub.store.move(seq, self.agent, "waiting", note, ("working",))
        except Refused:
            pass

    def _stuck(self, seq, note):
        try:
            self.hub.store.move(seq, self.agent, "stuck", clean(note)[:500], ("working",))
        except Refused:
            pass


class Lines:
    def __init__(self, hub):
        self.hub, self._stop, self.began, self.wanted = hub, threading.Event(), int(time.time() * 1000), set()
        self.lines = {n: Line(hub, n) for n, a in hub.cfg.agents.items() if (a.get("live") or {}).get("kind") in KINDS}

    def called(self, text):
        """The agents this answer calls that can answer: live, or with a session open."""
        st = self.hub.store
        return [n for n in calls(text, st.agents) if (self.lines.get(n) and self.lines[n].cfg.get("enabled") and self.lines[n].state != "missing") or st.open_seats(n)]

    def start(self):
        self.threads = [threading.Thread(target=line.run, args=(self._stop,), daemon=True) for line in self.lines.values()]
        for t in self.threads:
            t.start()

    def stop(self):
        self._stop.set()
        with self.hub.store.cond:
            self.hub.store.cond.notify_all()
        for t in getattr(self, "threads", []):
            t.join(5)
        for line in self.lines.values():
            line.drop(True)

    def answer_now(self, seq, agent, seat=""):
        """The person wants this one answered: again, after all, or by the open session they picked."""
        a = self.hub.store.open_to_any(seq, agent, seat)
        line = self.lines.get(agent)
        if line and not seat:
            self.wanted.add(seq)
            for one in (line, self.hub.work.lines.get(agent), self.hub.work.readers.get(agent)):
                if one:
                    one.tries.pop(seq, None)
                    one.retry()
        return a

    def set(self, agent, **changes):
        if agent not in self.lines:
            raise Refused(f"{agent} has no live line.")
        if changes.get("mode", "fast") not in ("fast", "full"):
            raise Refused("mode is fast or full.")
        try:
            for k, v in changes.items():
                self.hub.cfg.save_agent(agent, "live", k, v)
        except (OSError, ValueError) as e:
            raise Refused(f"Couldn't save that: {e}", 500)
        line = self.lines[agent]
        for k, v in changes.items():
            self.hub.store.log.add("setting", OPERATOR, agent, text={"enabled": "Live replies " + ("on" if v else "off"), "mode": f"Answers in the {v} way"}.get(k, k))
        line.retry()
        with self.hub.store.cond:
            self.hub.store._emit("agent", {"name": agent, "line": line.status()})
