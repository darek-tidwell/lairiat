#!/usr/bin/env python3
"""
Automated Cross-Platform Test Suite for Lairiat (macOS & Windows)
Run with: python -m pytest
      or: python3 tests/test_lairiat.py (Mac/Linux) or python tests\\test_lairiat.py (Windows)
"""
import json
import os
import subprocess
import sys
import time
import unittest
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
            "templates/Lairiat_OS_Template.xlsx",
            "docs/AGENT_RULES.md",
            "docs/PROTOCOL.md",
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

if __name__ == "__main__":
    unittest.main(verbosity=2)
