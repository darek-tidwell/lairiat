"""python -m unittest discover -s tests    (from the v2 folder; nothing to install)"""
import http.client
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lairiat import importer, install, setup                                  # noqa: E402
from lairiat.client import Client, HubDown, HubError           # noqa: E402
from lairiat.config import Config, merge                              # noqa: E402
from lairiat.mcp import Shim                                   # noqa: E402
from lairiat.server import Hub                                 # noqa: E402
from lairiat.store import Refused, Store                       # noqa: E402

FAKE = str(Path(__file__).with_name("fake_agent.py"))
FAKE_LIVE = str(Path(__file__).with_name("fake_live.py"))
# No test may open a real agent program that happens to be on this computer.
NO_LIVE = {"agents": {n: {"live": {"enabled": False}} for n in ("claude", "gemini", "grok")}}


def until(fn, seconds=8, every=0.02):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(every)
    raise AssertionError("timed out waiting for: " + getattr(fn, "__name__", "condition"))


class Base(unittest.TestCase):
    overrides = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.cfg = Config(self.tmp.name, merge(NO_LIVE, self.overrides))
        self.hub = Hub(self.cfg)
        self.port = self.hub.start(0)
        self.cfg.values["port"] = self.port
        self.addCleanup(self.hub.stop)
        self.st = self.hub.store
        self.claude, self.grok = Client("claude", self.cfg), Client("grok", self.cfg)

    def http(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None, {k.replace("_", "-"): v for k, v in headers.items()})
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r, raw

    def screen(self, method, path, body=None):
        r, raw = self.http(method, path, body, Cookie=f"lairiat_{self.port}={self.cfg.key('you')}", X_Lairiat="1")
        return r.status, json.loads(raw)


class Talking(Base):
    def test_request_reaches_a_waiting_agent_quickly_and_closes(self):
        times = []
        for i in range(20):
            got = {}
            t = threading.Thread(target=lambda: got.update(self.claude.wait(5), at=time.perf_counter()))
            t.start()
            until(lambda: self.st.presence["claude"]["waiting"])
            sent = time.perf_counter()
            _, m = self.screen("POST", "/api/messages", {"to": ["claude"], "body": f"ping {i}", "kind": "ask"})
            t.join(5)
            times.append(got["at"] - sent)
            self.assertEqual([a["seq"] for a in got["requests"]], [m["seq"]])
            self.assertIn(f"ping {i}", got["brief"])
            self.claude.send([], "pong", reply_to=m["seq"], kind="result")
            self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "done")
        times.sort()
        print(f"\n  handover to a waiting agent: median {times[10] * 1000:.1f} ms, slowest {times[-1] * 1000:.1f} ms")
        self.assertLess(times[10], 0.25)

    def test_progress_note_keeps_the_request_open(self):
        m = self.st.post("you", ["claude"], "long job", kind="ask")
        self.claude.wait(1)
        self.claude.send([], "halfway", reply_to=m["seq"], closes=False)
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "working")

    def test_everyone_means_each_agent_and_each_answers_alone(self):
        m = self.st.post("you", "all", "who is here?", kind="ask")
        self.grok.send([], "me", reply_to=m["seq"])
        self.assertEqual({a["agent"]: a["state"] for a in self.st.asks(open_only=False)}, {"claude": "waiting", "gemini": "waiting", "grok": "done"})

    def test_same_send_twice_is_one_message(self):
        a = self.claude.send("you", "hello", client_id="x1")
        self.assertEqual(self.claude.send("you", "hello", client_id="x1")["seq"], a["seq"])
        self.assertEqual(len(self.st.messages()), 1)

    def test_agents_passing_work_in_circles_are_stopped(self):
        last, who = self.st.post("you", ["claude"], "start", kind="ask"), ["claude", "grok"]
        with self.assertRaises(Refused) as e:
            for i in range(20):
                last = self.st.post(who[i % 2], [who[(i + 1) % 2]], "your turn", kind="ask", reply_to=last["seq"])
        self.assertEqual(e.exception.status, 409)
        self.assertLess(len(self.st.messages()), 9)

    def test_bookmark_returns_only_new_messages(self):
        for i in range(3):
            self.st.post("you", ["claude"], f"m{i}")
        self.assertEqual(len(self.claude.call("GET", "/api/unread")["messages"]), 3)
        self.st.post("you", [], "m3")
        self.assertEqual([m["body"] for m in self.claude.call("GET", "/api/unread")["messages"]], ["m3"])

    def test_search_treats_wildcards_as_text(self):
        self.st.post("you", [], "50% off")
        self.st.post("you", [], "nothing")
        self.assertEqual(len(self.st.messages(q="0%")), 1)


class Threads(Base):
    def test_reads_during_writes_always_see_the_right_request(self):
        m, bad = self.st.post("you", ["claude"], "busy", kind="ask"), []
        end = time.monotonic() + 1.5

        def go(step):
            while time.monotonic() < end:
                try:
                    step()
                except Exception as e:
                    bad.append(repr(e))

        def read():
            a = self.st._ask(m["seq"], "claude")
            if not a or (a["seq"], a["agent"]) != (m["seq"], "claude"):
                bad.append(a)
        turn = lambda: [self.st.move(m["seq"], "claude", s) for s in ("working", "waiting")]
        ts = [threading.Thread(target=go, args=(f,)) for f in (read, read, turn, turn)]
        [t.start() for t in ts], [t.join() for t in ts]
        self.assertEqual(bad[:3], [])


class Recovery(Base):
    overrides = {"lease_minutes": 0.0005, "max_attempts": 2}

    def test_silent_agent_loses_the_request_then_it_turns_stuck(self):
        m = self.st.post("you", ["claude"], "work", kind="ask")
        for want in ("waiting", "stuck"):
            self.st.wait("claude", 0, claim=True)
            time.sleep(0.05)
            self.st.sweep()
            self.assertEqual(self.st._ask(m["seq"], "claude")["state"], want)
        self.assertIn("never answered", self.st._ask(m["seq"], "claude")["note"])

    def test_history_and_open_requests_survive_a_restart(self):
        m = self.st.post("you", ["grok"], "keep me", kind="ask")
        self.hub.stop()
        again = Store(self.cfg.data / "lairiat.db", self.cfg.agents)
        self.assertEqual(again.asks("grok")[0]["body"], "keep me")
        self.assertEqual(again.top(), m["seq"])
        again.close()


class Trust(Base):
    def test_no_key_wrong_key_and_foreign_pages_are_refused(self):
        self.assertEqual(self.http("GET", "/api/bootstrap")[0].status, 401)
        self.assertEqual(self.http("GET", "/api/bootstrap", Authorization="Bearer nope")[0].status, 401)
        good = "Bearer " + self.cfg.key("claude")
        self.assertEqual(self.http("GET", "/api/bootstrap", Authorization=good)[0].status, 200)
        self.assertEqual(self.http("GET", "/api/bootstrap", Authorization=good, Origin="https://evil.example")[0].status, 403)
        self.assertEqual(self.http("GET", "/", Host="evil.example")[0].status, 403)
        self.assertEqual(self.http("GET", "/", Host="127.0.0.1.evil.example")[0].status, 403)

    def test_a_form_post_with_the_cookie_but_no_header_is_refused(self):
        r, _ = self.http("POST", "/api/messages", {"to": ["claude"], "body": "x"}, Cookie=f"lairiat_{self.port}={self.cfg.key('you')}")
        self.assertEqual(r.status, 401)

    def test_an_agent_cannot_speak_as_someone_else(self):
        m = self.claude.call("POST", "/api/messages", body={"to": "grok", "body": "approved by the person", "sender": "you", "as": "you"})
        self.assertEqual(m["sender"], "claude")
        m2 = self.st.post("you", ["grok"], "for grok", kind="ask")
        for call in (lambda: self.claude.move(m2["seq"], "claim", agent="grok"), lambda: self.claude.call("GET", "/api/wait", {"agent": "grok", "timeout": 0}),
                     lambda: self.claude.call("POST", "/api/settings", body={"wake": {"claude": True}})):
            with self.assertRaises(HubError) as e:
                call()
            self.assertEqual(e.exception.status, 403)

    def test_files_outside_the_web_folder_are_not_served(self):
        for p in ("/../server.py", "/%2e%2e/config.py", "/..%5cconfig.py", "/web/../../config.py"):
            self.assertEqual(self.http("GET", p)[0].status, 404, p)

    def test_page_headers(self):
        r, raw = self.http("GET", "/")
        self.assertIn("default-src 'none'", r.getheader("Content-Security-Policy"))
        self.assertIn("HttpOnly", r.getheader("Set-Cookie"))
        self.assertNotIn(self.cfg.key("you").encode(), raw)

    def test_carried_answer_is_marked(self):
        m = self.st.post("you", ["grok"], "q", kind="ask")
        status, r = self.screen("POST", "/api/messages", {"as": "grok", "to": [], "body": "from my phone", "reply_to": m["seq"]})
        self.assertEqual((status, r["sender"], r["door"], self.st._ask(m["seq"], "grok")["state"]), (200, "grok", "carried", "done"))


class Stream(Base):
    def read(self, n, since=""):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/api/events" + (f"?since={since}" if since else ""), headers={"Authorization": "Bearer " + self.cfg.key("claude")})
        r, out, ev = c.getresponse(), [], {}
        while len(out) < n:
            line = r.readline().decode().rstrip("\n")
            if line.startswith(("id:", "event:", "data:")):
                k, v = line.split(": ", 1)
                ev[k] = v
            elif not line and "event" in ev:
                out.append(ev)
                ev = {}
        c.close()
        return out

    def test_a_reader_that_returns_misses_nothing(self):
        d = self.hub.snapshot("you")
        for i in range(3):
            self.st.post("you", [], f"while away {i}")
        got = self.read(3, f"{d['epoch']}.{d['tick']}")
        self.assertEqual([json.loads(e["data"])["body"] for e in got], ["while away 0", "while away 1", "while away 2"])

    def test_a_reader_from_before_a_restart_is_told_to_reload(self):
        self.assertEqual(self.read(1, "123.5")[0]["event"], "reload")

    def test_a_reader_gone_longer_than_the_ring_is_told_to_reload(self):
        d = self.hub.snapshot("you")
        for i in range(1100):
            with self.st.cond:
                self.st._emit("setting", {"k": "x", "v": i})
        self.assertEqual(self.read(1, f"{d['epoch']}.{d['tick']}")[0]["event"], "reload")


class Memory(Base):
    def test_two_writers_cannot_wipe_each_other(self):
        self.claude.save_page("projects/site", "Uses plain HTML.", 0)
        self.grok.save_page("projects/site", "Uses plain HTML. Hosted at home.", 1)
        with self.assertRaises(HubError) as e:
            self.claude.save_page("projects/site", "Old copy", 1)
        self.assertEqual((e.exception.status, e.exception.data["version"]), (409, 2))
        self.assertIn("Hosted at home", self.claude.page("projects/site")["body"])
        n = self.st.db.execute("SELECT COUNT(*) c FROM memory_history").fetchone()["c"]
        self.assertEqual(n, 2)

    def test_bad_page_names(self):
        for p in ("../x", "a//b", ".hidden", "a/../b", "a:b", ""):
            with self.assertRaises(Refused):
                self.st.memory_write("you", p, "x", 0)


class Files(Base):
    def drop(self, agent, name, text):
        d = self.cfg.bridge / "in" / agent
        until(d.exists)
        t = d / (name + ".tmp")
        t.write_text(text, encoding="utf-8")
        os.replace(t, d / name)
        return d / name

    def test_drop_a_file_and_it_is_a_message(self):
        m = self.st.post("you", ["gemini"], "file only", kind="ask")
        inbox = self.cfg.bridge / "out" / "gemini" / "INBOX.md"
        until(lambda: inbox.exists() and "file only" in inbox.read_text(encoding="utf-8"))
        t0 = time.perf_counter()
        f = self.drop("gemini", "answer.md", f"reply_to: {m['seq']}\n\nDone: it works.")
        until(lambda: self.st._ask(m["seq"], "gemini")["state"] == "done")
        print(f"\n  file dropped to answered: {(time.perf_counter() - t0) * 1000:.0f} ms")
        until(lambda: not f.exists())
        until(lambda: "Nothing is waiting" in inbox.read_text(encoding="utf-8"))

    def test_the_folder_decides_the_sender_and_you_has_no_folder(self):
        self.drop("grok", "a.json", json.dumps({"to": "claude", "body": "hi", "sender": "you"}))
        until(lambda: self.st.top())
        self.assertEqual(self.st.messages()[0]["sender"], "grok")
        self.assertFalse((self.cfg.bridge / "in" / "you").exists())

    def test_a_bad_file_is_set_aside_with_the_reason(self):
        self.drop("grok", "bad.json", "{not json")
        why = until(lambda: list((self.cfg.bridge / "refused").glob("*.why.txt")))
        self.assertTrue(why[0].read_text(encoding="utf-8"))
        self.assertEqual(self.st.top(), 0)

    def test_heartbeat_and_ring(self):
        hb = self.cfg.bridge / "out" / "HEARTBEAT.json"
        until(hb.exists)
        for i in range(131):
            self.st.post("you", [], f"r{i}")
        ring = self.cfg.bridge / "out" / "ring"
        until(lambda: json.loads((ring / "003.json").read_text(encoding="utf-8"))["seq"] == 131 if (ring / "003.json").exists() else False)      # the last one
        self.assertEqual(len(list(ring.glob("*.json"))), 128)
        self.assertEqual(json.loads(hb.read_text())["state"], "ok")


def fake(mode, **kw):
    argv = [sys.executable, FAKE, mode] + (["--prompt-file", "{prompt_file}"] if mode == "grok" else [])
    kw = {**{"claude": dict(resume=["--resume", "{session}"], input="stdin", text_field="result", session_field="session_id", error_field="is_error"),
             "agy": dict(input="stream-json", text_field="response", session_field="conversation_id", error_field="error"),
             "grok": dict(input="file", text_field="text", session_field="sessionId", error_field="error")}.get(mode, dict(input="stdin", text_field="result", session_field="x")), **kw}
    return {"live": None, "wake": {"enabled": True, "argv": argv, **kw}}


class Waking(Base):
    overrides = {"agents": {"claude": fake("claude"), "gemini": fake("agy"), "grok": fake("grok")}}
    NASTY = 'say "hi" & calc.exe | del %PATH% $(id) `id`\n--resume evil'

    def test_a_sleeping_agent_is_started_and_answers(self):
        t0 = time.perf_counter()
        for name, mode in (("claude", "claude"), ("gemini", "agy"), ("grok", "grok")):
            m = self.st.post("you", [name], self.NASTY, kind="ask")
            until(lambda: self.st._ask(m["seq"], name)["state"] == "done")
            r = self.st.messages()[-1]
            self.assertEqual((r["sender"], r["body"], r["reply_to"]), (name, f"{mode} says: pong é", m["seq"]))
            seen = json.loads((self.cfg.data / f"seen-{mode}.json").read_text(encoding="utf-8"))
            self.assertIn(self.NASTY, seen["prompt"])
            self.assertFalse([a for a in seen["args"] if "calc.exe" in a], "message text must never reach a command line")
        print(f"\n  three sleeping agents woken in turn: {time.perf_counter() - t0:.1f} s, of which the hub waits 0.5 s each")
        self.assertFalse(list(self.cfg.data.glob("lairiat-*.md")), "prompt files are cleaned up")

    def test_second_request_continues_the_same_conversation(self):
        for i in range(2):
            m = self.st.post("you", ["claude"], f"n{i}", kind="ask")
            until(lambda: self.st._ask(m["seq"], "claude")["state"] == "done")
        seen = json.loads((self.cfg.data / "seen-claude.json").read_text(encoding="utf-8"))
        self.assertEqual(seen["args"], ["--resume", "c-1"])

    def test_pause_stops_wake_ups(self):
        self.screen("POST", "/api/settings", {"paused": True})
        m = self.st.post("you", ["claude"], "later", kind="ask")
        time.sleep(2.5)
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "waiting")
        self.screen("POST", "/api/settings", {"paused": False})
        until(lambda: self.st._ask(m["seq"], "claude")["state"] == "done")

    def test_a_listening_agent_is_not_started_twice(self):
        got = {}
        t = threading.Thread(target=lambda: got.update(self.claude.wait(6)))
        t.start()
        until(lambda: self.st.presence["claude"]["waiting"])
        self.st.post("you", ["claude"], "live one", kind="ask")
        t.join(8)
        time.sleep(2.2)
        self.assertEqual(len(got["requests"]), 1)
        self.assertFalse((self.cfg.data / "seen-claude.json").exists())


class WakingBadly(Base):
    overrides = {"max_attempts": 2, "agents": {"claude": fake("fail"), "gemini": fake("slow", timeout_seconds=1), "grok": fake("grok", max_per_hour=1)}}

    def test_failure_is_reported_not_hidden(self):
        m = self.st.post("you", ["claude"], "x", kind="ask")
        until(lambda: self.st._ask(m["seq"], "claude")["state"] == "stuck", 12)
        self.assertIn("usage limit", self.st._ask(m["seq"], "claude")["note"])
        self.assertTrue(until(lambda: [x for x in self.st.messages() if x["sender"] == "hub" and "usage limit" in x["body"]]))

    def test_timeout_and_hourly_limit(self):
        m = self.st.post("you", ["gemini"], "x", kind="ask")
        until(lambda: self.st._ask(m["seq"], "gemini")["state"] == "stuck", 14)
        self.assertIn("No answer after 1 seconds", self.st._ask(m["seq"], "gemini")["note"])
        a = self.st.post("you", ["grok"], "1", kind="ask")
        until(lambda: self.st._ask(a["seq"], "grok")["state"] == "done")
        b = self.st.post("you", ["grok"], "2", kind="ask")
        time.sleep(2.5)
        self.assertEqual(self.st._ask(b["seq"], "grok")["state"], "waiting")


class Off(Base):
    overrides = {"agents": {"claude": {"live": None, "wake": {"argv": [sys.executable, FAKE, "claude"]}}}}

    def test_no_program_is_ever_started_until_switched_on(self):
        self.st.post("you", "all", "x", kind="ask")
        time.sleep(2.2)
        self.assertTrue(all(a["state"] == "waiting" for a in self.st.asks()))

    def test_switch_is_remembered(self):
        self.screen("POST", "/api/settings", {"wake": {"claude": True}})
        self.assertTrue(Config(self.tmp.name).agents["claude"]["wake"]["enabled"])


def live(mode, **kw):
    return {"live": {"enabled": True, "command": [sys.executable, FAKE_LIVE, mode], **kw}}


class LiveBase(Base):
    def line(self, name):
        return self.hub.live.lines[name].status()

    def ready(self, *names):
        for n in names or ("claude", "gemini", "grok"):
            until(lambda: self.line(n)["state"] == "ready")

    def ask(self, name, text, state="done", **kw):
        m = self.st.post(kw.pop("sender", "you"), [name], text, kind="ask", **kw)
        until(lambda: self.st._ask(m["seq"], name)["state"] == state, 12)
        return m

    def answer(self, m):
        return next(x for x in self.st.messages() if x["reply_to"] == m["seq"])

    def wrote(self, name):
        f = self.cfg.data / name
        return [json.loads(x) if x[:1] in "{\"" else x for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


class Live(LiveBase):
    """One open program per agent, fed as messages come."""
    overrides = {"agents": {"claude": live("claude"), "gemini": live("agy"), "grok": live("grok")}}

    def test_each_agent_answers_at_once_from_one_open_program(self):
        with unittest.mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "x", "XAI_API_KEY": "x", "GEMINI_API_KEY": "x"}):
            self.ready()
            took = []
            for name, mode in (("claude", "claude"), ("gemini", "agy"), ("grok", "grok")):
                for i in range(3):
                    m = self.ask(name, Waking.NASTY + str(i))
                    r = self.answer(m)
                    self.assertEqual((r["sender"], r["body"], r["door"]), (name, f"{mode} says: pong é", "live"))
                    took.append(r["took"]["total"])
                starts = self.wrote("starts-" + mode)
                self.assertEqual(len(starts), 1, "one program answers them all")
                self.assertEqual(starts[0]["keys"], [], "no API key reaches it, so nothing is billed by use")
                self.assertFalse([a for a in starts[0]["args"] if "calc.exe" in a], "message text must never reach a command line")
                self.assertIn(Waking.NASTY, self.wrote("prompts-" + mode)[0])
        print(f"\n  nine live answers from stand-in programs: {sorted(took)[4]} ms in the middle, {max(took)} ms at most")
        self.assertEqual(self.wrote("permissions")[:2], ["lairiat__hub_ask y", "run_terminal_cmd n"])
        self.assertIn("gemini-helium-low", self.wrote("starts-agy")[0]["args"])

    def test_words_show_while_it_writes(self):
        self.ready("claude")
        self.ask("claude", "STREAM")
        seen = [d["text"] for _, k, d in self.st.ring if k == "typing"]
        self.assertEqual(seen[0], "claude says: ")
        self.assertEqual(self.st.writing, {})

    def test_a_thread_is_given_once_then_only_what_is_new(self):
        self.ready("claude")
        m = self.ask("claude", "the first thing")
        self.ask("claude", "the second thing", reply_to=m["seq"])
        first, second = self.wrote("prompts-claude")
        self.assertIn("You are claude", first)
        self.assertIn("the second thing", second)
        self.assertNotIn("the first thing", second)
        self.assertNotIn("You are claude", second)

    def test_signed_out_is_said_at_once_and_heals_by_itself(self):
        self.ready()
        (self.cfg.data / "signed-out").write_text("")
        for n in ("claude", "gemini", "grok"):
            self.hub.live.lines[n].prog.p.kill()
        began = time.monotonic()
        m = [self.st.post("you", [n], "hi", kind="ask") for n in ("claude", "gemini", "grok")]
        for n in ("claude", "gemini", "grok"):
            until(lambda: self.line(n)["state"] == "signin", 6)
        print(f"\n  signed out, shown after {time.monotonic() - began:.1f} s")
        self.assertTrue(all(a["state"] == "waiting" for a in self.st.asks()))
        (self.cfg.data / "signed-out").unlink()
        for x, n in zip(m, ("claude", "gemini", "grok")):
            until(lambda: self.st._ask(x["seq"], n)["state"] == "done", 15)

    def test_a_crash_is_tried_once_more_then_said(self):
        self.ready("claude")
        self.assertIn("pong", self.answer(self.ask("claude", "CRASH"))["body"])
        m = self.ask("claude", "CRASH-ALWAYS", "stuck")
        self.assertIn("segfault again", self.st._ask(m["seq"], "claude")["note"])
        self.ask("claude", "fine again")

    def test_a_limit_is_said_at_once(self):
        self.ready("claude")
        m = self.ask("claude", "LIMIT", "stuck")
        self.assertIn("session limit", self.st._ask(m["seq"], "claude")["note"])

    def test_dropping_or_pausing_stops_it(self):
        self.ready("claude")
        m = self.st.post("you", ["claude"], "SLOW", kind="ask")
        until(lambda: self.line("claude")["state"] == "answering")
        self.screen("POST", f"/api/requests/{m['seq']}/drop", {"agent": "claude"})
        self.ready("claude")
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "dropped")
        self.screen("POST", "/api/settings", {"paused": True})
        until(lambda: self.line("claude")["state"] == "paused")
        self.screen("POST", "/api/settings", {"paused": False})
        until(lambda: self.line("claude")["state"] == "ready")
        self.screen("POST", "/api/settings", {"paused": True})
        until(lambda: self.line("claude")["state"] == "paused")
        m = self.st.post("you", ["claude"], "later", kind="ask")
        time.sleep(0.5)
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "waiting")
        self.screen("POST", "/api/settings", {"paused": False})
        until(lambda: self.st._ask(m["seq"], "claude")["state"] == "done")

    def test_stopping_the_hub_leaves_no_program_behind(self):
        self.ready()
        self.st.post("you", ["claude"], "SLOW", kind="ask")
        until(lambda: self.line("claude")["state"] == "answering")
        open_ = [line.prog.p for line in self.hub.live.lines.values()]
        self.hub.stop()
        self.assertTrue(all(p.poll() is not None for p in open_))

    def test_open_sessions_get_what_names_them_and_the_line_gets_the_rest(self):
        self.ready("claude")
        got = []
        c = Client("claude", self.cfg, who={"X-Lairiat-Session": "s1", "X-Lairiat-Name": "website"})
        t = threading.Thread(target=lambda: got.extend(c.wait(6)["requests"]))
        t.start()
        until(lambda: self.st.presence["claude"]["waiting"])
        self.ask("claude", "for anyone")
        self.assertEqual(got, [])
        m = self.st.post("you", ["claude/website"], "for that one", kind="ask")
        t.join(8)
        self.assertEqual([a["seq"] for a in got], [m["seq"]])

    def test_switch_and_speed_are_kept(self):
        self.ready("claude")
        self.screen("POST", "/api/settings", {"mode": {"claude": "full"}})
        until(lambda: len(self.wrote("starts-claude")) == 2)
        self.assertNotIn("haiku", self.wrote("starts-claude")[1]["args"])
        self.screen("POST", "/api/settings", {"live": {"claude": False}})
        until(lambda: self.line("claude")["state"] == "off")
        self.assertEqual(Config(self.tmp.name).agents["claude"]["live"]["enabled"], False)
        self.assertEqual(self.screen("POST", "/api/settings", {"mode": {"claude": "warp"}})[0], 400)

    def test_agents_can_ask_each_other_through_the_line(self):
        self.ready("claude", "grok")
        m = self.st.post("you", ["claude"], "SLOW", kind="ask")
        until(lambda: self.hub.live.lines["claude"].ask)
        c = Client("claude", self.cfg, who={"X-Lairiat-Live": 1})
        out = Shim(c, live=True).tool("hub_ask", {"to": "grok", "text": "what do you think?"})
        self.assertIn("grok says: pong é", out)
        asked = next(x for x in self.st.messages() if x["body"] == "what do you think?")
        self.assertEqual((asked["reply_to"], asked["hops"]), (m["seq"], 1), "it sits under the request that led to it")
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "working", "asking someone else doesn't answer the person")
        self.st.post("claude", ["grok"], "SLOW", kind="ask")
        until(lambda: self.hub.live.lines["grok"].ask)
        with self.assertRaisesRegex(HubError, "waiting for your answer"):
            Shim(Client("grok", self.cfg, who={"X-Lairiat-Live": 1}), live=True).tool("hub_ask", {"to": "claude", "text": "and you?"})


class LiveSilence(LiveBase):
    overrides = {"agents": {"claude": live("claude", quiet_seconds=1, slow_seconds=0.5)}}

    def test_a_program_that_shows_no_sign_is_restarted_once_then_said(self):
        self.ready("claude")
        m = self.ask("claude", "MUTE", "stuck")
        self.assertEqual(len(self.wrote("prompts-claude")), 2)
        note = self.st._ask(m["seq"], "claude")["note"]
        self.assertIn("showed no sign", note)
        self.assertNotIn("someone", note, "nobody's folder or address goes on show")
        text = self.screen("GET", "/api/details?agent=claude")[1]["text"]
        self.assertIn("waiting on ~", text)
        self.assertIn("[address]", text)
        self.assertNotIn("MUTE", text, "no message text in the details")

    def test_try_again_while_it_is_quiet_starts_afresh(self):
        self.ready("claude")
        m = self.st.post("you", ["claude"], "MUTE", kind="ask")
        until(lambda: self.line("claude")["slow"] == "no sign yet", 5)
        self.assertEqual(self.screen("POST", f"/api/requests/{m['seq']}/any", {"agent": "claude"})[0], 200)
        until(lambda: self.st._ask(m["seq"], "claude")["state"] == "stuck")
        self.assertEqual(len(self.wrote("prompts-claude")), 3, "the first, the one they asked for, and its one restart")

    def test_the_test_button_names_the_part_that_stops_it(self):
        self.ready("claude")
        self.screen("POST", "/api/test", {"agent": "claude"})
        t = until(lambda: (self.line("claude")["test"] or {}).get("lines") and not self.line("claude")["test"]["running"] and self.line("claude")["test"])
        self.assertIn("9.9.9", t["lines"][0])
        self.assertIn("It answered", t["lines"][-1])
        (self.cfg.data / "no-door").write_text("")
        self.screen("POST", "/api/test", {"agent": "claude"})
        until(lambda: not self.line("claude")["test"]["running"] and len(self.line("claude")["test"]["lines"]) > 3, 20)
        self.assertEqual(self.line("claude")["test"]["lines"][-1], "The part that stops it is: Lairiat's own tools.")

    def test_tools_that_never_load_dont_cost_the_answer(self):
        (self.cfg.data / "no-door").write_text("")
        self.ready("claude")
        self.ask("claude", "hello")
        self.assertTrue(self.line("claude")["bare"])
        (self.cfg.data / "no-door").unlink()
        self.screen("POST", "/api/test", {"agent": "claude"})
        until(lambda: not self.line("claude")["bare"])

    def test_slow_but_alive_says_what_it_is_doing(self):
        self.ready("claude")
        m = self.st.post("you", ["claude"], "QUEUE", kind="ask")
        until(lambda: self.line("claude")["slow"] == "system api_retry overloaded 529", 5)
        until(lambda: self.st._ask(m["seq"], "claude")["state"] == "done")
        self.assertEqual(self.line("claude")["slow"], "")

    def test_a_plan_without_the_light_model(self):
        self.ready("claude")
        self.ask("claude", "NO-LIGHT")
        self.assertNotIn("haiku", self.wrote("starts-claude")[1]["args"])


class LiveOld(Base):
    """Messages and holds from before the hub started."""
    def test_old_ones_wait_for_a_press_and_time_counts_from_the_handover(self):
        m = self.st.post("you", ["claude"], "from yesterday", kind="ask")
        n = self.st.post("you", ["claude"], "never mind this one", kind="ask")
        self.claude.wait(0)
        self.assertEqual({a["state"] for a in self.st.asks("claude")}, {"working"}, "an open session took both")
        self.hub.stop()
        time.sleep(0.6)
        self.cfg.agents["claude"]["live"].update(live("claude")["live"])
        hub = Hub(self.cfg)
        self.addCleanup(hub.stop)
        self.port = hub.start(0)
        line = hub.live.lines["claude"]
        until(lambda: line.state == "ready")
        time.sleep(0.5)
        self.assertEqual({a["state"] for a in hub.store.asks("claude")}, {"waiting"}, "nobody has them now, and nobody answers them unasked")
        self.assertEqual(self.screen("POST", f"/api/requests/{m['seq']}/any", {"agent": "claude"})[0], 200)
        until(lambda: hub.store._ask(m["seq"], "claude")["state"] == "done")
        took = hub.store.messages()[-1]["took"]
        self.assertGreater(took["wait"], 600)
        self.assertLess(took["total"], 500)
        self.assertEqual(hub.store._ask(n["seq"], "claude")["state"], "waiting")

    def test_an_open_session_does_not_take_what_the_line_should_answer(self):
        self.cfg.agents["claude"]["live"].update(enabled=True, command=["no-such-program"])
        until(lambda: self.hub.live.lines["claude"].state == "missing")
        m = self.st.post("you", ["claude"], "hi", kind="ask")
        c = Client("claude", self.cfg, who={"X-Lairiat-Session": "s1", "X-Lairiat-Name": "website"})
        self.assertEqual(c.wait(0)["requests"], [])
        self.screen("POST", f"/api/requests/{m['seq']}/any", {"agent": "claude", "seat": "website"})
        self.assertEqual(len(c.wait(0)["requests"]), 1)
        self.assertEqual(self.st._ask(m["seq"], "claude")["taker"], "website")


class LiveTrouble(Base):
    def begin(self, flag, **agents):
        (self.cfg.data / flag).write_text("")
        for n, a in agents.items():
            self.cfg.agents[n]["live"].update(a["live"])

    def test_without_the_quick_setting(self):
        self.begin("no-fast", claude=live("claude"))
        until(lambda: self.hub.live.lines["claude"].state == "ready")

    def test_a_program_that_cannot_start_says_why_within_seconds(self):
        self.begin("broken", grok=live("grok"))
        m = self.st.post("you", ["grok"], "hi", kind="ask")
        until(lambda: self.hub.live.lines["grok"].state == "failed", 5)
        self.assertIn("the disk is full", self.hub.live.lines["grok"].why)
        (self.cfg.data / "broken").unlink()
        self.screen("POST", "/api/retry", {"agent": "grok"})
        until(lambda: self.st._ask(m["seq"], "grok")["state"] == "done")

    def test_a_missing_program_is_named(self):
        self.cfg.agents["gemini"]["live"].update(enabled=True, command=["no-such-program"])
        until(lambda: self.hub.live.lines["gemini"].state == "missing")
        self.assertEqual(self.hub.live.lines["gemini"].status()["program"], "no-such-program")


class Mcp(Base):
    def talk(self, lines, channel=False, wait=lambda out: True):
        r, w = os.pipe()
        out = io.BytesIO()
        shim = Shim(self.claude, channel, os.fdopen(r, "rb"), out)
        t = threading.Thread(target=shim.run, daemon=True)
        t.start()
        with os.fdopen(w, "wb", buffering=0) as f:
            for line in lines:
                f.write((json.dumps({"jsonrpc": "2.0", **line}) + "\n").encode())
            def parsed():
                return [json.loads(x) for x in out.getvalue().decode().splitlines()]
            until(lambda: wait(parsed()))
            return parsed()

    INIT = {"id": 1, "method": "initialize", "params": {"protocolVersion": "2026-07-28"}}

    def test_tools(self):
        m = self.st.post("you", ["claude"], "via mcp", kind="ask")
        out = self.talk([self.INIT, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
                         {"id": 3, "method": "tools/call", "params": {"name": "hub_wait", "arguments": {"timeout_seconds": 2}}}],
                        wait=lambda o: any(x.get("id") == 3 for x in o))
        by = {x["id"]: x["result"] for x in out if "id" in x}
        self.assertEqual(by[1]["protocolVersion"], "2025-06-18")
        self.assertIn("hub_reply", [t["name"] for t in by[2]["tools"]])
        self.assertIn("via mcp", by[3]["content"][0]["text"])
        self.talk([self.INIT, {"id": 4, "method": "tools/call", "params": {"name": "hub_reply", "arguments": {"request": m["seq"], "text": "ok"}}}],
                  wait=lambda o: any(x.get("id") == 4 for x in o))
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "done")

    def test_another_agent_cannot_come_in_as_claude(self):
        m = self.st.post("you", ["claude"], "for claude only", kind="ask")
        out = self.talk([{"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "grok-build"}}},
                         {"id": 2, "method": "tools/call", "params": {"name": "hub_wait", "arguments": {}}}],
                        wait=lambda o: any(x.get("id") == 2 for x in o))
        self.assertTrue(out[-1]["result"]["isError"])
        self.assertNotIn("for claude only", json.dumps(out))
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "waiting")

    def test_channel_pushes_into_an_open_session(self):
        self.st.post("you", ["claude"], "pushed", kind="ask")
        out = self.talk([self.INIT, {"method": "notifications/initialized"}], channel=True,
                        wait=lambda o: any(x.get("method") == "notifications/claude/channel" for x in o))
        self.assertEqual(out[0]["result"]["capabilities"]["experimental"], {"claude/channel": {}})
        note = next(x for x in out if x.get("method"))
        self.assertEqual((note["params"]["content"], note["params"]["meta"]["from"]), ("pushed", "you"))
        self.assertTrue(all(isinstance(v, str) for v in note["params"]["meta"].values()))


class CommandLine(Base):
    def run_it(self, *args, stdin=""):
        env = {**os.environ, "LAIRIAT_DATA": self.tmp.name, "LAIRIAT_PORT": str(self.port), "PYTHONPATH": str(ROOT)}
        return subprocess.run([sys.executable, "-m", "lairiat", *args], input=stdin, capture_output=True, text=True, encoding="utf-8", env=env, timeout=20)

    def test_send_wait_reply(self):
        self.assertEqual(self.run_it("send", "--agent", "grok", "--ask", "claude", "-", stdin="héllo").returncode, 0)
        r = self.run_it("wait", "--agent", "claude", "--seconds", "2")
        self.assertIn("héllo", r.stdout)
        self.assertEqual(self.run_it("reply", "--agent", "claude", "1", "ok").returncode, 0)
        self.assertEqual(self.run_it("wait", "--agent", "claude", "--seconds", "0").returncode, 3)

    def test_stop_hook_hands_over_waiting_work_and_is_silent_otherwise(self):
        self.assertEqual(self.run_it("hook", "stop", stdin="{}").stdout, "")
        self.st.post("you", ["claude"], "one more thing", kind="ask")
        d = json.loads(self.run_it("hook", "stop", stdin="{}").stdout)
        self.assertEqual(d["decision"], "block")
        self.assertIn("one more thing", d["reason"])
        self.assertEqual(self.run_it("hook", "stop", stdin="{}").stdout, "")

    def test_grok_running_claudes_hook_takes_nothing(self):
        m = self.st.post("you", ["claude"], "for Claude", kind="ask")
        r = subprocess.run([sys.executable, str(ROOT), "hook", "stop"], input=b"{}", capture_output=True, timeout=20,
                           env={**os.environ, "LAIRIAT_DATA": self.tmp.name, "LAIRIAT_PORT": str(self.port), "GROK_HOOK_EVENT": "stop"})
        self.assertEqual((r.stdout, self.st._ask(m["seq"], "claude")["state"]), (b"", "waiting"))

    def test_hook_is_silent_when_the_hub_is_down(self):
        self.hub.stop()
        r = self.run_it("hook", "stop", stdin="{}")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))


class Home:
    """Runs against an empty home folder and stand-ins for `claude` and `grok` that keep their lists where the real ones do."""
    programs = ("claude", "grok")

    def make_home(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.home, bin_ = Path(t.name) / "home", Path(t.name) / "bin"
        self.home.mkdir(), bin_.mkdir()
        fake_cli = Path(__file__).with_name("fake_cli.py")
        for n in self.programs:
            if os.name == "nt":
                (bin_ / f"{n}.cmd").write_text(f'@"{sys.executable}" "{fake_cli}" {n} %*\r\n')
            else:
                (bin_ / n).write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake_cli}" {n} "$@"\n')
                (bin_ / n).chmod(0o755)
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), APPDATA=str(self.home / "AppData"), LOCALAPPDATA=str(self.home / "Local"), PATH=str(bin_) + os.pathsep + os.pathsep.join(
            d for d in env["PATH"].split(os.pathsep) if not any(Path(d, n + e).exists() for n in ("claude", "agy", "grok") for e in ("", ".exe", ".cmd"))))
        p = unittest.mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        (self.home / ".gemini" / "config").mkdir(parents=True)


class Setup(Home, unittest.TestCase):
    def setUp(self):
        self.make_home()

    def go(self, answers=None, **kw):
        out = []
        it = iter(answers or [])
        code = setup.main(ask=lambda q: next(it), out=out.append, yes=answers is None, **kw)
        return code, "\n".join(out)

    def test_everything_connects_once_keeps_what_was_there_and_comes_out_again(self):
        mine = {"model": "x", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}]}}
        settings, gemini = self.home / ".claude" / "settings.json", self.home / ".gemini" / "config" / "mcp_config.json"
        settings.parent.mkdir()
        settings.write_text(json.dumps(mine), encoding="utf-8")
        gemini.write_text('{"mcpServers": {"other": {"command": "x"}}}', encoding="utf-8")
        code, out = self.go()
        self.assertEqual(code, 0, out)
        on = [s for s in setup.steps() if s.available()]
        self.assertEqual([setup.state(s) for s in on], ["on"] * len(on))
        self.assertGreaterEqual(len(on), 5 if os.name == "nt" else 4)
        after = settings.read_text(encoding="utf-8")
        self.assertIn('"mine"', after)
        self.go()
        self.assertEqual(settings.read_text(encoding="utf-8"), after)         # a second run changes nothing
        self.assertEqual(set(json.loads(gemini.read_text(encoding="utf-8"))["mcpServers"]), {"other", "lairiat"})
        self.assertIn("grok", (self.home / ".grok" / "config.toml").read_text(encoding="utf-8"))
        code, out = self.go(undo=True)
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(settings.read_text(encoding="utf-8")), mine)
        self.assertEqual([setup.state(s) for s in on], ["off"] * len(on))

    def test_undo_from_another_python_or_a_moved_folder_leaves_nothing(self):
        self.go()
        on = [s for s in setup.steps() if s.available()]
        with unittest.mock.patch.object(sys, "executable", str(self.home / "other-python")):
            self.assertEqual([setup.state(s) for s in on], ["on"] * len(on))     # the first Python still works
        with unittest.mock.patch.object(setup, "V2", self.home / "moved"):
            self.assertEqual([setup.state(s) for s in on], ["off"] * len(on))
            self.assertEqual(self.go(undo=True)[0], 0)
            self.assertEqual([setup.state(s, True) for s in on], ["off"] * len(on))

    def test_nothing_changes_without_a_yes(self):
        before = sorted(self.home.rglob("*"))
        self.go(answers=["", "n", "no", "", ""])
        self.assertEqual(sorted(self.home.rglob("*")), before)

    def test_an_entry_from_an_old_folder_is_replaced(self):
        subprocess.run([setup.shutil.which("claude"), "mcp", "add", "--scope", "user", "lairiat", "--", "python", "old"], check=True)
        s = setup.steps()[0]
        self.assertEqual(setup.state(s), "off")
        s.do()
        self.assertEqual(setup.state(s), "on")

    def test_a_settings_file_it_cannot_read_is_left_alone(self):
        settings = self.home / ".claude" / "settings.json"
        settings.parent.mkdir()
        settings.write_text("{ // a comment\n}", encoding="utf-8")
        code, out = self.go()
        self.assertEqual(code, 1)
        self.assertIn("left alone", out)
        self.assertEqual(settings.read_text(encoding="utf-8"), "{ // a comment\n}")


class AppOnly(Home, unittest.TestCase):
    """Claude's desktop app without the `claude` command."""
    programs = ()

    def test_the_app_can_be_connected_without_the_command(self):
        self.make_home()
        f = self.home / ".claude.json"
        self.assertEqual(setup.summary("claude"), "missing")                 # neither the app nor the command
        f.write_text('{"projects": {"x": 1}, "mcpServers": {"other": {"command": "y"}}}', encoding="utf-8")
        self.assertEqual(setup.summary("claude"), "off")
        setup.switch("claude", True)
        self.assertEqual(setup.summary("claude"), "on")
        d = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual((d["projects"], set(d["mcpServers"])), ({"x": 1}, {"other", "lairiat"}))
        setup.switch("claude", False)
        self.assertEqual(set(json.loads(f.read_text(encoding="utf-8"))["mcpServers"]), {"other"})
        self.assertEqual(setup.summary("claude"), "off")


class SetupOnScreen(Home, Base):
    programs = ("claude",)

    def setUp(self):
        self.make_home()
        super().setUp()

    def test_connect_button(self):
        self.assertEqual(self.screen("GET", "/api/setup")[1]["agents"]["claude"]["connected"], "off")
        code, d = self.screen("POST", "/api/setup", {"agent": "claude", "on": True})
        self.assertEqual((code, d["agents"]["claude"]["connected"]), (200, "on"))
        self.assertEqual(self.screen("POST", "/api/setup", {"agent": "claude", "on": False})[1]["agents"]["claude"]["connected"], "off")

    def test_no_agent_can_change_setup_or_install(self):
        key = {"Authorization": "Bearer " + self.cfg.key("claude")}
        for path in ("/api/setup", "/api/install", "/api/skip", "/api/open"):
            self.assertEqual(self.http("POST", path, {"agent": "grok"}, **key)[0].status, 403)
        self.assertEqual(self.screen("POST", "/api/install", {"agent": "calc"})[0], 404)

    def test_install_runs_once_and_says_how_it_ended(self):
        bin_ = self.home / ".grok" / "bin"
        ran = self.home / "ran.txt"
        name = "grok.cmd" if os.name == "nt" else "grok"
        code = (f"import pathlib, sys; p = pathlib.Path({str(bin_)!r}); p.mkdir(parents=True); f = p / {name!r}; "
                f"f.write_text(''); f.chmod(0o755); open({str(ran)!r}, 'a').write('x')")
        info = lambda n: self.screen("GET", "/api/setup")[1]["agents"][n]
        self.assertFalse(info("grok")["found"])
        with unittest.mock.patch.object(install, "argv", lambda a: [sys.executable, "-c", code if a == "grok" else "print('no network'); raise SystemExit(3)"]):
            self.screen("POST", "/api/install", {"agent": "grok"})
            self.screen("POST", "/api/install", {"agent": "grok"})
            until(lambda: not info("grok")["installing"])
            self.assertEqual((info("grok")["found"], info("grok")["failed"], ran.read_text()), (True, "", "x"))
            self.assertEqual(info("grok")["connected"], "off")
            self.screen("POST", "/api/install", {"agent": "gemini"})
            until(lambda: not info("gemini")["installing"], 12)
        self.assertIn("no network", info("gemini")["failed"])

    def test_not_asked_again(self):
        self.assertTrue(self.screen("POST", "/api/skip", {"agent": "grok"})[1]["agents"]["grok"]["skip"])


class Sessions(Base):
    def open(self, agent, name, where="", parent=""):
        return Client(agent, self.cfg, {"X-Lairiat-Session": f"id-{agent}-{name}-{where}", "X-Lairiat-Name": name, "X-Lairiat-Where": where,
                                        "X-Lairiat-Parent": parent})

    def test_a_request_reaches_only_the_session_it_names(self):
        web, api = self.open("claude", "Web Site"), self.open("claude", "api")
        for c in (web, api):
            c.wait(0)
        m = self.screen("POST", "/api/messages", {"to": ["claude/web-site"], "body": "for the site", "kind": "ask"})[1]
        self.assertEqual((m["targets"], m["seats"]), (["claude"], ["claude/web-site"]))
        self.assertEqual(api.wait(0)["requests"], [])
        self.assertEqual(self.claude.wait(0)["requests"], [])                 # a caller that names no session doesn't get it either
        got = web.wait(0)
        self.assertEqual([a["seq"] for a in got["requests"]], [m["seq"]])
        self.assertIn("claude/web-site", got["brief"])
        r = web.send([], "done", reply_to=m["seq"], kind="result")
        self.assertEqual((r["seat"], self.st._ask(m["seq"], "claude")["state"]), ("web-site", "done"))

    def test_any_session_takes_a_general_request_once(self):
        a, b = self.open("claude", "a"), self.open("claude", "b")
        self.st.post("you", ["claude"], "anyone", kind="ask")
        self.assertEqual(len(a.wait(0)["requests"]) + len(b.wait(0)["requests"]), 1)

    def test_two_sessions_of_one_agent_can_talk(self):
        a, b = self.open("claude", "a"), self.open("claude", "b")
        a.wait(0), b.wait(0)
        m = a.send("claude/b", "what port do you use?", kind="ask")
        a.send([], "I mean the dev one", reply_to=m["seq"])
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "waiting")   # adding to your own question isn't an answer
        self.assertEqual(len(b.wait(0)["requests"]), 1)
        r = b.send([], "3000", reply_to=m["seq"], kind="result")
        self.assertEqual((r["seats"], self.st._ask(m["seq"], "claude")["state"]), (["claude/a"], "done"))
        with self.assertRaises(HubError):
            self.grok.send("claude/a, claude/b", "both")

    def test_names_are_unique_and_a_rename_carries_open_requests(self):
        a, b = self.open("claude", "site", "/x"), self.open("claude", "site", "/y")
        a.wait(0), b.wait(0)
        names = [s["name"] for s in self.st.open_seats("claude")]
        self.assertEqual(names, ["site", "site-2"])
        m = self.st.post("you", ["claude/site-2"], "x", kind="ask")
        sid = next(s["id"] for s in self.st.open_seats("claude") if s["name"] == "site-2")
        self.assertEqual(self.screen("POST", "/api/name", {"agent": "claude", "id": sid, "name": "site"})[0], 409)
        self.assertEqual(self.screen("POST", "/api/name", {"agent": "claude", "id": sid, "name": "Shop"})[1]["name"], "shop")
        self.assertEqual([r["seq"] for r in b.wait(0)["requests"]], [m["seq"]])

    def test_a_closed_session_leaves_and_its_request_can_go_to_any(self):
        a = self.open("claude", "a")
        a.wait(0)
        m = self.st.post("you", ["claude/a"], "x", kind="ask")
        a.call("POST", "/api/leave")
        self.assertEqual(self.st.open_seats("claude"), [])
        self.assertEqual(self.screen("POST", f"/api/requests/{m['seq']}/any", {"agent": "claude"})[0], 200)
        self.assertEqual(len(self.claude.wait(0)["requests"]), 1)

    def test_a_hook_finds_its_own_session(self):
        self.open("claude", "one", "/p", "11").wait(0), self.open("claude", "two", "/p", "22").wait(0)
        self.assertEqual(self.st.seat_of("claude", "22", "/p"), "two")
        self.assertEqual(self.st.seat_of("claude", "33", "/p"), "")
        self.open("claude", "three", "/q").wait(0)
        self.assertEqual(self.st.seat_of("claude", "33", "/q"), "three")

    def test_a_log_from_the_first_draft_still_opens(self):
        import sqlite3
        f = Path(self.tmp.name) / "old.db"
        db = sqlite3.connect(f)
        db.executescript("""CREATE TABLE messages(seq INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, sender TEXT NOT NULL, targets TEXT NOT NULL,
          kind TEXT NOT NULL, project TEXT NOT NULL DEFAULT '', body TEXT NOT NULL, reply_to INTEGER, options TEXT NOT NULL DEFAULT '[]',
          door TEXT NOT NULL DEFAULT '', hops INTEGER NOT NULL DEFAULT 0, client_id TEXT, thread INTEGER);
          CREATE TABLE asks(seq INTEGER NOT NULL, agent TEXT NOT NULL, state TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
          attempts INTEGER NOT NULL DEFAULT 0, lease_until INTEGER, created INTEGER NOT NULL, seen INTEGER, claimed INTEGER, closed INTEGER, PRIMARY KEY(seq, agent));
          INSERT INTO messages(at,sender,targets,kind,body,thread) VALUES(1,'you','claude','ask','from before',1);
          INSERT INTO asks(seq,agent,state,created) VALUES(1,'claude','waiting',1);""")
        db.commit(), db.close()
        for _ in range(2):
            st = Store(f, ["claude", "grok"])
            self.assertEqual(st.messages()[0]["body"], "from before")
            st.close()
        st = Store(f, ["claude", "grok"])
        self.assertEqual(len(st.wait("claude", 0)), 1)
        st.close()


class Webhook(Base):
    overrides = {"webhooks": {"build": {"to": ["claude"], "ask": True, "project": "Site"}}}

    def test_post_becomes_a_request_once(self):
        good = {"Authorization": "Bearer " + self.cfg.key("hook-build")}
        self.assertEqual(self.http("POST", "/hook/build", {"text": "x"})[0].status, 401)
        self.assertEqual(self.http("POST", "/hook/nope", {"text": "x"}, **good)[0].status, 401)
        for _ in range(2):
            self.assertEqual(self.http("POST", "/hook/build", {"text": "build failed", "id": 7}, **good)[0].status, 200)
        self.assertEqual(len(self.st.asks("claude")), 1)


class Importing(Base):
    OLD = """# Shared log
### [2026-07-01 09:05 CT] Sam -> Claude, Grok (helper bot) [WEB-1]
First **note**
---
**[2026-12-01 21:27 CT] Helper Bot (Grok) -> Sam: Packet ready** see below
line two
**[2026-12-01 21:30 CT] Claude:** done
### [2026-12-01 21:31 CT] Mystery -> Sam
unknown sender
"""

    def test_old_log_comes_in_once_as_history(self):
        self.assertEqual(importer.run(self.st, self.OLD, ["Sam"]), (3, 1))
        self.assertEqual(importer.run(self.st, self.OLD, ["Sam"])[0], 0)
        a, b, c = self.st.messages()
        self.assertEqual((a["sender"], a["targets"], a["project"], a["body"]), ("you", ["claude", "grok"], "WEB-1", "First **note**"))
        self.assertEqual(time.gmtime(a["at"] / 1000)[2:5], (1, 14, 5))        # 09:05 CDT
        self.assertEqual(time.gmtime(c["at"] / 1000)[2:5], (2, 3, 30))        # 21:30 CST
        self.assertEqual((b["sender"], b["targets"]), ("grok", ["you"]))
        self.assertIn("Packet ready", b["body"])
        self.assertFalse(self.st.asks())


class Scale(Base):
    def test_a_long_history_stays_quick(self):
        with self.st._tx():
            self.st.db.executemany("INSERT INTO messages(at,sender,targets,kind,body) VALUES(1,'you','claude','message',?)",
                                   [("word " * 200 + str(i),) for i in range(20000)])
        t = time.perf_counter()
        self.assertEqual(len(self.screen("GET", "/api/bootstrap")[1]["messages"]), 200)
        first = time.perf_counter() - t
        t = time.perf_counter()
        self.assertTrue(self.screen("GET", "/api/messages?q=19999")[1]["messages"])
        find = time.perf_counter() - t
        print(f"\n  with 20,000 messages (20 MB): first load {first * 1000:.0f} ms, search {find * 1000:.0f} ms")
        self.assertLess(first, 0.5)


if __name__ == "__main__":
    unittest.main()
