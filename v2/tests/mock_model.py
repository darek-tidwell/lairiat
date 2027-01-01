"""A stand-in for the makers' model services, on this computer only. The real programs talk to it in the speed test, with no account
and nothing sent anywhere. `think` is the seconds before its first word, `write` the seconds its answer takes after that."""
import http.server
import json
import threading
import time

WORDS = ["The ", "stand-in ", "has ", "answered, ", "ten ", "words ", "at ", "an ", "even ", "pace."]


def start(think=0.0, write=0.0):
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
        sizes, tools = [], []

        def handle_error(self, *a):
            pass
    s = S(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s
