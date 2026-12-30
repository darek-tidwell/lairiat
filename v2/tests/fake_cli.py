"""Stands in for `claude mcp add|remove` and `grok mcp add|remove` in the setup tests."""
import json
import os
import re
import sys
from pathlib import Path

who, _, verb, *rest = sys.argv[1:]
home = Path(os.path.expanduser("~"))
rest = [a for i, a in enumerate(rest) if a != "--scope" and (i == 0 or rest[i - 1] != "--scope")]
name, cmd = rest[0], rest[2:]
if who == "claude":
    p = home / ".claude.json"
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    servers = d.setdefault("mcpServers", {})
    if verb == "add":
        if name in servers:
            sys.exit(f"MCP server {name} already exists in user config")
        servers[name] = {"type": "stdio", "command": cmd[0], "args": cmd[1:], "env": {}}
    else:
        del servers[name]
    p.write_text(json.dumps(d), encoding="utf-8")
else:
    p = home / ".grok" / "config.toml"
    p.parent.mkdir(exist_ok=True)
    t = p.read_text(encoding="utf-8") if p.exists() else ""
    if verb == "add":
        t += f"\n[mcp_servers.{name}]\ncommand = {json.dumps(cmd[0])}\nargs = {json.dumps(cmd[1:])}\nenabled = true\n"
    else:
        t = re.sub(r"\n\[mcp_servers\.%s\][^\[]*(\[[^\]\n]*\][^\[]*)?" % name, "\n", t)
    p.write_text(t, encoding="utf-8")
