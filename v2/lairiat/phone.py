"""A buzz on the person's phone when something here waits for them, through the free ntfy app. Off until they switch it on.

The alert passes through ntfy's server, where anyone who knows the code could read it. So it always says the same few words: not who
wrote, not what about, not which command. Nothing comes back the other way: answers and OKs are given on this computer only.
"""
import json
import secrets
import threading
import time
import urllib.error
import urllib.request

from .config import OPERATOR
from .store import OPEN, Refused

WORDS = "Lairiat needs a reply"
SERVER = "https://ntfy.sh"
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"     # none that look alike, since the code is typed on a phone


def code():
    """What to follow in the app. It works like a password: 20 of these letters can't be guessed."""
    return "-".join("".join(secrets.choice(LETTERS) for _ in range(5)) for _ in range(4))


class Phone:
    def __init__(self, hub):
        self.hub, self.began = hub, int(time.time() * 1000)
        self.seen, self.told, self.last, self.sent, self.next = {}, set(), None, 0.0, 0.0
        self.grace, self.gap = 20, 120          # seconds: time to answer at the screen first, and the least time between two alerts
        self._stop = threading.Event()

    def about(self):
        return self.hub.store.setting("phone") or {}

    def status(self):
        p = self.about()
        return {"on": bool(p.get("on")), "code": p.get("code", ""), "last": self.last, "words": WORDS}

    def _say(self):
        st = self.hub.store
        with st.cond:
            if not st.closed:
                st._emit("phone", self.status())

    def set(self, on=None, fresh=False):
        p = self.about()
        if fresh or (on and not p.get("code")):
            p["code"], self.last = code(), None
        if on is not None:
            p["on"] = bool(on)
            self.told |= set(self.waiting())    # only what comes from now on
        self.hub.store.setting("phone", p, tell=False)
        self.hub.store.log.add("setting", OPERATOR, text="Phone alerts: a new code" if fresh else f"Phone alerts {'on' if p.get('on') else 'off'}")
        self._say()
        return self.status()

    def waiting(self):
        """Everything that only the person can move on, by a name of its own."""
        hub = self.hub
        now = {f"ask {a['seq']}" for a in hub.store.asks(OPERATOR) if a["state"] in OPEN and a["created"] >= self.began}
        now |= {f"ok {i}" for i in list(hub.work.waiting)}
        b = hub.breaker.state
        now |= {f"stopped {t['at']}" for t in [b["all"], *b["agents"].values()] if t and t["at"] >= self.began and t["by"] != OPERATOR}
        for agent in hub.work.lines:
            w = hub.work.about(agent)
            r = w.get("reviews") or {}
            if r.get("head") and r["head"] != w.get("pushed") and hub.work.reviews(agent, r["head"])["enough"]:
                now.add(f"push {agent} {r['head']}")
        return now

    def look(self, t=None):
        t = time.monotonic() if t is None else t
        if not self.about().get("on"):
            self.seen = {}
            return False
        now = self.waiting()
        self.seen = {k: self.seen.get(k, t) for k in now}
        self.told &= now
        due = {k for k, since in self.seen.items() if k not in self.told and t - since >= self.grace}
        if not due or t < self.next:
            return False
        if self.send():
            self.told |= now                    # one buzz covers all that waits by then
            self.next = t + self.gap
            return True
        self.next = t + 60
        return False

    def send(self):
        """True when ntfy took it."""
        p = self.about()
        if not p.get("code"):
            raise Refused("Switch phone alerts on first.")
        body = json.dumps({"topic": p["code"], "title": "Lairiat", "message": WORDS}).encode()
        server = str(self.hub.cfg.values.get("ntfy") or SERVER).rstrip("/") + "/"
        why = ""
        try:
            with urllib.request.urlopen(urllib.request.Request(server, body, {"Content-Type": "application/json", "User-Agent": "Lairiat"}), timeout=10) as r:
                r.read(2000)
        except urllib.error.HTTPError as e:
            why = "ntfy has had too many alerts from here for now. It will work again later." if e.code == 429 else f"ntfy's server didn't take it (it said {e.code})."
        except (OSError, ValueError):
            why = "ntfy's server can't be reached from this computer right now."
        self.last = {"at": int(time.time() * 1000), "ok": not why, "why": why}
        self._say()
        return not why

    def run(self):
        while not self._stop.wait(2):
            try:
                self.look()
            except Exception as e:              # an alert that fails must never take the hub along
                self.last = {"at": int(time.time() * 1000), "ok": False, "why": f"The alert couldn't be sent ({type(e).__name__})."}

    def stop(self):
        self._stop.set()
