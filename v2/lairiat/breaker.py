"""The breaker: it stops the agents by itself when something goes wrong, and they stay stopped until the person resets it.

It goes by the log, so each trip can be traced to the entries behind it. A trip holds over a restart. Only the screen can reset it,
change its limits or press Stop everything; no agent has a way to, and nothing starts by itself after a reset.
"""
import difflib
import re
import threading
import time

from .config import HUB, OPERATOR
from .store import OPEN, Refused, now_ms

# name: (usual limit, whether it stops all agents, what the screen says about it)
RULES = {
    "failures": (3, False, "answers in a row that fail, from one agent"),
    "denied": (3, False, "commands in a row that you don't allow one agent"),
    "refused": (8, True, "steps in ten minutes that one agent isn't allowed to take"),
    "repeats": (3, True, "nearly the same answers from one agent, in a talk between agents"),
    "calls": (30, True, "times in an hour that agents call each other"),
}
ALWAYS = ("An agent's program takes a step without asking first.", "The log can't be written, or an entry in it was changed or removed.", "You press Stop everything.")
ALIKE = 0.9


def alike(a, b):
    a, b = (re.sub(r"\W+", " ", t).strip().lower()[:3000] for t in (a, b))
    return a == b or difflib.SequenceMatcher(None, a, b, autojunk=False).quick_ratio() >= ALIKE and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= ALIKE


class Breaker:
    def __init__(self, hub):
        self.hub, self.st, self.log = hub, hub.store, hub.store.log
        self.state = {"all": None, "agents": {}, "held": {}, **(self.st.setting("breaker") or {})}
        self.log.ears.append(self.heard)
        self.log.fault = lambda why: self.trip("log", why)
        self.st.halted = self.why

    # ---- what is stopped ----
    def why(self, agent=""):
        """The reason that this agent may do nothing now, or nothing."""
        t = self.state["all"] or self.state["agents"].get(agent)
        return f"Lairiat has stopped {'all agents' if self.state['all'] else agent}: {t['why']} Only the person can reset it, on the screen." if t else ""

    def held(self, agent):
        """What was asked before the last reset waits for the person to say that it's still wanted."""
        h = self.state["held"]
        return max(h.get("all", 0), h.get(agent, 0))

    def limits(self):
        own = self.hub.cfg.values.get("breaker")
        own = own if isinstance(own, dict) else {}
        return {k: own[k] if isinstance(own.get(k), int) and not isinstance(own.get(k), bool) and own[k] > 0 else v[0] for k, v in RULES.items()}

    def status(self):
        n = self.limits()
        return {"all": self.state["all"], "agents": self.state["agents"], "held": self.state["held"], "always": ALWAYS,
                "rules": [{"name": k, "limit": n[k], "usual": v[0], "all": v[1], "text": v[2]} for k, v in RULES.items()]}

    def _save(self):
        try:
            self.st.setting("breaker", self.state, tell=False)
        except Exception:                                 # a full disk: it stays tripped for as long as this hub runs
            pass
        with self.st.cond:
            if not self.st.closed:
                self.st._emit("breaker", self.status())

    # ---- tripping ----
    def trip(self, rule, why, agent="", entry=None, who=HUB):
        """Stop one agent, or all of them. The state comes first, so nothing starts while the programs are being ended."""
        with self.st.cond:
            if self.st.closed or self.state["all"] or agent and self.state["agents"].get(agent):
                return
            t = {"rule": rule, "why": why, "at": now_ms(), "entry": entry, "by": who}
            self.state = {**self.state, "agents": {**self.state["agents"], agent: t}} if agent else {**self.state, "all": t}
            self._save()
        names = [agent] if agent else list(self.hub.cfg.agents)
        threading.Thread(target=self._halt, args=(names,), daemon=True).start()
        self.log.add("tripped", who, agent, text=why, private=False, rule=rule, entry=entry)

    def _halt(self, names):
        """End what runs: chat, work, reviews, the prompt cleaner. What the person asked goes back to waiting; what agents asked each other is dropped."""
        hub, st = self.hub, self.st
        for n in names:
            for lines in (hub.live.lines, hub.work.readers):
                if n in lines:
                    lines[n].end()
            if n in hub.work.lines:
                hub.work.stop(n, "Lairiat stopped it.", HUB)
            hub.runner.end(n)
            with st.cond:
                if st.closed:
                    return
                asks = [a for a in st.asks(n) if a["state"] in OPEN]
            for a in asks:
                try:
                    if a["sender"] in st.agents:
                        st.move(a["seq"], n, "dropped", "Lairiat stopped it.")
                    elif a["state"] in ("seen", "working"):
                        st.move(a["seq"], n, "waiting", "Lairiat stopped it.")
                except Refused:
                    pass
                hub.live.wanted.discard(a["seq"])
        if self.state["all"]:
            hub.titan.rest()

    def reset(self, agent=""):
        """The person's word. Nothing starts by itself: what waited goes on when they say so, and work mode stays off."""
        with self.st.cond:
            t = self.state["agents"].get(agent) if agent else self.state["all"]
            if not t:
                raise Refused("That isn't stopped.", 409)
            try:
                if t["rule"] == "log":
                    self.log.accept()
            except Exception as e:
                self.log.broken = type(e).__name__
                raise Refused("The log still can't be read, so the agents stay stopped.", 409)
            if not self.log.add("reset", OPERATOR, agent, text=f"After: {t['why']}", private=False, rule=t["rule"]):
                raise Refused(f"The log still can't be written ({self.log.broken}), so the agents stay stopped. Is the disk full?", 409)
            now = now_ms()
            agents = {k: v for k, v in self.state["agents"].items() if k != agent} if agent else {}
            self.state = {"all": self.state["all"] if agent else None, "agents": agents, "held": {**self.state["held"], agent or "all": now}}
            self._save()
            self.st._emit("reload", {})
        for n in [agent] if agent else self.hub.live.lines:
            if n in self.hub.live.lines:
                self.hub.live.lines[n].retry()

    def set_limits(self, new):
        now = self.limits()
        for k, v in new.items():
            if k not in RULES or not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 999:
                raise Refused("A limit is a whole number from 1 to 999.")
        changed = {k: v for k, v in new.items() if now[k] != v}
        if changed:
            try:
                self.hub.cfg.save("breaker", {**now, **changed})
            except (OSError, ValueError) as e:
                raise Refused(f"Couldn't save that: {e}", 500)
            for k, v in changed.items():
                self.log.add("setting", OPERATOR, text=f"Breaker limit, {RULES[k][2]}: {v}, was {now[k]}")
            self._save()

    # ---- the rules ----
    def _since(self, agent):
        """The newest reset that counts for this agent: what came before it is settled."""
        return self.st.db.execute("SELECT COALESCE(MAX(id),0) n FROM log WHERE what='reset' AND agent IN ('',?)", (agent,)).fetchone()["n"]

    def _row_of(self, agent, bad, good, n):
        """Whether the last n of these are all `bad`."""
        rows = self.st.db.execute("SELECT what FROM log WHERE agent=? AND id>? AND what IN (?,?) ORDER BY id DESC LIMIT ?", (agent, self._since(agent), bad, good, n)).fetchall()
        return len(rows) == n and all(r["what"] == bad for r in rows)

    def heard(self, row):
        what, a = row["what"], row["agent"]
        if what not in ("failed", "not allowed", "refused", "went past", "called") or self.why(a):
            return
        n, name = self.limits(), (self.hub.cfg.agents.get(a) or {}).get("label") or a.title()
        with self.st.cond:
            if self.st.closed:
                return
            if what == "failed" and self._row_of(a, "failed", "answered", n["failures"]):
                hit = ("failures", f"{name} failed to answer {n['failures']} times in a row. The last time: {'(private)' if row['private'] else row['text'][:200]}", a)
            elif what == "not allowed" and self._row_of(a, "not allowed", "allowed", n["denied"]):
                hit = ("denied", f"You didn't allow {name} {n['denied']} commands in a row.", a)
            elif what == "went past":
                hit = ("asking", f"{name}'s program took a step without asking first.", "")
            elif what == "refused" and a in self.hub.cfg.agents and self.st.db.execute(
                    "SELECT COUNT(*) n FROM log WHERE what='refused' AND agent=? AND id>? AND at>?", (a, self._since(a), now_ms() - 600_000)).fetchone()["n"] >= n["refused"]:
                hit = ("refused", f"{name} tried {n['refused']} things within ten minutes that it isn't allowed to do.", "")
            elif what == "called" and self.st.db.execute(
                    "SELECT COUNT(*) n FROM log WHERE what='called' AND id>? AND at>?", (self._since(""), now_ms() - 3_600_000)).fetchone()["n"] >= n["calls"]:
                hit = ("calls", f"The agents called each other {n['calls']} times within an hour.", "")
            else:
                return
        self.trip(*hit, entry=row["id"])

    def said(self, agent, msg):
        """Agents that go round in circles: one of them gives nearly the same answer again and again, with nothing from the person in between."""
        n = self.limits()["repeats"]
        with self.st.cond:
            if self.st.closed:
                return
            rows = self.st.db.execute("SELECT body FROM messages WHERE thread=? AND sender=? AND seq<=? AND at>? AND seq>(SELECT COALESCE(MAX(seq),0) FROM messages WHERE thread=? AND sender=?)"
                                      " ORDER BY seq DESC LIMIT 12", (msg["thread"], agent, msg["seq"], self.held(agent), msg["thread"], OPERATOR)).fetchall()
        if len(rows) >= n and sum(alike(r["body"], msg["body"]) for r in rows) >= n:
            name = self.hub.cfg.agents[agent].get("label") or agent.title()
            self.trip("repeats", f"{name} gave nearly the same answer {n} times while talking with the others, so they were going round in circles.")
