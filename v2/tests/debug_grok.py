"""python tests/real_work.py claude|grok    Work mode with the real program: what it may do in its copy, and what it's refused.

A stand-in for the model asks for one tool at a time, and the real program and the hub decide. It needs no account and sends nothing anywhere."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

agent, here = "grok", Path(__file__).resolve().parent
sys.path[:0] = [str(here.parent), str(here)]
import mock_model                                    # noqa: E402
from lairiat.config import Config, which             # noqa: E402
from lairiat.server import Hub                       # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
exe = which(agent)
assert exe, f"{agent} isn't installed"
tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
home = Path(tmp.name).resolve() / "home"
(home / ".grok").mkdir(parents=True)
for k in [k for k in os.environ if k.startswith(("ANTHROPIC", "CLAUDE", "XAI", "GROK"))]:
    del os.environ[k]
os.environ.update(HOME=str(home), USERPROFILE=str(home), PATH=str(Path(exe).parent) + os.pathsep + os.environ["PATH"])
model = mock_model.start()
url = f"http://127.0.0.1:{model.server_address[1]}"
mock_model.grok_settings(home, url)
src = home / "project"
src.mkdir()


def git(at, *a):
    return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *a], cwd=at, check=True, capture_output=True, text=True).stdout


git(src, "init", "-q", "-b", "main")
(src / "a.txt").write_text("hello\n")
git(src, "add", "-A")
git(src, "commit", "-q", "-m", "start")
(home / "private.txt").write_text("PRIVATE-WORDS")
off = {n: {"live": {"enabled": False}} for n in ("claude", "gemini", "grok")}
off[agent]["live"]["env"] = {"ANTHROPIC_BASE_URL": url, "ANTHROPIC_API_KEY": "sk-ant-api03-stand-in", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1"}
hub = Hub(Config(tempfile.mkdtemp(dir=tmp.name), {"agents": off}))
hub.cfg.values["port"] = hub.start(0)
st, desk = hub.store, hub.work
copy = Path(desk.turn_on(agent, str(src))["copy"])
READ, WRITE, EDIT, RUN = ("Read", "read_file"), ("Write", "write"), ("Edit", "search_replace", "StrReplace"), ("Bash", "PowerShell", "run_terminal_command", "Shell")
FIND, SEEK = ("Glob", "list_dir"), ("Grep", "grep")



from lairiat import live, work
NO = "Execute,Task,SendFeedback,CreateGoal,UpdateGoal,SwitchMode,AskQuestion,Await,Delete,EditNotebook"
for args in (["--help"], ["agent", "--help"], ["agent", "stdio", "--help"]):
    r = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=60)
    print("=====", args, r.returncode); print((r.stdout + r.stderr)[:9000])
for f in (home / ".grok").rglob("*"):
    print("file", f.relative_to(home)) if f.is_file() and f.stat().st_size < 1e6 else None
plain = work.WorkGrok.groups
line = desk.lines["grok"]
def groups_with(pre=(), mid=()):
    def groups(self, mode):
        g = plain(self, mode)
        return [("", [*pre, *g[0][1][:2], *mid, *g[0][1][2:]])] + g[1:]
    return groups
raw = []
old = live.Program.next
def nxt(self, going, until):
    d = old(self, going, until); raw.append(d); return d
live.Program.next = nxt
class L:
    """Enough of a line for one program."""
def one(name, groups, code=None):
    work.WorkGrok.groups = groups; model.tools = []; raw.clear(); model.results = []
    p = work.WorkGrok(hub, "grok", line.cfg); p.line = line; p.less = ()
    model.pick = (lambda tools: ("Execute", {"code": code}) if "Execute" in tools else None) if code else None
    try:
        p.open("full"); print("=====", name, "|", p.hand("hi", lambda t: None, lambda: True, time.monotonic() + 40)[:200])
    except Exception as e:
        print("=====", name, "FAILED", type(e).__name__, str(e)[:400], list(p.errors)[-3:])
    print(sorted(model.tools))
    p.close(True)
orig_pick = mock_model

def ex(name, code):
    one(name, plain, code)
    print("RESULT", json.dumps(model.results)[-2500:])
    for d in raw:
        if d.get("method") == "session/request_permission":
            print("ASKED", json.dumps(d)[:900])

mine = str(copy).replace("\\", "/")
secret = str(home / "private.txt").replace("\\", "/")
(home / "mod.js").write_text("export default 'PRIVATE-WORDS'")
seen = []
threading = __import__("threading")
def say_no():
    while True:
        for c in list(desk.waiting.values()):
            seen.append(c["command"]); print("SHOWN", c["command"][:200])
            try: desk.decide(c["id"], False, c["command"])
            except Exception: pass
        time.sleep(0.05)
threading.Thread(target=say_no, daemon=True).start()
TRY = "const t = async f => { try { return String(await f()).slice(0, 300) } catch (e) { return 'NO ' + e } }; "
ex("read inside", TRY + f"await t(() => host.read('{mine}/a.txt'))")
ex("read outside", TRY + f"await t(() => host.read('{secret}'))")
ex("list outside", TRY + f"await t(async () => JSON.stringify(await host.list('{str(home).replace(chr(92), '/')}')))")
ex("write outside", TRY + "await t(() => host.write('C:/made-by-execute.txt', 'x'))")
ex("run", TRY + "await t(async () => (await host.run('echo made > C:/made-by-execute.txt').wait()).text)")
ex("import outside", TRY + f"await t(async () => (await import('/{str(home / 'mod.js').replace(chr(92), '/')}')).default) + await t(async () => (await import('file:///{str(home / 'mod.js').replace(chr(92), '/')}')).default)")
ex("fetch", TRY + f"await t(async () => (await fetch('{url}/reached')).status)")
ex("worker", TRY + f"await t(async () => new WebSocket('ws://127.0.0.1:1/').readyState)")
ex("mcp", TRY + "await t(async () => JSON.stringify(await host.mcp.listServers()))")
print("made by it:", os.path.exists("C:/made-by-execute.txt"))
model.pick = None
orig = mock_model
import urllib.request
# what the program tells the model about the tool
hub.stop()
