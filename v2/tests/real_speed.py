"""python tests/real_speed.py claude|grok [other v2 folder]    Times the real program through a hub, with a stand-in for its model.

What it shows is the hub's and the program's own time. The model's thinking time comes on top, and only a signed-in account has that.
Given another v2 folder (an older version), it times that one instead. Everything happens in a temporary home, without an account."""
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

agent, here = sys.argv[1], Path(__file__).resolve().parent
v2 = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else here.parent
sys.path[:0] = [str(v2), str(here)]
import mock_model                                    # noqa: E402
from lairiat.config import Config, which             # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
program = {"claude": "claude", "grok": "grok"}[agent]
exe = which(program)
assert exe, f"{program} isn't installed"
tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
home = Path(tmp.name) / "home"
(home / ".grok").mkdir(parents=True)
for k in [k for k in os.environ if k.startswith(("ANTHROPIC", "CLAUDE", "XAI", "GROK"))]:
    del os.environ[k]
os.environ.update(HOME=str(home), USERPROFILE=str(home), PATH=str(Path(exe).parent) + os.pathsep + os.environ["PATH"])


def run(think, write, times):
    model = mock_model.start(think, write)
    url = f"http://127.0.0.1:{model.server_address[1]}"
    (home / ".grok" / "config.toml").write_text(
        f'[cli]\nauto_update = false\n[models]\ndefault = "m"\n[model.m]\nmodel = "stand-in"\nname = "Stand-in"\nbase_url = "{url}/v1"\napi_key = "none"\n'
        'context_window = 128000\n')
    env = {"ANTHROPIC_BASE_URL": url, "ANTHROPIC_API_KEY": "sk-ant-api03-stand-in", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1"}
    os.environ.update(env)
    from lairiat.server import Hub
    new = (v2 / "lairiat" / "live.py").exists()
    off = {n: {"live": {"enabled": False}} if new else {"wake": {"enabled": False}} for n in ("claude", "gemini", "grok")}
    off[agent] = {"live": {"env": env}} if new else {"wake": {"enabled": True, "max_per_hour": 99}}
    hub = Hub(Config(tempfile.mkdtemp(dir=tmp.name), {"agents": off}))
    hub.start(0)
    st, first, total = hub.store, [], []
    opened = ""
    if new:
        line, began = hub.live.lines[agent], time.time()
        while line.state != "ready":
            assert time.time() - began < 60 and line.state != "failed", (line.state, line.why)
            time.sleep(0.02)
        opened = f"opened once in {line.opened:.1f} s; "
        time.sleep(3)
    for i in range(times):
        t = time.perf_counter()
        m = st.post("you", [agent], "How are you?", kind="ask")
        seen = None
        while st._ask(m["seq"], agent)["state"] not in ("done", "stuck"):
            if seen is None and getattr(st, "writing", None):
                seen = time.perf_counter() - t
            assert time.perf_counter() - t < 120
            time.sleep(0.003)
        a = st._ask(m["seq"], agent)
        assert a["state"] == "done", a
        total.append(time.perf_counter() - t)
        first.append(seen if seen is not None else total[-1])
        time.sleep(0.3)
    hub.stop()
    time.sleep(1)
    print(f"{'new' if new else 'old'} {agent}, model takes {think:g} s to its first word and {write:g} s to write: {opened}"
          f"first words on screen {statistics.median(first):.2f} s, whole answer {statistics.median(total):.2f} s "
          f"(slowest {max(total):.2f}), largest message to the model {max(model.sizes) / 1000:.0f} KB, tools: {' '.join(model.tools)}")
    model.shutdown()


run(0, 0, 5)
run(1, 4, 3)
