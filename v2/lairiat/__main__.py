"""python -m lairiat [serve | setup | check | send | reply | wait | mcp | hook | key | import]"""
import argparse
import json
import os
import subprocess
import sys
import time
import webbrowser

from . import __version__
from .config import OPERATOR, Config, fail, which


def close_other(there):
    """End a hub of another version, with the programs it has open. Messages are kept in the log, so nothing said is lost."""
    pid = there.get("pid")
    if not isinstance(pid, int) or pid < 5 or pid == os.getpid():
        return False
    try:
        if os.name == "nt":
            return subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=15).returncode == 0
        import signal
        os.kill(pid, signal.SIGINT)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def serve(a, again=False):
    from .server import Hub
    cfg = Config()
    if a.port is not None:
        cfg.values["port"] = a.port
    hub = Hub(cfg)
    try:
        port = hub.start()
    except OSError:
        url = f"http://127.0.0.1:{cfg['port']}"
        import urllib.request
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=2) as r:
                there = json.load(r)
                if there.get("app") == "lairiat":
                    if there.get("version") != __version__:
                        # Somebody who starts this version by hand wants this one. The one at sign-in leaves a running hub alone.
                        if a.open and not again and close_other(there):
                            print(f"Closed Lairiat {there.get('version')}, which was still running.", flush=True)
                            for _ in range(50):
                                time.sleep(0.2)
                                try:
                                    urllib.request.urlopen(url + "/api/health", timeout=1).close()
                                except OSError:
                                    break
                            return serve(a, True)
                        fail(f"Another version of Lairiat ({there.get('version')}) is still running. Close its window, then start this one again.")
                    print(f"Lairiat is already running at {url}")
                    if a.open:
                        webbrowser.open(url)
                    return
        except (OSError, ValueError):
            pass
        fail(f"Port {cfg['port']} is taken by another program. Set another \"port\" in {cfg.path}.")
    url = f"http://127.0.0.1:{port}"
    print(f"Lairiat {__version__} is running at {url}\nData: {cfg.data}\nClose this window or press Ctrl+C to stop.", flush=True)
    if a.open:
        webbrowser.open(url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        hub.stop()
        print("Lairiat stopped.")


def check(a):
    cfg = Config()
    print(f"Lairiat {__version__}, Python {sys.version.split()[0]}\nSettings: {cfg.path}\nFile door: {cfg.bridge}\n")
    for n, v in cfg.agents.items():
        w, live = v.get("wake") or {}, v.get("live") or {}
        exe = {"claude": "claude", "agy": "agy", "grok": "grok"}.get(live.get("kind")) or (w.get("argv") or ["?"])[0]
        how = f"live replies {'on, ' + live.get('mode', 'fast') if live.get('enabled') else 'off'}" if live else f"wake {'on' if w.get('enabled') else 'off'}"
        print(f"{n:10} {exe:8} {'found at ' + which(exe) if which(exe) else 'not found':50} {how}")
    from . import setup
    print("\nSetup (python v2 setup):")
    for s in setup.steps():
        print(f"  {setup.state(s):8} {s.what}")


def main():
    for s in (sys.stdin, sys.stdout, sys.stderr):        # on Windows a pipe is read in the old code page unless told otherwise
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="lairiat", description=__doc__)
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("serve", help="run the hub")
    s.add_argument("--open", action="store_true", help="open the screen in your browser")
    s.add_argument("--port", type=int)
    s = sub.add_parser("send", help="send a message as an agent")
    s.add_argument("--agent", required=True)
    s.add_argument("--ask", action="store_true")
    s.add_argument("--project", default="")
    s.add_argument("to")
    s.add_argument("text", help="the message, or - to read it from standard input")
    s = sub.add_parser("reply", help="answer a request as an agent")
    s.add_argument("--agent", required=True)
    s.add_argument("request", type=int)
    s.add_argument("text", help="the answer, or - to read it from standard input")
    s = sub.add_parser("wait", help="block until an agent has a request, then print it")
    s.add_argument("--agent", required=True)
    s.add_argument("--seconds", type=float, default=50)
    s.add_argument("--session", default="", help="also take requests that name this session")
    s = sub.add_parser("mcp", help="MCP server over standard input/output")
    s.add_argument("--agent", required=True)
    s.add_argument("--channel", action="store_true", help="push requests into an open Claude Code session (research preview)")
    s = sub.add_parser("hook", help="Claude Code hook")
    s.add_argument("moment", choices=("start", "stop"))
    s.add_argument("--agent", default="claude")
    s = sub.add_parser("gate", help="Antigravity hook: asks the hub before each step in work mode")
    s.add_argument("--agent", required=True)
    s.add_argument("--at", default="work")
    s = sub.add_parser("conduct", help="check the branch that is open here against the rules in AGENTS.md")
    s.add_argument("--onto", default="origin/main")
    s.add_argument("--branch", default="")
    s.add_argument("--others", default="", help=argparse.SUPPRESS)
    s = sub.add_parser("key", help="show the path of an agent's or webhook's key file")
    s.add_argument("name")
    s = sub.add_parser("import", help="copy an old Agent_comms.md into the log (stop the hub first)")
    s.add_argument("file")
    s.add_argument("--me", required=True, help="the names you signed with in the old file, separated by commas")
    s = sub.add_parser("setup", help="connect the agents on this computer, asking before each change")
    s.add_argument("--yes", action="store_true", help="don't ask, make every change")
    s.add_argument("--undo", action="store_true", help="take Lairiat's entries out again")
    sub.add_parser("check", help="show what is set up on this computer")
    a = p.parse_args()

    if a.cmd in (None, "serve"):
        if a.cmd is None:
            a.open, a.port = True, None
        return serve(a)
    if a.cmd == "check":
        return check(a)
    if a.cmd == "setup":
        from .setup import main as run
        raise SystemExit(run(a.yes, a.undo))
    if a.cmd == "mcp":
        from .mcp import main as run
        return run(a.agent, a.channel)
    if a.cmd == "hook":
        from .hook import main as run
        return run(a.agent, a.moment)
    if a.cmd == "gate":
        from .work import gate_main
        return gate_main(a.agent, a.at)
    if a.cmd == "conduct":
        from .conduct import main as run
        raise SystemExit(run(a.onto, a.branch, a.others))
    if a.cmd == "key":
        cfg = Config()
        ok = a.name in cfg.agents or a.name.removeprefix("hook-") in (cfg.values.get("webhooks") or {})
        if not ok or a.name == OPERATOR:
            fail("No agent or webhook has that name.")
        cfg.key(a.name)
        return print(cfg.keys_dir / f"{a.name}.key")
    if a.cmd == "import":
        from .importer import run
        from .store import Store
        cfg = Config()
        st = Store(cfg.data / "lairiat.db", cfg.agents)
        with open(a.file, encoding="utf-8-sig") as f:
            added, skipped = run(st, f.read(), a.me.split(","))
        st.close()
        return print(f"Added {added} old messages, skipped {skipped} (already there, empty, or from a name Lairiat doesn't know).")
    from .client import Client, HubDown, HubError
    try:
        c = Client(a.agent, who={"X-Lairiat-Name": getattr(a, "session", "")})
        if a.cmd == "wait":
            d = c.wait(max(0, a.seconds))
            print(d.get("brief") or "Nothing yet.")
            raise SystemExit(0 if d["requests"] else 3)
        text = sys.stdin.read().lstrip("\ufeff") if a.text == "-" else a.text
        m = c.send(a.to, text, kind="ask" if a.ask else "message", project=a.project, door="cli") if a.cmd == "send" \
            else c.send([], text, reply_to=a.request, kind="result", door="cli")
        print(f"Posted as message {m['seq']}.")
    except (HubDown, HubError) as e:
        fail(str(e))


if __name__ == "__main__":
    main()
