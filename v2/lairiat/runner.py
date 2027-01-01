"""Waking an agent of your own, one that live.py has no open line for.

When a request is for an agent that isn't already listening, the hub starts that agent's own command-line
program once, hands it the request, and posts what it prints as the reply. It is off until the person turns it
on for each agent. Message text never goes on a command line: it goes in through standard input or a file,
because on Windows these programs are often .cmd files, and cmd.exe would run parts of a message as commands.
"""
import collections
import json
import os
import subprocess
import tempfile
import threading
import time

from .config import HUB, OPERATOR, which
from .live import kill
from .store import Refused

GRACE_SECONDS = 0.5         # a live agent gets this long to pick a request up before a new process is started
TAIL = ("\nAnswer the request above. Your printed answer is posted in the hub exactly as you write it, so write only the answer. "
        "If you can't do it, say what you need.\n")


class Runner:
    def __init__(self, hub):
        self.hub, self._stop = hub, threading.Event()
        self.busy, self.starts, self.last = {}, collections.defaultdict(collections.deque), {}
        self.lock = threading.Lock()

    def stop(self):
        self._stop.set()
        with self.lock:
            procs = [p for p in self.busy.values() if p]
        for p in procs:
            kill(p)

    def wake(self, name):
        return self.hub.cfg.agents[name].get("wake") or {}

    def status(self, name):
        w = self.wake(name)
        exe = (w.get("argv") or [""])[0]
        return {"wake": bool(w.get("enabled")), "program": exe, "found": bool(exe and which(exe)),
                "running": name in self.busy, "last_run": self.last.get(name)}

    def end(self, name):
        p = self.busy.get(name)
        if p:
            kill(p)

    def set_enabled(self, name, on):
        if not self.wake(name).get("argv"):
            raise Refused(f"{name} has no command to start. Add one in config.json.")
        try:
            self.hub.cfg.save_agent(name, "wake", "enabled", bool(on))
        except (OSError, ValueError) as e:
            raise Refused(f"Couldn't save that: {e}", 500)
        self.hub.store.log.add("setting", OPERATOR, name, text=f"Wake when asked {'on' if on else 'off'}")
        self._tell(name)

    def _tell(self, name):
        with self.hub.store.cond:
            self.hub.store._emit("agent", {"name": name, **self.status(name)})

    def run(self):
        st = self.hub.store
        while not self._stop.is_set():
            soon = False
            try:
                soon = self.look()
            except Exception as e:                      # never let one bad setting stop every wake-up
                if st.closed:
                    return
                self.last["error"] = str(e)
            with st.cond:
                if st.closed:
                    return
                st.cond.wait(0.2 if soon else 2)          # any new event ends the wait early

    def look(self):
        """Start whoever is due. Returns True when something is inside its grace period and worth another look soon."""
        st, soon = self.hub.store, False
        if st.setting("paused"):
            return False
        now = int(time.time() * 1000)
        for name in self.hub.cfg.agents:
            if st.halted(name):
                continue
            w = self.wake(name)
            if not w.get("enabled") or not w.get("argv") or name in self.hub.live.lines or name in self.busy or st.presence[name]["waiting"] > 0:
                continue
            waiting = [a for a in st.asks(name, seat="") if a["state"] == "waiting" and not a["work"] and (a["created"] >= self.hub.breaker.held(name) or a["seq"] in self.hub.live.wanted)]      # not those for one open session
            due = [a for a in waiting if now - a["created"] >= GRACE_SECONDS * 1000]
            if not due:
                soon = soon or bool(waiting)
                continue
            ran = self.starts[name]
            while ran and ran[0] < time.time() - 3600:
                ran.popleft()
            if len(ran) >= int(w.get("max_per_hour", 12)):
                continue                                # stays visibly waiting; the screen shows the limit
            ran.append(time.time())
            with self.lock:
                self.busy[name] = None
            threading.Thread(target=self._go, args=(name, due[0]), daemon=True).start()
        return soon

    # ---- one run -----------------------------------------------------------------------------------------
    def _go(self, name, ask):
        st, began, ok, note = self.hub.store, time.time(), False, ""
        try:
            st.move(ask["seq"], name, "working", "Started by the hub", ("waiting", "seen"))
            self._tell(name)
            text, session = self.call(name, st.brief(name, [ask]) + TAIL)
            if session:
                st.session(name, session)
            a = st._ask(ask["seq"], name)
            if a and a["state"] == "working":           # it may have answered through its own tools already
                st.post(name, [], text, kind="result", reply_to=ask["seq"], door="wake")
            ok = True
        except Refused as e:
            note = str(e)
        except Exception as e:
            note = f"{type(e).__name__}: {e}"
        finally:
            with self.lock:
                self.busy.pop(name, None)
            if not st.closed:
                if st.halted(name):
                    st.log.add("cut short", name, name, ask["seq"], "Lairiat's breaker stopped it.", line="wake")
                else:
                    st.log.add("answered" if ok else "failed", name, name, ask["seq"], "" if ok else note, line="wake", asker=ask["sender"], total=int((time.time() - began) * 1000))
                if not ok:
                    st.session(name, "")                # a lost or damaged session must not fail every later try
                    try:
                        a = st._ask(ask["seq"], name)
                        if a and a["state"] == "working":
                            again = a["attempts"] < st.max_attempts
                            st.move(ask["seq"], name, "waiting" if again else "stuck", note[:500])
                            if not again:
                                st.post(HUB, [OPERATOR], f"{name} couldn't answer request {ask['seq']}. {note[:500]}", kind="note",
                                        door="wake")
                    except Refused:
                        pass
                self.last[name] = {"at": int(began * 1000), "seconds": round(time.time() - began, 1), "ok": ok, "note": note[:300]}
                self._tell(name)

    def call(self, name, prompt):
        """Returns (answer, session id). Raises with a plain reason when the program fails."""
        w = self.wake(name)
        argv = [str(a) for a in w["argv"]]
        exe = which(argv[0])
        if not exe:
            raise RuntimeError(f"{argv[0]} isn't installed, or isn't on this account's PATH.")
        session = self.hub.store.session(name)
        if session and w.get("resume") and all(c.isalnum() or c in "-_" for c in session):
            argv += [a.replace("{session}", session) for a in w["resume"]]
        cwd = w.get("cwd") or str(self.hub.cfg.data / "work" / name)
        os.makedirs(cwd, exist_ok=True)
        tmp = None
        try:
            feed = None
            if w.get("input") == "file":
                fd, tmp = tempfile.mkstemp(prefix="lairiat-", suffix=".md", dir=str(self.hub.cfg.data))
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                    f.write(prompt)
                argv = [a.replace("{prompt_file}", tmp) for a in argv]
            elif w.get("input") == "stream-json":
                feed = json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
            else:
                feed = prompt
            flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt" \
                else {"start_new_session": True}
            env = dict(os.environ, LAIRIAT_AGENT=name, LAIRIAT_DATA=str(self.hub.cfg.data), PYTHONIOENCODING="utf-8")
            p = subprocess.Popen([exe, *argv[1:]], stdin=subprocess.PIPE if feed is not None else subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env, **flags)
            with self.lock:
                self.busy[name] = p
            try:
                out, err = p.communicate(feed.encode("utf-8") if feed is not None else None, timeout=float(w.get("timeout_seconds", 600)))
            except subprocess.TimeoutExpired:
                kill(p)
                p.communicate()
                raise RuntimeError(f"No answer after {int(float(w.get('timeout_seconds', 600)))} seconds, so it was stopped.")
            return self.read(w, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"), p.returncode)
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    @staticmethod
    def read(w, out, err, code):
        """One JSON object, or JSON lines whose last `result` carries the answer."""
        d = None
        try:
            d = json.loads(out)
        except ValueError:
            for line in reversed(out.strip().split("\n")):
                try:
                    x = json.loads(line)
                except ValueError:
                    continue
                if isinstance(x, dict) and (x.get(w["text_field"]) or x.get("type") == "result" or x.get("event") == "result"):
                    d = x
                    break
        if isinstance(d, dict) and isinstance(d.get("result"), dict) and w["text_field"] in d["result"]:
            d = d["result"]
        why = (err.strip() or out.strip())[-400:]
        if not isinstance(d, dict):
            raise RuntimeError(f"It stopped with code {code}. {why}" if code else f"Its output wasn't in the expected form. {why}")
        text, bad = d.get(w["text_field"]), d.get(w.get("error_field") or "")
        if bad or code:
            raise RuntimeError(str(text or bad or why)[:400])
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError("It finished without an answer.")
        return text, str(d.get(w["session_field"]) or "")
