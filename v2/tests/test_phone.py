"""python -m unittest test_phone    The alert on the person's phone. A server on this computer stands in for ntfy's."""
import http.server
import json
import threading
import unittest

from test_work import WorkBase, until                  # noqa: E402  (it sets the path)
from lairiat import phone                               # noqa: E402
from lairiat.client import HubError                     # noqa: E402


class Ntfy(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.got.append((self.path, json.loads(body), dict(self.headers)))
        self.send_response(self.server.answer)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


class Phone(WorkBase):
    def setUp(self):
        super().setUp()
        self.ntfy = http.server.HTTPServer(("127.0.0.1", 0), Ntfy)
        self.ntfy.got, self.ntfy.answer = [], 200
        threading.Thread(target=self.ntfy.serve_forever, daemon=True).start()
        self.addCleanup(self.ntfy.server_close)
        self.addCleanup(self.ntfy.shutdown)
        self.cfg.values["ntfy"] = f"http://127.0.0.1:{self.ntfy.server_address[1]}"
        self.ph = self.hub.phone
        self.ph.stop()                                      # the tests turn the clock themselves

    def test_off_until_the_person_switches_it_on(self):
        self.st.post("claude", ["you"], "Which one?", kind="ask")
        self.assertFalse(any(self.ph.look(t) for t in (0, 100, 1000)))
        self.assertEqual(self.ph.status()["code"], "")
        for who in (self.claude, self.grok):
            with self.assertRaises(HubError) as e:
                who.call("POST", "/api/phone", body={"on": True})
            self.assertEqual(e.exception.status, 403)
            self.assertNotIn("phone", who.call("GET", "/api/bootstrap"))
        self.assertEqual(self.ntfy.got, [])

    def test_it_says_only_that_a_reply_is_needed(self):
        s, d = self.screen("POST", "/api/phone", {"on": True})
        self.assertRegex(d["code"], r"^([a-z2-9]{5}-){3}[a-z2-9]{5}$")
        self.st.post("claude", ["you"], "SECRET-QUESTION about SECRET-PROJECT?", kind="ask", project="General")
        self.assertFalse(self.ph.look(10))
        self.assertFalse(self.ph.look(29), "there is time to answer at the screen first")
        self.assertTrue(self.ph.look(31))
        path, body, headers = self.ntfy.got[0]
        self.assertEqual((path, body), ("/", {"topic": d["code"], "title": "Lairiat", "message": phone.WORDS}))
        self.assertNotIn("SECRET", json.dumps(headers))
        self.assertFalse(any(self.ph.look(t) for t in (60, 200, 2000)), "once for each thing")

    def test_not_for_what_was_answered_and_not_in_a_row(self):
        self.screen("POST", "/api/phone", {"on": True})
        m = self.st.post("claude", ["you"], "one?", kind="ask")
        self.ph.look(0)
        self.st.post("you", [], "yes", kind="result", reply_to=m["seq"])
        self.assertFalse(self.ph.look(30))
        self.st.post("claude", ["you"], "two?", kind="ask")
        self.ph.look(40)
        self.assertTrue(self.ph.look(61))
        self.st.post("grok", ["you"], "three?", kind="ask")
        self.assertFalse(any(self.ph.look(t) for t in (62, 100, 170)))
        self.assertTrue(self.ph.look(190))
        self.assertEqual(len(self.ntfy.got), 2)

    def test_a_command_and_an_approved_branch_count(self):
        self.screen("POST", "/api/phone", {"on": True})
        self.on("claude")
        self.give("claude", "go\nSTEP Bash echo hi", state="")
        c = self.shown("claude")
        self.assertEqual(self.ph.waiting(), {f"ok {c['id']}"})
        self.screen("POST", "/api/work/refuse", {"id": c["id"]})
        until(lambda: not self.desk.lines["claude"].ask)
        self.assertEqual(self.ph.waiting(), set())
        self.desk._save("claude", reviews={"head": "abc", "by": {"grok": "approve", "gemini": "approve"}})
        self.assertEqual(self.ph.waiting(), {"push claude abc"})
        self.desk._save("claude", pushed="abc")
        self.assertEqual(self.ph.waiting(), set())

    def test_a_failure_shows_and_is_tried_again(self):
        self.screen("POST", "/api/phone", {"on": True})
        self.ntfy.answer = 429
        s, d = self.screen("POST", "/api/phone", {"test": True})
        self.assertIn("too many", d["last"]["why"])
        self.st.post("claude", ["you"], "one?", kind="ask")
        self.ph.look(0)
        self.assertFalse(self.ph.look(21))
        self.ntfy.answer = 200
        self.assertFalse(self.ph.look(30))
        self.assertTrue(self.ph.look(82))
        old = self.ph.status()["code"]
        s, d = self.screen("POST", "/api/phone", {"fresh": True})
        self.assertNotEqual(d["code"], old)
        self.assertTrue(d["on"])
        self.ntfy.shutdown()
        self.ntfy.server_close()
        s, d = self.screen("POST", "/api/phone", {"test": True})
        self.assertIn("can't be reached", d["last"]["why"])


del WorkBase                                            # so that its tests don't run a second time here

if __name__ == "__main__":
    unittest.main()
