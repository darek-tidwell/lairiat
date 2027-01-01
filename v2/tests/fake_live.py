"""Stands in for an agent program that is kept open. `python fake_live.py claude|agy|grok ...`; words in the prompt pick what it does.
Each start is counted in <data>/starts-<mode>, so a test can tell one open program from many."""
import json, os, sys, time
mode, args = sys.argv[1], sys.argv[2:]
data = os.environ["LAIRIAT_DATA"]
sys.stdin.reconfigure(encoding="utf-8")


def say(d):
    print(json.dumps(d), flush=True)


def note(name, text):
    with open(os.path.join(data, name), "a", encoding="utf-8") as f:
        f.write(text + "\n")


if args[:2] == ["auth", "status"]:
    say({"loggedIn": not os.path.exists(os.path.join(data, "signed-out"))})
    sys.exit()
if args == ["models"]:
    print("gemini-4-neon-low\ngemini-helium-low\ngemini-helium-high")
    sys.exit()
if args == ["--version"]:
    print("9.9.9 (stand-in)")
    sys.exit()
if os.path.exists(os.path.join(data, "no-door")) and "--mcp-config" in args:
    print("loading the door", file=sys.stderr, flush=True)
    time.sleep(20)
note("starts-" + mode, json.dumps({"args": args, "keys": [k for k in os.environ if k.endswith("_API_KEY")]}))
if os.path.exists(os.path.join(data, "no-fast")) and ("haiku" in args or "low" in args):
    sys.exit("error: unknown option")
if os.path.exists(os.path.join(data, "broken")):
    sys.exit("the disk is full")
if mode == "agy" and os.path.exists(os.path.join(data, "signed-out")):
    print("authentication required: run agy login", file=sys.stderr)
    sys.exit(1)


def words(prompt):
    note("prompts-" + mode, json.dumps(prompt))
    last = prompt.rsplit("<message", 1)[-1]
    if "CRASH" in last and not os.path.exists(os.path.join(data, "crashed")):
        note("crashed", "1")
        sys.exit("segfault")
    if "CRASH-ALWAYS" in last:
        sys.exit("segfault again")
    if "MUTE" in last:
        print("waiting on C:\\Users\\someone\\x for someone@example.com", file=sys.stderr, flush=True)
        time.sleep(20)
    if "SLOW" in last:
        time.sleep(20)
    return f"{mode} says: ", "pong é"


if mode == "claude":
    for line in sys.stdin:
        if "NO-LIGHT" in line and "haiku" in args:
            say({"type": "result", "subtype": "success", "is_error": True, "result": "There's an issue with the selected model (haiku)."})
            continue
        if "QUEUE" in line:
            say({"type": "system", "subtype": "api_retry", "error": "overloaded", "error_status": 529})
            time.sleep(2)
        a, b = words(json.loads(line)["message"]["content"])
        if "LIMIT" in line:
            say({"type": "result", "subtype": "success", "is_error": True, "result": "You’ve hit your session limit"})
            continue
        say({"type": "system", "subtype": "init"})
        say({"type": "stream_event", "event": {"type": "message_start"}})
        say({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": a}}})
        time.sleep(0.3 if "STREAM" in line else 0)
        say({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": b}}})
        say({"type": "result", "subtype": "success", "is_error": False, "result": a + b})
elif mode == "agy":
    say({"event": "init", "init": {}})
    for n, line in enumerate(sys.stdin):
        a, b = words(json.loads(line)["message"]["content"])
        for t in (a, b):
            say({"event": "step_update", "step_update": {"step_index": n, "step_type": "agent_response", "state": "ACTIVE", "text_delta": t}})
        say({"event": "result", "result": {"status": "SUCCESS", "response": a + b}})
else:
    for line in sys.stdin:
        d = json.loads(line)
        m, i = d.get("method"), d.get("id")
        if m == "initialize":
            say({"jsonrpc": "2.0", "id": i, "result": {"protocolVersion": 1}})
        elif m == "session/new":
            out = os.path.exists(os.path.join(data, "signed-out"))
            say({"jsonrpc": "2.0", "id": i, **({"error": {"code": -32000, "message": "Authentication required", "data": "no auth method"}} if out else {"result": {"sessionId": "s1"}})})
        elif m == "session/prompt":
            a, b = words(d["params"]["prompt"][0]["text"])
            for title, given in (("lairiat__hub_ask", {"tool_name": "lairiat__hub_ask"}), ("run_terminal_cmd", {"command": "lairiat__hub_ask; calc"})):
                say({"jsonrpc": "2.0", "id": title, "method": "session/request_permission", "params": {"toolCall": {"title": title, "rawInput": given}, "options": [
                    {"optionId": "y", "kind": "allow_once"}, {"optionId": "n", "kind": "reject_once"}]}})
                note("permissions", title + " " + json.loads(sys.stdin.readline())["result"]["outcome"]["optionId"])
            for t in (a, b):
                say({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": t}}}})
            say({"jsonrpc": "2.0", "id": i, "result": {"stopReason": "end_turn"}})
