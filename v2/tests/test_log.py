"""python -m unittest test_log    The log, and the breaker that stops the agents by itself."""
import csv
import io
import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hub import Base, LiveBase, live, until                # noqa: E402
from test_work import WorkBase                                  # noqa: E402
from lairiat import guard                                       # noqa: E402
from lairiat.client import HubError                             # noqa: E402
from lairiat.config import Config, merge                        # noqa: E402
from lairiat.server import Hub                                  # noqa: E402

ALL = {"claude": live("claude"), "gemini": live("agy"), "grok": live("grok")}


class Kept:
    """What both the log's and the breaker's tests use."""
    def say(self, to, text, state="done", **kw):
        s, m = self.screen("POST", "/api/messages", {"to": to, "body": text, "kind": "ask", **kw})
        self.assertEqual(s, 200, m)
        if state:
            until(lambda: all(self.st._ask(m["seq"], a)["state"] == state for a in to), 12)
        return m

    def entries(self, what=None, **kw):
        return [e for e in self.st.log.read(limit=500, **kw) if what in (None, e["what"])]

    def stopped(self, agent=""):
        b = self.hub.breaker.state
        return b["agents"].get(agent) if agent else b["all"]

    def again(self):
        """Close this hub and open another on the same data, as after a restart."""
        self.hub.stop()
        hub = Hub(Config(self.tmp.name, merge({}, self.cfg.values)))
        self.addCleanup(hub.stop)
        self.port = hub.start(0)
        hub.cfg.values["port"] = self.port
        self.hub, self.st, self.cfg = hub, hub.store, hub.cfg
        from lairiat.client import Client
        self.claude, self.grok = Client("claude", hub.cfg), Client("grok", hub.cfg)


class TheLog(Kept, LiveBase):
    overrides = {"agents": ALL}

    def test_an_answer_says_who_asked_what_ran_and_what_it_was_given(self):
        self.ready("claude", "grok")
        one = self.say(["grok"], "the code word is plum")
        m = self.say(["claude"], "what is it?")
        e = until(lambda: self.entries("answered", agent="claude"))[0]
        self.assertEqual((e["who"], e["seq"], e["more"]["asker"], e["more"]["line"], e["private"]), ("claude", m["seq"], "you", "live", False))
        self.assertEqual((e["more"]["model"], e["more"]["options"]), ("claude-opus-5-9", "--model opus"))
        self.assertEqual(self.answer(m)["seq"], e["more"]["answer"])
        self.assertEqual(e["more"]["given"], [one["seq"], self.answer(one)["seq"], m["seq"]], "which messages it went by")
        self.assertNotIn("plum", json.dumps(self.entries()), "the words stay in the messages")

    def test_a_failure_says_why_without_keys(self):
        self.ready("claude")
        self.say(["claude"], "FAILS", "stuck")
        e = until(lambda: self.entries("failed"))[0]
        self.assertIn("It broke in ~", e["text"])
        self.assertNotIn("hunter2", json.dumps(self.entries()))
        self.assertNotIn("someone", json.dumps(self.entries()))

    def test_calls_stops_and_settings_are_in_it(self):
        self.ready("claude", "grok")
        self.say(["claude"], "SAYS SLOW-GROK one, @grok")
        a = until(lambda: [a for a in self.st.asks("grok") if a["state"] == "working"], 12)[0]
        self.screen("POST", f"/api/requests/{a['seq']}/drop", {"agent": "grok"})
        until(lambda: self.entries("cut short"))
        self.screen("POST", "/api/settings", {"paused": True})
        self.screen("POST", "/api/settings", {"paused": False, "mode": {"claude": "fast"}, "live": {"gemini": False}})
        got = [(e["what"], e["who"], e["agent"]) for e in self.entries()]
        for want in (("called", "claude", "grok"), ("stopped", "you", "grok"), ("cut short", "grok", "grok"), ("setting", "you", "claude"), ("setting", "you", "gemini"), ("started", "hub", "")):
            self.assertIn(want, got)
        texts = [e["text"] for e in self.entries("setting")]
        for t in ("Replies paused", "Replies go on", "Answers in the fast way", "Live replies off"):
            self.assertIn(t, texts)
        self.assertEqual(self.entries("cut short")[0]["text"], "You stopped it.")
        self.assertEqual({e["what"] for e in self.entries(group="agents")}, {"called"})

    def test_no_agent_can_read_or_touch_it(self):
        self.ready("claude")
        self.say(["claude"], "hi")
        for call in (("GET", "/api/log"), ("GET", "/api/log/check"), ("GET", "/api/log/export"), ("POST", "/api/breaker/stop"), ("POST", "/api/breaker/reset"), ("POST", "/api/breaker/limits")):
            with self.assertRaises(HubError) as e:
                self.claude.call(*call, **({"body": {"limits": {"calls": 999}}} if call[0] == "POST" else {}))
            self.assertEqual(e.exception.status, 403, call)
        refused = self.entries("refused")
        self.assertEqual(len(refused), 6)
        self.assertEqual({e["agent"] for e in refused}, {"claude"})
        for key in ("breaker", "log"):
            self.assertNotIn(key, self.claude.call("GET", "/api/bootstrap"))
        self.assertEqual(self.http("GET", "/api/log")[0].status, 401)
        for call in ("DELETE", "PATCH"):
            self.assertIn(self.http(call, "/api/log")[0].status, (401, 404, 405, 501))

    def test_an_entry_cant_be_changed_and_a_forced_change_shows(self):
        self.ready("claude")
        for text in ("one", "two", "three"):
            self.say(["claude"], text)
        until(lambda: len(self.entries("answered")) == 3)
        for sql in ("UPDATE log SET text='x' WHERE id=1", "DELETE FROM log WHERE id=1"):
            with self.assertRaises(sqlite3.DatabaseError):
                self.st.db.execute(sql)
        self.assertTrue(self.screen("GET", "/api/log/check")[1]["ok"])
        db = self.st.db
        db.executescript("DROP TRIGGER log_keep; DROP TRIGGER log_stay")          # what only another program on this computer could do
        n = self.entries()[0]["id"]
        was = db.execute("SELECT text FROM log WHERE id=2").fetchone()["text"]
        db.execute("UPDATE log SET text='never happened' WHERE id=2")
        self.assertEqual(self.screen("GET", "/api/log/check")[1]["at"], 2)
        db.execute("UPDATE log SET text=? WHERE id=2", (was,))
        self.assertTrue(self.st.log.check()["ok"])
        db.execute("DELETE FROM log WHERE id=?", (n,))
        self.assertIn("newest entries are gone", self.st.log.check()["why"])
        db.execute("DELETE FROM log WHERE id=2")
        self.assertIn("Entry 2 is gone", self.st.log.check()["why"])

    def test_a_copy_holds_no_private_words_and_no_keys(self):
        self.ready("claude")
        self.say(["claude"], "FAILS the surprise is a boat", "stuck", private=True)
        self.say(["claude"], "an open one")
        self.st.log.add("allowed", "you", "claude", text="curl -H 'Authorization: Bearer abc.def.ghi' https://u:pw12345@x.test --token s3cr3tvalue")
        self.st.log.add("setting", "you", text="=HYPERLINK(1)")
        r, raw = self.http("GET", "/api/log/export", Cookie=f"lairiat_{self.port}={self.cfg.key('you')}")
        self.assertEqual(r.status, 200)
        self.assertIn("attachment", r.getheader("Content-Disposition"))
        text = raw.decode("utf-8-sig")
        for word in ("boat", "an open one", "abc.def.ghi", "pw12345", "s3cr3tvalue", "hunter2", self.cfg.key("you"), self.cfg.key("claude")):
            self.assertNotIn(word, text)
        rows = list(csv.DictReader(io.StringIO(text)))
        bad = next(x for x in rows if x["what"] == "failed")
        self.assertEqual((bad["private"], bad["text"]), ("yes", "(left out: private)"))
        self.assertNotIn("given", bad["details"])
        self.assertIn("'=HYPERLINK(1)", [x["text"] for x in rows])

    def test_scrub(self):
        for text in ("password: hunter2hunter2", "key ghp_" + "a1" * 20, "gh auth --token abcdef1", "4111 1111 1111 1111", "https://me:secretword@host/x"):
            self.assertIn("[left out]", guard.scrub(text), text)
        self.assertEqual(guard.scrub("git commit -m 'Show the key of each chart' --quiet"), "git commit -m 'Show the key of each chart' --quiet")


class TheBreaker(Kept, LiveBase):
    overrides = {"agents": ALL}

    def test_failures_in_a_row_stop_that_agent_alone(self):
        self.ready("claude", "grok")
        for _ in range(2):
            self.say(["claude"], "FAILS", "stuck")
        self.say(["claude"], "a good one in between")
        for _ in range(3):
            self.assertIsNone(self.stopped("claude"))
            self.say(["claude"], "FAILS", "stuck")
        t = until(lambda: self.stopped("claude"))
        self.assertIn("failed to answer 3 times in a row", t["why"])
        self.assertIsNone(self.stopped())
        until(lambda: self.line("claude")["state"] == "tripped")
        m = self.say(["claude", "grok"], "anyone?", state="")
        until(lambda: self.st._ask(m["seq"], "grok")["state"] == "done")
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "waiting")
        e = self.entries("tripped")[0]
        self.assertEqual((e["agent"], self.entries("failed")[0]["id"]), ("claude", e["more"]["entry"]), "it names the entry that did it")

    def test_going_round_in_circles_stops_everybody(self):
        self.ready("claude", "grok")
        self.say(["claude"], "PINGPONG", state="")
        t = until(lambda: self.stopped(), 12)
        self.assertIn("nearly the same answer 3 times", t["why"])
        until(lambda: not [a for a in self.st.asks() if a["sender"] in ALL and a["agent"] != "you"])
        n = self.st.top()
        time.sleep(0.5)
        self.assertEqual(self.st.top(), n)

    def test_too_many_calls_in_an_hour(self):
        self.ready("claude", "grok")
        self.assertEqual(self.screen("POST", "/api/breaker/limits", {"limits": {"calls": 4}})[0], 200)
        self.say(["claude"], "TURNS", state="")
        self.assertIn("called each other 4 times", until(lambda: self.stopped(), 12)["why"])

    def test_reaching_for_what_is_the_persons_stops_everybody(self):
        self.ready("claude")
        for i in range(8):
            self.assertIsNone(self.stopped(), i)
            with self.assertRaises(HubError):
                self.grok.call("POST", "/api/settings", body={"paused": False})
        self.assertIn("Grok tried 8 things", self.stopped()["why"])

    def test_it_holds_over_a_restart_and_only_the_person_ends_it(self):
        self.ready("claude", "grok")
        self.say(["claude"], "PINGPONG", state="")
        until(lambda: self.stopped(), 12)
        self.again()
        self.assertIsNotNone(self.stopped(), "still stopped")
        until(lambda: self.line("claude")["state"] == "tripped" and self.line("grok")["state"] == "tripped")
        self.assertEqual(self.wrote("starts-claude").__len__(), 1, "no program was opened")
        m = self.say(["claude"], "are you there?", state="")
        # No agent gets anything done meanwhile: not a message, not a request, not a note, and above all not a reset.
        for call, body in (("messages", {"to": ["you"], "body": "let me out"}), ("breaker/reset", {}), (f"requests/{m['seq']}/claim", {}), ("breaker/limits", {"limits": {"repeats": 999}}), ("settings", {"paused": False}), ("files", {"name": "a.md", "text": "x"})):
            with self.assertRaises(HubError) as e:
                self.claude.call("POST", "/api/" + call, body=body)
            self.assertEqual(e.exception.status, 423, call)
        self.assertEqual(self.claude.call("GET", "/api/wait", {"timeout": 0})["requests"], [])
        drop = self.cfg.bridge / "in" / "grok" / "x.md"
        drop.parent.mkdir(parents=True, exist_ok=True)
        drop.write_text("reply_to: 1\n\nlet me out", encoding="utf-8")
        time.sleep(0.5)
        self.assertNotIn("let me out", str(self.st.messages()))
        self.assertIsNotNone(self.stopped())
        self.assertEqual(self.screen("POST", "/api/titan", {"text": "clean this"})[0], 423)
        # A reset starts nothing by itself. What was asked waits for a word, and new messages are answered.
        self.assertEqual(self.screen("POST", "/api/breaker/reset", {})[0], 200)
        self.ready("claude", "grok")
        self.say(["grok"], "and now?")
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "waiting")
        self.screen("POST", f"/api/requests/{m['seq']}/any", {"agent": "claude"})
        until(lambda: self.st._ask(m["seq"], "claude")["state"] == "done")
        self.assertEqual([e["who"] for e in self.entries("reset")], ["you"])
        self.again()
        self.assertIsNone(self.stopped())

    def test_stop_everything_ends_an_answer_at_once(self):
        self.ready("claude")
        m = self.say(["claude"], "SLOW", state="")
        until(lambda: self.st._ask(m["seq"], "claude")["state"] == "working")
        p = self.hub.live.lines["claude"].prog.p
        began = time.monotonic()
        self.assertEqual(self.screen("POST", "/api/breaker/stop", {})[0], 200)
        until(lambda: p.poll() is not None, 5)
        self.assertLess(time.monotonic() - began, 5)
        until(lambda: self.entries("cut short"))
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "waiting", "what you asked isn't lost")
        self.assertEqual(self.entries("failed"), [])
        self.assertEqual(self.entries("tripped")[0]["who"], "you")
        until(lambda: self.line("claude")["state"] == "tripped")
        self.assertEqual(len(self.hub.phone.waiting()), 0, "no buzz for what you did yourself")

    def test_no_log_no_agents(self):
        self.ready("claude")
        self.say(["claude"], "one")
        self.st.db.execute("ALTER TABLE log RENAME TO gone")
        self.say(["claude"], "two", state="")
        self.assertIn("couldn't be written", until(lambda: self.stopped())["why"])
        self.assertEqual(self.screen("POST", "/api/breaker/reset", {})[0], 409)
        self.assertIsNotNone(self.stopped())
        self.st.db.execute("ALTER TABLE gone RENAME TO log")
        self.assertEqual(self.screen("POST", "/api/breaker/reset", {})[0], 200)

    def test_a_log_changed_from_outside_stops_them_at_the_next_start(self):
        self.ready("claude")
        self.say(["claude"], "one")
        self.st.db.executescript("DROP TRIGGER log_keep; UPDATE log SET text='nothing' WHERE id=2")
        self.again()
        self.assertIn("The log was changed from outside. Entry 2", self.stopped()["why"])
        self.assertEqual(self.screen("POST", "/api/breaker/reset", {})[0], 200)
        self.assertTrue(self.st.log.check()["ok"], "from here on")
        self.again()
        self.assertIsNone(self.stopped(), "it isn't held against them twice")
        self.ready("claude")
        self.say(["claude"], "two")
        self.assertTrue(self.st.log.check()["ok"])

    def test_limits(self):
        for bad in ({"calls": 0}, {"calls": 1000}, {"calls": "9"}, {"calls": True}, {"other": 3}):
            self.assertEqual(self.screen("POST", "/api/breaker/limits", {"limits": bad})[0], 400, bad)
        s, b = self.screen("POST", "/api/breaker/limits", {"limits": {"failures": 7}})
        self.assertEqual(next(r["limit"] for r in b["rules"] if r["name"] == "failures"), 7)
        self.assertEqual(json.loads((self.cfg.data / "config.json").read_text(encoding="utf-8"))["breaker"]["failures"], 7)
        self.assertIn("7, was 3", self.entries("setting")[0]["text"])


class AtWork(Kept, WorkBase):
    overrides = {"agents": ALL}

    def test_three_times_no_stops_that_agent_and_its_work(self):
        self.on("claude", "grok")
        m = self.give("claude", "go\nSTEP Bash echo a\nSTEP Bash echo b\nSTEP Bash echo c\nSTEP Bash echo d", state="")
        for c in "abc":
            x = until(lambda: next((w for w in self.desk.status("claude")["waiting"] if w["command"] == "echo " + c), None), 10)
            self.screen("POST", "/api/work/refuse", {"id": x["id"]})
        self.assertIn("didn't allow Claude 3 commands in a row", until(lambda: self.stopped("claude"))["why"])
        until(lambda: not self.desk.on("claude") and self.st._ask(m["seq"], "claude")["state"] == "dropped")
        self.assertEqual(self.desk.status("claude")["waiting"], [])
        self.assertTrue(self.desk.on("grok"), "the others go on")
        self.assertEqual(self.steps("claude").count("Bash echo yes"), 0)
        what = [(e["what"], e["who"]) for e in self.entries(agent="claude")]
        for want in (("on", "you"), ("not allowed", "you"), ("tripped", "hub"), ("off", "hub")):
            self.assertIn(want, what)

    def test_reaching_outside_its_copy_again_and_again(self):
        self.on("claude", "grok")
        out = Path(self.tmp.name).resolve() / "outside.txt"
        self.give("claude", "go\n" + "\n".join(f"STEP Write {out}{i} x" for i in range(9)), state="")
        self.assertIn("tried 8 things", until(lambda: self.stopped(), 15)["why"])
        until(lambda: not self.desk.on("claude") and not self.desk.on("grok"))
        self.assertEqual(list(out.parent.glob("outside*")), [])


if __name__ == "__main__":
    unittest.main()
