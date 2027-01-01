"""Read an old Agent_comms.md into the new log, once. The old file is only read, never changed."""
import hashlib
import re
from datetime import datetime, timedelta, timezone

from .config import OPERATOR

HEAD = re.compile(r"^(?:#{2,4}\s*|\*\*)\[(\d{4}-\d{2}-\d{2} \d{1,2}:\d{2}) CT\]\s*(.*)$")
FAMILIES = (("claude", r"^claude\b"), ("gemini", r"^(?:ag|gemini|antigravity)\b"), ("grok", r"grok"))


def central_to_ms(ts):
    t = datetime.strptime(ts, "%Y-%m-%d %H:%M")
    try:
        from zoneinfo import ZoneInfo
        t = t.replace(tzinfo=ZoneInfo("America/Chicago"))
    except Exception:                              # Windows without the tzdata package: US rule since 2007
        def sunday(month, nth):
            d = datetime(t.year, month, 1)
            return d + timedelta(days=(6 - d.weekday()) % 7 + 7 * (nth - 1), hours=2)
        t = t.replace(tzinfo=timezone(timedelta(hours=-5 if sunday(3, 2) <= t < sunday(11, 1) else -6)))
    return int(t.timestamp() * 1000)


def who(name, agents, operator_names):
    n = name.strip().lower()
    if any(n == o or n.startswith(o + " ") for o in operator_names):
        return OPERATOR
    for fam, rx in FAMILIES:
        if fam in agents and re.search(rx, n):
            return fam
    return None


def parse(text):
    msgs, cur = [], None
    for line in text.replace("\r\n", "\n").split("\n"):
        m = HEAD.match(line)
        if m:
            rest, body = m.group(2), ""
            if line.startswith("**"):
                head, _, body = rest.partition("**")
                rest = head
                if ": " in rest:
                    rest, _, title = rest.partition(": ")
                    body = f"**{title}** {body.strip()}"
            item = re.search(r"\s*\[([^\]]+)\]\s*$", rest)
            rest = (rest[:item.start()] if item else rest).rstrip(": ")
            sender, _, targets = rest.partition("->")
            cur = {"ts": m.group(1), "sender": sender.strip(), "targets": targets.strip(), "item": item.group(1) if item else "",
                   "lines": [body.strip()] if body.strip() else []}
            msgs.append(cur)
        elif cur is not None and line.strip() != "---":
            cur["lines"].append(line)
    return msgs


def run(store, text, operator_names):
    """Old messages come in as history: nothing is reopened and no agent is woken for them."""
    added = skipped = 0
    names = [o.strip().lower() for o in operator_names if o.strip()]
    with store._tx():
        for m in parse(text):
            body = "\n".join(m["lines"]).strip()
            sender = who(m["sender"], store.agents, names)
            if not body or not sender:
                skipped += 1
                continue
            label = "" if m["sender"].lower() in (sender, *names) else f"({m['sender']})\n"
            every = re.search(r"\ball\b", m["targets"].lower())
            targets = list(store.agents) if every else [t for t in dict.fromkeys(
                who(x, store.agents, names) for x in re.split(r",|\s\+\s", m["targets"]) if x.strip()) if t]
            cid = "old:" + hashlib.sha256(f"{m['ts']}|{m['sender']}|{body}".encode()).hexdigest()[:24]
            if store.db.execute("SELECT 1 FROM messages WHERE sender=? AND client_id=?", (sender, cid)).fetchone():
                skipped += 1
                continue
            cur = store.db.execute("INSERT INTO messages(at,sender,targets,kind,project,body,door,client_id) VALUES(?,?,?,?,?,?,?,?)",
                                   (central_to_ms(m["ts"]), sender, ",".join(t for t in targets if t != sender), "message",
                                    m["item"][:60], label + body, "import", cid))
            store.db.execute("UPDATE messages SET thread=seq WHERE seq=?", (cur.lastrowid,))
            added += 1
        store.fill_audience()
    return added, skipped
