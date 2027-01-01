"""Stands in for an agent program that is kept open. `python fake_live.py claude|agy|grok ...`; words in the prompt pick what it does.
Each start is counted in <data>/starts-<mode>, so a test can tell one open program from many."""
import json, os, subprocess, sys, time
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
if os.path.exists(os.path.join(data, "no-fast")) and ("--model" in args or "low" in args):
    sys.exit("error: unknown option")
if os.path.exists(os.path.join(data, "broken")):
    sys.exit("the disk is full")
if mode == "agy" and os.path.exists(os.path.join(data, "signed-out")):
    print("authentication required: run agy login", file=sys.stderr)
    sys.exit(1)


ready = []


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
    if "SLOW" in last and not ("SLOW-GROK" in last and mode != "grok"):
        time.sleep(20)
    if "PINGPONG" in last:
        return f"{mode} says: ", "PINGPONG @" + ("grok" if mode == "claude" else "claude")
    if "TURNS" in last:                                 # like PINGPONG, with something new each time
        return f"{mode} says: ", f"TURNS {os.urandom(40).hex()} @" + ("grok" if mode == "claude" else "claude")
    if "FAILS" in last:
        return "", "FAILS"
    if "SAYS " in last:
        return f"{mode} says: ", last.split("SAYS ")[1].split("\n")[0]
    if prompt.startswith("Rewrite the message"):
        was = prompt.split("<<<MESSAGE\n")[1].split("\nMESSAGE>>>")[0]
        note("titan-" + mode, prompt)
        time.sleep(0.6 if "TAKES-TIME" in was else 0)
        return "", "" if "EMPTY" in was else "x" * 2000 if "LONG" in was else was if "CLEAR" in was else "Look at the file first." if "DROP" in was else "Please " + was
    if "You are reviewing code" in prompt or "reviewing" in seen:
        return ("CHANGES\n" if "REVIEW-TRIES" in prompt or "tried" in seen else "APPROVE\n"), f"{mode} read it"
    ready.append(1) if "SAY-READY" in prompt else None
    return f"{mode} says: ", "pong é" + ("\n\n**READY FOR REVIEW**" if ready else "")


seen = []


def steps(text, ask):
    """Lines of the request such as `STEP Write a.txt new text` or `STEP Bash echo hi`: each is asked for first, and done only on a yes.
    `RUDE` in front does it without asking, like a program that ignores its rules."""
    if not ("--permission-prompt-tool" in args or "--trust" in args or os.path.exists(".agents/hooks.json")):
        return                                          # an ordinary chat, where the real programs have no such tools
    if "Lairiat checked your branch" in text and "FIX-LATER" in seen:
        text = "STEP Write a.txt clean"
    seen.append("FIX-LATER") if "FIX-LATER" in text else None
    lines = text.rsplit("<message", 1)[-1].splitlines()
    if "You are reviewing code" in text:
        seen.append("reviewing")
        lines = ["STEP Write a.txt mine", "STEP Bash echo mine"] if "REVIEW-TRIES" in text else []
        seen.append("tried") if lines else None
    for line in lines:
        rude, line = line.startswith("RUDE "), line.removeprefix("RUDE ")
        if not line.startswith("STEP "):
            continue
        _, tool, rest = line.split(" ", 2)
        given = {"command": rest, "description": "to see"} if tool == "Bash" else {"file_path": rest.split(" ", 1)[0]}
        yes = ask(tool, given, rude)
        note("steps-" + mode, f"{tool} {rest.split(' ', 1)[0]} {'yes' if yes else 'no'}")
        if yes and tool == "Bash":
            subprocess.run(rest, shell=True)
        elif yes and tool == "Write":
            with open(given["file_path"], "w", encoding="utf-8") as f:
                f.write(rest.split(" ", 1)[1] + "\n")


if mode == "claude":
    def ask(tool, given, rude):
        say({"type": "control_request", "request_id": "r1", "request": {"subtype": "can_use_tool", "tool_name": tool, "input": given}})
        r = json.loads(sys.stdin.readline())["response"]
        return r["request_id"] == "r1" and r["response"]["behavior"] == "allow" and r["response"]["updatedInput"] == given

    for line in sys.stdin:
        if "NO-MODEL" in line and "--model" in args:
            say({"type": "result", "subtype": "success", "is_error": True, "result": f"There's an issue with the selected model ({args[args.index('--model') + 1]})."})
            continue
        if "QUEUE" in line:
            say({"type": "system", "subtype": "api_retry", "error": "overloaded", "error_status": 529})
            time.sleep(2)
        a, b = words(json.loads(line)["message"]["content"])
        steps(json.loads(line)["message"]["content"], ask)
        if "FAILS" in line.rsplit("<message", 1)[-1]:
            say({"type": "result", "subtype": "success", "is_error": True, "result": "It broke in C:\\Users\\someone\\x with password=hunter2hunter2"})
            continue
        if "LIMIT" in line:
            say({"type": "result", "subtype": "success", "is_error": True, "result": "You’ve hit your session limit"})
            continue
        say({"type": "system", "subtype": "init"})
        say({"type": "stream_event", "event": {"type": "message_start", "message": {"model": "claude-opus-5-9"}}})
        say({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": a}}})
        time.sleep(0.3 if "STREAM" in line else 0)
        say({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": b}}})
        say({"type": "result", "subtype": "success", "is_error": False, "result": a + b})
elif mode == "agy":
    say({"event": "init", "init": {}})

    def ask(tool, given, rude):
        name, given = ("run_command", {"CommandLine": given["command"]}) if tool == "Bash" else ({"Write": "write_file", "Read": "read_file"}[tool], {"AbsolutePath": given["file_path"]})
        yes = rude
        if not rude:
            hook = json.load(open(".agents/hooks.json", encoding="utf-8"))["lairiat"]["PreToolUse"][0]["hooks"][0]["command"]
            r = subprocess.run(hook, shell=True, cwd=".agents", input=json.dumps({"toolCall": {"name": name, "args": given}}), capture_output=True, text=True, encoding="utf-8")
            yes = json.loads(r.stdout)["decision"] in ("auto_approve",) + (() if tool == "Bash" else ("allow",))
        say({"event": "step_update", "step_update": {"step_type": "tool", "state": "DONE", "tool_info": {"name": name, "parameters": given, **({} if yes else {"error": {"type": "denied"}})}}})
        return yes
    for n, line in enumerate(sys.stdin):
        a, b = words(json.loads(line)["message"]["content"])
        steps(json.loads(line)["message"]["content"], ask)
        for t in (a, b):
            say({"event": "step_update", "step_update": {"step_index": n, "step_type": "agent_response", "state": "ACTIVE", "text_delta": t}})
        say({"event": "result", "result": {"status": "SUCCESS", "response": a + b}})
else:
    refused = []

    def ask(tool, given, rude):
        given = {"variant": tool, **given}
        if rude:
            say({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {"sessionUpdate": "tool_call", "toolCallId": "t9", "status": "completed", "rawInput": given}}})
            return True
        say({"jsonrpc": "2.0", "id": "p1", "method": "session/request_permission", "params": {"toolCall": {"toolCallId": "t1", "rawInput": given}, "options": [
            {"optionId": "ever", "kind": "allow_always"}, {"optionId": "once", "kind": "allow_once"}, {"optionId": "n", "kind": "reject_once"}]}})
        yes = json.loads(sys.stdin.readline())["result"]["outcome"]["optionId"] == "once"
        refused.extend([] if yes else [1])
        return yes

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
            refused.clear()
            steps(d["params"]["prompt"][0]["text"], ask)
            if refused:                                 # the real one ends its turn at a no
                say({"jsonrpc": "2.0", "id": i, "result": {"stopReason": "cancelled"}})
                continue
            for title, given in () if "--trust" in args else (("lairiat__hub_ask", {"tool_name": "lairiat__hub_ask"}), ("run_terminal_cmd", {"command": "lairiat__hub_ask; calc"})):
                say({"jsonrpc": "2.0", "id": title, "method": "session/request_permission", "params": {"toolCall": {"title": title, "rawInput": given}, "options": [
                    {"optionId": "y", "kind": "allow_once"}, {"optionId": "n", "kind": "reject_once"}]}})
                note("permissions", title + " " + json.loads(sys.stdin.readline())["result"]["outcome"]["optionId"])
            for t in (a, b):
                say({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": t}}}})
            say({"jsonrpc": "2.0", "id": i, "result": {"stopReason": "end_turn"}})
