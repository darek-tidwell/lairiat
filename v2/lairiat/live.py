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
import threading
import time
from pathlib import Path

from . import __version__
from .config import OPERATOR, atomic_write, which
from .store import Refused

V2 = Path(__file__).resolve().parent.parent
API_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "XAI_API_KEY", "GROK_CODE_XAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "CLAUDECODE")
SIGN_IN = re.compile(r"not (logged|signed) in|log ?in\b|sign ?in\b|authenticat|unauthori[sz]ed|oauth|token (has )?expired", re.I)
TURNS = 25                  # then a fresh program takes over, so a long history can't slow it down
SHOW_SECONDS = 0.06         # how often the screen gets the words written so far
HOW = ("You are in a live chat, so answer at once. Keep it short unless the request needs more, and look things up only when you have to. "
       "Write only the answer: it is posted exactly as you write it. You can read files here and use the hub's tools, such as hub_ask to ask another "
       "agent. You can't run commands or change files here, so don't try: say what you would do.")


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


class Program:
    """One open program that speaks JSON, a line at a time."""
    name = program = ""
    fast = ()

    def __init__(self, hub, agent, cfg):
        self.hub, self.agent, self.cfg = hub, agent, cfg
        self.p, self.lines, self.errors, self.turns = None, queue.Queue(), collections.deque(maxlen=20), 0
        self.work = Path(cfg.get("cwd") or hub.cfg.data / "work" / agent)

    def env(self):
        keep = {k: v for k, v in os.environ.items() if k.upper() not in API_KEYS}
        return {**keep, "LAIRIAT_AGENT": self.agent, "LAIRIAT_LIVE": "1", "LAIRIAT_DATA": str(self.hub.cfg.data), "LAIRIAT_PORT": str(self.hub.port()),
                "PYTHONIOENCODING": "utf-8", **{k: str(v) for k, v in (self.cfg.get("env") or {}).items()}}

    def door(self):
        """How the program starts Lairiat's own tools, so a live agent can reach the others and the shared memory."""
        return sys.executable, [str(V2), "mcp", "--agent", self.agent]

    def argv(self, mode):
        raise NotImplementedError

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
                if time.monotonic() > until:
                    raise RuntimeError("No answer in time, so it was stopped.")
                continue
            if d is None:
                raise self.ended()
            return d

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

    def argv(self, mode):
        door = self.hub.cfg.data / "live-claude.json"
        exe, args = self.door()
        atomic_write(door, json.dumps({"mcpServers": {"lairiat": {"type": "stdio", "command": exe, "args": args, "env": {
            "LAIRIAT_LIVE": "1", "LAIRIAT_DATA": str(self.hub.cfg.data), "LAIRIAT_PORT": str(self.hub.port())}}}}))
        return ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
                # Only what a chat reply needs: the person's other servers, hooks and skills would be loaded and sent with every message.
                "--strict-mcp-config", "--mcp-config", str(door), "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence",
                "--tools", "Read,Grep,Glob", "--allowedTools", "mcp__lairiat", "--permission-mode", "dontAsk",
                *(self.cfg.get("fast", ["--model", "haiku"]) if mode == "fast" else self.cfg.get("full", []))]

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
                    said = ""
                elif (e.get("delta") or {}).get("type") == "text_delta":
                    said += e["delta"].get("text") or ""
                    show(said)
            elif d.get("type") == "result":
                if d.get("is_error") or d.get("subtype") not in (None, "success"):
                    raise trouble(d.get("result") or d.get("errors") or d.get("subtype"))
                return d.get("result") or said


class Antigravity(Program):
    program = "agy"

    def argv(self, mode):
        extra = self.cfg.get("fast") if mode == "fast" else self.cfg.get("full", [])
        return ["--input-format", "stream-json", "--output-format", "stream-json", "--mode", "accept-edits", *(self.quick() if extra is None else extra)]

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
    PROFILE = ("---\nname: lairiat\ndescription: Answers in the Lairiat hub\ntools:\n  - read_file\n  - grep\n  - list_dir\n  - Read\n  - Grep\n  - Glob\n---\n"
               "You answer messages in a chat on this computer, shared by one person and several AI agents.\n")

    def argv(self, mode):
        profile = self.hub.cfg.data / "live-grok.md"
        atomic_write(profile, self.PROFILE)
        return ["agent", "--no-leader", "--agent-profile", str(profile),
                *(self.cfg.get("fast", ["--reasoning-effort", "low"]) if mode == "fast" else self.cfg.get("full", [])), "stdio"]

    def hello(self):
        self.ids, self.session, self.refused, end = 0, None, "", time.monotonic() + 30
        self.call("initialize", {"protocolVersion": 1, "clientInfo": {"name": "lairiat", "version": __version__},
                                 "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}}, None, lambda: True, end)
        exe, args = self.door()
        env = {"LAIRIAT_LIVE": "1", "LAIRIAT_DATA": str(self.hub.cfg.data), "LAIRIAT_PORT": str(self.hub.port())}
        self.session = self.call("session/new", {"cwd": str(self.work), "_meta": {"yoloMode": False}, "mcpServers": [
            {"name": "lairiat", "command": exe, "args": args, "env": [{"name": k, "value": v} for k, v in env.items()]}]}, None, lambda: True, end)["sessionId"]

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

    def __init__(self, hub, agent):
        self.hub, self.agent = hub, agent
        self.prog, self.ask, self.seen = None, None, {}
        self.state, self.why, self.since, self.model = "off", "", time.time(), ""
        self.again, self.mode_open, self.from_agents, self.plain = 0, None, collections.deque(), False
        self.opened = None                                # seconds the last opening took

    @property
    def cfg(self):
        return self.hub.cfg.agents[self.agent]["live"]

    def status(self):
        return {"on": bool(self.cfg.get("enabled")), "state": self.state, "why": self.why, "since": int(self.since * 1000), "mode": self.cfg.get("mode", "fast"),
                "program": Program.command(self._kind())[0], "opened": self.opened}

    def _kind(self):
        return KINDS[self.cfg["kind"]](self.hub, self.agent, self.cfg)

    def say(self, state, why=""):
        if (state, why) == (self.state, self.why):
            return
        self.state, self.why, self.since = state, why, time.time()
        st = self.hub.store
        with st.cond:
            # While the line is up it takes the requests that are for the agent in general. Open sessions get those that name them.
            (st.taken.add if state in ("starting", "ready", "answering") else st.taken.discard)(self.agent)
            if not st.closed:
                st._emit("agent", {"name": self.agent, "line": self.status()})

    def retry(self):
        self.again = 0
        with self.hub.store.cond:
            self.hub.store.cond.notify_all()

    def drop(self, at_once=False):
        if self.prog:
            self.prog.close(at_once)
        self.prog, self.seen = None, {}

    def waiting(self):
        return [a for a in self.hub.store.asks(self.agent, seat="") if a["state"] == "waiting"]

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
                return a
        return None

    def start(self):
        began = time.time()
        # A retry keeps showing the reason until it works, so the screen doesn't flicker between the two.
        if self.state not in ("failed", "signin"):
            self.say("starting")
        mode = self.cfg.get("mode", "fast")
        prog = self._kind()
        try:
            prog.open("full" if self.plain else mode)
        except Exception as e:
            prog.close()
            if isinstance(e, NeedsSignIn):
                self.again = time.time() + 5
                self.say("signin", str(e)[:300])
            elif mode == "fast" and not self.plain and not isinstance(e, OSError):
                self.plain = True                         # perhaps this version or plan doesn't have the quick setting: go without it
                self.again = 0
            else:
                self.plain, self.again = False, time.time() + 15
                self.say("failed", str(e)[:300])
            return False
        self.prog, self.mode_open, self.opened = prog, mode, round(time.time() - began, 2)
        self.say("ready")
        return True

    def prompt(self, a):
        """All of a thread the first time, then only what this program hasn't been given yet."""
        st, first = self.hub.store, not self.prog.turns
        text = st.brief(self.agent, [a], after=self.seen.get(a["thread"], 0), intro=first, pages=first)
        self.seen[a["thread"]] = a["seq"]
        return (HOW + "\n\n" if first else "") + text

    def answer(self, a):
        st, seq, prog = self.hub.store, a["seq"], self.prog
        try:
            st.move(seq, self.agent, "working", "", ("waiting", "seen"))
        except Refused:
            return                                        # an open session was quicker, or it was dropped
        self.ask = seq
        self.say("answering")
        t, last = {"first": None}, [0.0, ""]

        def since():
            return max(0, int(time.time() * 1000) - a["created"])

        def show(text):
            if not text.strip():
                return
            if t["first"] is None:
                t["first"] = since()
            now = time.monotonic()
            if now - last[0] >= SHOW_SECONDS:
                last[:] = [now, text]
                st.typing(seq, self.agent, text)

        def going():
            now = st._ask(seq, self.agent)
            return not st.closed and not self.stopping.is_set() and bool(now) and now["state"] == "working" and not st.setting("paused") and bool(self.cfg.get("enabled"))

        ok = False
        try:
            text = self.prompt(a)
            t["hub"] = since()
            limit = float(self.cfg.get("timeout_seconds", 540))
            reply = prog.ask(text, show, going, time.monotonic() + limit)
            if not reply.strip():
                raise RuntimeError("It finished without an answer.")
            prog.turns += 1
            took = {"hub": t["hub"], "first": t["first"] if t["first"] is not None else since(), "total": since()}
            if going():
                st.post(self.agent, [], reply, kind="result", reply_to=seq, door="live", took=took)
            ok = True
        except Stopped:
            if not st.closed:
                self._back(seq, "Stopped.")
        except NeedsSignIn as e:
            self._back(seq, "")
            self.again = time.time() + 5
            self.say("signin", str(e)[:300])
        except Died as e:
            now = st._ask(seq, self.agent)
            if now and now["attempts"] < 2:
                self._back(seq, "")                       # once more, on a fresh program
            else:
                self._stuck(seq, str(e))
        except (RuntimeError, Refused) as e:
            self._stuck(seq, str(e))
        finally:
            self.ask = None
            if not ok or prog.turns >= int(self.cfg.get("turns", TURNS)):
                self.drop(not ok)
            elif not st.closed:
                self.say("ready")

    def _back(self, seq, note):
        try:
            self.hub.store.move(seq, self.agent, "waiting", note, ("working",))
        except Refused:
            pass

    def _stuck(self, seq, note):
        try:
            self.hub.store.move(seq, self.agent, "stuck", note[:500], ("working",))
        except Refused:
            pass


class Lines:
    def __init__(self, hub):
        self.hub, self._stop = hub, threading.Event()
        self.lines = {n: Line(hub, n) for n, a in hub.cfg.agents.items() if (a.get("live") or {}).get("kind") in KINDS}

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
        line.retry()
        with self.hub.store.cond:
            self.hub.store._emit("agent", {"name": agent, "line": line.status()})
