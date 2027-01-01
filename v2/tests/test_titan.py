"""python -m unittest test_titan    The button that cleans up a message before it's sent."""
import time
import unittest

from test_hub import Base, live                          # noqa: E402
from lairiat.client import HubError                      # noqa: E402
from lairiat.titan import lost                         # noqa: E402


class Titan(Base):
    overrides = {"agents": {"claude": live("claude"), "gemini": live("agy"), "grok": live("grok")}}

    def ask(self, text, to=("claude",)):
        return self.screen("POST", "/api/titan", {"text": text, "to": list(to)})

    def test_it_comes_back_and_nothing_is_sent(self):
        before = len(self.st.messages())
        s, d = self.ask("fix the thing in v2/lairiat/live.py line 40", ("claude", "grok/website"))
        self.assertEqual((s, d), (200, {"text": "Please fix the thing in v2/lairiat/live.py line 40", "lost": [], "same": False}))
        self.assertEqual(len(self.st.messages()), before)
        p = (self.cfg.data / "titan-claude").read_text(encoding="utf-8")
        self.assertIn("so that Claude and Grok can act on it", p)
        self.assertEqual(self.ask("CLEAR enough")[1]["same"], True)

    def test_what_went_missing_shows(self):
        s, d = self.ask("DROP look at v2/app.js line 40, don't touch `setup()` or https://example.org/a, and tell @grok")
        self.assertEqual(s, 200, d)
        self.assertEqual(d["lost"], ["v2/app.js", "40", "`setup()`", "https://example.org/a", "@grok", "a “don’t”, “only” or “without”"])
        self.assertEqual(lost("Don’t stop at 5:30", "Keep going past 5:30, don't stop"), [])
        self.assertEqual(lost("see C:\\dev\\x and #12", "See C:\\dev\\x and #12."), [])

    def test_an_answer_in_place_of_a_message_is_refused(self):
        for text in ("LONG", "EMPTY"):
            s, d = self.ask(text)
            self.assertEqual(s, 502, d)
        self.assertEqual(self.ask("  ")[0], 400)
        self.assertEqual(self.ask("x" * 30_000)[0], 400)

    def test_only_the_person_and_only_with_an_agent_on(self):
        with self.assertRaises(HubError) as e:
            self.claude.call("POST", "/api/titan", body={"text": "hi"})
        self.assertEqual(e.exception.status, 403)
        for a in self.cfg.agents.values():
            a["live"]["enabled"] = False
        s, d = self.ask("hi there")
        self.assertEqual(s, 409)
        self.cfg.agents["grok"]["live"]["enabled"] = True
        self.assertEqual(self.ask("hi there")[1]["text"], "Please hi there")

    def test_each_message_gets_a_fresh_program_and_all_are_closed(self):
        t = self.hub.titan
        self.ask("one")
        end = time.monotonic() + 5
        while not t.warm and time.monotonic() < end:
            time.sleep(0.02)
        first = t.warm.p
        self.ask("two")
        self.assertIsNotNone(first.poll(), "used once")
        while not t.warm and time.monotonic() < end + 5:
            time.sleep(0.02)
        last = t.warm.p
        t.stop()
        last.wait(3)


del Base

if __name__ == "__main__":
    unittest.main()
