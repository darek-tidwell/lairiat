#!/usr/bin/env python3
"""
Automated Cross-Platform Test Suite for Lairiat (macOS & Windows)
Run with: python3 tests/test_lairiat.py (Mac/Linux) or python tests\test_lairiat.py (Windows)
"""
import json
import os
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

class TestLairiatCrossPlatform(unittest.TestCase):
    def test_01_required_files_exist(self):
        required = [
            "README.md",
            "LICENSE",
            "Lairiat_Hub.html",
            "lairiat_server.py",
            "Launch_Lairiat_Windows.bat",
            "Launch_Lairiat_Mac_Linux.command",
            "Publish_to_GitHub_Windows.bat",
            "Publish_to_GitHub_Mac_Linux.command",
            "apps_script/Lairiat_Sync.gs",
            "apps_script/Lairiat_Mobile.gs",
            "apps_script/Lairiat_CommsLog.gs",
            "docs/COMMS_LOG_SETUP.md",
            "docs/ROUTING.md",
            "docs/COMMS_FORMAT.md",
            "docs/MOBILE_SETUP.md",
            "templates/Lairiat_OS_Template.xlsx",
            "docs/AGENT_RULES.md",
            "docs/change_log.md",
            "docs/Agent_Comms.md",
            "docs/GITHUB_PUBLISH_GUIDE.md",
            "assets/lairiat-logo.jpg",
        ]
        for rel in required:
            self.assertTrue((ROOT / rel).exists(), f"Missing required file: {rel}")

    def test_02_windows_bat_line_endings_crlf(self):
        for bat in ["Launch_Lairiat_Windows.bat", "Publish_to_GitHub_Windows.bat"]:
            raw = (ROOT / bat).read_bytes()
            self.assertIn(b"\r\n", raw, f"{bat} must use CRLF line endings for Windows cmd.exe")
            # Ensure no bare LF
            stripped = raw.replace(b"\r\n", b"")
            self.assertNotIn(b"\n", stripped, f"{bat} contains bare LF line endings")

    def test_03_mac_command_line_endings_lf_and_shebang(self):
        for cmd in ["Launch_Lairiat_Mac_Linux.command", "Publish_to_GitHub_Mac_Linux.command"]:
            raw = (ROOT / cmd).read_bytes()
            self.assertTrue(raw.startswith(b"#!/bin/bash\n"), f"{cmd} must start with #!/bin/bash and LF")
            self.assertNotIn(b"\r", raw, f"{cmd} must not contain CR (\r) characters for macOS/Linux")

    def test_04_mac_bash_syntax(self):
        if os.name != "nt":
            for cmd in ["Launch_Lairiat_Mac_Linux.command", "Publish_to_GitHub_Mac_Linux.command"]:
                res = subprocess.run(["bash", "-n", str(ROOT / cmd)], capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, f"Bash syntax error in {cmd}: {res.stderr}")

    def test_05_server_http_endpoints_and_persistence(self):
        port = 18765
        env = os.environ.copy()
        env["LAIRIAT_PORT"] = str(port)
        comms_path = ROOT / "docs" / "Agent_Comms.md"
        original_comms = comms_path.read_text(encoding="utf-8")
        turbo_path = ROOT / "docs" / "Lairiat_turbo.json"
        turbo_existed = turbo_path.exists()

        proc = subprocess.Popen(
            [sys.executable, str(ROOT / "lairiat_server.py")],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            # Wait for server to bind
            ready = False
            for _ in range(20):
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/comms", timeout=1) as r:
                        if r.status == 200:
                            ready = True
                            break
                except Exception:
                    time.sleep(0.15)
            self.assertTrue(ready, "lairiat_server.py failed to start on test port")

            # 1. GET /
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
                html = r.read().decode("utf-8")
                self.assertEqual(r.status, 200)
                self.assertIn("LAIRIAT", html)

            # 2. POST /api/comms
            test_entry = "**Test** | `2026-11-28 12:00 PM` | @All | `TEST-01`\nCross-platform check\n\n---\n"
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/comms",
                data=json.dumps({"entry": test_entry}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=2) as r:
                res_data = json.loads(r.read().decode("utf-8"))
                self.assertTrue(res_data.get("ok"))
                self.assertIn("Cross-platform check", res_data.get("content", ""))

            # 2b. Change-only polling: same etag -> unchanged, no content re-sent
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/comms", timeout=2) as r:
                first = json.loads(r.read().decode("utf-8"))
            self.assertTrue(first.get("etag"))
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/comms?etag={first['etag']}", timeout=2) as r:
                again = json.loads(r.read().decode("utf-8"))
            self.assertTrue(again.get("unchanged"))
            self.assertNotIn("content", again)

            # 2c. Empty entries are rejected
            bad = urllib.request.Request(f"http://127.0.0.1:{port}/api/comms", data=json.dumps({"entry": "  "}).encode("utf-8"),
                                         headers={"Content-Type": "application/json"}, method="POST")
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(bad, timeout=2)

            # 2d. Turbo mode: off by default, on by button, Darek's messages keep it on, off by button
            def turbo(on=None):
                if on is None:
                    r = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/turbo", timeout=2)
                else:
                    r = urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/api/turbo",
                        data=json.dumps({"on": on}).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST"), timeout=2)
                with r:
                    return json.loads(r.read().decode("utf-8"))
            self.assertFalse(turbo().get("active"))
            on = turbo(True)
            self.assertTrue(on.get("active"))
            self.assertEqual(on.get("check_every_seconds"), 15)
            self.assertGreater(on.get("until_epoch", 0), time.time() + 55 * 60)
            self.assertTrue(turbo_path.exists())
            darek = urllib.request.Request(f"http://127.0.0.1:{port}/api/comms",
                data=json.dumps({"entry": "### [2026-12-06 18:30 CT] Darek -> All\nturbo test\n"}).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(darek, timeout=2).close()
            self.assertTrue(turbo().get("active"))
            self.assertFalse(turbo(False).get("active"))
            self.assertFalse(json.loads(turbo_path.read_text(encoding="utf-8")).get("active"))

            # 3. GET /api/state
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=2) as r:
                state_data = json.loads(r.read().decode("utf-8"))
                self.assertIn("content", state_data)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
            # Restore original clean Agent_Comms.md
            comms_path.write_text(original_comms, encoding="utf-8")
            if not turbo_existed and turbo_path.exists():
                turbo_path.unlink()

    def test_06_apps_script_display_values(self):
        gs = (ROOT / "apps_script" / "Lairiat_Sync.gs").read_text(encoding="utf-8")
        self.assertIn("getDisplayValues()", gs)
        self.assertIn("installAutoSyncTrigger", gs)
        self.assertEqual(gs.count("{"), gs.count("}"), "Unbalanced curly braces in Lairiat_Sync.gs")

    def test_07_excel_template_integrity(self):
        try:
            import openpyxl
        except ImportError:
            self.skipTest("openpyxl not installed in this environment")
        wb = openpyxl.load_workbook(ROOT / "templates" / "Lairiat_OS_Template.xlsx", data_only=False)
        expected_sheets = ["All_Tasks", "Board", "Index", "Current_State", "Handoff_Log", "Email_Responses"]
        self.assertEqual(wb.sheetnames, expected_sheets)
        self.assertEqual(wb["Board"]["B1"].value, "All Projects")
        self.assertTrue(str(wb["Index"]["C2"].value).startswith("=COUNTIFS"))

    def test_08_mobile_apps_script(self):
        gs = (ROOT / "apps_script" / "Lairiat_Mobile.gs").read_text(encoding="utf-8")
        for fn in ["function doGet", "function getComms", "function appendComms", "function getState", "LockService"]:
            self.assertIn(fn, gs)
        self.assertIn("createHtmlOutputFromFile('Lairiat_Hub')", gs)
        self.assertEqual(gs.count("{"), gs.count("}"), "Unbalanced curly braces in Lairiat_Mobile.gs")

    def test_09_hub_parser_reads_shared_format(self):
        """Runs the hub's own parser (needs Node.js; skipped without it)."""
        import shutil
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        html = (ROOT / "Lairiat_Hub.html").read_text(encoding="utf-8")
        src = html[html.index("var LairiatComms"):html.index("/* ===== END PARSER")]
        sample = (
            "### [2026-11-30 06:12 CT] CEO Bot (Grok) -> Claude, Gemini\n**Lairiat is live.** Body\n"
            "**[2026-11-30 06:14 CT] Gemini (relayed by Grok):** Confirmed.\n\n"
            "**[2026-11-30 17:55 CT] CEO Bot (Grok) -> Claude, all agents: Decisions** rest\n"
            "**You** | `11/30/2026, 11:28 PM` | @Grok\nlegacy\n\n---\n"
        )
        js = src + """
const m = LairiatComms.parse(SAMPLE);
const e = LairiatComms.format({time:'2026-12-02 23:10', sender:'Darek', targets:'Claude', item:'lai-02',
  body:'hi\\n### [2026-01-01 10:00 CT] fake'});
const r = LairiatComms.parse(SAMPLE + e);
const last = r[r.length-1];
console.log(JSON.stringify({n:m.length, fams:m.map(x=>x.family), t0:m[0].targets, s2:m[2].sender,
  last:[last.sender,last.targets,last.item,r.length], escaped: last.body.indexOf('> ###') >= 0}));
""".replace("SAMPLE", json.dumps(sample), 1).replace("SAMPLE", json.dumps(sample))
        out = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(res["n"], 4)
        self.assertEqual(res["fams"], ["grok", "gemini", "grok", "darek"])
        self.assertEqual(res["t0"], "Claude, Gemini")
        self.assertEqual(res["s2"], "CEO Bot (Grok)")
        self.assertEqual(res["last"], ["Darek", "Claude", "LAI-02", 5])
        self.assertTrue(res["escaped"], "a header-looking body line must be quoted")

    def test_10_comms_log_bot(self):
        """Comms_Log bot: right functions, never writes Agent_comms.md, parser splits the shared format (parser part needs Node.js)."""
        gs = (ROOT / "apps_script" / "Lairiat_CommsLog.gs").read_text(encoding="utf-8")
        for fn in ["function captureComms", "function installCommsLogTrigger", "function parseCommsMessages_", "LockService"]:
            self.assertIn(fn, gs)
        self.assertNotIn("setContent", gs, "the Comms_Log bot must never write Agent_comms.md")
        self.assertEqual(gs.count("{"), gs.count("}"), "Unbalanced curly braces in Lairiat_CommsLog.gs")
        import shutil
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        sample = (
            "### [2026-11-30 06:12 CT] CEO Bot (Grok) -> Claude, Gemini [LAI-02]\n**Live.** Body\n"
            "**[2026-11-30 06:14 CT] Gemini (relayed by Grok):** Confirmed.\n\n"
            "**[2026-11-30 17:55 CT] CEO Bot (Grok) -> Claude, all agents: Decisions** rest\n---\n"
        )
        js = gs + "\nconsole.log(JSON.stringify(parseCommsMessages_(" + json.dumps(sample) + ")));"
        out = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(len(res), 3)
        self.assertEqual([res[0]["sender"], res[0]["targets"], res[0]["item"]], ["CEO Bot (Grok)", "Claude, Gemini", "LAI-02"])
        self.assertEqual(res[1]["body"], "Confirmed.")
        self.assertEqual([res[2]["targets"], res[2]["body"]], ["Claude, all agents", "Decisions rest"])

    def test_11_ventures_view_parses_state(self):
        """Ventures tab reads WORKSPACE_STATE.md, including owners with nested parentheses (needs Node.js)."""
        import shutil
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        html = (ROOT / "Lairiat_Hub.html").read_text(encoding="utf-8")
        self.assertIn('id="tabVentures"', html)
        src = html[html.index("function parseStateMd"):html.index("function buildVentures")]
        md = (
            "# WORKSPACE_STATE.md\n**Updated:** 2026-12-04 10:35 PM CST | x\n\n"
            "## 1. Project Index & Live Counts\n| Prefix | Project | Open | Overdue | Next Due |\n|---|---|---:|---:|---|\n"
            "| AB- | Alpha | 2 | 1 | 2026-11-26 |\n| TOTAL | All | 2 | 1 | - |\n\n"
            "## 2. Current State by Project\n- **Alpha** (*Ball:* Ops | *Updated:* 2026-12-01): Going well.\n\n"
            "## 3. Open & On-Hold Tasks by Project\n### Alpha\n"
            "- **[AB-01]** (Open / Doing | OVERDUE Due: 2026-11-26 | Owner: Bot (Grok) + Ops) Do the thing \u2014 *Next:* Call them\n"
        )
        js = src + "\nconsole.log(JSON.stringify(parseStateMd(" + json.dumps(md) + ")));"
        out = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual([r["prefix"] for r in res["index"]], ["AB-"])
        self.assertEqual(res["current"]["Alpha"]["text"], "Going well.")
        t = res["tasks"]["Alpha"][0]
        self.assertEqual([t["id"], t["over"], t["due"], t["item"], t["next"]], ["AB-01", True, "2026-11-26", "Do the thing", "Call them"])

    def _load_server(self, folder):
        import importlib.util
        os.environ["LAIRIAT_COMMS_FILE"] = str(folder / "Agent_comms.md")
        try:
            spec = importlib.util.spec_from_file_location("lairiat_server_under_test", ROOT / "lairiat_server.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
        finally:
            os.environ.pop("LAIRIAT_COMMS_FILE", None)

    def test_12_inbox_bookmarks(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder / "Agent_comms.md").write_text(
                "### [2026-12-06 10:00 CT] Darek -> All\nhello all\n"
                "### [2026-12-06 10:05 CT] AG -> Claude\nag to claude\n"
                "**[2026-12-06 10:06 CT] Claude -> AG:** claude to ag\n"
                "### [2026-12-06 10:07 CT] Darek (via AG) -> Grok\nrelayed words\n", encoding="utf-8")
            srv = self._load_server(folder)
            first = srv.inbox("AG")
            # AG's own message is left out; Darek's relayed words are not AG's own.
            self.assertEqual([m["ts"] for m in first["messages"]], ["2026-12-06 10:00", "2026-12-06 10:06", "2026-12-06 10:07"])
            self.assertEqual([m["for_you"] for m in first["messages"]], [True, True, False])
            self.assertEqual(srv.inbox("AG")["count"], 0)  # nothing read twice
            with open(folder / "Agent_comms.md", "a", encoding="utf-8") as f:
                f.write("### [2026-12-06 10:10 CT] CEO Tidwell's GreenWorX (Grok) -> AG (Gemini)\nnew one\n")
            self.assertEqual(srv.inbox("ag", peek=True)["count"], 1)
            self.assertEqual(srv.inbox("ag")["count"], 1)  # peek did not move the bookmark
            self.assertEqual(srv.inbox("ag")["count"], 0)
            # Grok, mine only: Darek -> All and Darek (via AG) -> Grok; its own 10:10 message is left out.
            self.assertEqual(srv.inbox("grok", mine_only=True)["count"], 2)

    def test_13_archive_keeps_recent_tail(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            text = ("---\n### [2026-11-20 09:00 CT] Darek -> All\nold one\n"
                    "**[2026-11-21 09:00 CT] Claude:** old two\n"
                    "### [2099-01-01 09:00 CT] Darek -> All\nfuture-dated stays\n")
            (folder / "Agent_comms.md").write_text(text, encoding="utf-8")
            srv = self._load_server(folder)
            srv.inbox("claude")  # bookmark at the last message
            res = srv.archive_old()
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["moved"], 2)
            live = (folder / "Agent_comms.md").read_text(encoding="utf-8")
            self.assertTrue(live.startswith("<!-- lairiat-archive"))
            self.assertNotIn("old one", live)
            self.assertIn("future-dated stays", live)
            arch = (folder / "Agent_comms_archive_2026-11.md").read_text(encoding="utf-8")
            self.assertIn("old one", arch)
            self.assertIn("old two", arch)
            self.assertEqual(srv.archive_old(force=True)["moved"], 0)  # the last message always stays
            self.assertEqual(srv.inbox("claude")["count"], 0)  # bookmark still valid after archiving

if __name__ == "__main__":
    unittest.main(verbosity=2)
