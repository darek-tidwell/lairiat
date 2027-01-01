"""Installs one agent for real through a running hub, then connects and disconnects it. For a throwaway computer only."""
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lairiat.config import Config, which      # noqa: E402
from lairiat.server import Hub                # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
agent = sys.argv[1]
hub = Hub(Config())
port = hub.start(0)


def call(path, body=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode() if body else None,
                               {"Cookie": f"lairiat_{port}={hub.cfg.key('you')}", "X-Lairiat": "1"})
    with urllib.request.urlopen(r, timeout=90) as x:
        return json.load(x)["agents"][agent]


now = call("/api/setup")
print("before:", now)
assert not now["found"], "already installed here"
began = time.time()
now = call("/api/install", {"agent": agent})
while now["installing"]:
    time.sleep(2)
    now = call("/api/setup")
print(f"after {time.time() - began:.0f} s:", now)
print((hub.cfg.data / f"install-{agent}.log").read_text(encoding="utf-8", errors="replace")[-1500:])
assert now["found"] and not now["failed"]
print("program:", which(now["program"]))
now = call("/api/setup", {"agent": agent, "on": True})
print("connect:", now["connected"])
assert now["connected"] == "on"
assert call("/api/setup", {"agent": agent, "on": False})["connected"] == "off"
print("disconnect: off")
# Nobody is signed in here, so the live line must say exactly that, and soon.
line, began = hub.live.lines[agent], time.time()
m = hub.store.post("you", [agent], "Are you there?", kind="ask")
while line.state not in ("signin", "failed") and time.time() - began < 60:
    time.sleep(0.1)
print(f"signed out, shown {time.time() - began:.1f} s after asking: {line.state}: {line.why}")
assert line.state == "signin"
assert hub.store._ask(m["seq"], agent)["state"] == "waiting"
hub.stop()
