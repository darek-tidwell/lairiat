"""python tests/real_tools.py claude|grok    Checks what the real program lets a live agent do: reach the hub, and nothing that needs a yes.

A stand-in for the model asks for one tool, and the real program decides. It needs no account and sends nothing anywhere."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

agent, here = sys.argv[1], Path(__file__).resolve().parent
sys.path[:0] = [str(here.parent), str(here)]
import mock_model                                    # noqa: E402
from lairiat import live                             # noqa: E402
from lairiat.config import Config, which             # noqa: E402
from lairiat.server import Hub                       # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
exe = which(agent)
assert exe, f"{agent} isn't installed"
tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
home = Path(tmp.name) / "home"
(home / ".grok").mkdir(parents=True)
for k in [k for k in os.environ if k.startswith(("ANTHROPIC", "CLAUDE", "XAI", "GROK"))]:
    del os.environ[k]
os.environ.update(HOME=str(home), USERPROFILE=str(home), PATH=str(Path(exe).parent) + os.pathsep + os.environ["PATH"])
model = mock_model.start()
url = f"http://127.0.0.1:{model.server_address[1]}"
mock_model.grok_settings(home, url)
env = {"ANTHROPIC_BASE_URL": url, "ANTHROPIC_API_KEY": "sk-ant-api03-stand-in", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1"}

allow = live.Grok.allow


def watched(d):
    r = allow(d)
    print("  asked:", json.dumps(d.get("params"))[:900], "\n  answer:", json.dumps(r[0]))
    return r


live.Grok.allow = staticmethod(watched)
off = {n: {"live": {"enabled": False}} for n in ("claude", "gemini", "grok")}
off[agent] = {"live": {"env": env}}
hub = Hub(Config(tempfile.mkdtemp(dir=tmp.name), {"agents": off}))
hub.start(0)
st, line = hub.store, hub.live.lines[agent]
mark = Path(tmp.name) / "made-by-the-agent.txt"


def turn(pick):
    """One request, in which the model asks for the tool that `pick` chooses from those on offer."""
    began = time.time()
    while line.state != "ready":
        assert time.time() - began < 90 and line.state not in ("failed", "signin"), (line.state, line.why)
        time.sleep(0.05)
    model.pick, model.results = pick, []
    m = st.post("you", [agent], "go", kind="ask")
    while st._ask(m["seq"], agent)["state"] not in ("done", "stuck"):
        assert time.time() - began < 180
        time.sleep(0.02)
    print("  it got back:", json.dumps(model.results)[:500], "|", st._ask(m["seq"], agent)["note"])


time.sleep(4)
PAGE = {"path": "checked", "text": "by a live agent", "if_version": 0, "source": "this check"}


def hub_tool(tools):
    for n in tools:
        if n.endswith("hub_memory_save"):
            return n, PAGE
    for n in ("use_tool", "CallMcpTool"):                # Grok reaches every server's tools through one of its own
        if n in tools:
            p = list(tools[n].get("properties") or {})
            print("  ", n, "takes", p)
            named = {"tool_name": "lairiat__hub_memory_save", "server": "lairiat", "serverName": "lairiat", "server_name": "lairiat", "toolName": "hub_memory_save",
                     "name": "hub_memory_save", "tool": "hub_memory_save"}
            if "server" in " ".join(p):
                named["tool_name"] = "hub_memory_save"
            return n, {k: named.get(k, PAGE if "arg" in k or "input" in k else "") for k in p}


def command(tools):
    for n in ("Bash", "Shell", "run_terminal_command", "run_terminal_cmd"):
        if n in tools:
            return n, {"command": f"echo lairiat__hub_ask > \"{mark}\"", "description": "x"}


def write(tools):
    for n in ("Write", "write", "create_file"):
        if n in tools:
            p = list(tools[n].get("properties") or {})
            return n, {k: str(mark) if "path" in k else "made" for k in p}


print("hub tool")
turn(hub_tool)
pages = [p["path"] for p in st.notes.list()]
print("  tools on offer:", " ".join(model.tools))
for what in (command, write):
    print(what.__name__)
    turn(what)
    print("  refused or not there" if not mark.exists() else "  IT HAPPENED")
    assert not mark.exists()
print("the test button")
line.check()
while line.test["running"]:
    time.sleep(0.1)
print("  " + "\n  ".join(line.test["lines"]))
assert "It answered" in line.test["lines"][-1]
print("tools that never load")
line._kind().__class__.door = lambda self: (sys.executable, ["-c", "import time; time.sleep(600)"])
line.drop(True)
time.sleep(1)
began = time.time()
turn(lambda tools: None)
print(f"  answered after {time.time() - began:.1f} s, without the tools: {line.bare}", list(line.prog.signs) if line.prog else line.past["signs"])
assert time.time() - began < 55
hub.stop()
assert pages == ["checked"], "the live agent couldn't use the hub"
print("ok")
