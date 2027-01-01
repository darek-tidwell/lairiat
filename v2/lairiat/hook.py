"""Hooks: Claude Code runs these at fixed moments, so a session catches up without being told to look.

  start  a session opens: it is told what is waiting and which memory pages exist
  stop   a session is about to go idle: if a request is waiting, it is handed over and the session keeps going
"""
import json
import os
import sys
from pathlib import Path

from .client import Client, HubDown, HubError


def main(agent, moment):
    if os.environ.get("LAIRIAT_LIVE"):
        return                                   # opened by the hub, which gives it its requests itself
    if os.environ.get("GROK_HOOK_EVENT") or os.environ.get("GROK_SESSION_ID"):
        return                                   # Grok Build runs Claude Code's hooks too, and would take Claude's requests as Claude
    try:
        given = json.loads(sys.stdin.read().lstrip("\ufeff") or "{}")
    except ValueError:
        given = {}
    try:
        here = given.get("cwd") or os.getcwd()
        c = Client(agent, who={"X-Lairiat-Parent": os.getppid(), "X-Lairiat-Where": here})
        if moment == "start":
            text = c.call("GET", "/api/brief", timeout=5)["brief"]
            print(json.dumps({"hookSpecificOutput": {"hookEventName": given.get("hook_event_name") or "SessionStart", "additionalContext": text}}))
        else:
            d = c.wait(0, claim=True, how="hook")
            if d["requests"]:
                print(json.dumps({"decision": "block", "reason": d["brief"] + "\nAnswer with the hub_reply tool. Without it, run: "
                                  f"\"{sys.executable}\" \"{Path(__file__).resolve().parent.parent}\" reply --agent {agent} <request number> \"<text>\""}))
    except (HubDown, HubError):
        pass                                     # the hub being off must never get in the way of a session
