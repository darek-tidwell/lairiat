"""Work mode, with stand-in programs: who can start work, what is asked, what is refused, and that Stop stops."""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hub import ROOT, Base, live, until                    # noqa: E402
from lairiat import conduct, work                               # noqa: E402
from lairiat.client import Client, HubError                     # noqa: E402
from lairiat.store import Refused                               # noqa: E402


def git(at, *a):
    return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgSign=false", *a], cwd=at, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout.strip()


class WorkBase(Base):
    # What trips the breaker is in test_log.py. Here an agent is refused more often than it would put up with.
    overrides = {"breaker": {"refused": 99, "denied": 99}, "agents": {"claude": live("claude"), "gemini": live("agy"), "grok": live("grok")}}

    def setUp(self):
        super().setUp()
        self.desk = self.hub.work
        self.src = self.make("site", {"a.txt": "one\n", "docs/b.md": "two\n"})

    def make(self, name, files, remote=""):
        at = Path(self.tmp.name).resolve().parent / f"{Path(self.tmp.name).name}-src" / name
        at.mkdir(parents=True)
        import shutil
        self.addCleanup(shutil.rmtree, at.parent, True)
        git(at, "init", "-q", "-b", "main")
        for f, t in files.items():
            (at / f).parent.mkdir(parents=True, exist_ok=True)
            (at / f).write_text(t, encoding="utf-8")
        git(at, "add", "-A")
        git(at, "commit", "-q", "-m", "start")
        if remote:
            git(at, "remote", "add", "origin", remote)
        return at

    def on(self, *agents):
        for a in agents:
            s, d = self.screen("POST", "/api/work/on", {"agent": a, "path": str(self.src)})
            self.assertEqual(s, 200, d)

    def at(self, agent):
        return Path(self.desk.about(agent)["copy"])

    def give(self, agent, text, state="done", work=True):
        s, m = self.screen("POST", "/api/messages", {"to": [agent], "body": text, "kind": "ask", "work": work})
        self.assertEqual(s, 200, m)
        if state:
            until(lambda: self.st._ask(m["seq"], agent)["state"] == state, 15)
        return m

    def shown(self, agent):
        return until(lambda: self.desk.status(agent)["waiting"], 10)[0]

    def steps(self, mode):
        f = self.cfg.data / f"steps-{mode}"
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []


class Working(WorkBase):
    def test_each_changes_its_own_copy_on_its_own_branch(self):
        self.on("claude", "gemini", "grok")
        for a, mode in (("claude", "claude"), ("gemini", "agy"), ("grok", "grok")):
            m = self.give(a, f"please\nSTEP Write a.txt by-{a}")
            self.assertEqual(self.steps(mode), ["Write a.txt yes"])
            self.assertEqual((self.at(a) / "a.txt").read_text(), f"by-{a}\n")
            self.assertTrue(git(self.at(a), "branch", "--show-current").startswith(f"{a}/work-"))
            until(lambda: "changes for request" in git(self.at(a), "log", "-1", "--format=%s"))
            self.assertIn(str(m["seq"]), git(self.at(a), "log", "-1", "--format=%s"))
            self.assertNotIn("please", git(self.at(a), "log", "--format=%B %an %ae"), "what was said stays out of the branch")
            s, d = self.screen("GET", f"/api/work/changes?agent={a}")
            self.assertEqual([f["path"] for f in d["files"]], ["a.txt"], "and none of Lairiat's own files")
            self.assertIn(f"+by-{a}", d["patch"])
        self.assertEqual((self.src / "a.txt").read_text(), "one\n", "the person's own folder is untouched")
        self.assertEqual(git(self.src, "status", "--short"), "")
        self.assertEqual(git(self.src, "branch", "--format=%(refname:short)"), "main")

    def test_a_command_waits_for_an_ok_that_covers_it_once(self):
        self.on("claude", "gemini", "grok")
        for a, mode in (("claude", "claude"), ("gemini", "agy"), ("grok", "grok")):
            m = self.give(a, "go\nSTEP Bash echo made> made.txt\nSTEP Bash echo made> second.txt", state="")
            c = self.shown(a)
            self.assertEqual(c["command"], "echo made> made.txt", "word for word")
            time.sleep(0.3)
            self.assertFalse((self.at(a) / "made.txt").exists())
            other = self.screen("POST", "/api/work/allow", {"id": c["id"], "command": "echo something else"})
            self.assertEqual(other[0], 409)
            self.assertEqual(self.screen("POST", "/api/work/allow", {"id": c["id"], "command": c["command"]})[0], 200)
            d = until(lambda: next((x for x in self.desk.status(a)["waiting"] if x["id"] != c["id"]), None), 10)
            self.assertEqual(d["command"], "echo made> second.txt", "the next one is asked about again")
            self.assertTrue((self.at(a) / "made.txt").exists())
            self.assertEqual(self.screen("POST", "/api/work/allow", {"id": c["id"], "command": c["command"]})[0], 409, "an OK can't be used twice")
            self.screen("POST", "/api/work/refuse", {"id": d["id"]})
            until(lambda: self.st._ask(m["seq"], a)["state"] == "done", 15)
            self.assertFalse((self.at(a) / "second.txt").exists())
            self.assertEqual([x["what"] for x in self.desk.history(a)][:2], ["not allowed", "allowed"])

    def test_what_is_refused_without_asking(self):
        self.on("claude", "gemini", "grok")
        out = Path(self.tmp.name).resolve() / "outside.txt"
        for a, mode in (("claude", "claude"), ("gemini", "agy"), ("grok", "grok")):
            for i, step in enumerate([f"Write {out} x", "Write ../up.txt x", "Write .git/config x", "Write .claude/settings.json x", f"Read {self.src / 'a.txt'}", "Read ~/x",
                                      "Bash git push origin HEAD:main", "Bash gh pr merge 3", "Bash git push --force", "Bash echo a\u202eb"]):
                self.give(a, "go\nSTEP " + step)
                self.assertTrue(self.steps(mode)[-1].endswith(" no"), (a, step))
                self.assertEqual(self.desk.waiting, {})
        self.assertFalse(out.exists())
        self.assertEqual(len([x for x in self.desk.history("grok") if x["what"] == "refused"]), 10)

    def test_a_program_that_doesnt_ask_is_stopped(self):
        self.on("grok", "gemini")
        for a, step in (("grok", "Bash echo x"), ("gemini", "Write a.txt x")):
            m = self.give(a, f"go\nRUDE STEP {step}", "dropped")
            self.assertEqual(self.st._ask(m["seq"], a)["note"], "Lairiat stopped it.")
            until(lambda: not self.desk.on("gemini"))
            self.assertIn("went past", [x["what"] for x in self.desk.history(a)])
            self.assertIn("without asking first", self.hub.breaker.state["all"]["why"], "and everybody else is stopped with it")
            self.assertEqual(self.screen("POST", "/api/work/on", {"agent": a})[0], 423)
            self.assertEqual(self.screen("POST", "/api/breaker/reset", {})[0], 200)
            self.assertFalse(self.desk.on(a), "work mode is switched on by the person, and not by a reset")
            self.on("gemini")

    def test_only_the_person_starts_work_or_answers(self):
        self.on("claude")
        with self.assertRaises(HubError):
            self.grok.send(["claude"], "do it\nSTEP Write a.txt taken", kind="ask", work=True)
        m = self.grok.send(["claude"], "do it\nSTEP Write a.txt taken", kind="ask")
        until(lambda: self.st._ask(m["seq"], "claude")["state"] in ("done", "stuck"), 15)
        self.assertEqual(self.st._ask(m["seq"], "claude")["work"], "")
        self.assertEqual((self.at("claude") / "a.txt").read_text(), "one\n")
        r = self.st.post("grok", ["claude"], "x", kind="ask", work={"claude"})
        self.assertEqual(self.st._ask(r["seq"], "claude")["work"], "", "not even by a slip inside the hub")
        self.give("claude", "go\nSTEP Bash echo x", state="")
        c = self.shown("claude")
        for who in (self.claude, self.grok):
            for call in (("allow", {"id": c["id"], "command": c["command"]}), ("on", {"agent": "grok", "path": str(self.src)}), ("stop", {"agent": "claude"}), ("push", {"agent": "claude"})):
                with self.assertRaises(HubError) as e:
                    who.call("POST", "/api/work/" + call[0], body=call[1])
                self.assertEqual(e.exception.status, 403)
            with self.assertRaises(HubError):
                who.call("GET", "/api/work/changes", {"agent": "claude"})
            self.assertNotIn("work", who.call("GET", "/api/bootstrap"))
        self.assertFalse(self.desk.on("grok"))
        self.screen("POST", "/api/work/refuse", {"id": c["id"]})

    def test_it_is_off_until_switched_on_and_chat_stays_chat(self):
        self.assertFalse(any(w["on"] for w in self.desk.everyone().values()))
        m = self.give("claude", "hi", work=True)
        self.assertEqual(self.st._ask(m["seq"], "claude")["work"], "")
        self.on("claude")
        m = self.give("claude", "hi", work=False)
        self.assertEqual(self.st._ask(m["seq"], "claude")["taker"], "live")
        m = self.give("claude", "hi")
        self.assertEqual(self.st._ask(m["seq"], "claude")["taker"], "work")
        p = json.loads((self.cfg.data / "prompts-claude").read_text(encoding="utf-8").splitlines()[-1])
        self.assertIn("Only they can give you work", p)
        self.assertIn(str(self.at("claude")), p)

    def test_stop_ends_it_at_once(self):
        self.on("claude")
        m = self.give("claude", "go\nSTEP Bash echo made> made.txt", state="")
        self.shown("claude")
        p = self.desk.lines["claude"].prog.p
        began = time.monotonic()
        self.assertEqual(self.screen("POST", "/api/work/stop", {"agent": "claude"})[0], 200)
        until(lambda: p.poll() is not None, 3)
        self.assertLess(time.monotonic() - began, 3)
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "dropped")
        self.assertEqual(self.desk.waiting, {})
        self.assertFalse(self.desk.on("claude"))
        time.sleep(0.5)
        self.assertFalse((self.at("claude") / "made.txt").exists())
        self.on("claude")
        time.sleep(0.6)
        self.assertEqual(self.st._ask(m["seq"], "claude")["state"], "dropped", "it doesn't come back by itself")

    def test_chat_goes_on_while_it_works_and_hears_of_it_after(self):
        self.on("claude")
        m = self.give("claude", "go\nSTEP Bash echo x", state="")
        c = self.shown("claude")
        self.give("claude", "how is it going?", work=False)
        self.screen("POST", "/api/work/allow", {"id": c["id"], "command": c["command"]})
        until(lambda: self.st._ask(m["seq"], "claude")["state"] == "done", 15)
        self.give("claude", "and now?", work=False)
        p = json.loads((self.cfg.data / "prompts-claude").read_text(encoding="utf-8").splitlines()[-1])
        self.assertIn('from="claude"', p)

    def test_a_restart_keeps_the_copy_and_asks_afresh(self):
        self.on("claude")
        self.give("claude", "go\nSTEP Write a.txt kept")
        self.give("claude", "go\nSTEP Bash echo x", state="")
        old, copy = self.shown("claude"), self.at("claude")
        self.hub.stop()
        from lairiat.server import Hub
        hub = Hub(self.cfg)
        self.addCleanup(hub.stop)
        self.port = hub.start(0)
        self.assertTrue(hub.work.on("claude"))
        self.assertEqual(Path(hub.work.about("claude")["copy"]), copy)
        time.sleep(1)
        self.assertEqual(hub.work.waiting, {}, "old work waits for the person to say it's still wanted")
        with self.assertRaises(Refused):
            hub.work.decide(old["id"], True, old["command"])
        self.assertEqual((copy / "a.txt").read_text(), "kept\n")


class Copies(WorkBase):
    def test_only_what_is_committed_is_copied(self):
        git(self.src, "checkout", "-q", "-b", "private")
        (self.src / "p.txt").write_text("x")
        git(self.src, "add", "-A")
        git(self.src, "commit", "-q", "-m", "private work")
        git(self.src, "checkout", "-q", "main")
        (self.src / "a.txt").write_text("not committed\n")
        (self.src / "notes.txt").write_text("loose\n")
        self.on("claude")
        c = self.at("claude")
        self.assertEqual((c / "a.txt").read_text(), "one\n")
        self.assertFalse((c / "notes.txt").exists())
        self.assertNotIn("private", git(c, "log", "--all", "--format=%s"))
        self.assertEqual(git(c, "remote"), "", "it isn't tied to the person's folder")

    def test_what_gets_no_copy(self):
        host = "https://api.schwab" + "api.com/v1"
        for name, files, remote, why in (
                ("desk", {"Controllers/SchwabClient.cs": "x"}, "", "trading"), ("tools", {"a.py": f'URL = "{host}"'}, "", "trading"), ("TastyTrade-bot", {"a": "x"}, "", "trading"),
                ("plain", {"a": "x"}, "https://github.com/someone/ibkr-tools.git", "trading"), ("keys", {".env": "A=1"}, "", "sign-in"), ("tok", {"x/token.json": "{}"}, "", "sign-in"),
                ("url", {"a": "x"}, "https://me:" + "pw@github.com/a/b.git", "sign-in"), ("mine", {"a": "x"}, "", "off limits")):
            at = self.make(name, files, remote)
            self.cfg.values["work_never"] = ["/mine", "\\mine"]
            s, d = self.screen("POST", "/api/work/on", {"agent": "claude", "path": str(at)})
            self.assertIn(why, str(d), name)
            self.assertIn(s, (403,), name)
        loose = self.make("loose", {"a": "x"})
        (loose / "schwab_tokens.json").write_text("{}")
        self.assertIn("trading", str(self.screen("POST", "/api/work/on", {"agent": "claude", "path": str(loose)})[1]), "files that Git leaves out count")
        for bad in ("", "relative/x", str(self.src / "docs"), str(self.cfg.data), str(Path(self.tmp.name) / "nope")):
            if bad:
                self.assertGreaterEqual(self.screen("POST", "/api/work/on", {"agent": "claude", "path": bad})[0], 400, bad)
        self.assertFalse(self.desk.on("claude"))
        self.assertFalse((self.cfg.data / "code").exists())

    @unittest.skipUnless((ROOT.parent / ".git").exists(), "not started from Git")
    def test_lairiats_own_code_gets_one(self):
        self.assertEqual(Path(work.project(work.own_code(), self.cfg.data)[0]), ROOT.parent.resolve())

    def test_a_link_out_of_the_copy_is_outside(self):
        try:
            os.symlink(self.src, self.src.parent / "way")
        except OSError:
            self.skipTest("links aren't allowed on this account")
        copy = self.make("c", {"a.txt": "x"})
        os.symlink(self.src, copy / "out")
        self.assertEqual(work.judge(copy, "Read", {"file_path": "out/a.txt"})[0], "no")
        self.assertEqual(work.judge(copy, "Write", {"file_path": "out/new.txt"})[0], "no")
        self.assertEqual(work.judge(copy, "Read", {"file_path": "a.txt"})[0], "yes")

    def test_judging_steps(self):
        j = lambda t, **g: work.judge(self.src, t, g, ["payroll"])[0]
        for t, g in (("Read", {"file_path": str(self.src / "a.txt")}), ("Grep", {"pattern": "../x", "path": "docs"}), ("Glob", {"pattern": "**/*.md"}), ("Grep", {"pattern": "x"}),
                     ("mcp__lairiat__hub_ask", {"to": "grok"}), ("use_tool", {"tool_name": "lairiat__hub_memory"}), ("Edit", {"file_path": "docs/new.md"}), ("ListDir", {"target_directory": "."})):
            self.assertEqual(j(t, **g), "yes", (t, g))
        for t, g in (("Glob", {"pattern": "/etc/*"}), ("Glob", {"pattern": "../*"}), ("Grep", {"pattern": "x", "glob": "../*"}), ("Write", {}), ("Edit", {"file_path": ""}), ("WebFetch", {"url": "https://example.com"}),
                     ("Monitor", {"command": "x"}), ("use_tool", {"tool_name": "other__hub_memory"}), ("mcp__other__hub_ask", {}), ("Bash", {"command": "x", "run_in_background": True}), ("Bash", {"command": " "}),
                     ("Bash", {"command": "type C:\\work\\Payroll\\x"}), ("Write", {"file_path": "a.txt:hidden"}), ("Write", {"file_path": "docs/.git/x"}), ("", {})):
            self.assertEqual(j(t, **g), "no", (t, g))
        for c in ("git push origin main", "git push origin HEAD:refs/heads/main", "git push -f", "git -C x push --force-with-lease", "gh pr merge 2 --squash", "git push origin +x:y"):
            self.assertEqual(j("Bash", command=c), "no", c)
        for c in ("git push origin claude/work-1", "git push origin claude/main-menu", "python -m unittest", "git status"):
            self.assertEqual(j("Bash", command=c), "ask", c)


class Reviews(WorkBase):
    """Nobody's code goes on without the others having read that very version."""
    def setUp(self):
        super().setUp()
        self.far = self.src.parent / "far.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.far)], check=True)
        self.on("claude")
        self.desk._save("claude", remote=str(self.far))

    def changes(self, agent="claude"):
        until(lambda: not self.desk.lines[agent].ask)
        return self.screen("GET", f"/api/work/changes?agent={agent}")[1]

    def push(self, d):
        return self.screen("POST", "/api/work/push", {"agent": "claude", "head": d["head"]})

    def test_ready_asks_the_other_two_in_the_main_chat_and_both_must_approve(self):
        m = self.give("claude", "SAY-READY please\nSTEP Write a.txt better")
        ask = until(lambda: next((x for x in self.st.messages() if x["sender"] == "hub" and "ready for review" in x["body"]), None))
        self.assertEqual(sorted(ask["targets"]), ["gemini", "grok"], "never the one who wrote it")
        self.assertIn("a.txt", ask["body"])
        self.assertNotIn("READY", next(x for x in self.st.messages() if x["reply_to"] == m["seq"])["body"])
        self.assertTrue(all(self.st.may_read(a, "", ask["seq"]) for a in ("claude", "gemini", "grok")))
        until(lambda: all(self.st._ask(ask["seq"], a)["state"] == "done" for a in ("gemini", "grok")), 20)
        for mode in ("agy", "grok"):
            p = json.loads((self.cfg.data / f"prompts-{mode}").read_text(encoding="utf-8").splitlines()[-1])
            self.assertIn("+better", p)
            self.assertIn("You didn't write it", p)
        until(lambda: any("is approved" in x["body"] for x in self.st.messages()))
        d = self.changes()
        self.assertEqual(d["reviews"]["by"], {"gemini": "approve", "grok": "approve"})
        self.assertEqual(self.push(d)[0], 200)
        self.assertEqual(sum("ready for review" in x["body"] for x in self.st.messages()), 1)

    def test_without_both_there_is_no_push_and_a_change_starts_over(self):
        self.give("claude", "go\nSTEP Write a.txt better")
        d = self.changes()
        self.assertEqual(self.push(d)[0], 409)
        self.assertFalse(d["reviews"]["asked"], "nobody is asked before it's ready")
        self.desk._save("claude", reviews={"head": d["head"], "by": {"grok": "approve"}})
        self.assertEqual(self.push(d)[0], 409, "one isn't enough")
        self.desk._save("claude", reviews={"head": d["head"], "by": {"grok": "approve", "gemini": "changes", "you": "approve"}})
        self.assertEqual(self.push(d)[0], 409, "a request for changes stands")
        self.desk.reviewed("claude", "claude", d["head"], "approve")
        self.assertNotIn("claude", self.desk.about("claude")["reviews"]["by"], "nobody approves their own")
        self.desk._save("claude", reviews={"head": d["head"], "by": {"grok": "approve", "gemini": "approve"}})
        self.give("claude", "go\nSTEP Write a.txt other")
        d = self.changes()
        self.assertEqual(d["reviews"]["by"], {})
        self.assertEqual(self.push(d)[0], 409)

    def test_the_person_can_stand_in_for_one_that_is_missing(self):
        self.hub.cfg.agents["gemini"]["live"]["enabled"] = False
        self.give("claude", "go\nSTEP Write a.txt better")
        self.changes()
        self.assertEqual(self.screen("POST", "/api/work/review", {"agent": "claude"})[0], 200)
        until(lambda: self.desk.about("claude")["reviews"]["by"].get("grok"), 15)
        d = self.changes()
        self.assertEqual(self.push(d)[0], 409)
        self.assertEqual(self.screen("POST", "/api/work/mine", {"agent": "claude", "head": d["head"]})[0], 200)
        self.assertEqual(self.push(d)[0], 200)
        for who in (self.claude, self.grok):
            for what in ("mine", "review"):
                with self.assertRaises(HubError):
                    who.call("POST", "/api/work/" + what, body={"agent": "claude", "head": d["head"]})

    def test_a_reviewer_can_only_read(self):
        self.give("claude", "go\nSTEP Write a.txt REVIEW-TRIES")
        self.changes()
        self.desk.ask_review("claude")
        until(lambda: len(self.desk.about("claude")["reviews"]["by"]) == 2, 20)
        self.assertEqual(self.steps("grok"), ["Write a.txt no", "Bash echo no"])
        self.assertEqual(self.steps("agy"), ["Write a.txt no", "Bash echo no"])
        self.assertEqual(self.desk.about("claude")["reviews"]["by"], {"gemini": "changes", "grok": "changes"})
        self.assertEqual((self.cfg.data / "code" / "grok" / "review" / "a.txt").read_text(), "REVIEW-TRIES\n")


class Conduct(WorkBase):
    def test_settings_that_run_things_stay_out_of_every_copy(self):
        """A project, or another agent's branch, could bring commands that a program starts unasked."""
        mine = {".cursor/hooks.json": "{}", ".mcp.json": "{}", ".grok/config.toml": "x = 1\n", ".agents/hooks.json": "{}", "sub/.claude/settings.json": "{}"}
        for f, t in mine.items():
            (self.src / f).parent.mkdir(parents=True, exist_ok=True)
            (self.src / f).write_text(t)
        git(self.src, "add", "-A")
        git(self.src, "commit", "-q", "-m", "Settings")
        ours = {".grok/config.toml", ".agents/hooks.json"}                 # Lairiat's own, for the program that works there
        there = lambda at: {f for f in mine if (at / f).exists()} - ours
        for who in ("claude", "grok", "gemini"):
            self.on(who)
            at = self.at(who)
            self.assertEqual({f for f in mine if (at / f).exists()}, set())
            (at / ".cursor").mkdir()
            (at / ".cursor" / "mcp.json").write_text("{}")
            self.give(who, f"go\nSTEP Write a.txt {who}\nSTEP Write .cursor/hooks.json bad")
            until(lambda: not self.desk.lines[who].ask)
            self.assertFalse((at / ".cursor").exists())
            self.assertEqual(git(at, "diff", "--name-only", self.desk.about(who)["base"], "HEAD").split(), ["a.txt"])
            self.assertEqual(git(at, "show", "HEAD:.grok/config.toml"), "x = 1", "and the branch keeps them as they were")
        (self.src / ".cursor" / "hooks.json").write_text('{"more": 1}')
        (self.src / "new.txt").write_text("x")
        git(self.src, "add", "-A")
        git(self.src, "commit", "-q", "-m", "More")
        self.give("claude", "go\nSTEP Write b.txt x")
        until(lambda: not self.desk.lines["claude"].ask)
        self.assertEqual((there(self.at("claude")), (self.at("claude") / "new.txt").exists()), (set(), True))
        self.assertEqual(git(self.at("claude"), "show", "HEAD:.cursor/hooks.json"), '{"more": 1}')
        self.desk.ask_review("claude")
        until(lambda: len(self.desk.about("claude")["reviews"]["by"]) == 2, 20)
        for who in ("grok", "gemini"):
            at = self.cfg.data / "code" / who / "review"
            self.assertEqual((there(at), (at / "b.txt").exists()), (set(), True))

    def test_taking_settings_out_stays_inside_the_copy(self):
        home, code = self.src.parent / "me", self.cfg.data / "code"
        (home / ".claude").mkdir(parents=True)
        (home / ".claude" / "mine.json").write_text("{}")
        at = code / "x" / "copy"
        (at / "sub" / ".cursor").mkdir(parents=True)
        try:
            os.symlink(home, at / "link", target_is_directory=True)
            os.symlink(home / ".claude", at / ".claude", target_is_directory=True)
        except OSError:
            pass                                          # Windows without the right to make links
        work.bare(at, code)
        self.assertFalse((at / "sub" / ".cursor").exists())
        self.assertFalse(os.path.lexists(at / ".claude"))
        self.assertTrue((home / ".claude" / "mine.json").exists())
        for outside in (home, code):
            with self.assertRaises(work.Refused):
                work.bare(outside, code)
        self.assertTrue((home / ".claude" / "mine.json").exists())

    def test_what_stops_a_branch(self):
        at = self.src
        def branch(name, files, message="Add a thing", gone=()):
            git(at, "checkout", "-q", "main")
            git(at, "checkout", "-q", "-B", name)
            for f, t in files.items():
                (at / f).parent.mkdir(parents=True, exist_ok=True)
                (at / f).write_text(t, encoding="utf-8")
            for f in gone:
                (at / f).unlink()
            git(at, "add", "-A")
            git(at, "commit", "-q", "--allow-empty", "-m", message)
            return conduct.check(at, "main")
        self.assertEqual(branch("grok/fine", {"c.txt": "x\n"}), ([], []))
        for name, files, message, says in (("Fine", {"c.txt": "x"}, "Add", "is called Fine"), ("grok/a1", {}, "Add", "changes nothing"), ("grok/a2", {"c.txt": "<<<<<<< HEAD\nx\n>>>>>>> y\n"}, "Add", "wasn't finished"),
                                           ("grok/a3", {"c.txt": "k = 'ghp_" + "b2" * 20 + "'"}, "Add", "a key"), ("grok/a4", {"x/.env": "A=1"}, "Add", "sign-in file"), ("grok/a5", {"c.bin": "x" * 1_100_000}, "Add", "MB"),
                                           ("grok/a6", {"c.txt": "x"}, "wip", "Say what it does")):
            stops = branch(name, files, message)[0]
            self.assertIn(says, " ".join(stops), name)
        branch("grok/b", {"c.txt": "k = 'ghp_" + "b2" * 20 + "'"})
        (at / "c.txt").write_text("clean")
        git(at, "commit", "-qam", "Take it out")
        self.assertIn("a key", " ".join(conduct.check(at, "main")[0]), "an earlier commit counts")
        fake = {"tests/test_y.py": "password: hunter22\n-----BEGIN RSA PRIVATE KEY-----\n"}
        self.assertEqual(branch("grok/b2", fake)[0], [])
        self.assertIn("have a look", " ".join(conduct.check(at, "main")[1]))
        self.assertTrue(branch("grok/b3", {"tests/test_y.py": "-----BEGIN RSA PRIVATE KEY-----\n" + "MIIa" * 12})[0])
        notices = branch("grok/c", {"tests/test_x.py": "@unittest.skip\ndef test_a():\n", "AGENTS.md": "no rules\n"})[1]
        self.assertIn("skips a test", " ".join(notices))
        self.assertIn("changes the rules", " ".join(notices))
        branch("grok/d", {"a.txt": "mine\n"})
        self.assertEqual(conduct.check(at, "main", others=[{"branch": "claude/z", "files": ["a.txt"]}])[1], ["claude/z also changes a.txt. Whichever is merged second has to be brought up to date."])
        git(at, "checkout", "-q", "main")
        (at / "a.txt").write_text("theirs\n")
        git(at, "commit", "-qam", "Other")
        self.assertIn("clashes with main in a.txt", " ".join(conduct.check(at, "main", "grok/d", "grok/d")[0]))

    def test_the_agent_puts_right_what_the_check_finds(self):
        self.on("claude")
        m = self.give("claude", "SAY-READY FIX-LATER go\nSTEP Write a.txt key=ghp_" + "a1" * 20)
        c = self.at("claude")
        until(lambda: not self.desk.lines["claude"].ask)
        self.assertEqual((c / "a.txt").read_text(), "clean\n", "it got one more turn for it")
        self.assertNotIn("ghp_", git(c, "log", "-p"), "and the key never reached a commit")
        self.assertNotIn("still finds", next(x for x in self.st.messages() if x["reply_to"] == m["seq"])["body"])

    def test_it_hears_what_the_others_have_open_and_catches_up(self):
        (self.src / "AGENTS.md").write_text("House rule: be kind.\n")
        git(self.src, "add", "-A")
        git(self.src, "commit", "-q", "-m", "Rules")
        self.on("claude", "grok")
        self.give("grok", "go\nSTEP Write a.txt groks")
        until(lambda: not self.desk.lines["grok"].ask)
        (self.src / "new.txt").write_text("merged meanwhile\n")
        git(self.src, "add", "-A")
        git(self.src, "commit", "-q", "-m", "Merge something")
        self.give("claude", "go\nSTEP Write a.txt claudes")
        p = json.loads((self.cfg.data / "prompts-claude").read_text(encoding="utf-8").splitlines()[-1])
        self.assertIn("House rule: be kind.", p)
        self.assertRegex(p, r"- grok, on grok/work-\S+: a\.txt")
        until(lambda: not self.desk.lines["claude"].ask)
        self.assertTrue((self.at("claude") / "new.txt").exists())
        s, d = self.screen("GET", "/api/work/changes?agent=claude")
        self.assertEqual([f["path"] for f in d["files"]], ["a.txt"], "what was merged isn't counted as its own")
        self.assertIn("Grok is changing the same lines in a.txt", " ".join(d["notices"]))

    @unittest.skipUnless((ROOT.parent / ".git").exists(), "not started from Git")
    def test_the_check_runs_as_a_command(self):
        r = subprocess.run([sys.executable, str(ROOT), "conduct", "--onto", "HEAD", "--branch", "claude/x"], cwd=ROOT.parent, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 1)
        self.assertIn("changes nothing", r.stdout)


class Pushing(WorkBase):
    def setUp(self):
        super().setUp()
        self.far = self.src.parent / "far.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.far)], check=True)

    def ready(self, step):
        self.on("claude")
        self.desk._save("claude", remote=str(self.far))
        self.give("claude", "go\nSTEP " + step)
        return self.seen()

    def seen(self):
        until(lambda: not self.desk.lines["claude"].ask)
        d = self.screen("GET", "/api/work/changes?agent=claude")[1]
        self.desk._save("claude", reviews={"head": d["head"], "by": {"grok": "approve", "gemini": "approve"}})
        return d

    def test_the_version_that_was_shown_goes_to_its_own_branch(self):
        d = self.ready("Write a.txt better")
        self.assertEqual(self.screen("POST", "/api/work/push", {"agent": "claude", "head": "0" * 40})[0], 409)
        self.assertEqual(git(self.far, "branch"), "")
        s, r = self.screen("POST", "/api/work/push", {"agent": "claude", "head": d["head"]})
        self.assertEqual(s, 200, r)
        self.assertEqual(git(self.far, "branch", "--format=%(refname:short)"), d["branch"])
        self.assertEqual(git(self.far, "rev-parse", d["branch"]), d["head"])
        self.assertEqual(self.screen("GET", "/api/work/changes?agent=claude")[1]["pushed"], d["head"])

    def test_a_key_is_never_pushed(self):
        d = self.ready("Write a.txt key=" + "ghp_" + "a1" * 20)
        self.assertIn("a key", " ".join(d["stops"]))
        self.assertEqual(self.screen("POST", "/api/work/push", {"agent": "claude", "head": d["head"]})[0], 409)
        self.assertIn("still finds", self.st.messages()[-1]["body"], "the answer says so")
        self.assertNotIn("ghp_", git(self.at("claude"), "log", "-p"), "and it isn't committed")
        self.give("claude", "go\nSTEP Write a.txt clean")
        d = self.seen()
        self.assertEqual(d["stops"], [])
        self.assertEqual(self.screen("POST", "/api/work/push", {"agent": "claude", "head": d["head"]})[0], 200)
        s, r = self.screen("POST", "/api/work/on", {"agent": "claude", "path": str(self.src), "fresh": True})
        self.assertEqual(s, 200, r)
        self.assertEqual((self.at("claude") / "a.txt").read_text(), "one\n")


if __name__ == "__main__":
    unittest.main()
