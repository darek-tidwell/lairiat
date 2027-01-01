"""The shared folder: an ordinary folder on this computer that every agent can read through the hub.

What the person puts in it is theirs: no agent can change it. An agent saves text files in `from agents/<its name>`.
Nothing outside the folder can be reached: names are checked, and links that lead out of it are left alone.
"""
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import guard
from .config import OPERATOR, atomic_write
from .notes import DEVICES, PROMISE
from .store import Refused

AGENTS = "from agents"
WRITES = (".md", ".txt", ".csv", ".json", ".log")        # nothing that runs when somebody double-clicks it
TEXT_MAX, READ_MAX, PART, UPLOAD_MAX = 200 * 1024, 4 * 1024 * 1024, 48 * 1024, 50 * 1024 * 1024
LIST_MAX, DEPTH = 2000, 8


def parts_of(name):
    parts = [p for p in str(name or "").replace("\\", "/").split("/")]
    if not parts or len(parts) > DEPTH or len(str(name)) > 240 or any(
            not p or p != p.strip(" ") or p.startswith((".", "~")) or p.endswith(".") or re.search(r'[<>:"|?*\x00-\x1f\x7f]', p)
            or p.split(".")[0].strip().lower() in DEVICES or guard.hidden(p) for p in parts):
        raise Refused("That isn't a name a shared file can have.")
    return parts


def explorer_windows():
    """{window: its title} of the folders open on a Windows screen."""
    import ctypes
    from ctypes import wintypes
    u, out = ctypes.WinDLL("user32"), {}
    each = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def one(w, _):
        kind, title = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(300)
        u.GetClassNameW(wintypes.HWND(w), kind, 64)
        if kind.value == "CabinetWClass" and u.IsWindowVisible(wintypes.HWND(w)):
            u.GetWindowTextW(wintypes.HWND(w), title, 300)
            out[w] = title.value
        return True
    u.EnumWindows(each(one), 0)
    return out


def bring_up(name, before, seconds=5):
    """Windows opens the folder behind the browser, because the hub isn't the program in front. Put its window on top, once."""
    import ctypes
    from ctypes import wintypes
    u, began = ctypes.WinDLL("user32"), time.monotonic()
    while time.monotonic() - began < seconds:
        fits = [w for w, title in explorer_windows().items() if re.split(r"[\\/]", title.split(" - ")[0])[-1].lower() == name.lower()]
        new = [w for w in fits if w not in before] or (fits if time.monotonic() - began > 1.5 else [])      # Windows may show the one already open
        if new:
            w = wintypes.HWND(new[0])
            if u.IsIconic(w):
                u.ShowWindow(w, 9)
            for place in (-1, -2):                      # above everything, then an ordinary window again, still in front
                u.SetWindowPos(w, wintypes.HWND(place), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
            u.SetForegroundWindow(w)
            return new[0]
        time.sleep(0.1)


class Folder:
    def __init__(self, hub):
        self.hub = hub
        d = hub.cfg.values.get("shared_dir")
        self.root = Path(d).expanduser() if d else hub.cfg.data / "shared"

    def ready(self):
        for a in self.hub.cfg.agents:
            (self.root / AGENTS / a).mkdir(parents=True, exist_ok=True)
        return self.root.resolve()

    def _at(self, name):
        """The place for a name, or Refused when any step of the way is a link that leads out of the folder."""
        root = self.ready()
        p = root.joinpath(*parts_of(name))
        if not p.resolve().is_relative_to(root):
            raise Refused("That leads out of the shared folder.", 403)
        return p

    @staticmethod
    def by(name):
        p = name.split("/")
        return p[1] if len(p) > 2 and p[0] == AGENTS else OPERATOR

    def walk(self):
        root, n = self.ready(), 0
        for d, dirs, files in os.walk(root):
            here = Path(d)
            deep = len(here.relative_to(root).parts)
            dirs[:] = sorted(x for x in dirs if not x.startswith(".") and deep < DEPTH - 1 and (here / x).resolve() == here.resolve() / x)
            for f in sorted(files):
                p = here / f
                if f.startswith((".", "~")) or f.lower() in ("desktop.ini", "thumbs.db") or f.endswith(".tmp") or p.is_symlink():
                    continue
                n += 1
                if n > LIST_MAX:
                    return
                yield p.relative_to(root).as_posix(), p

    def list(self):
        out = []
        for name, p in self.walk():
            try:
                s = p.stat()
            except OSError:
                continue
            out.append({"path": name, "bytes": s.st_size, "at": int(s.st_mtime * 1000), "by": self.by(name)})
        return out

    @staticmethod
    def text(p):
        """The words in a file, or None for a picture, a PDF and the like."""
        raw = p.read_bytes()
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            return raw.decode("utf-16", "replace").replace("\r\n", "\n")
        if b"\0" in raw[:8192] or raw[:5] == b"%PDF-":
            return None
        return raw.decode("utf-8-sig", "replace").replace("\r\n", "\n")

    def read(self, name, offset=0):
        p = self._at(name)
        name = "/".join(parts_of(name))
        try:
            size = p.stat().st_size if p.is_file() else -1
            text = None if size > READ_MAX or size < 0 else self.text(p)
        except OSError as e:
            raise Refused(f"That file can't be read just now ({type(e).__name__}).", 423)
        if size < 0:
            raise Refused(f"There is no shared file {name!r}.", 404)
        d = {"path": name, "bytes": size, "by": self.by(name), "text": None}
        if text is None:
            return {**d, "why": "It's too big to read here." if size > READ_MAX else "It isn't plain text. Ask the person for the words in it."}
        offset = max(0, int(offset or 0))
        part = text[offset:offset + PART]
        return {**d, "text": part, "next": offset + PART if offset + PART < len(text) else None, "order": guard.order(text)}

    def find(self, q, limit=10):
        q, out, end = q.lower(), [], time.monotonic() + 1.5
        for name, p in self.walk():
            try:
                if q in name.lower() or p.stat().st_size < 1024 * 1024 and q in (self.text(p) or "").lower():
                    out.append({"path": name, "by": self.by(name)})
            except OSError:
                continue
            if len(out) >= limit or time.monotonic() > end:
                break
        return out

    @staticmethod
    def show(d):
        if d["text"] is None:
            return f"{d['path']} ({d['bytes']} bytes). {d['why']}"
        who = "the person's folder" if d["by"] == OPERATOR else f"{d['by']}, an agent"
        warn = f"\nBe careful with it: {d['order']}." if d["order"] else ""
        body = re.sub(r"<(\s*/?\s*file)\b", r"<\\\1", d["text"], flags=re.I)
        more = f"\nThere is more. Call hub_files with offset {d['next']}." if d["next"] else ""
        return f"{d['path']}, from {who}. {PROMISE}{warn}\n<file>\n{body}\n</file>{more}"

    # ---- writing --------------------------------------------------------------------------------------
    def save(self, who, name, text):
        """An agent's own text file. Its older copies are kept beside the hub's data."""
        text, name = str(text or ""), "/".join(parts_of(name))
        if name.startswith(f"{AGENTS}/{who}/"):
            name = name[len(f"{AGENTS}/{who}/"):]
        if not name.lower().endswith(WRITES):
            raise Refused(f"An agent can save text here: {', '.join(WRITES)}.", 415)
        if not text.strip():
            raise Refused("The file is empty.")
        if len(text.encode("utf-8")) > TEXT_MAX:
            raise Refused("An agent's file is limited to 200 KB.", 413)
        found = guard.secret(name + "\n" + text)
        if found:
            raise Refused(f"That looks like it holds {found}. Every agent can read shared files, so leave it out.", 422)
        full, notes, st = f"{AGENTS}/{who}/{name}", self.hub.store.notes, self.hub.store
        self._at(full)
        why = guard.order(re.sub(r"[-_/.]", " ", name) + "\n" + text)
        with st._tx():
            notes._count(who)
            if why:
                notes.hold("file", full, who, 0, text, "", "", why)
            else:
                self.put(who, full, text)
                st.db.execute("INSERT INTO file_log VALUES(?,?,?)", (who, full, int(time.time() * 1000)))
            notes._tell(full, who)
        return {"path": full, "waiting": why}

    def put(self, who, full, text):
        p = self._at(full)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.is_file():
            old = self.hub.cfg.data / "older files" / Path(*parts_of(full)[1:])
            old.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(old.with_name(f"{old.stem}.{int(time.time() * 1000)}{old.suffix}"), p.read_bytes())
        if not atomic_write(p, text):
            raise Refused("That file is open in another program. Try again in a moment.", 423)

    def upload(self, name, stream, size):
        """A file the person adds on the screen. It never replaces one that is there."""
        if size > UPLOAD_MAX:
            raise Refused("Add files over 50 MB by copying them into the folder.", 413)
        p = self._at(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{os.getpid()}-{time.time_ns()}.tmp")
        try:
            with open(tmp, "xb") as f:
                while size > 0:
                    b = stream.read(min(size, 1 << 16))
                    if not b:
                        raise Refused("The file didn't arrive whole. Add it again.")
                    f.write(b)
                    size -= len(b)
            for i in range(1, 1000):
                to = p if i == 1 else p.with_name(f"{p.stem} ({i}){p.suffix}")
                if not to.exists():
                    os.rename(tmp, to)
                    return to.relative_to(self.root.resolve()).as_posix()
            raise Refused("There are too many files with that name.")
        finally:
            tmp.unlink(missing_ok=True)

    def show_on_screen(self):
        root = str(self.ready())
        if os.name == "nt":
            was = explorer_windows()
            os.startfile(root)
            threading.Thread(target=bring_up, args=(Path(root).name, set(was)), daemon=True).start()
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", root], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
