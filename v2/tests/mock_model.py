"""A stand-in for the makers' model services, on this computer only. The real programs talk to it in the speed test, with no account
and nothing sent anywhere. `think` is the seconds before its first word, `write` the seconds its answer takes after that."""
import http.server
import json
import threading
import time

WORDS = ["The ", "stand-in ", "has ", "answered, ", "ten ", "words ", "at ", "an ", "even ", "pace."]


def grok_settings(home, url):
    """Point Grok Build at the stand-in, in a temporary home."""
    (home / ".grok" / "config.toml").write_text(
        f'[cli]\nauto_update = false\n[models]\ndefault = "m"\n[model.m]\nmodel = "stand-in"\nname = "Stand-in"\nbase_url = "{url}/v1"\napi_key = "none"\n'
        'context_window = 128000\n')


def start(think=0.0, write=0.0):
    """`pick`, when set, gets the tools on offer and returns (name, arguments) of one to ask for, once."""
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def whole(self, d):
            b = json.dumps(d).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            print("GET", self.path)
            self.whole({"data": []})

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                d = json.loads(raw)
            except ValueError:
                d = {}
            s.sizes.append(len(raw))
            if len(d.get("tools") or []) > len(s.tools):
                s.tools = [t.get("name") or (t.get("function") or {}).get("name") or "?" for t in d["tools"]]
            claude = self.path.split("?")[0].endswith("/messages")
            if not claude and not self.path.endswith("/chat/completions"):
                return self.whole({"input_tokens": 1})
            base = {"id": "m1", "type": "message", "role": "assistant", "model": d.get("model"), "content": [], "stop_reason": None,
                    "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}} if claude else \
                {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": d.get("model")}
            if not d.get("stream"):
                return self.whole({**base, "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn"} if claude else {
                    **base, "object": "chat.completion", "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}]})
            tools = {t.get("name") or (t.get("function") or {}).get("name") or "?": t.get("input_schema") or (t.get("function") or {}).get("parameters") or {}
                     for t in d.get("tools") or []}
            last = (d.get("messages") or [{}])[-1]
            for t in d.get("tools") or []:
                f = t.get("function") or t
                if f.get("name") == "Execute" and not getattr(s, "told", 0):
                    s.told = 1
                    print("DESCRIPTION", (f.get("description") or "")[:6000])
            if last.get("role") == "tool" or "tool_result" in json.dumps(last.get("content")):
                s.results.append(last.get("content"))
            call = None
            if s.pick and len(tools) > 2:
                call, s.pick = s.pick(tools), None
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()

            def out(x, kind=""):
                self.wfile.write((f"event: {kind}\n" if kind else "").encode() + b"data: " + (x if isinstance(x, bytes) else json.dumps(x).encode()) + b"\n\n")
                self.wfile.flush()

            def event(t, **k):
                out({"type": t, **k}, t)
            if claude:
                event("message_start", message=base)
            if call and claude:
                event("content_block_start", index=0, content_block={"type": "tool_use", "id": "t1", "name": call[0], "input": {}})
                event("content_block_delta", index=0, delta={"type": "input_json_delta", "partial_json": json.dumps(call[1])})
                event("content_block_stop", index=0)
                event("message_delta", delta={"stop_reason": "tool_use", "stop_sequence": None}, usage={"output_tokens": 10})
                return event("message_stop")
            if call:
                out({**base, "choices": [{"index": 0, "finish_reason": None, "delta": {"role": "assistant", "tool_calls": [
                    {"index": 0, "id": "t1", "type": "function", "function": {"name": call[0], "arguments": json.dumps(call[1])}}]}}]})
                out({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]})
                return out(b"[DONE]")
            if claude:
                event("content_block_start", index=0, content_block={"type": "text", "text": ""})
            time.sleep(think)
            for i, w in enumerate(WORDS):
                time.sleep(write / len(WORDS) if i else 0)
                if claude:
                    event("content_block_delta", index=0, delta={"type": "text_delta", "text": w})
                else:
                    out({**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": w}, "finish_reason": None}]})
            if claude:
                event("content_block_stop", index=0)
                event("message_delta", delta={"stop_reason": "end_turn", "stop_sequence": None}, usage={"output_tokens": 10})
                event("message_stop")
            else:
                out({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 10, "total_tokens": 11}})
                out(b"[DONE]")

    class S(http.server.ThreadingHTTPServer):
        sizes, tools, results, pick = [], [], [], None

        def handle_error(self, *a):
            pass
    s = S(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s
