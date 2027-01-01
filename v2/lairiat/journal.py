"""The log: what each agent was asked, what it was given, what came of it, and what you changed or stopped.

Entries are only ever added. Each one carries a fingerprint of the one before it, so an entry that was changed or taken out later
shows. No agent can read or write it through the hub. What was said stays in the messages; an entry names them by number.
"""
import csv
import hashlib
import io
import json
import re
import sqlite3
import time

from . import guard
from .config import HUB, OPERATOR

SCHEMA = """
CREATE TABLE IF NOT EXISTS log(
  id INTEGER PRIMARY KEY, at INTEGER NOT NULL, what TEXT NOT NULL, who TEXT NOT NULL, agent TEXT NOT NULL, seq INTEGER,
  private INTEGER NOT NULL, text TEXT NOT NULL, more TEXT NOT NULL, mark TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS log_agent ON log(agent,id);
CREATE TRIGGER IF NOT EXISTS log_keep BEFORE UPDATE ON log BEGIN SELECT RAISE(ABORT,'The log is only added to.'); END;
CREATE TRIGGER IF NOT EXISTS log_stay BEFORE DELETE ON log BEGIN SELECT RAISE(ABORT,'The log is only added to.'); END;
"""
# What the screen can show by itself.
GROUPS = {
    "answers": ("answered", "failed", "cut short", "cleaned up"),
    "agents": ("called", "waits for you", "limit"),
    "commands": ("allowed", "not allowed", "no answer", "refused", "review", "review asked", "pushed", "checked", "not committed", "trouble", "on", "off", "went past"),
    "yours": ("setting", "stopped", "reset", "allowed", "not allowed", "pushed", "on", "off", "shared", "test"),
    "trouble": ("failed", "not started", "refused", "went past", "limit", "trouble", "not committed", "tripped"),
}
COLUMNS = ("id", "at", "what", "who", "agent", "seq", "private", "text", "more")
TEXT_MAX = 2000


def mark(before, row):
    return hashlib.sha256((before + json.dumps([row[c] for c in COLUMNS], ensure_ascii=False)).encode("utf-8", "replace")).hexdigest()


class Journal:
    def __init__(self, store):
        self.st, self.ears, self.broken, self.fault = store, [], "", lambda why: None
        store.db.executescript(SCHEMA)

    def add(self, what, who="", agent="", seq=None, text="", private=None, **more):
        """One more entry. Keys and passwords are left out as it is written, whoever wrote them."""
        st = self.st
        with st.cond:
            if st.closed:
                return None
            if private is None:
                private = bool(seq) and st.private(seq)
            row = {"at": int(time.time() * 1000), "what": what, "who": who, "agent": agent or "", "seq": seq, "private": int(bool(private)),
                   "text": guard.scrub(str(text or ""))[:TEXT_MAX], "more": guard.scrub(json.dumps({k: v for k, v in more.items() if v not in (None, "", [], {})}, ensure_ascii=False))}
            mine = not st.db.in_transaction
            try:
                if mine:
                    st.db.execute("BEGIN IMMEDIATE")
                last = st.db.execute("SELECT id,mark FROM log ORDER BY id DESC LIMIT 1").fetchone()
                row = {"id": (last["id"] if last else 0) + 1, **row}
                now = mark(last["mark"] if last else "", row)
                st.db.execute("INSERT INTO log VALUES(?,?,?,?,?,?,?,?,?,?)", (*(row[c] for c in COLUMNS), now))
                st.db.execute("INSERT OR REPLACE INTO settings VALUES('log top',?)", (json.dumps([row["id"], now]),))
                if mine:
                    st.db.execute("COMMIT")
                self.broken = ""
            except sqlite3.Error as e:
                if mine and st.db.in_transaction:
                    st.db.execute("ROLLBACK")
                self.broken = f"{type(e).__name__}: {e}"
                row = None
            if row:
                st._emit("log", self.shown(row))
        if not row:
            self.fault(f"An entry couldn't be written to the log ({self.broken}).")
            return None
        for ear in self.ears:
            ear(row)
        return row

    @staticmethod
    def shown(row):
        d = {c: row[c] for c in COLUMNS}
        return {**d, "private": bool(d["private"]), "more": json.loads(d["more"]) if d["more"] else {}}

    def read(self, before=None, after=None, limit=100, group="", agent="", seq=None):
        """Newest first."""
        sql, args = "SELECT * FROM log WHERE 1=1", []
        for cond, val in (("id<?", before), ("id>?", after), ("seq=?", seq)):
            if val is not None:
                sql += " AND " + cond
                args.append(val)
        if agent:
            sql += " AND (agent=? OR who=?)"
            args += [agent, agent]
        if group in GROUPS:
            sql += f" AND what IN ({','.join('?' * len(GROUPS[group]))})"
            args += GROUPS[group]
        with self.st.cond:
            return [self.shown(r) for r in self.st.db.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, max(1, min(int(limit), 500))))]

    def check(self):
        """Whether every entry is as it was written. "log from" is the entry after which the person accepted it as it is."""
        try:
            return self._check()
        except (sqlite3.Error, ValueError, TypeError) as e:
            return {"ok": False, "count": 0, "at": None, "why": f"It can't be read ({type(e).__name__})."}

    def _check(self):
        with self.st.cond:
            start = self.st.setting("log from") or 0
            rows = self.st.db.execute("SELECT * FROM log WHERE id>=? ORDER BY id", (start,))
            before, n, want = "", 0, None
            for r in rows:
                if start and r["id"] == start:
                    before, want = r["mark"], start + 1
                    continue
                if r["id"] != (want or 1):
                    return {"ok": False, "count": n, "at": want or 1, "why": f"Entry {want or 1} is gone."}
                if mark(before, r) != r["mark"]:
                    return {"ok": False, "count": n, "at": r["id"], "why": f"Entry {r['id']} isn't as it was written."}
                before, want, n = r["mark"], r["id"] + 1, n + 1
            top = self.st.setting("log top")
            if top and [(want or 1) - 1, before] != top:
                return {"ok": False, "count": n, "at": want or 1, "why": f"The newest entries are gone, from {want or 1} on."}
            return {"ok": True, "count": n, "at": None, "why": ""}

    def accept(self):
        """The person has seen what was wrong. From here on it is checked again."""
        with self.st.cond:
            r = self.st.db.execute("SELECT id,mark FROM log ORDER BY id DESC LIMIT 1").fetchone()
            self.st.setting("log from", r["id"] if r else 0, tell=False)
            self.st.setting("log top", [r["id"], r["mark"]] if r else [0, ""], tell=False)

    def export(self):
        """A table for a spreadsheet, without messages. Of private ones it says only that there was one."""
        out = io.StringIO()
        w = csv.writer(out, lineterminator="\r\n")
        w.writerow(["entry", "time (UTC)", "what", "by", "agent", "message", "private", "text", "details"])
        # A spreadsheet takes a cell that begins like this for a formula.
        cell = lambda t: "'" + t if re.match(r"\s*[=+\-@\t]", t) else t
        last = 0
        while True:
            with self.st.cond:
                rows = self.st.db.execute("SELECT * FROM log WHERE id>? ORDER BY id LIMIT 2000", (last,)).fetchall()
            if not rows:
                return "\ufeff" + out.getvalue()
            for r in rows:
                last, hide = r["id"], r["private"]
                when = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(r["at"] / 1000))
                more = json.loads(r["more"] or "{}")
                if hide:
                    more = {k: v for k, v in more.items() if k in ("model", "first", "total", "wait", "line", "asker")}
                w.writerow([r["id"], when, r["what"], r["who"], r["agent"], r["seq"] or "", "yes" if hide else "", "(left out: private)" if hide and r["text"] else cell(guard.scrub(r["text"])),
                            cell("; ".join(f"{k}: {', '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in more.items()))])


def by(agent, what):
    """Who did it, for what the code desk writes down."""
    return OPERATOR if what in ("on", "off", "allowed", "not allowed", "pushed") else HUB if what in ("refused", "checked", "trouble", "not committed", "no answer", "went past", "review asked") else agent
