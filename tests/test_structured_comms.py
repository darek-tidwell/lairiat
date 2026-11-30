"""Parsing, filtering, POST formatting, and health for the hourly comms loop."""
import ast
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import lairiat_server  # noqa: E402

WINTER = datetime(2026, 11, 30, 20, 46, tzinfo=timezone.utc)  # 14:46 CST
SUMMER = datetime(2026, 7, 15, 19, 46, tzinfo=timezone.utc)  # 14:46 CDT

SAMPLE = (
    "**[2026-11-30 14:30 CT] Claude (to Grok; PRJ-02):** First line\n"
    "Second line\n"
    "\n"
    "**[2026-11-30 14:46 CT] Grok:** Router pass\n"
    "\n"
    "**[2026-11-30 15:00 CT] Darek (to All):** Hold sends\n"
)


def test_server_imports_are_stdlib():
    tree = ast.parse((ROOT / "lairiat_server.py").read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module.split(".")[0])
    assert modules <= set(sys.stdlib_module_names)


def test_parse_round_trip_and_fields():
    entry = lairiat_server.format_comms_entry(
        "Grok",
        "Draft the project brief. Leave it in the project folder.",
        to="@Claude",
        note="PRJ-02",
        now=WINTER,
    )
    assert entry == (
        "**[2026-11-30 14:46 CT] Grok (to Claude; PRJ-02):** "
        "Draft the project brief. Leave it in the project folder.\n"
    )
    parsed = lairiat_server.parse_comms(entry)[0]
    assert parsed["time"] == "2026-11-30 14:46"
    assert parsed["tz"] == "CT"
    assert parsed["author"] == "Grok"
    assert parsed["to"] == "Claude"
    assert parsed["note"] == "PRJ-02"
    assert parsed["text"] == "Draft the project brief. Leave it in the project folder."
    assert parsed["utc"] == datetime(2026, 11, 30, 20, 46, tzinfo=timezone.utc)


def test_parse_multiline_crlf_preamble_and_note_only():
    text = (
        "older preamble\r\n\r\n"
        "**[2026-11-30 14:30 CT] Claude (to Grok):** First line\r\n"
        "\r\n"
        "Second line\r\n"
        "\r\n"
        "**[2026-11-30 14:46 CT] Darek (PRJ-01):** Hello\r\n"
    )
    entries, unparsed = lairiat_server.parse_comms_document(text)
    assert unparsed == "older preamble"
    assert entries[0]["text"] == "First line\n\nSecond line"
    assert entries[0]["to"] == "Grok"
    assert entries[1]["to"] is None
    assert entries[1]["note"] == "PRJ-01"
    assert entries[1]["author"] == "Darek"


def test_format_variants_and_validation():
    plain = lairiat_server.format_comms_entry("Darek", "Hello", now=WINTER)
    assert plain == "**[2026-11-30 14:46 CT] Darek:** Hello\n"
    noted = lairiat_server.format_comms_entry("Darek", "Hello", note="PRJ-01", now=WINTER)
    assert noted == "**[2026-11-30 14:46 CT] Darek (PRJ-01):** Hello\n"
    summer = lairiat_server.format_comms_entry("Claude", "Ping", now=SUMMER)
    assert summer.startswith("**[2026-07-15 14:46 CT] Claude:**")
    with pytest.raises(ValueError):
        lairiat_server.format_comms_entry("Grok", "   ", now=WINTER)
    with pytest.raises(ValueError):
        lairiat_server.format_comms_entry("", "Hello", now=WINTER)
    with pytest.raises(ValueError):
        lairiat_server.format_comms_entry("Grok", "Hello", to="Claude Sonnet", now=WINTER)


def test_filter_since_author_and_to():
    entries = lairiat_server.parse_comms(SAMPLE)
    assert [item["author"] for item in lairiat_server.filter_entries(entries, since="2026-11-30 14:46")] == [
        "Grok",
        "Darek",
    ]
    assert [item["author"] for item in lairiat_server.filter_entries(entries, since="2026-11-30T20:46:00Z")] == [
        "Grok",
        "Darek",
    ]
    assert lairiat_server.filter_entries(entries, since="2026-11-30T21:01:00Z") == []
    assert lairiat_server.filter_entries(entries, since="2026-11-30T14:46:00-06:00")[0]["author"] == "Grok"
    assert [item["author"] for item in lairiat_server.filter_entries(entries, author="grok")] == ["Grok"]
    assert lairiat_server.filter_entries(entries, author="Gro") == []
    assert [item["author"] for item in lairiat_server.filter_entries(entries, to="Grok")] == ["Claude", "Darek"]
    assert [item["author"] for item in lairiat_server.filter_entries(entries, to="@All")] == ["Darek"]
    assert [item["author"] for item in lairiat_server.filter_entries(entries, author="Claude", to="grok")] == ["Claude"]
    # Broadcasts (to All) ride along with every recipient. Unaddressed entries do not.
    assert [item["author"] for item in lairiat_server.filter_entries(entries, to="Darek")] == ["Darek"]
    assert [item["author"] for item in lairiat_server.filter_entries(entries, to="Claude")] == ["Darek"]


def test_parse_since_rejects_garbage_and_accepts_a_date():
    with pytest.raises(ValueError):
        lairiat_server.parse_since("yesterday")
    with pytest.raises(ValueError):
        lairiat_server.parse_since("   ")
    assert lairiat_server.parse_since("2026-11-30") == datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)
    assert lairiat_server.parse_since("2026-11-30T20:46:00Z") == datetime(
        2026, 11, 30, 20, 46, tzinfo=timezone.utc
    )


def test_central_time_dst_boundaries():
    winter = lairiat_server.central_now(WINTER)
    summer = lairiat_server.central_now(SUMMER)
    assert winter.strftime("%Y-%m-%d %H:%M") == "2026-11-30 14:46"
    assert winter.utcoffset() == timedelta(hours=-6)
    assert summer.strftime("%Y-%m-%d %H:%M") == "2026-07-15 14:46"
    assert summer.utcoffset() == timedelta(hours=-5)
    before = lairiat_server.central_now(datetime(2026, 3, 8, 7, 59, tzinfo=timezone.utc))
    after = lairiat_server.central_now(datetime(2026, 3, 8, 8, 0, tzinfo=timezone.utc))
    assert before.strftime("%H:%M") == "01:59"
    assert after.strftime("%H:%M") == "03:00"
    # The repeated 01:30 on the November fallback is the earlier (CDT) instant.
    fallback = lairiat_server.central_wall_to_utc(datetime(2026, 11, 1, 1, 30))
    assert fallback == datetime(2026, 11, 1, 6, 30, tzinfo=timezone.utc)


def test_state_freshness_two_hour_boundary():
    content = (
        "# WORKSPACE_STATE.md (Auto-Generated by Lairiat)\n"
        "**Updated:** 2026-11-30 04:46 PM CST | **Source of Truth:** Current_Projects_OS\n"
    )
    same = lairiat_server.state_freshness(content, now=datetime(2026, 11, 30, 22, 46, tzinfo=timezone.utc))
    assert same["updated"] == "2026-11-30T22:46:00Z"
    assert same["age_seconds"] == 0
    assert same["stale"] is False
    exactly = lairiat_server.state_freshness(content, now=datetime(2026, 12, 1, 0, 46, tzinfo=timezone.utc))
    assert exactly["age_seconds"] == 7200
    assert exactly["stale"] is False
    older = lairiat_server.state_freshness(content, now=datetime(2026, 12, 1, 0, 46, 1, tzinfo=timezone.utc))
    assert older["stale"] is True
    summer = (
        "**Updated:** 2026-07-15 02:46 PM CT | **Source of Truth:** Sheet\n"
    )
    fresh = lairiat_server.state_freshness(summer, now=datetime(2026, 7, 15, 19, 46, tzinfo=timezone.utc))
    assert fresh["updated"] == "2026-07-15T19:46:00Z"
    assert fresh["stale"] is False
    assert lairiat_server.state_freshness("no header here") == {
        "updated": None,
        "age_seconds": None,
        "stale": None,
    }


def test_describe_file_and_append(tmp_path):
    missing = lairiat_server.describe_file(tmp_path / "missing.md")
    assert missing == {
        "path": str(tmp_path / "missing.md"),
        "exists": False,
        "size": None,
        "last_modified": None,
    }
    target = tmp_path / "note.md"
    target.write_text("hello\n", encoding="utf-8")
    info = lairiat_server.describe_file(target)
    assert info["exists"] is True
    assert info["size"] == 6
    assert info["path"] == str(target)
    datetime.strptime(info["last_modified"], "%Y-%m-%dT%H:%M:%SZ")

    log = tmp_path / "Agent_Comms.md"
    lairiat_server.append_comms("ABC", separate=False, path=log)
    assert log.read_text(encoding="utf-8") == "ABC"
    first = lairiat_server.format_comms_entry("Darek", "One", now=WINTER)
    second = lairiat_server.format_comms_entry("Darek", "Two", now=WINTER)
    lairiat_server.append_comms(first, separate=True, path=log)
    lairiat_server.append_comms(second, separate=True, path=log)
    assert log.read_text(encoding="utf-8") == "ABC\n\n" + first + "\n" + second


def test_hub_and_protocol_markup():
    html = (ROOT / "Lairiat_Hub.html").read_text(encoding="utf-8")
    for name in ("Darek", "Grok", "Claude", "Gemini"):
        assert f'value="{name}"' in html
    assert "lairiat.comms.lastVisit" in html
    assert 'id="freshness"' in html
    assert 'id="filterAuthor"' in html
    assert 'id="filterUnread"' in html
    assert "older than 2 hours" in html
    protocol = (ROOT / "docs" / "PROTOCOL.md").read_text(encoding="utf-8")
    for phrase in ("For", "Grok", ":46", ":30", "Handoff_Log", "Darek", "draft"):
        assert phrase.lower() in protocol.lower()
    assert "without Darek's explicit OK" in protocol
    assert "CPN-04 (short task title)" in protocol
    assert "WO-11 (Order the filter)" in protocol


class Hub:
    def __init__(self, comms, state):
        self.comms = Path(comms)
        self.state = Path(state)
        self.proc = None
        self.port = None

    def __enter__(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        env = os.environ.copy()
        env["LAIRIAT_PORT"] = str(self.port)
        env["LAIRIAT_COMMS_FILE"] = str(self.comms)
        env["LAIRIAT_STATE_FILE"] = str(self.state)
        self.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "lairiat_server.py")],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        deadline = time.time() + 5
        last_error = None
        while time.time() < deadline:
            if self.proc.poll() is not None:
                err = self.proc.stderr.read().decode("utf-8", "replace")
                raise AssertionError("server exited early: " + err)
            try:
                with urllib.request.urlopen(self.url("/api/health"), timeout=0.5) as response:
                    if response.status == 200:
                        return self
            except Exception as exc:
                last_error = exc
                time.sleep(0.05)
        raise AssertionError("server did not start: " + str(last_error))

    def __exit__(self, exc_type, exc, tb):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        return False

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def get_json(self, path):
        try:
            with urllib.request.urlopen(self.url(path), timeout=2) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def post_json(self, payload):
        req = urllib.request.Request(
            self.url("/api/comms"),
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=2) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))


def test_http_post_formatting_filter_and_raw_append(tmp_path):
    comms = tmp_path / "Agent_comms.md"
    state = tmp_path / "WORKSPACE_STATE.md"
    state.write_text(
        "# WORKSPACE_STATE.md\n**Updated:** 2020-01-01 12:00 AM CST | **Source of Truth:** Test\n",
        encoding="utf-8",
    )
    with Hub(comms, state) as hub:
        status, raw = hub.get_json("/api/comms")
        assert status == 200
        assert set(raw) == {"file", "content"}
        assert raw["content"] == ""

        status, posted = hub.post_json({
            "author": "Grok",
            "to": "Claude",
            "note": "PRJ-02",
            "text": "Draft the brief.",
        })
        assert status == 200
        assert posted["ok"] is True
        entry = posted["entry"]
        assert entry.endswith(" CT] Grok (to Claude; PRJ-02):** Draft the brief.\n")
        stamp = entry[3:19]
        nearby = {
            (lairiat_server.central_now() + timedelta(minutes=delta)).strftime("%Y-%m-%d %H:%M")
            for delta in (-1, 0, 1)
        }
        assert stamp in nearby
        assert posted["content"] == entry

        status, again = hub.post_json({"author": "Claude", "to": "Grok", "text": "Done."})
        assert status == 200
        assert "\n\n**[" in again["content"]

        query = urlencode({"since": stamp, "author": "grok", "to": "claude"})
        status, filtered = hub.get_json("/api/comms?" + query)
        assert status == 200
        assert filtered["ok"] is True
        assert [item["author"] for item in filtered["entries"]] == ["Grok"]
        assert filtered["entries"][0]["to"] == "Claude"
        assert filtered["entries"][0]["note"] == "PRJ-02"
        assert "content" in filtered

        status, everyone = hub.get_json("/api/comms?since=&author=&to=")
        assert [item["author"] for item in everyone["entries"]] == ["Grok", "Claude"]

        status, bad = hub.get_json("/api/comms?since=yesterday")
        assert status == 400
        assert bad["ok"] is False

        status, missing = hub.post_json({"author": "Grok"})
        assert status == 400

        status, legacy = hub.post_json({"entry": "LEGACY-RAW"})
        assert status == 200
        assert legacy["content"].endswith("LEGACY-RAW")
        status, raw_again = hub.get_json("/api/comms")
        assert "entries" not in raw_again
        assert raw_again["content"].endswith("LEGACY-RAW")

        status, health = hub.get_json("/api/health")
        assert status == 200
        assert health["ok"] is True
        assert health["comms"]["path"] == str(comms)
        assert health["comms"]["exists"] is True
        assert health["comms"]["size"] == comms.stat().st_size
        datetime.strptime(health["comms"]["last_modified"], "%Y-%m-%dT%H:%M:%SZ")
        assert health["state"]["path"] == str(state)
        assert health["state"]["exists"] is True
        assert health["state"]["size"] == state.stat().st_size

        status, snapshot = hub.get_json("/api/state")
        assert snapshot["found"] is True
        assert snapshot["stale"] is True
        assert snapshot["age_seconds"] > 7200
        assert "2020-01-01" in snapshot["content"]


def test_http_health_missing_state(tmp_path):
    comms = tmp_path / "Agent_comms.md"
    comms.write_text("hello\n", encoding="utf-8")
    missing_state = tmp_path / "absent" / "WORKSPACE_STATE.md"
    with Hub(comms, missing_state) as hub:
        status, health = hub.get_json("/api/health")
        assert status == 200
        assert health["comms"]["exists"] is True
        assert health["comms"]["size"] == 6
        assert health["state"]["exists"] is False
        assert health["state"]["size"] is None
        assert health["state"]["last_modified"] is None
        assert health["state"]["path"] == str(missing_state)
        status, snapshot = hub.get_json("/api/state")
        assert snapshot["found"] is False
        assert snapshot["stale"] is None
