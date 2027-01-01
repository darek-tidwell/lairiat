"""Connects the agents on this computer to the hub, and starts the hub at sign-in.

It says what it will change and asks before each one. Files it edits are copied to <name>.lairiat-backup first,
only Lairiat's own entries are touched, and `setup --undo` takes them out again.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from .config import atomic_write, which

V2 = Path(__file__).resolve().parent.parent
NAME = "lairiat"


def home():
    return Path(os.path.expanduser("~"))


def command(agent):
    return [sys.executable, str(V2), "mcp", "--agent", agent]


def works(exe, args, want):
    """An entry is good when it runs this folder with a Python that still exists. A computer can have several Pythons, and
    the one that ran setup last time is as good as this one."""
    return list(args) == want[1:] and bool(exe) and Path(str(exe)).exists()


class Problem(Exception):
    pass


# ---- settings files ----------------------------------------------------------------------------------------
def load(path):
    if not path.exists() or not path.read_text(encoding="utf-8-sig").strip():
        return {}
    try:
        d = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise Problem(f"{path} isn't plain JSON ({e}), so it was left alone. See docs/CONNECT.md to add it by hand.")
    if not isinstance(d, dict):
        raise Problem(f"{path} isn't in the expected form, so it was left alone.")
    return d


def save(path, d):
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = path.with_name(path.name + ".lairiat-backup")
    if path.exists() and not backup.exists():            # the first copy is the one from before Lairiat
        shutil.copy2(path, backup)
    if not atomic_write(path, json.dumps(d, indent=2, ensure_ascii=False) + "\n"):
        raise Problem(f"{path} is open in another program. Close it and try again.")


def run(program, *args):
    exe = which(program)
    if not exe:
        raise Problem(f"{program} isn't installed on this account.")
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        return subprocess.run([exe, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60, **flags)
    except subprocess.TimeoutExpired:
        raise Problem(f"{program} didn't answer within a minute.")


def must(r):
    if r.returncode:
        raise Problem((r.stderr.strip() or r.stdout.strip() or f"It stopped with code {r.returncode}.")[-300:])


# ---- one class per change ----------------------------------------------------------------------------------
class Servers:
    """Claude Code and Grok Build keep their own list of servers, and have a command that edits it. The list is only read
    here: asking the program for it would start every server on it.

    Grok Build also reads Claude Code's list. Its own entry has to exist and have the same name, or it would come in as Claude.
    """
    def __init__(self, agent, program, label, scope=()):
        self.agent, self.program, self.label, self.scope = agent, program, label, list(scope)
        self.what = f"Connect {label}"

    def available(self):
        return bool(which(self.program)) or self.app_only()

    def file(self):
        base = os.environ.get("CLAUDE_CONFIG_DIR")
        return (Path(base) if base else home()) / ".claude.json"

    def app_only(self):
        """Claude's desktop app runs Code sessions without the `claude` command, and reads the same list."""
        return self.agent == "claude" and not which("claude") and self.file().exists()

    def current(self):
        """'same', 'other' (an entry from another folder or Python), or ''."""
        if self.agent == "claude":
            e = (load(self.file()).get("mcpServers") or {}).get(NAME)
            return "" if not e else "same" if works(e.get("command"), e.get("args") or [], command(self.agent)) else "other"
        path = home() / ".grok" / "config.toml"
        text = path.read_text(encoding="utf-8-sig", errors="replace") if path.exists() else ""
        m = re.search(r'^\s*\[mcp_servers\.(?:%s|"%s")\](.*?)(?=^\s*\[(?!\s*["\'])|\Z)' % (NAME, NAME), text, re.M | re.S)
        if not m:
            return ""
        return "same" if all(c in m[1] or c.replace("\\", "\\\\") in m[1] for c in command(self.agent)[1:]) else "other"

    def done(self):
        return self.current() == "same"

    def present(self):
        return bool(self.current())

    def do(self):
        if self.app_only():
            return self.write({"type": "stdio", "command": sys.executable, "args": command(self.agent)[1:], "env": {}})
        if self.current() == "other":
            self.undo()
        must(run(self.program, "mcp", "add", *self.scope, NAME, "--", *command(self.agent)))
        if not self.done():
            raise Problem(f"{self.program} said it was added, but the entry isn't where Lairiat expects it. Check with: {self.program} mcp list")

    def write(self, entry):
        """An open session saves this file too, so read it at the last moment and check that the change is still there."""
        for _ in range(3):
            d = load(self.file())
            servers = d.setdefault("mcpServers", {})
            servers.pop(NAME, None)
            if entry:
                servers[NAME] = entry
            save(self.file(), d)
            time.sleep(0.5)
            if self.present() == bool(entry):
                return
        raise Problem("Claude keeps saving its settings over the change. Close the Claude app, then try again.")

    def undo(self):
        if not self.present():
            return
        if self.app_only():
            return self.write(None)
        must(run(self.program, "mcp", "remove", *self.scope, NAME))


class ClaudeHooks:
    label, what = "Claude Code", "Let Claude Code pick up waiting requests as it starts and before it goes idle"

    def path(self):
        return Path(os.environ.get("CLAUDE_CONFIG_DIR") or home() / ".claude") / "settings.json"

    def available(self):
        return steps()[0].available()

    @staticmethod
    def ours(hook):
        """The folder a hook of Lairiat's runs, or None. One from a copy that has moved or gone counts too."""
        a = hook.get("args") if isinstance(hook, dict) else None
        if not isinstance(a, list) or len(a) != 3 or a[1] != "hook" or a[2] not in ("start", "stop"):
            return None
        d = Path(str(a[0]))
        return d if d == V2 or not d.exists() or (d / "lairiat" / "hook.py").exists() else None

    def found(self, event):
        hooks = load(self.path()).get("hooks") or {}
        return [h for g in hooks.get(event) or [] for h in g.get("hooks") or [] if self.ours(h)]

    def done(self):
        return all(len(hs) == 1 and works(hs[0].get("command"), hs[0]["args"], ["", str(V2), "hook", m])
                   for hs, m in ((self.found("SessionStart"), "start"), (self.found("Stop"), "stop")))

    def present(self):
        return bool(self.found("SessionStart") or self.found("Stop"))

    def do(self):
        d = self.without(load(self.path()))
        for event, moment in (("SessionStart", "start"), ("Stop", "stop")):
            d.setdefault("hooks", {}).setdefault(event, []).append(
                {"hooks": [{"type": "command", "command": sys.executable, "args": [str(V2), "hook", moment], "timeout": 15}]})
        save(self.path(), d)

    def without(self, d):
        hooks = d.get("hooks") or {}
        for event in ("SessionStart", "Stop"):
            kept = []
            for g in hooks.get(event) or []:
                left = [h for h in g.get("hooks") or [] if not self.ours(h)]
                if left or not g.get("hooks"):
                    kept.append({**g, "hooks": left} if "hooks" in g else g)
            if kept:
                hooks[event] = kept
            else:
                hooks.pop(event, None)
        if not hooks:
            d.pop("hooks", None)
        return d

    def undo(self):
        save(self.path(), self.without(load(self.path())))


class Antigravity:
    label, what = "Antigravity (Gemini)", "Connect Antigravity"

    def path(self):
        return home() / ".gemini" / "config" / "mcp_config.json"

    def available(self):
        return bool(which("agy")) or self.path().parent.exists()

    def entry(self):
        c = command("gemini")
        return {"command": c[0], "args": c[1:]}

    def done(self):
        e = (load(self.path()).get("mcpServers") or {}).get(NAME) or {}
        return works(e.get("command"), e.get("args") or [], command("gemini"))

    def present(self):
        return NAME in (load(self.path()).get("mcpServers") or {})

    def do(self):
        d = load(self.path())
        d.setdefault("mcpServers", {})[NAME] = self.entry()
        save(self.path(), d)

    def undo(self):
        d = load(self.path())
        if (d.get("mcpServers") or {}).pop(NAME, None):
            save(self.path(), d)


class AtSignIn:
    label, what = "Windows", "Start the hub when you sign in, in a minimized window"

    def path(self):
        return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Lairiat hub.cmd"

    def available(self):
        return os.name == "nt" and bool(os.environ.get("APPDATA"))

    def text(self, exe=sys.executable):
        exe, v2 = (str(p).replace("%", "%%") for p in (exe, V2))
        return f"@echo off\r\nchcp 65001 >nul\r\nstart \"Lairiat hub\" /min \"{exe}\" \"{v2}\" serve\r\n"

    def done(self):
        if not self.present():
            return False
        now = self.path().read_bytes().decode("utf-8", "replace")
        exe = (re.search(r'/min "(.+?)"', now) or ["", ""])[1].replace("%%", "%")
        return bool(exe) and Path(exe).exists() and now == self.text(exe)

    def present(self):
        return self.path().exists()

    def do(self):
        self.path().parent.mkdir(parents=True, exist_ok=True)
        self.path().write_bytes(self.text().encode("utf-8"))

    def undo(self):
        self.path().unlink(missing_ok=True)


def steps():
    return [Servers("claude", "claude", "Claude Code", ("--scope", "user")), ClaudeHooks(), Antigravity(),
            Servers("grok", "grok", "Grok Build", ("--scope", "user")), AtSignIn()]


def state(step, any_trace=False):
    """'on', 'off', 'missing', or the reason it couldn't be read. With any_trace, an entry that no longer works is 'on' too."""
    try:
        return "missing" if not step.available() else "on" if (step.present() if any_trace else step.done()) else "off"
    except (Problem, OSError) as e:
        return str(e)


# ---- what the screen uses ----------------------------------------------------------------------------------
PARTS = {"claude": (0, 1), "gemini": (2,), "grok": (3,), "windows": (4,)}
BUSY = threading.Lock()


def parts(agent):
    all_ = steps()
    return [all_[i] for i in PARTS.get(agent, ())]


def summary(agent):
    """'on', 'off', 'missing' (nothing here to connect), '' (no setup for this agent), or what is wrong."""
    got = [state(s) for s in parts(agent)]
    if not got or "missing" in got:
        return "missing" if got else ""
    return next((g for g in got if g not in ("on", "off")), "on" if set(got) == {"on"} else "off")


def switch(agent, on):
    if not parts(agent):
        raise Problem("There is no automatic setup for that. See docs/CONNECT.md.")
    with BUSY:
        for s in parts(agent):
            now = state(s, not on)
            if now == "missing":
                raise Problem(f"{s.label} isn't installed on this account.")
            if now not in ("on", "off"):
                raise Problem(now)
            if now == ("off" if on else "on"):
                s.do() if on else s.undo()


def main(yes=False, undo=False, ask=input, out=print):
    failed, missing = 0, {"Windows"}
    for s in steps():
        now = state(s, undo)
        if now == "missing":
            if s.label not in missing:
                out(f"-  {s.label} isn't installed on this account. Skipped.")
            missing.add(s.label)
            continue
        if now == ("off" if undo else "on"):
            out(f"ok {s.what}: already {'off' if undo else 'done'}.")
            continue
        if now not in ("on", "off"):
            out(f"!  {s.what}: {now}")
            failed += 1
            continue
        q = f"{'Take out: ' if undo else ''}{s.what}? [y/N] "
        if not yes:
            try:
                if ask(q).strip().lower() not in ("y", "yes"):
                    out("   Skipped.")
                    continue
            except EOFError:
                out("\nNobody answered, so nothing more was changed.")
                return 1
        try:
            s.undo() if undo else s.do()
            out(f"ok {s.what}: {'taken out' if undo else 'done'}.")
        except (Problem, OSError) as e:
            out(f"!  {s.what}: {e}")
            failed += 1
    if not undo and not failed:
        out("\nClose and reopen any agent that was already running, so it notices the change.")
    return 1 if failed else 0
