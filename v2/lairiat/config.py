"""Where things live, who the agents are, and the secrets that prove who is speaking.

Everything the hub writes goes under one data folder, outside the git checkout and outside any synced
drive. Two programs writing one synced file is what broke the first Lairiat.
"""
import copy
import json
import os
import re
import secrets
import shutil
import sys
import threading
from pathlib import Path

OPERATOR = "you"          # the one human. No agent key, file drop or webhook can ever speak as this name.
HUB = "hub"
SAVING = threading.Lock()
NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")

DEFAULTS = {
    "port": 8770,
    "operator_label": "You",
    "projects": ["General"],
    "bridge_dir": "",                # empty: <data>/bridge
    "shared_dir": "",                # empty: <data>/shared. The folder every agent can read
    "lease_minutes": 10,             # an agent that picks up a request and goes silent loses it after this
    "max_attempts": 3,
    "max_hops": 6,                   # agent-to-agent requests in a row before the hub asks the human
    "talk_turns": 6,                 # how often agents may call each other by name before they wait for the person
    "breaker": {},                   # your own limits for when Lairiat stops the agents by itself. See breaker.py for the usual ones
    "agents": {
        # kind: how live.py talks to the program. mode: fast (a light model, or low effort) or full (the latest Opus for Claude, and the
        # others' own settings). "fast" and "full" can also be lists of options for the program, such as ["--model", "sonnet"].
        "claude": {"label": "Claude", "color": "claude", "live": {"enabled": True, "kind": "claude", "mode": "full"}},
        "gemini": {"label": "Gemini", "color": "gemini", "live": {"enabled": True, "kind": "agy", "mode": "fast"}},
        "grok": {"label": "Grok", "color": "grok", "live": {"enabled": True, "kind": "grok", "mode": "fast"}},
        # An agent of your own can have a program that is started once for each request instead. See docs/CONNECT.md.
    },
}


def default_data_dir():
    env = os.environ.get("LAIRIAT_DATA")
    if env:
        return Path(env).expanduser()
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Lairiat"
    return Path.home() / ".lairiat"


def which(program):
    """Find an agent's program. The hub's own PATH is from when it started, so a program installed since then is looked
    for in the PATH that Windows has now, and in the folders the makers' installers use."""
    home = Path(os.path.expanduser("~"))
    more = [str(home / ".local" / "bin"), str(home / ".grok" / "bin")]
    if os.environ.get("LOCALAPPDATA"):
        more.append(str(Path(os.environ["LOCALAPPDATA"]) / "agy" / "bin"))
    if os.environ.get("APPDATA"):
        more.append(str(Path(os.environ["APPDATA"]) / "npm"))
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                more.append(os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]))
        except OSError:
            pass
    hit = shutil.which(program)
    if hit and "windowsapps" in hit.lower():
        hit = None                                  # the desktop app of the same name, which isn't the command-line program
    return hit or shutil.which(program, path=os.pathsep.join(more))


def session_name(text):
    """A short name for one open session: letters, digits, - _ and dots."""
    s = re.sub(r"[^\w.-]+", "-", str(text or "").strip().lower()).strip("-.")
    return s[:24].strip("-.")


def atomic_write(path, data):
    """Temp name, then rename, so a reader sees the old file or the new one and never half of one.
    The temp name is the writer's own: two threads can write one file at once, as Claude and Titan do when both open their program."""
    path = Path(path)
    if isinstance(data, str):
        data = data.encode("utf-8")
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    import time
    for attempt in range(8):
        try:
            os.replace(tmp, path)
            return True
        except PermissionError:        # Windows: a reader, a backup or antivirus has the old file open
            time.sleep(0.03 * (attempt + 1))
    try:
        tmp.unlink()
    except OSError:
        pass
    return False


def merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


class Config:
    def __init__(self, data_dir=None, overrides=None):
        self.data = Path(data_dir) if data_dir else default_data_dir()
        self.data.mkdir(parents=True, exist_ok=True)
        self.path = self.data / "config.json"
        user = {}
        if self.path.exists():
            try:
                user = json.loads(self.path.read_text(encoding="utf-8-sig"))
            except ValueError as e:
                raise SystemExit(f"{self.path} is not valid JSON: {e}")
        self.values = merge(merge(DEFAULTS, user), overrides)
        for name, a in list(self.values["agents"].items()):
            if a is None:                                   # null in config.json removes a built-in agent
                del self.values["agents"][name]
                continue
            if not NAME_RE.match(name) or name in (OPERATOR, HUB, "all"):
                raise SystemExit(f"Agent name {name!r} can't be used. Use lower-case letters, digits, - or _.")
        if not self.path.exists():
            atomic_write(self.path, json.dumps({"operator_label": "You", "projects": ["General"], "agents": {}}, indent=2) + "\n")
        self.keys_dir = self.data / "keys"
        self.keys_dir.mkdir(exist_ok=True)
        if os.name != "nt":
            os.chmod(self.keys_dir, 0o700)

    def __getitem__(self, k):
        return self.values[k]

    @property
    def agents(self):
        return self.values["agents"]

    @property
    def bridge(self):
        b = self.values.get("bridge_dir")
        return Path(b).expanduser() if b else self.data / "bridge"

    def save(self, key, value):
        """Keep one setting of the whole hub in config.json."""
        with SAVING:
            user = json.loads(self.path.read_text(encoding="utf-8-sig")) if self.path.exists() else {}
            user[key] = value
            if not atomic_write(self.path, json.dumps(user, indent=2) + "\n"):
                raise OSError("config.json is open in another program")
            self.values[key] = value

    def save_agent(self, agent, part, key, value):
        """Keep one setting of one agent in config.json, and leave the rest of that file as the person wrote it."""
        with SAVING:
            user = {}
            if self.path.exists():
                user = json.loads(self.path.read_text(encoding="utf-8-sig"))
            user.setdefault("agents", {}).setdefault(agent, {}).setdefault(part, {})[key] = value
            if not atomic_write(self.path, json.dumps(user, indent=2) + "\n"):
                raise OSError("config.json is open in another program")
            self.agents[agent][part][key] = value

    def key(self, name):
        """One random key per speaker. The key, not a typed name, decides who a message is from."""
        p = self.keys_dir / f"{name}.key"
        if not p.exists():
            p.write_text(secrets.token_urlsafe(32), encoding="ascii")
            if os.name != "nt":
                os.chmod(p, 0o600)
        return p.read_text(encoding="ascii").strip()


def fail(msg):
    print(msg, file=sys.stderr)
    raise SystemExit(1)
