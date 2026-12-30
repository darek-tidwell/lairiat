"""Stands in for a real agent program in the tests. Modes: claude, agy, grok, fail, slow, tree."""
import json, os, sys, time
mode, args = sys.argv[1], sys.argv[2:]
if mode == "slow":
    time.sleep(30)
if mode == "fail":
    print("usage limit reached", file=sys.stderr); sys.exit(1)
if mode == "agy":
    prompt = json.loads(sys.stdin.readline())["message"]["content"]
elif mode == "grok":
    prompt = open(args[args.index("--prompt-file") + 1], encoding="utf-8").read()
else:
    prompt = sys.stdin.buffer.read().decode("utf-8")
seen = os.path.join(os.environ["LAIRIAT_DATA"], f"seen-{mode}.json")
json.dump({"args": args, "prompt": prompt, "cwd": os.getcwd()}, open(seen, "w", encoding="utf-8"))
text = f"{mode} says: pong é"
if mode == "agy":
    print(json.dumps({"event": "init"})); print(json.dumps({"event": "result", "result": {"conversation_id": "conv-1", "status": "SUCCESS", "response": text}}))
elif mode == "grok":
    print(json.dumps({"text": text, "sessionId": "g-1"}))
else:
    print(json.dumps({"type": "result", "is_error": False, "result": text, "session_id": "c-1"}))
