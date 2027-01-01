"""HTTP on this computer only: the screen, a live event stream, and the plain JSON calls the agents use."""
import hmac
import http.server
import json
import mimetypes
import os
import re
import socket
import socketserver
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__
from . import setup
from .config import HUB, NAME_RE, OPERATOR, session_name
from .store import Refused

WEB = Path(__file__).resolve().parent / "web"
MAX_REQUEST = 256 * 1024
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    # On Windows the usual "reuse address" option lets two hubs share one port and split the traffic.
    allow_reuse_address = os.name != "nt"

    def __init__(self, hub, port):
        self.hub = hub
        super().__init__(("127.0.0.1", port), Handler)

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)      # skips a reverse DNS lookup that can stall for seconds
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]

    def handle_error(self, request, client_address):
        import sys
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Lairiat"
    sys_version = ""
    disable_nagle_algorithm = True
    timeout = 75

    def log_message(self, *a):
        pass

    # ---- who is calling --------------------------------------------------------------------------------
    def _local(self):
        """Refuse any request that a web page elsewhere could have caused. Binding to 127.0.0.1 is not enough:
        a page open in a browser on this computer can reach the port too."""
        host = (self.headers.get("Host") or "").lower()
        port = self.server.server_port
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin.lower() in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")

    def _who(self):
        cfg = self.server.hub.cfg
        auth = self.headers.get("Authorization") or ""
        if auth.startswith("Bearer "):
            given = auth[7:].strip().encode("utf-8", "replace")
            for name in list(cfg.agents):
                if hmac.compare_digest(given, cfg.key(name).encode()):
                    return name
            return None
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == f"lairiat_{self.server.server_port}" and hmac.compare_digest(v.encode("utf-8", "replace"), cfg.key(OPERATOR).encode()):
                # The screen's own calls carry this header; a form or image on another site can't add it.
                if self.command == "GET" or self.headers.get("X-Lairiat") == "1":
                    return OPERATOR
        return None

    def _seat(self, who):
        """Which open session of the agent is calling, by name; empty when it doesn't say."""
        st, h = self.server.hub.store, {k: unquote(self.headers.get("X-Lairiat-" + k) or "") for k in ("Session", "Name", "Where", "Parent")}
        if who not in st.seats:
            return ""
        if h["Session"]:
            return st.sit(who, h["Session"][:64], h["Name"], h["Where"], h["Parent"])
        if h["Parent"] or h["Where"]:                    # a hook: find the session it belongs to, or go by its folder
            return st.seat_of(who, h["Parent"], h["Where"]) or session_name(re.split(r"[\\/]", h["Where"].rstrip("\\/"))[-1])
        return session_name(h["Name"])

    # ---- replies ---------------------------------------------------------------------------------------
    def _send(self, status, body, ctype="application/json; charset=utf-8", headers=()):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in headers:
            self.send_header(k, v)
        if not any(k == "Cache-Control" for k, _ in headers):
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > MAX_REQUEST:
            self.close_connection = True
            raise Refused("That request is too large.", 413)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            d = json.loads(raw.decode("utf-8"))
        except ValueError:
            raise Refused("The body must be JSON.")
        if not isinstance(d, dict):
            raise Refused("The body must be a JSON object.")
        return d

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")

    def _route(self, method):
        try:
            if not self._local():
                self.close_connection = True
                return self._send(403, {"error": "Lairiat only answers this computer."})
            url = urlparse(self.path)
            path, q = unquote(url.path), {k: v[-1] for k, v in parse_qs(url.query).items()}
            if method == "GET" and not path.startswith("/api/"):
                return self._static(path)
            if path == "/api/health":
                return self._send(200, self.server.hub.health())
            if method == "POST" and path.startswith("/hook/"):
                return self._hook(path[6:])
            who = self._who()
            if not who:
                self.close_connection = True
                return self._send(401, {"error": "No key. Agents send Authorization: Bearer <key>; the screen signs in by itself."})
            if method == "PUT" and path.startswith("/api/files/"):
                return self._upload(who, path[11:])
            body = self._body() if method != "GET" else {}
            if method != "GET" and path not in ("/api/beat", "/api/leave", "/api/name") and who != OPERATOR and self.server.hub.store.halted(who):
                raise Refused(self.server.hub.store.halted(who), 423)
            for m, rx, fn in ROUTES:
                hit = m == method and re.fullmatch(rx, path)
                if hit:
                    return fn(self, who, q, body, *hit.groups())
            self._send(404, {"error": "No such call."})
        except Refused as e:
            self._note_refusal(e)
            self._send(e.status, {"error": str(e), **e.extra})
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except (ValueError, TypeError) as e:
            self._send(400, {"error": f"Bad value: {e}"})

    def _note_refusal(self, e):
        """An agent that reached for something that is the person's alone, or ran into a limit, leaves a trace."""
        who = self._who()
        if who and who != OPERATOR and (e.status == 403 or e.extra.get("limit")):
            self.server.hub.store.log.add("limit" if e.extra.get("limit") else "refused", HUB, who, self._live_on(who), f"{self.command} {urlparse(self.path).path[:80]}: {e}")

    def _static(self, path):
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        f = (WEB / name).resolve()
        if WEB not in f.parents or not f.is_file():
            return self._send(404, "Not found", "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if f.suffix == ".js":
            ctype = "text/javascript"                  # the Windows registry sometimes says text/plain
        if ctype.startswith("text/") or f.suffix in (".svg", ".webmanifest"):
            ctype += "; charset=utf-8"
        headers = [("Content-Security-Policy", CSP), ("Cache-Control", "no-cache")]
        if name == "index.html":
            headers.append(("Set-Cookie", f"lairiat_{self.server.server_port}={self.server.hub.cfg.key(OPERATOR)}; "
                                          "Path=/; HttpOnly; SameSite=Strict"))
        self._send(200, f.read_bytes(), ctype, headers)

    # ---- calls -----------------------------------------------------------------------------------------
    def _operator_only(self, who):
        if who != OPERATOR:
            raise Refused("Only the person at the screen can do that.", 403)

    def bootstrap(self, who, q, body):
        self._send(200, self.server.hub.snapshot(who, self._seat(who)))

    def events(self, who, q, body):
        """Server-sent events. A reader that drops and returns picks up from its last event; one that was gone
        too long is told to reload instead of silently missing some."""
        st, seat = self.server.hub.store, self._seat(who)
        epoch, _, tick = (self.headers.get("Last-Event-ID") or q.get("since") or "").partition(".")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        with st.cond:
            last = int(tick) if tick.isdigit() else st.ticks
            gap = bool(epoch) and (epoch != st.epoch or (st.ring and last < st.ring[0][0] - 1) or last > st.ticks)
            if gap:
                last = st.ticks
        self.wfile.write(b"retry: 1000\n\n" + (f"id: {st.epoch}.{last}\nevent: reload\ndata: {{}}\n\n".encode() if gap else b""))
        while not st.closed:
            with st.cond:
                if st.ticks <= last:
                    st.cond.wait(15)
                fresh = [e for e in st.ring if e[0] > last]
                lost = bool(fresh) and fresh[0][0] > last + 1
            if lost:
                last = fresh[-1][0]
                out = f"id: {st.epoch}.{last}\nevent: reload\ndata: {{}}\n\n"
            elif fresh:
                last = fresh[-1][0]
                out = "".join(f"id: {st.epoch}.{t}\nevent: {k}\ndata: {json.dumps(d, ensure_ascii=False)}\n\n" for t, k, d in fresh
                              if (who == OPERATOR or k not in ("work", "phone", "log", "breaker")) and (k not in ("message", "ask", "typing") or st.may_read(who, seat, d["seq"]))) or ": still here\n\n"
            else:
                out = ": still here\n\n"
            self.wfile.write(out.encode("utf-8"))

    def list_messages(self, who, q, body):
        def num(k):
            return int(q[k]) if q.get(k) else None
        self._send(200, {"messages": self.server.hub.store.messages(
            before=num("before"), after=num("after"), limit=num("limit") or 100, q=q.get("q", ""),
            project=q.get("project", ""), thread=num("thread"), viewer=(who, self._seat(who)))})

    def post_message(self, who, q, body):
        door = "screen" if who == OPERATOR else (str(body.get("door") or "http")[:20])
        reply_to, seat, closes = body.get("reply_to"), self._seat(who), body.get("closes", True) is not False
        now = self._live_on(who)
        if now and not reply_to:                         # said while answering a request, so it belongs under that one and doesn't close it
            reply_to, closes = now, False
            self._no_circle(who, body)
        if who == OPERATOR and body.get("as"):          # an answer carried over by hand from an app that can't reach the hub
            who, door = str(body["as"]), "carried"
            if who not in self.server.hub.cfg.agents:
                raise Refused("No such agent.", 404)
        work = ()
        if body.get("work"):
            self._operator_only(who)
            work = {a for a in self.server.hub.work.lines if self.server.hub.work.on(a)}
        m = self.server.hub.store.post(
            who, body.get("to"), str(body.get("body") or ""), kind=str(body.get("kind") or "message"),
            project=str(body.get("project") or "")[:60], reply_to=int(reply_to) if reply_to else None,
            options=body.get("options") if isinstance(body.get("options"), list) else None, door=door,
            client_id=str(body["client_id"])[:100] if body.get("client_id") else None, closes=closes, seat=seat, work=work,
            shared=not body.get("private"), calls=self.server.hub.live.called(str(body.get("body") or "")) if who != OPERATOR and reply_to and closes else ())
        self._send(200, m)

    def _live_on(self, who):
        """The request that an agent's live line is answering, when this call comes from that line's own tools."""
        kind, hub = self.headers.get("X-Lairiat-Live"), self.server.hub
        line = {"work": hub.work.lines, "review": hub.work.readers}.get(kind, hub.live.lines).get(who) if kind else None
        return line.ask if line else None

    def _no_circle(self, who, body):
        """Two live agents waiting on each other would both sit there until the time ran out."""
        st = self.server.hub.store
        to = {str(t).strip().lower().lstrip("@") for t in (body.get("to") if isinstance(body.get("to"), list) else str(body.get("to") or "").split(","))}
        if body.get("kind") == "ask":
            for a in st.asks(who):
                if a["state"] == "working" and a["sender"] in to:
                    raise Refused(f"{a['sender']} is waiting for your answer to request {a['seq']}. Put your question in that answer instead.", 409)

    def answers(self, who, q, body, seq):
        msgs, left = self.server.hub.store.answers(int(seq), float(q.get("timeout") or 60))
        st, seat = self.server.hub.store, self._seat(who)
        self._send(200, {"messages": [m for m in msgs if st.may_read(who, seat, m["seq"])], "waiting_for": left})

    def retry(self, who, q, body):
        self._operator_only(who)
        line = self.server.hub.live.lines.get(str(body.get("agent") or ""))
        if not line:
            raise Refused("No such agent.", 404)
        line.retry()
        self._send(200, {"ok": True})

    def test(self, who, q, body):
        self._operator_only(who)
        line = self.server.hub.live.lines.get(str(body.get("agent") or ""))
        if not line:
            raise Refused("No such agent.", 404)
        if self.server.hub.store.halted(""):
            raise Refused(self.server.hub.store.halted(""), 423)
        self.server.hub.store.log.add("test", OPERATOR, line.agent, text="You tested its program.")
        line.check()
        self._send(200, {"ok": True})

    def wait(self, who, q, body):
        agent = q.get("agent") or who
        if who not in (agent, OPERATOR) or agent not in self.server.hub.store.presence:
            raise Refused("You can only wait for your own requests.", 403)
        seat = self._seat(who)
        asks = self.server.hub.store.wait(agent, seat=seat, seat_id=(self.headers.get("X-Lairiat-Session") or "")[:64], timeout=float(q.get("timeout") or 25), claim=q.get("claim") == "1",
                                          how=str(q.get("how") or "http")[:20])
        out = {"requests": asks}
        if asks and q.get("brief") == "1":
            out["brief"] = self.server.hub.store.brief(agent, asks, self._seat(who))
        self._send(200, out)

    def list_asks(self, who, q, body):
        st, seat = self.server.hub.store, self._seat(who)
        self._send(200, {"requests": [a for a in st.asks(q.get("agent") or None, open_only=q.get("all") != "1") if st.may_read(who, seat, a["seq"])]})

    def move_ask(self, who, q, body, seq, state):
        agent = str(body.get("agent") or who)
        if who != OPERATOR and agent != who:
            raise Refused("You can only move your own requests.", 403)
        state = {"claim": "working", "release": "waiting", "fail": "stuck", "drop": "dropped", "done": "done"}[state]
        if state == "dropped":
            self._operator_only(who)
        only = ("waiting", "seen") if state == "working" else ("waiting", "seen", "working", "stuck")
        if state == "working" and body.get("renew"):
            only = ("working",)
        st = self.server.hub.store
        a = st.move(int(seq), agent, state, str(body.get("note") or ""), only, by=self._seat(who) or "session")
        if state == "dropped":
            st.log.add("stopped", OPERATOR, agent, int(seq), "You dropped this request.")
            st.hush(int(seq))
        elif state == "stuck":
            st.log.add("failed", agent, agent, int(seq), str(body.get("note") or "It gave no reason."), line="session")
        self._send(200, a)

    def beat(self, who, q, body):
        if who in self.server.hub.store.presence:
            self._seat(who)
            self.server.hub.store.beat(who, str(body.get("how") or "")[:20])
        self._send(200, {"ok": True})

    def unread(self, who, q, body):
        if who == OPERATOR:
            raise Refused("The screen shows everything already.")
        self._send(200, {"messages": self.server.hub.store.unread(who, move=q.get("peek") != "1", seat=self._seat(who))})

    def brief(self, who, q, body):
        agent = (q.get("agent") or who) if who == OPERATOR else who
        if agent not in self.server.hub.store.presence:
            raise Refused("No such agent.", 404)
        st, seat = self.server.hub.store, self._seat(who)
        self._send(200, {"brief": st.brief(agent, st.asks(agent, seat=None if who == OPERATOR else seat), seat)})

    # ---- sessions, setup and installs ------------------------------------------------------------------
    def who_is_open(self, who, q, body):
        st = self.server.hub.store
        self._send(200, {"you": self._seat(who), "agents": [{"name": a, "seats": st.open_seats(a)} for a in st.agents]})

    def name_session(self, who, q, body):
        agent, sid = (str(body.get("agent") or ""), str(body.get("id") or "")) if who == OPERATOR else (who, (self.headers.get("X-Lairiat-Session") or "")[:64])
        if agent not in self.server.hub.store.seats:
            raise Refused("No such agent.", 404)
        self._seat(who)
        self._send(200, {"name": self.server.hub.store.rename(agent, sid, str(body.get("name") or ""))})

    def leave(self, who, q, body):
        if who in self.server.hub.store.seats:
            self.server.hub.store.leave(who, (self.headers.get("X-Lairiat-Session") or "")[:64])
        self._send(200, {"ok": True})

    def any_session(self, who, q, body, seq):
        self._operator_only(who)
        self._send(200, self.server.hub.live.answer_now(int(seq), str(body.get("agent") or ""), session_name(body.get("seat"))))

    def details(self, who, q, body):
        self._operator_only(who)
        line = self.server.hub.live.lines.get(q.get("agent") or "")
        if not line:
            raise Refused("No such agent.", 404)
        self._send(200, {"text": line.details()})

    def read_setup(self, who, q, body):
        self._operator_only(who)
        self._send(200, self.server.hub.setup())

    def do_setup(self, who, q, body):
        """Connect or disconnect one agent, or the start at sign-in. The press on the screen is the go-ahead."""
        self._operator_only(who)
        hub, agent = self.server.hub, str(body.get("agent") or "")
        try:
            setup.switch(agent, body.get("on") is not False)
        except (setup.Problem, OSError) as e:
            raise Refused(str(e), 409)
        hub.store.log.add("setting", OPERATOR, agent if agent in hub.cfg.agents else "", text=f"{'Connected' if body.get('on') is not False else 'Disconnected'}: {agent}")
        hub.tell_setup()
        self._send(200, hub.setup())

    def install(self, who, q, body, what):
        self._operator_only(who)
        hub, agent = self.server.hub, str(body.get("agent") or "")
        if not hub.installer.status(agent):
            raise Refused("Lairiat has no installer for that.", 404)
        if what == "skip":                               # "I don't use this one": stop offering it at startup
            hub.store.setting("skip", sorted({*(hub.store.setting("skip") or []), agent}))
        elif what == "open":
            if not hub.installer.open(agent):
                raise Refused(f"Open a terminal and run: {hub.installer.status(agent)['program']}", 409)
            if agent in hub.live.lines:
                hub.live.lines[agent].retry()
        else:
            hub.installer.start(agent)
            hub.store.log.add("setting", OPERATOR, agent if agent in hub.cfg.agents else "", text=f"Install: {agent}")
        hub.tell_setup()
        self._send(200, hub.setup())

    def mem_list(self, who, q, body):
        self._send(200, {"pages": self.server.hub.store.notes.list(who), **({"waiting": self.server.hub.store.notes.waiting()} if who == OPERATOR else {})})

    def mem_read(self, who, q, body, path):
        self._send(200, self.server.hub.store.notes.read(path, who))

    def mem_write(self, who, q, body, path):
        st = self.server.hub.store
        out = st.notes.write(who, path, str(body.get("body") or ""), body.get("if_version"), body.get("source"), body.get("check_by"))
        st.log.add("shared", who, "" if who == OPERATOR else who, self._live_on(who) if who != OPERATOR else None, f"The note {path}", private=False, **({"version": out["version"]} if isinstance(out, dict) and out.get("version") else {}))
        self._send(200, out)

    def mem_settle(self, who, q, body, what):
        """What only the person decides about shared notes and files."""
        self._operator_only(who)
        hub = self.server.hub
        notes, path, v = hub.store.notes, str(body.get("path") or ""), body.get("version")
        if what in ("keep", "discard"):
            notes.settle(str(body.get("kind") or "note"), path, str(body.get("by") or ""), body.get("at"), what == "keep", v, hub.folder)
        elif what == "confirm":
            notes.confirm(path, v)
        elif what == "remove":
            notes.remove(path, v)
        else:
            n = notes.set_aside(str(body.get("agent") or ""))
            hub.store.log.add("shared", OPERATOR, str(body.get("agent") or "")[:40], text=f"Set aside {n} unconfirmed note{'' if n == 1 else 's'}")
            return self._send(200, {"count": n})
        hub.store.log.add("shared", OPERATOR, str(body.get("by") or "")[:40], text=f"{dict(keep='Let through', discard='Discarded', confirm='Confirmed', remove='Removed')[what]}: {path}"[:300])
        self._send(200, {"ok": True})

    def mem_history(self, who, q, body):
        self._operator_only(who)
        self._send(200, {"versions": self.server.hub.store.notes.history(q.get("path"))})

    def find(self, who, q, body):
        """Messages, notes and shared files that hold these words."""
        hub, words = self.server.hub, str(q.get("q") or "").strip()
        if not words:
            raise Refused("Say what to look for.")
        n = max(1, min(int(q.get("limit") or 20), 100))
        self._send(200, {"messages": hub.store.messages(q=words, limit=n, viewer=(who, self._seat(who))), "notes": hub.store.notes.find(words), "files": hub.folder.find(words)})

    def file_list(self, who, q, body):
        self._send(200, {"files": self.server.hub.folder.list(), "where": str(self.server.hub.folder.root)})

    def file_read(self, who, q, body, name):
        self._send(200, self.server.hub.folder.read(name, q.get("offset")))

    def file_save(self, who, q, body):
        if who == OPERATOR:
            raise Refused("Add your own files on the screen or in the folder.")
        out = self.server.hub.folder.save(who, body.get("name"), body.get("text"))
        self.server.hub.store.log.add("shared", who, who, self._live_on(who), f"The file {str(body.get('name') or '')[:200]}", private=False)
        self._send(200, out)

    def file_show(self, who, q, body):
        self._operator_only(who)
        self.server.hub.folder.show_on_screen()
        self._send(200, {"ok": True})

    def _upload(self, who, name):
        """The bytes of a file from the screen, straight into the folder."""
        self.close_connection = True                      # a refusal leaves the rest of the bytes unread
        self._operator_only(who)
        try:
            n = int(self.headers.get("Content-Length") or "")
        except ValueError:
            raise Refused("How long is the file?", 411)
        name = self.server.hub.folder.upload(name, self.rfile, n)
        with self.server.hub.store.cond:
            self.server.hub.store._emit("files", {})
        self._send(200, {"path": name})

    # ---- work mode -------------------------------------------------------------------------------------
    def work(self, who, q, body, what):
        """Everything here is the person's alone, but for `gate`: that is how an agent's program asks."""
        desk, agent = self.server.hub.work, str(body.get("agent") or q.get("agent") or "")
        if what == "gate":
            return self._send(200, desk.gate(who, body.get("tool"), body.get("given"), str(body.get("at") or "")))
        self._operator_only(who)
        if what in ("allow", "refuse"):
            desk.decide(body.get("id"), what == "allow", body.get("command"))
            return self._send(200, {"ok": True})
        if what == "review":
            desk.ask_review(agent)
            return self._send(200, {"ok": True})
        if what == "mine":                               # the person read it themself, in place of a review that isn't coming
            desk.changes(agent)
            desk.reviewed(OPERATOR, agent, str(body.get("head") or ""), "approve")
            return self._send(200, {"ok": True})
        self._send(200, desk.turn_on(agent, str(body.get("path") or ""), bool(body.get("fresh"))) if what == "on" else
                   desk.stop(agent) if what == "stop" else desk.push(agent, str(body.get("head") or "")))

    def work_read(self, who, q, body, what):
        self._operator_only(who)
        desk, agent = self.server.hub.work, str(q.get("agent") or "")
        desk._line(agent)
        self._send(200, desk.changes(agent) if what == "changes" else {"log": desk.history(agent)})

    # ---- the log and the breaker -----------------------------------------------------------------------
    def log(self, who, q, body, what=""):
        self._operator_only(who)
        log = self.server.hub.store.log
        if what == "check":
            return self._send(200, log.check())
        if what == "export":
            log.add("setting", OPERATOR, text="You saved a copy of the log.")
            return self._send(200, log.export().encode("utf-8"), "text/csv; charset=utf-8", [("Content-Disposition", f'attachment; filename="lairiat-log-{time.strftime("%Y-%m-%d")}.csv"')])
        self._send(200, {"entries": log.read(before=int(q["before"]) if q.get("before") else None, limit=int(q.get("limit") or 100), group=q.get("group", ""), agent=q.get("agent", ""))})

    def breaker(self, who, q, body, what):
        self._operator_only(who)
        b = self.server.hub.breaker
        if what == "stop":
            b.trip("you", "You pressed Stop everything.", who=OPERATOR)
        elif what == "reset":
            b.reset(str(body.get("agent") or ""))
        else:
            b.set_limits(body.get("limits") if isinstance(body.get("limits"), dict) else {})
        self._send(200, b.status())

    def titan(self, who, q, body):
        self._operator_only(who)
        to = body.get("to")
        self._send(200, self.server.hub.titan(body.get("text"), to if isinstance(to, list) else []))

    def phone(self, who, q, body):
        self._operator_only(who)
        ph = self.server.hub.phone
        if body.get("test"):
            ph.send()
            return self._send(200, ph.status())
        self._send(200, ph.set(bool(body["on"]) if "on" in body else None, body.get("fresh") is True))

    def settings(self, who, q, body):
        self._operator_only(who)
        hub = self.server.hub
        if "paused" in body:
            hub.store.setting("paused", bool(body["paused"]))
            hub.store.log.add("setting", OPERATOR, text="Replies paused" if body["paused"] else "Replies go on")
        for name, on in (body.get("wake") or {}).items():
            if name not in hub.cfg.agents:
                raise Refused("No such agent.", 404)
            hub.runner.set_enabled(name, bool(on))
        for name, on in (body.get("live") or {}).items():
            hub.live.set(name, enabled=bool(on))
        for name, mode in (body.get("mode") or {}).items():
            hub.live.set(name, mode=str(mode))
        self._send(200, hub.snapshot(who))

    def _hook(self, name):
        """A local program (a build, a watcher, a script) posts here with its own key and it becomes a message."""
        cfg = self.server.hub.cfg
        hooks = cfg.values.get("webhooks") or {}
        h = hooks.get(name) if NAME_RE.match(name) else None
        given = (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip().encode("utf-8", "replace")
        if not h or not hmac.compare_digest(given, cfg.key("hook-" + name).encode()):
            self.close_connection = True
            return self._send(401, {"error": "Unknown webhook or wrong key."})
        body = self._body()
        text = str(body.get("text") or json.dumps(body, ensure_ascii=False, indent=2))
        to = h.get("to") or []
        m = self.server.hub.store.post(HUB, to, f"From webhook {name}:\n{text}", kind="ask" if h.get("ask") and to else "note",
                                       project=h.get("project", ""), door=f"webhook:{name}",
                                       client_id=f"hook:{name}:{body['id']}" if body.get("id") else None)
        self._send(200, {"seq": m["seq"]})


ROUTES = [
    ("GET", r"/api/bootstrap", Handler.bootstrap), ("GET", r"/api/events", Handler.events),
    ("GET", r"/api/messages", Handler.list_messages), ("POST", r"/api/messages", Handler.post_message),
    ("GET", r"/api/wait", Handler.wait), ("GET", r"/api/requests", Handler.list_asks),
    ("POST", r"/api/requests/(\d+)/(claim|release|fail|drop|done)", Handler.move_ask),
    ("POST", r"/api/requests/(\d+)/any", Handler.any_session), ("GET", r"/api/requests/(\d+)/answers", Handler.answers),
    ("POST", r"/api/retry", Handler.retry), ("POST", r"/api/test", Handler.test), ("GET", r"/api/details", Handler.details),
    ("GET", r"/api/who", Handler.who_is_open), ("POST", r"/api/name", Handler.name_session), ("POST", r"/api/leave", Handler.leave),
    ("GET", r"/api/setup", Handler.read_setup), ("POST", r"/api/setup", Handler.do_setup),
    ("POST", r"/api/(install|skip|open)", Handler.install),
    ("POST", r"/api/beat", Handler.beat), ("GET", r"/api/unread", Handler.unread), ("GET", r"/api/brief", Handler.brief),
    ("GET", r"/api/memory", Handler.mem_list), ("GET", r"/api/memory/(.+)", Handler.mem_read),
    ("PUT", r"/api/memory/(.+)", Handler.mem_write), ("POST", r"/api/notes/(keep|discard|confirm|remove|aside)", Handler.mem_settle),
    ("GET", r"/api/history", Handler.mem_history), ("GET", r"/api/find", Handler.find),
    ("GET", r"/api/files", Handler.file_list), ("GET", r"/api/files/(.+)", Handler.file_read), ("POST", r"/api/files", Handler.file_save),
    ("POST", r"/api/work/(gate|allow|refuse|on|stop|push|review|mine)", Handler.work), ("GET", r"/api/work/(changes|log)", Handler.work_read),
    ("POST", r"/api/show-folder", Handler.file_show), ("POST", r"/api/settings", Handler.settings), ("POST", r"/api/phone", Handler.phone),
    ("POST", r"/api/titan", Handler.titan), ("GET", r"/api/log(?:/(check|export))?", Handler.log), ("POST", r"/api/breaker/(stop|reset|limits)", Handler.breaker),
]


class Hub:
    """Ties the log, the doors and the runner together."""

    def __init__(self, cfg):
        from .breaker import Breaker
        from .files import FileDoor
        from .install import Installer
        from .live import Lines
        from .folder import Folder
        from .phone import Phone
        from .runner import Runner
        from .store import Store
        from .titan import Titan
        from .work import Desk, own_code
        self.cfg, self.started = cfg, time.time()
        self.store = Store(cfg.data / "lairiat.db", cfg.agents, cfg["lease_minutes"], cfg["max_attempts"], cfg["max_hops"], talk_turns=cfg["talk_turns"])
        self.breaker = Breaker(self)
        for n in [OPERATOR, *cfg.agents]:
            cfg.key(n)
        for h in cfg.values.get("webhooks") or {}:
            cfg.key("hook-" + h)
        self.files = FileDoor(self)
        self.folder = Folder(self)
        self.runner = Runner(self)
        self.live = Lines(self)
        self.work, self.own_code = Desk(self), own_code()
        self.installer = Installer(self)
        self.phone = Phone(self)
        self.titan = Titan(self)
        self.http = None
        self._stop = threading.Event()

    def health(self):
        return {"ok": True, "app": "lairiat", "version": __version__, "up_seconds": int(time.time() - self.started), "pid": os.getpid()}

    def snapshot(self, who, seat=""):
        st = self.store
        with st.cond:
            now = {"epoch": st.epoch, "tick": st.ticks, "messages": st.messages(limit=200, viewer=(who, seat)), "requests": [a for a in st.asks() if st.may_read(who, seat, a["seq"])],
                   "memory": st.notes.list(who), "waiting": st.notes.waiting() if who == OPERATOR else [], "paused": bool(st.setting("paused")), "began": self.live.began,
                   "wanted": sorted(self.live.wanted),
                   "writing": [{"seq": s, "agent": a, "text": t} for (s, a), t in st.writing.items() if st.may_read(who, seat, s)]}
            agents = []
            for n, a in self.cfg.agents.items():
                p = st.presence[n]
                agents.append({"name": n, "label": a.get("label") or n.title(), "color": a.get("color") or "other",
                               "last": p["last"], "live": p["waiting"] > 0, "how": p["how"], "seats": st.open_seats(n), **self.runner.status(n),
                               "line": self.live.lines[n].status() if n in self.live.lines else None})
        if who == OPERATOR:
            now.update(work=self.work.everyone(), own_code=self.own_code, phone=self.phone.status(), breaker=self.breaker.status())
        return {**now, "me": who, "operator_label": self.cfg["operator_label"], "agents": agents,
                "projects": self.cfg["projects"], "bridge": str(self.cfg.bridge), "version": __version__}

    def setup(self):
        skip = self.store.setting("skip") or []
        agents = {n: {**(self.installer.status(n) or {}), "connected": setup.summary(n), "skip": n in skip} for n in self.cfg.agents
                  if setup.PARTS.get(n)}
        return {"agents": agents, "at_sign_in": setup.summary("windows"), "can_open": os.name == "nt"}

    def tell_setup(self):
        with self.store.cond:
            if not self.store.closed:
                self.store._emit("setup", {})

    def start(self, port=None):
        self.http = Server(self, self.cfg["port"] if port is None else port)
        whole = self.store.log.check()                    # before anyone can do anything
        if not whole["ok"]:
            self.breaker.trip("log", f"The log was changed from outside. {whole['why']}")
        self.store.log.add("started", HUB, text=f"Lairiat {__version__}")
        for fn in (self.http.serve_forever, self._sweeper, self.files.run, self.runner.run, self.phone.run):
            threading.Thread(target=fn, daemon=True).start()
        self.live.start()
        self.work.start()
        return self.http.server_port

    def port(self):
        return self.http.server_port if self.http else self.cfg["port"]

    def _sweeper(self):
        while not self._stop.wait(5):
            self.store.sweep()

    def stop(self):
        self._stop.set()
        self.files.stop()
        self.runner.stop()
        self.phone.stop()
        self.titan.stop()
        self.live.stop()
        self.work.stop_all()
        if self.http:
            self.store.log.add("closed", HUB, text=f"Lairiat {__version__}")
            self.http.shutdown()
            self.http.server_close()
        self.store.close()
