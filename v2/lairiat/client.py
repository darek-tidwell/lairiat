"""A small client for the hub. Agents' tools and the command line use it; it finds the port and key by itself."""
import http.client
import json
import os
from urllib.parse import quote, urlencode

from .config import Config


class HubDown(Exception):
    pass


class HubError(Exception):
    def __init__(self, status, data):
        super().__init__(data.get("error") or f"HTTP {status}")
        self.status, self.data = status, data


class Client:
    def __init__(self, name, cfg=None, who=None):
        """`who` says which open session this is, as headers: see mcp.py and hook.py."""
        self.who = {k: quote(str(v)) for k, v in (who or {}).items() if v}
        self.cfg = cfg or Config()
        if name not in self.cfg.agents:
            raise SystemExit(f"There is no agent called {name!r} in {self.cfg.path}.")
        self.name, self.port, self.key = name, int(os.environ.get("LAIRIAT_PORT") or self.cfg["port"]), self.cfg.key(name)

    def call(self, method, path, query=None, body=None, timeout=30):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            c.request(method, path + ("?" + urlencode(query) if query else ""),
                      json.dumps(body or {}).encode() if method != "GET" else None,
                      {"Authorization": "Bearer " + self.key, "Content-Type": "application/json", **self.who})
            r = c.getresponse()
            d = json.loads(r.read().decode("utf-8") or "{}")
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise HubDown(f"The Lairiat hub isn't answering on port {self.port}. Start it on this computer first. ({type(e).__name__})")
        finally:
            c.close()
        if r.status >= 400:
            raise HubError(r.status, d)
        return d

    def wait(self, seconds, claim=True, how="cli", brief=True):
        return self.call("GET", "/api/wait", {"timeout": seconds, "claim": int(claim), "how": how, "brief": int(brief)}, timeout=seconds + 15)

    def send(self, to, body, **kw):
        return self.call("POST", "/api/messages", body={"to": to, "body": body, **kw})

    def move(self, seq, state, **kw):
        return self.call("POST", f"/api/requests/{int(seq)}/{state}", body=kw)

    def page(self, path):
        return self.call("GET", "/api/memory/" + quote(path))

    def save_page(self, path, body, if_version, source="", check_by=""):
        return self.call("PUT", "/api/memory/" + quote(path), body={"body": body, "if_version": if_version, "source": source, "check_by": check_by})

    def file(self, path, offset=0):
        return self.call("GET", "/api/files/" + quote(path), {"offset": int(offset or 0)})

    def save_file(self, name, text):
        return self.call("POST", "/api/files", body={"name": name, "text": text})
