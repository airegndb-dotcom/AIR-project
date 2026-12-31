"""Stands in for the AI service: a small server that speaks its streaming format.

The tests give it the replies that come next. Started by hand it answers by itself, for the
journey in the browser: python -m offices.tests.ai_service 8300
"""

import json
import sys
import threading
import time
from contextlib import suppress
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

THINKING = {"type": "thinking", "thinking": "", "signature": "signed-by-the-stand-in"}
USAGE = {"input_tokens": 1000, "output_tokens": 100}


def text(words):
    return {"type": "text", "text": words}


def call(given, name="search_guides", number="toolu_1"):
    return {"type": "tool_use", "id": number, "name": name, "input": given}


@dataclass
class Reply:
    content: list = field(default_factory=list)
    stop: str | None = "end_turn"
    status: int = 200
    error: str = ""  # with a status, or in the middle of a reply that has 200
    usage: dict = field(default_factory=lambda: dict(USAGE))
    wait: float = 0  # before the first word
    pause: float = 0  # between the pieces
    hang: float = 0  # after the first words
    size: int = 20  # letters of a piece
    cut: bool = False  # ends without its last lines
    raw: bytes | None = None  # sent in place of all this


def search(words, **more):
    return Reply([THINKING, call({"words": words})], stop="tool_use", **more)


def say(words, **more):
    return Reply([text(words)], **more)


class Service:
    def __init__(self, port=0, choose=None):
        self.requests, self.headers, self.replies = [], [], []
        self.left = threading.Event()  # somebody closed the connection during a reply
        self.sent = 0  # pieces
        self.choose = choose or (lambda body: self.replies.pop(0))
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                service.requests.append(body)
                service.headers.append(dict(self.headers))
                try:
                    service.answer(self, service.choose(body))
                except (BrokenPipeError, ConnectionResetError):
                    service.left.set()
                    self.close_connection = True

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self):
        threading.Thread(
            target=self.server.serve_forever, args=(0.02,), daemon=True
        ).start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()

    def answer(self, http, reply):
        time.sleep(reply.wait)
        http.close_connection = True
        if reply.status != 200:
            data = json.dumps(self._error(reply.error)).encode()
            http.send_response(reply.status)
            http.send_header("Content-Type", "application/json")
            http.send_header("request-id", "req_standin")
            http.send_header("Content-Length", str(len(data)))
            http.end_headers()
            http.wfile.write(data)
            return
        http.send_response(200)
        http.send_header("Content-Type", "text/event-stream")
        http.send_header("request-id", "req_standin")
        http.send_header("Connection", "close")
        http.end_headers()
        if reply.raw is not None:
            http.wfile.write(reply.raw)
            return
        for event in self._events(reply):
            data = json.dumps(event, ensure_ascii=False)
            http.wfile.write(f"event: {event['type']}\ndata: {data}\n\n".encode())
            http.wfile.flush()
            self.sent += 1
            if event["type"] == "content_block_delta":
                time.sleep(reply.hang)
            time.sleep(reply.pause)

    def _error(self, kind):
        # A real one can quote what was sent. Ours must never pass that on.
        return {
            "type": "error",
            "error": {"type": kind, "message": "SECRET-FROM-SERVICE"},
        }

    def _events(self, reply):
        start = {**reply.usage, "output_tokens": 1}
        message = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "stand-in",
        }
        message |= {"content": [], "stop_reason": None, "stop_sequence": None}
        yield {"type": "message_start", "message": {**message, "usage": start}}
        yield {"type": "ping"}
        for index, block in enumerate(reply.content):
            empty, deltas = self._pieces(block, reply.size)
            yield {
                "type": "content_block_start",
                "index": index,
                "content_block": empty,
            }
            for delta in deltas:
                yield {"type": "content_block_delta", "index": index, "delta": delta}
            if reply.cut or reply.error:
                break
            yield {"type": "content_block_stop", "index": index}
        if reply.error:
            yield self._error(reply.error)
        if reply.cut or reply.error:
            return
        delta = {"stop_reason": reply.stop, "stop_sequence": None}
        usage = {"output_tokens": reply.usage["output_tokens"]}
        yield {"type": "message_delta", "delta": delta, "usage": usage}
        yield {"type": "message_stop"}

    def _pieces(self, block, size):
        def cut(whole):
            return [whole[i : i + size] for i in range(0, len(whole), size)]

        if block["type"] == "text":
            parts = [{"type": "text_delta", "text": p} for p in cut(block["text"])]
            return {**block, "text": ""}, parts
        if block["type"] == "tool_use":
            given = block["input"]
            whole = (
                given
                if isinstance(given, str)
                else json.dumps(given, ensure_ascii=False)
            )
            parts = [
                {"type": "input_json_delta", "partial_json": p} for p in cut(whole)
            ]
            return {**block, "input": {}}, parts
        parts = [{"type": "signature_delta", "signature": block["signature"]}]
        return {**block, "signature": ""}, parts


# ---- By itself, for the browser ----

ENGLISH = (
    "Only an officer can approve a lease.\n\n1. Open **Lease register** and click the "
    "number.\n2. Check the figures.\n3. Press **Approve and lock**. "
    "[[how-approving-locking-and-reopening]]\n\nIt is then locked. To change it, an officer "
    "reopens it with a reason. <img src=x onerror=alert(1)> [a link](https://example.com/)"
)
TAMIL = (
    "அலுவலர் மட்டுமே lease-ஐ approve செய்ய முடியும்.\n\n1. **Lease register**-ஐத் திறந்து, எண்ணை "
    "அழுத்துங்கள்.\n2. தொகைகளைச் சரிபார்க்கவும்.\n3. **Approve and lock** அழுத்துங்கள். "
    "[[how-approving-locking-and-reopening]]\n\nபிறகு அது பூட்டப்படும். மாற்ற வேண்டுமானால், "
    "அலுவலர் காரணம் எழுதி மீண்டும் திறக்க வேண்டும்."
)


def by_itself(body):
    said = [b for m in body["messages"] for b in m["content"]]
    last = body["messages"][-1]["content"][-1]
    question = [b["text"] for b in said if b["type"] == "text"][-1]
    if last["type"] == "tool_result":
        tamil = any("\u0b80" <= x <= "\u0bff" for x in question)
        return say(TAMIL if tamil else ENGLISH, pause=0.03, size=8)
    for word, reply in {
        "BUSY": Reply(status=529, error="overloaded_error"),
        "REFUSE": say("Part of it", stop="refusal"),
        "SLOW": say("One word after the other. " * 40, pause=0.2, size=6),
        "CUT": say("This answer is long", stop="max_tokens"),
    }.items():
        if word in question:
            return reply
    return search("approve lease lock officer", wait=0.3)


if __name__ == "__main__":
    with suppress(KeyboardInterrupt):
        Service(int(sys.argv[1]), by_itself).server.serve_forever()
