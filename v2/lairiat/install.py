"""Gets a missing agent program with its maker's own installer, after the person presses the button for it.

The commands are the ones each maker publishes, checked on 30 December 2026:
  Claude Code   https://code.claude.com/docs/en/quickstart
  Antigravity   https://antigravity.google/docs/cli/install
  Grok Build    https://docs.x.ai/build/overview
Nothing here runs by itself, and only the person at the screen can start it.
"""
import os
import subprocess
import threading
import time

from .config import which

PROGRAMS = {
    "claude": {"program": "claude", "label": "Claude Code", "maker": "Anthropic",
               "windows": "irm https://claude.ai/install.ps1 | iex", "other": "curl -fsSL https://claude.ai/install.sh | bash"},
    "gemini": {"program": "agy", "label": "Antigravity", "maker": "Google",
               "windows": "irm https://antigravity.google/cli/install.ps1 | iex", "other": "curl -fsSL https://antigravity.google/cli/install.sh | bash"},
    "grok": {"program": "grok", "label": "Grok Build", "maker": "xAI",
             "windows": "irm https://x.ai/cli/unified/install.ps1 | iex", "other": "curl -fsSL https://x.ai/cli/unified/install.sh | bash"},
}
LIMIT_SECONDS = 15 * 60


def command(agent):
    return PROGRAMS[agent]["windows" if os.name == "nt" else "other"]


def argv(agent):
    if os.name == "nt":
        return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command(agent)]
    return ["bash", "-o", "pipefail", "-c", command(agent)]


class Installer:
    def __init__(self, hub):
        self.hub, self.running, self.failed, self.lock = hub, set(), {}, threading.Lock()

    def status(self, agent):
        p = PROGRAMS.get(agent)
        return {"program": p["program"], "label": p["label"], "maker": p["maker"], "command": command(agent), "found": bool(which(p["program"])),
                "installing": agent in self.running, "failed": self.failed.get(agent, "")} if p else None

    def start(self, agent):
        with self.lock:
            if agent in self.running:
                return
            self.running.add(agent)
            self.failed.pop(agent, None)
        threading.Thread(target=self._go, args=(agent,), daemon=True).start()

    def _go(self, agent):
        why = ""
        log = self.hub.cfg.data / f"install-{agent}.log"
        try:
            flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
            # Started from PowerShell 7, the hub hands on a module path that hides Get-FileHash from Windows PowerShell.
            env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
            with open(log, "wb") as out:
                r = subprocess.run(argv(agent), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, timeout=LIMIT_SECONDS,
                                   cwd=os.path.expanduser("~"), env=env, **flags)
            for _ in range(10):                          # the maker's installer can finish a moment after its first window
                if which(PROGRAMS[agent]["program"]):
                    break
                time.sleep(0.5)
            else:
                last = [x for x in log.read_text(encoding="utf-8", errors="replace").replace("\0", "").splitlines() if x.strip()][-3:]
                why = f"The installer ended (code {r.returncode}), but {PROGRAMS[agent]['program']} isn't here. " + " ".join(last)[-300:]
        except subprocess.TimeoutExpired:
            why = "The installer was still going after 15 minutes, so it was stopped."
        except OSError as e:
            why = f"The installer couldn't start: {e}"
        with self.lock:
            self.running.discard(agent)
            if why:
                self.failed[agent] = why
        self.hub.tell_setup()

    def open(self, agent):
        """Open the program in a window of its own, so the person can sign in."""
        exe = which(PROGRAMS[agent]["program"])
        if not exe or os.name != "nt":
            return False
        subprocess.Popen([exe], cwd=os.path.expanduser("~"), creationflags=subprocess.CREATE_NEW_CONSOLE)
        return True
