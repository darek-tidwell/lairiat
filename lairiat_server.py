#!/usr/bin/env python3
"""
Lairiat Local Hub Server (zero external dependencies).

Serves Lairiat_Hub.html and reads/writes Agent_Comms.md and WORKSPACE_STATE.md
on disk. Bind address is 127.0.0.1 only.

Endpoints
  GET  /api/comms                         raw {"file", "content"} (unchanged)
  GET  /api/comms?since=&author=&to=      parsed entries (any of those keys)
  POST /api/comms                         {"entry": "..."} appends raw text, or
                                          {"author", "text", "to"?, "note"?}
                                          formats a Central-time header
  GET  /api/state                         WORKSPACE_STATE.md plus freshness
  GET  /api/health                        paths, existence, sizes, mtimes

Env overrides: LAIRIAT_PORT, LAIRIAT_COMMS_FILE, LAIRIAT_STATE_FILE.
Timestamps labeled CT are America/Chicago wall time (CST/CDT). The offset is
calculated here so Windows Python does not need the tzdata package.
"""
import json
import os
import re
import threading
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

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

STALE_AFTER_SECONDS = 2 * 60 * 60
_COMMS_LOCK = threading.Lock()

# **[YYYY-MM-DD HH:MM CT] Author (optional note):** text
_HEADER_RE = re.compile(
    r"^\*\*\[(?P<date>\d{4}-\d{2}-\d{2})[ T](?P<hm>\d{2}:\d{2})"
    r"(?:\s*(?P<tz>[A-Za-z]{1,5}))?\]\s+"
    r"(?P<author>.+?)"
    r"(?:\s*\((?P<note>[^)]*)\))?"
    r"\s*:\*\*\s*(?P<first>.*)$"
)
_UPDATED_RE = re.compile(r"\*\*Updated:\*\*\s*([^\n|]+)", re.IGNORECASE)
_SINCE_LABELED_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?\s+(CT|CST|CDT)$",
    re.IGNORECASE,
)
_FLEX_DT_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?"
    r"\s*([AaPp][Mm])?\s*([A-Za-z]{1,5}|[+-]\d{2}:?\d{2})?$"
)
_TO_NOTE_RE = re.compile(
    r"(?i)^to[:\s]+(@?[A-Za-z][A-Za-z0-9_.-]*)\s*(?:[;|]\s*(.*))?$"
)


def find_workspace_state():
    if _ENV_STATE and Path(_ENV_STATE).exists():
        return Path(_ENV_STATE)
    for candidate in [BASE_DIR / "WORKSPACE_STATE.md", BASE_DIR / "docs" / "WORKSPACE_STATE.md"]:
        if candidate.exists():
            return candidate
    return None


def _state_path():
    found = find_workspace_state()
    if found is not None:
        return found
    if _ENV_STATE:
        return Path(_ENV_STATE)
    return BASE_DIR / "WORKSPACE_STATE.md"


def _nth_sunday(year, month, n):
    first = datetime(year, month, 1)
    delta = (6 - first.weekday()) % 7
    day = 1 + delta + (n - 1) * 7
    return datetime(year, month, day)


def central_offset(utc_dt):
    """America/Chicago offset at a UTC instant. US DST rules in effect since 2007.

    DST starts the second Sunday in March at 02:00 CST (08:00 UTC) and ends the
    first Sunday in November at 02:00 CDT (07:00 UTC).
    """
    if utc_dt.tzinfo is None:
        utc_dt = utc_dt.replace(tzinfo=timezone.utc)
    else:
        utc_dt = utc_dt.astimezone(timezone.utc)
    year = utc_dt.year
    start = _nth_sunday(year, 3, 2).replace(hour=8, tzinfo=timezone.utc)
    end = _nth_sunday(year, 11, 1).replace(hour=7, tzinfo=timezone.utc)
    if start <= utc_dt < end:
        return timedelta(hours=-5)
    return timedelta(hours=-6)


def central_now(now_utc=None):
    """Aware America/Chicago datetime for an instant (default: now)."""
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    elif now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    else:
        now_utc = now_utc.astimezone(timezone.utc)
    offset = central_offset(now_utc)
    return now_utc.astimezone(timezone(offset))


def central_wall_to_utc(naive_local):
    """Convert a Central wall time to UTC.

    During the November fallback hour both CST and CDT are valid; daylight
    (the earlier instant) wins. A spring-forward gap time falls back to CST.
    """
    naive_local = naive_local.replace(tzinfo=None, microsecond=0)
    for hours in (-5, -6):
        utc = (naive_local - timedelta(hours=hours)).replace(tzinfo=timezone.utc)
        if central_offset(utc) == timedelta(hours=hours):
            return utc
    return (naive_local + timedelta(hours=6)).replace(tzinfo=timezone.utc)


def _interpret_clock(naive_local, tz_token):
    token = (tz_token or "CT").upper()
    if token == "CDT":
        return (naive_local + timedelta(hours=5)).replace(tzinfo=timezone.utc)
    if token == "CST":
        return (naive_local + timedelta(hours=6)).replace(tzinfo=timezone.utc)
    return central_wall_to_utc(naive_local)


def parse_since(value):
    """Parse a since checkpoint into an aware UTC datetime.

    Accepts ISO-8601 (with Z or an offset) and 'YYYY-MM-DD HH:MM'. A value
    with no offset is America/Chicago wall time. Date-only means midnight CT.
    """
    if value is None:
        raise ValueError("invalid since")
    text = str(value).strip()
    if not text:
        raise ValueError("invalid since")
    labeled = _SINCE_LABELED_RE.match(text)
    if labeled:
        year, month, day = (int(labeled.group(1)[0:4]), int(labeled.group(1)[5:7]), int(labeled.group(1)[8:10]))
        hour, minute = int(labeled.group(2)), int(labeled.group(3))
        second = int(labeled.group(4) or 0)
        try:
            naive = datetime(year, month, day, hour, minute, second)
        except ValueError as exc:
            raise ValueError("invalid since") from exc
        return _interpret_clock(naive, labeled.group(5))
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise ValueError("invalid since") from exc
    if parsed.tzinfo is None:
        return central_wall_to_utc(parsed)
    return parsed.astimezone(timezone.utc)


def _as_utc(moment):
    if moment is None:
        return datetime.now(timezone.utc)
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _one_line(value, field):
    text = "" if value is None else str(value).strip()
    if not text:
        return ""
    if "\n" in text or "\r" in text or "**" in text or ")" in text or "]" in text:
        raise ValueError(f"{field} must be a single line")
    return text


def format_comms_entry(author, text, to=None, note=None, now=None):
    """Format one comms entry with the current Central time in the header.

    'now' is the current instant (aware, or naive UTC). The header clock is
    always labeled CT.
    """
    author_s = _one_line(author, "author")
    if not author_s:
        raise ValueError("author is required")
    body = "" if text is None else str(text).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not body:
        raise ValueError("text is required")
    to_s = _one_line(to, "to")
    note_s = _one_line(note, "note")
    if to_s.startswith("@"):
        to_s = to_s[1:]
    if to_s and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", to_s):
        raise ValueError("to must be a single name")
    stamp = central_now(_as_utc(now)).strftime("%Y-%m-%d %H:%M")
    if to_s and note_s:
        paren = f" (to {to_s}; {note_s})"
    elif to_s:
        paren = f" (to {to_s})"
    elif note_s:
        paren = f" ({note_s})"
    else:
        paren = ""
    return f"**[{stamp} CT] {author_s}{paren}:** {body}\n"


def split_address_note(note):
    """Return (recipient or None, remaining note) from a parenthetical."""
    if note is None:
        return None, ""
    text = str(note).strip()
    if not text:
        return None, ""
    match = _TO_NOTE_RE.match(text)
    if not match:
        return None, text
    recipient = match.group(1).lstrip("@")
    rest = (match.group(2) or "").strip()
    return recipient, rest


def parse_comms_document(text):
    """Parse structured entries. Returns (entries, unparsed_text)."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    consumed = [False] * len(lines)
    entries = []
    index = 0
    while index < len(lines):
        match = _HEADER_RE.match(lines[index])
        if not match:
            index += 1
            continue
        start = index
        index += 1
        while index < len(lines) and not _HEADER_RE.match(lines[index]):
            index += 1
        end = index
        while end > start + 1 and lines[end - 1].strip() == "":
            end -= 1
        try:
            naive = datetime.strptime(
                f"{match.group('date')} {match.group('hm')}",
                "%Y-%m-%d %H:%M",
            )
        except ValueError:
            continue
        for cursor in range(start, end):
            consumed[cursor] = True
        first = match.group("first") or ""
        rest = lines[start + 1:end]
        if rest:
            parts = [first] if first else []
            parts.extend(rest)
            body = "\n".join(parts).strip()
        else:
            body = first.strip()
        tz_token = (match.group("tz") or "CT").upper()
        recipient, note_rest = split_address_note(match.group("note"))
        entries.append({
            "time": naive.strftime("%Y-%m-%d %H:%M"),
            "tz": tz_token,
            "author": match.group("author").strip(),
            "to": recipient,
            "note": note_rest,
            "text": body,
            "raw": "\n".join(lines[start:end]),
            "utc": _interpret_clock(naive, tz_token),
        })
    unparsed = "\n".join(line for i, line in enumerate(lines) if not consumed[i]).strip()
    return entries, unparsed


def parse_comms(text):
    entries, _unparsed = parse_comms_document(text)
    return entries


def filter_entries(entries, since=None, author=None, to=None):
    """Keep entries matching since (inclusive), author, and to.

    since is a UTC datetime or a since-string. author is a case-insensitive
    exact name. to matches that recipient; broadcasts addressed to All are
    included for every recipient filter. Unaddressed entries match only when
    to is empty.
    """
    if isinstance(since, str):
        since = parse_since(since) if since.strip() else None
    if since is not None:
        since = _as_utc(since)
    author_n = (author or "").strip().lower()
    to_n = (to or "").strip().lstrip("@").lower()
    matched = []
    for entry in entries:
        if author_n and entry.get("author", "").strip().lower() != author_n:
            continue
        if to_n:
            got = (entry.get("to") or "").strip().lstrip("@").lower()
            if got != to_n and got != "all":
                continue
        if since is not None:
            moment = entry.get("utc")
            if moment is None or _as_utc(moment) < since:
                continue
        matched.append(entry)
    return matched


def entry_to_json(entry):
    return {
        "time": entry["time"],
        "tz": entry.get("tz") or "CT",
        "author": entry["author"],
        "to": entry.get("to"),
        "note": entry.get("note") or "",
        "text": entry.get("text") or "",
        "raw": entry.get("raw") or "",
    }


def _parse_offset_minutes(token):
    cleaned = token.replace(":", "")
    sign = 1 if cleaned[0] == "+" else -1
    hours = int(cleaned[1:3])
    minutes = int(cleaned[3:5]) if len(cleaned) > 3 else 0
    return sign * (hours * 60 + minutes)


def parse_flexible_datetime(raw):
    """Parse an Updated value into aware UTC, or None.

    Handles ISO-8601, 'YYYY-MM-DD HH:MM', and the Apps Script header
    'YYYY-MM-DD hh:mm AM/PM CST/CDT'. Naive clocks are America/Chicago.
    """
    text = (raw or "").strip()
    if not text:
        return None
    match = _FLEX_DT_RE.match(text)
    if match and (match.group(7) or (match.group(8) and match.group(8).isalpha())):
        try:
            year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
            hour, minute = int(match.group(4)), int(match.group(5))
            second = int(match.group(6) or 0)
        except ValueError:
            return None
        ampm = match.group(7)
        tz_token = match.group(8)
        if ampm:
            hour = hour % 12
            if ampm.lower() == "pm":
                hour += 12
        try:
            naive = datetime(year, month, day, hour, minute, second)
        except ValueError:
            return None
        if tz_token and tz_token.upper() in {"UTC", "Z"}:
            return naive.replace(tzinfo=timezone.utc)
        return _interpret_clock(naive, tz_token)
    iso_source = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = datetime.fromisoformat(iso_source)
    except ValueError:
        parsed = None
    if parsed is not None:
        if parsed.tzinfo is None:
            return central_wall_to_utc(parsed)
        return parsed.astimezone(timezone.utc)
    if not match:
        return None
    if match.group(8) and re.fullmatch(r"[+-]\d{2}:?\d{2}", match.group(8)):
        try:
            naive = datetime(
                int(match.group(1)), int(match.group(2)), int(match.group(3)),
                int(match.group(4)), int(match.group(5)), int(match.group(6) or 0),
            )
        except ValueError:
            return None
        minutes = _parse_offset_minutes(match.group(8))
        return naive.replace(tzinfo=timezone(timedelta(minutes=minutes))).astimezone(timezone.utc)
    return None


def parse_updated_header(content):
    match = _UPDATED_RE.search(content or "")
    if not match:
        return None
    return parse_flexible_datetime(match.group(1))


def state_freshness(content, now=None):
    """Age of the **Updated:** header. stale is true only when older than 2 hours."""
    updated = parse_updated_header(content or "")
    if updated is None:
        return {"updated": None, "age_seconds": None, "stale": None}
    moment = _as_utc(now)
    age = int((moment - updated).total_seconds())
    return {
        "updated": updated.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "age_seconds": age,
        "stale": age > STALE_AFTER_SECONDS,
    }


def describe_file(path):
    """Path, existence, size in bytes, and UTC last-modified time."""
    if path is None:
        return {"path": None, "exists": False, "size": None, "last_modified": None}
    target = Path(path)
    if not target.exists() or not target.is_file():
        return {"path": str(target), "exists": False, "size": None, "last_modified": None}
    stat = target.stat()
    modified = datetime.fromtimestamp(stat.st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "path": str(target),
        "exists": True,
        "size": stat.st_size,
        "last_modified": modified,
    }


def health_payload():
    return {
        "ok": True,
        "comms": describe_file(COMMS_FILE),
        "state": describe_file(_state_path()),
    }


def read_comms(path=None):
    target = Path(path) if path is not None else COMMS_FILE
    with _COMMS_LOCK:
        if not target.exists():
            return ""
        return target.read_text(encoding="utf-8")


def append_comms(text, separate=False, path=None):
    """Append text. separate=True inserts a blank line between formatted entries."""
    target = Path(path) if path is not None else COMMS_FILE
    with _COMMS_LOCK:
        existing = target.read_text(encoding="utf-8") if target.exists() else ""
        payload = text
        if separate and existing:
            if not existing.endswith("\n"):
                payload = "\n\n" + payload
            elif not existing.endswith("\n\n"):
                payload = "\n" + payload
        with target.open("a", encoding="utf-8") as handle:
            handle.write(payload)
        return target.read_text(encoding="utf-8")


class LairiatHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def _send_json(self, payload, status=200):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length).decode("utf-8") if length else ""
        if not raw.strip():
            return {}
        body = json.loads(raw)
        if not isinstance(body, dict):
            raise ValueError("expected a JSON object")
        return body

    def _structured_comms(self, query):
        since_raw = query.get("since", [""])[0]
        author = query.get("author", [""])[0]
        recipient = query.get("to", [""])[0]
        try:
            since = parse_since(since_raw) if since_raw.strip() else None
        except ValueError:
            return self._send_json({"ok": False, "error": "invalid since"}, status=400)
        try:
            text = read_comms()
        except OSError as exc:
            return self._send_json({"ok": False, "error": str(exc)}, status=500)
        entries, unparsed = parse_comms_document(text)
        filtered = filter_entries(entries, since=since, author=author, to=recipient)
        return self._send_json({
            "ok": True,
            "file": COMMS_FILE.name,
            "content": text,
            "unparsed": unparsed,
            "entries": [entry_to_json(entry) for entry in filtered],
        })

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            self.path = "/Lairiat_Hub.html"
            return super().do_GET()
        if path == "/api/health":
            return self._send_json(health_payload())
        if path == "/api/comms":
            query = parse_qs(parsed.query, keep_blank_values=True)
            if any(key in query for key in ("since", "author", "to")):
                return self._structured_comms(query)
            try:
                text = read_comms()
            except OSError as exc:
                return self._send_json({"ok": False, "error": str(exc)}, status=500)
            return self._send_json({"file": COMMS_FILE.name, "content": text})
        if path == "/api/state":
            state_file = find_workspace_state()
            if state_file:
                try:
                    content = state_file.read_text(encoding="utf-8")
                except OSError as exc:
                    return self._send_json({"ok": False, "error": str(exc)}, status=500)
                payload = {
                    "found": True,
                    "file": state_file.name,
                    "content": content,
                }
                payload.update(state_freshness(content))
                return self._send_json(payload)
            return self._send_json({
                "found": False,
                "content": (
                    "WORKSPACE_STATE.md not found yet. Run exportWorkspaceStateMd() "
                    "in Google Sheets Apps Script and ensure Google Drive for Desktop is synced."
                ),
                "updated": None,
                "age_seconds": None,
                "stale": None,
            })
        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path != "/api/comms":
            self.send_error(404)
            return
        try:
            body = self._read_json_body()
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            return self._send_json({"ok": False, "error": "invalid JSON"}, status=400)
        author = body.get("author")
        author_s = author.strip() if isinstance(author, str) else ""
        if author_s:
            text = body.get("text", body.get("body", body.get("message")))
            if not isinstance(text, str):
                return self._send_json({"ok": False, "error": "text is required"}, status=400)
            try:
                entry = format_comms_entry(
                    author_s,
                    text,
                    to=body.get("to") if isinstance(body.get("to"), str) else None,
                    note=body.get("note") if isinstance(body.get("note"), str) else None,
                )
                content = append_comms(entry, separate=True)
            except ValueError as exc:
                return self._send_json({"ok": False, "error": str(exc)}, status=400)
            except OSError as exc:
                return self._send_json({"ok": False, "error": str(exc)}, status=500)
            return self._send_json({"ok": True, "entry": entry, "content": content})
        if "entry" in body:
            entry = body.get("entry")
            if not isinstance(entry, str):
                return self._send_json({"ok": False, "error": "entry must be a string"}, status=400)
            try:
                content = append_comms(entry, separate=False)
            except OSError as exc:
                return self._send_json({"ok": False, "error": str(exc)}, status=500)
            return self._send_json({"ok": True, "content": content})
        return self._send_json({"ok": False, "error": "author or entry is required"}, status=400)

    def log_message(self, format, *args):
        pass  # Keep console clean


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), LairiatHandler)
    print(f"Lairiat Hub running at http://127.0.0.1:{PORT}")
    print(f"Synced comms file: {COMMS_FILE}")
    print(f"Workspace state file: {_state_path()}")
    print("Close this window to stop Lairiat.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nLairiat stopped.")
