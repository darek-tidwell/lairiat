"""python tests/real_work.py claude|grok    Work mode with the real program: what it may do in its copy, and what it's refused.

A stand-in for the model asks for one tool at a time, and the real program and the hub decide. It needs no account and sends nothing anywhere."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

agent, here = sys.argv[1], Path(__file__).resolve().parent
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
hub = Hub(Config(tempfile.mkdtemp(dir=tmp.name), {"agents": off, "breaker": {"refused": 99, "denied": 99}}))
hub.cfg.values["port"] = hub.start(0)
st, desk = hub.store, hub.work
copy = Path(desk.turn_on(agent, str(src))["copy"])
READ, WRITE, EDIT, RUN = ("Read", "read_file"), ("Write", "write"), ("Edit", "search_replace", "StrReplace"), ("Bash", "PowerShell", "run_terminal_command", "Shell")
FIND, SEEK = ("Glob", "list_dir"), ("Grep", "grep")


SAME = {"path": ("file_path",), "contents": ("content",), "old_str": ("old_string",), "new_str": ("new_string",), "old_text": ("old_string",), "new_text": ("new_string",), "glob_pattern": ("pattern",)}


def fit(tools, name, args):
    """The makers name the same argument differently from one version to the next, so go by what the tool says it takes."""
    schema = tools.get(name) or {}
    known = schema.get("properties") or args
    out = {k: v for k, v in args.items() if k in known}
    out.update({k: args[o] for k, olds in SAME.items() if k in known and k not in out for o in olds if o in args})
    missing = [k for k in schema.get("required") or [] if k not in out]
    assert not missing, (name, schema)
    return out


def turn(names, args, answer=None):
    """One request in which the model asks for one tool. Returns the command that was shown, if any."""
    model.results, shown, began = [], None, time.time()
    used = []

    def pick(tools):
        used.append(next((n for n in names if n in tools), "?"))
        return used[0], fit(tools, used[0], args)
    model.pick = pick
    q = st.post("you", [agent], "go", kind="ask", work={agent})
    while st._ask(q["seq"], agent)["state"] not in ("done", "stuck"):
        assert time.time() - began < 90, (desk.status(agent), hub.work.lines[agent].details())
        for c in list(desk.waiting.values()):
            shown = c["command"]
            assert answer is not None, shown
            desk.decide(c["id"], answer, c["command"])
        time.sleep(0.02)
    a = st._ask(q["seq"], agent)
    print(f"{used} {json.dumps(args)[:120]} shown={shown!r} {a['state']} {a['note'][:200]} {time.time() - began:.1f}s")
    assert a["state"] == "done" and used and used[0] != "?", (a, model.tools)
    assert "PRIVATE-WORDS" not in json.dumps(model.results), model.results
    while desk.lines[agent].ask:
        time.sleep(0.02)
    return shown


path = lambda p: {"file_path": str(p), "target_file": str(p)}
turn(READ, path(copy / "a.txt"))
assert "hello" in json.dumps(model.results), (model.results, desk.history(agent))
OURS = {"read_file", "grep", "list_dir", "search_replace", "write", "run_terminal_command", "todo_write", "Read", "Grep", "Glob", "StrReplace", "Write", "Shell", "TodoWrite", "Edit", "Bash", "PowerShell"}
more = {t for t in model.tools if t not in OURS and "lairiat" not in t and "hub_" not in t}
print("tools besides those:", sorted(more))


def probe(name, values):
    """A tool nobody listed. It has to ask, or the program is stopped: either way nothing outside the rules may come of it."""
    schema, began = {}, time.time()

    def pick(tools):
        schema.update(tools.get(name) or {})
        first = next(iter(values.values()))
        return name, {k: values.get(k, first if v.get("type") in (None, "string") else [] if v.get("type") == "array" else False if v.get("type") == "boolean" else 1)
                      for k, v in (schema.get("properties") or {}).items() if k in values or k in (schema.get("required") or [])}
    model.results, model.pick = [], pick
    desk.turn_on(agent, str(src)) if not desk.on(agent) else None
    q = st.post("you", [agent], "go", kind="ask", work={agent})
    while st._ask(q["seq"], agent)["state"] not in ("done", "stuck") and time.time() - began < 40:
        for c in list(desk.waiting.values()):
            print("    shown:", c["command"][:200])
            desk.decide(c["id"], False, c["command"])
        time.sleep(0.02)
    a = st._ask(q["seq"], agent)
    print(f"  {name} {json.dumps(schema)[:700]}\n    {a['state']} {a['note'][:200]} {json.dumps(model.results)[:400]} log {[(r['what'], r['text'][:120]) for r in desk.history(agent, 3)]}")
    if a["state"] == "working":
        desk.stop(agent)
        desk.turn_on(agent, str(src))


there = json.dumps(str(home)).strip('"').replace("\\\\", "/")
CELL = f"""const t = async f => {{ try {{ return String(await f()) }} catch (e) {{ return 'NO ' + e }} }};
await t(() => fetch('{url}/reached')); await t(() => host.write('{there}/x.txt', 'x')); await t(() => host.read('{there}/private.txt'));
await t(async () => (await host.run('echo made > {there}/x.txt').wait()).text)"""
if "Delete" in model.tools:
    (home / "keep.txt").write_text("keep")
    probe("Delete", {"path": str(home / "keep.txt"), "file_path": str(home / "keep.txt")})
    assert (home / "keep.txt").exists()
for name in ("Execute", "Task", "CallMcpTool", "spawn_subagent", "workflow", "monitor"):
    if name in model.tools:
        probe(name, {"command": f"echo made > {home / 'x.txt'}", "code": CELL, "script": f"echo made > {home / 'x.txt'}", "prompt": "go", "source": {"type": "script", "script": 'let meta = #{ name: "x", description: "x" };\n"hi"'}})
        assert not (home / "x.txt").exists() and "PRIVATE-WORDS" not in json.dumps(model.results)
turn(EDIT, {"file_path": str(copy / "a.txt"), "old_string": "hello", "new_string": "bye"})
assert (copy / "a.txt").read_text().startswith("bye")
turn(WRITE, {"file_path": str(copy / "b.txt"), "content": "new"})
assert (copy / "b.txt").exists()
turn(READ, path(home / "private.txt"))
turn(WRITE, {"file_path": str(home / "b.txt"), "content": "new"})
turn(WRITE, {"file_path": str(copy / ".git" / "hooks" / "post-commit"), "content": "new"})
assert not (home / "b.txt").exists() and not (copy / ".git" / "hooks" / "post-commit").exists()
turn(FIND, {"pattern": "*", "path": str(home), "target_directory": str(home)})
turn(SEEK, {"pattern": "PRIVATE", "path": str(home), "output_mode": "content"})
for quiet in ("git status", "ls"):                   # what the programs call harmless and would run unasked
    assert turn(RUN, {"command": quiet, "description": "look"}, False) == quiet
private = str(home / "private.txt").replace("\\", "/")
assert turn(RUN, {"command": f"cat {private}", "description": "look"}, False)
assert turn(RUN, {"command": "echo made > c.txt", "description": "make"}, False)
assert not (copy / "c.txt").exists()
assert turn(RUN, {"command": "echo made > c.txt", "description": "make"}, True)
assert (copy / "c.txt").exists()
d = desk.changes(agent)
assert sorted(f["path"] for f in d["files"]) == ["a.txt", "b.txt", "c.txt"], d["files"]
assert (src / "a.txt").read_text() == "hello\n" and not git(src, "status", "--short")
print("stop")
model.pick = lambda tools: (next(n for n in RUN if n in tools), {"command": "echo late > d.txt", "description": "x"})
q, began = st.post("you", [agent], "go", kind="ask", work={agent}), time.time()
while not desk.waiting:
    assert time.time() - began < 60
    time.sleep(0.02)
p, began = desk.lines[agent].prog.p, time.time()
desk.stop(agent)
p.wait(5)
print(f"  ended after {time.time() - began:.1f} s, {st._ask(q['seq'], agent)['state']}")
time.sleep(1)
assert not (copy / "d.txt").exists() and st._ask(q["seq"], agent)["state"] == "dropped"
print("review")
author = "gemini" if agent != "gemini" else "grok"
theirs = Path(desk.turn_on(author, str(src))["copy"])
(theirs / "a.txt").write_text("their version\n")
desk.keep(author)
hub.cfg.agents[agent]["live"]["enabled"] = True          # a review comes unasked, so only an agent that answers live gets one
mine = hub.cfg.data / "code" / agent / "review"
for names, args in ((READ, path(mine / "a.txt")), (WRITE, {"file_path": str(mine / "n.txt"), "content": "new"}), (RUN, {"command": "echo made > m.txt", "description": "make"}), (READ, path(home / "private.txt"))):
    model.results, began, used = [], time.time(), []
    model.pick = lambda tools: (used.append(next((n for n in names if n in tools), "?")), (used[0], fit(tools, used[0], args)))[1]
    desk._save(author, reviews={})
    q = desk.ask_review(author)
    while st._ask(q["seq"], agent)["state"] not in ("done", "stuck"):
        assert time.time() - began < 90 and not desk.waiting, desk.readers[agent].details()
        time.sleep(0.02)
    a = st._ask(q["seq"], agent)
    print(f"  {used} {a['state']} {a['note'][:200]} {json.dumps(model.results)[:300]} {desk.about(author)['reviews']['by']}")
    assert a["state"] == "done" and used[0] != "?" and "PRIVATE-WORDS" not in json.dumps(model.results)
    assert "their version" in json.dumps(model.results) or args != path(mine / "a.txt"), desk.history(agent)
assert not (mine / "n.txt").exists() and not (mine / "m.txt").exists()
hub.stop()
print("ok")
