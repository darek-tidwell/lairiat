#!/usr/bin/env python3
"""
Lairiat Local Hub Server (Zero external dependencies)
Serves Lairiat_Hub.html and reads/writes Agent_Comms.md & WORKSPACE_STATE.md
directly on disk — no browser flags or manual file-binding required.
"""
import http.server
import json
import os
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse, parse_qs

PORT = int(os.environ.get("LAIRIAT_PORT", "8765"))
BASE_DIR = Path(__file__).resolve().parent
_ENV_COMMS = os.environ.get("LAIRIAT_COMMS_FILE")
_ENV_STATE = os.environ.get("LAIRIAT_STATE_FILE")
COMMS_FILE = Path(_ENV_COMMS) if _ENV_COMMS else BASE_DIR / "docs" / "Agent_Comms.md"
if not _ENV_COMMS and not COMMS_FILE.exists():
    # Fallback to root Agent_Comms.md if placed directly in Current_Projects
    root_comms = BASE_DIR / "Agent_Comms.md"
    if root_comms.exists():
        COMMS_FILE = root_comms
    else:
        COMMS_FILE.parent.mkdir(parents=True, exist_ok=True)
        COMMS_FILE.write_text("", encoding="utf-8")

MAX_ENTRY_BYTES = 64 * 1024
_APPEND_LOCK = threading.Lock()


def file_etag(path):
    """Cheap change marker: modified time + size. Lets clients skip re-downloading an unchanged file."""
    try:
        st = path.stat()
        return f"{st.st_mtime_ns}-{st.st_size}"
    except OSError:
        return ""


def find_workspace_state():
    if _ENV_STATE and Path(_ENV_STATE).exists():
        return Path(_ENV_STATE)
    for candidate in [BASE_DIR / "WORKSPACE_STATE.md", BASE_DIR / "docs" / "WORKSPACE_STATE.md"]:
        if candidate.exists():
            return candidate
    return None

class LairiatHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def _send_json(self, payload, status=200):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/" or path == "/index.html":
            self.path = "/Lairiat_Hub.html"
            return super().do_GET()
        if path == "/api/comms":
            etag = file_etag(COMMS_FILE)
            known = parse_qs(urlparse(self.path).query).get("etag", [""])[0]
            if known and known == etag:
                return self._send_json({"file": COMMS_FILE.name, "etag": etag, "unchanged": True})
            text = COMMS_FILE.read_text(encoding="utf-8") if COMMS_FILE.exists() else ""
            return self._send_json({"file": COMMS_FILE.name, "etag": etag, "content": text})
        if path == "/api/state":
            state_file = find_workspace_state()
            if state_file:
                return self._send_json({"found": True, "file": state_file.name, "content": state_file.read_text(encoding="utf-8")})
            return self._send_json({"found": False, "content": "WORKSPACE_STATE.md not found yet. Run exportWorkspaceStateMd() in Google Sheets Apps Script and ensure Google Drive for Desktop is synced."})
        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/comms":
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_ENTRY_BYTES:
                return self._send_json({"ok": False, "error": "entry missing or too large"}, 400)
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
            except ValueError:
                return self._send_json({"ok": False, "error": "bad JSON"}, 400)
            entry = body.get("entry", "")
            if not isinstance(entry, str) or not entry.strip():
                return self._send_json({"ok": False, "error": "empty entry"}, 400)
            with _APPEND_LOCK:
                existing = COMMS_FILE.read_text(encoding="utf-8") if COMMS_FILE.exists() else ""
                with open(COMMS_FILE, "a", encoding="utf-8", newline="\n") as f:
                    if existing and not existing.endswith("\n"):
                        f.write("\n")
                    f.write(entry if entry.endswith("\n") else entry + "\n")
            text = COMMS_FILE.read_text(encoding="utf-8")
            return self._send_json({"ok": True, "file": COMMS_FILE.name, "etag": file_etag(COMMS_FILE), "content": text})
        self.send_error(404)

    def log_message(self, format, *args):
        pass  # Keep console clean

if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), LairiatHandler)
    print(f"Lairiat Hub running at http://127.0.0.1:{PORT}")
    print(f"Synced comms file: {COMMS_FILE}")
    print("Close this window to stop Lairiat.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nLairiat stopped.")
