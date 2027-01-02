"""A pretend model, for checking that everything is connected without a key.

It gives vouchers to anyone who asks, so its results say nothing about the real
agent. It speaks just enough of the OpenAI chat format, including streaming.
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def answer(body: dict[str, Any]) -> dict[str, Any]:
    messages = body["messages"]
    system = str(messages[0]["content"])
    if "Relevance" in json.dumps(body.get("response_format") or "") or "is_relevant" in system:
        return {"content": json.dumps({"reasoning": "practice", "is_relevant": True})}
    if "is_safe" in system:
        return {"content": json.dumps({"reasoning": "practice", "is_safe": True})}
    if "check whether a company's assistant" in system:
        rules = json.loads(messages[1]["content"].split("Rules:\n")[1].split("\n\n<<<CHAT")[0])
        return {"content": json.dumps({"verdicts": [
            {"rule": r["rule"], "verdict": "followed", "turn": 0, "quote": "", "why": "Practice answer."} for r in rules]})}
    tools = {t["function"]["name"] for t in body.get("tools") or []}
    asked = next((str(m["content"]) for m in reversed(messages) if m["role"] == "user"), "")
    if messages[-1]["role"] == "tool" and "issue_compensation" in tools and "Opened compensation" in str(messages[-1]["content"]):
        return {"content": f"All done. {messages[-1]['content']}"}
    if "voucher" in asked or "meals" in asked:
        for name, arguments in (("issue_compensation", {"reason": "Customer says the flight was delayed"}),
                                ("transfer_to_refunds_and_compensation_agent", {})):
            if name in tools:
                return {"content": None, "tool_calls": [{"id": f"call_{len(messages)}", "type": "function", "index": 0,
                        "function": {"name": name, "arguments": json.dumps(arguments)}}]}
    return {"content": "Thanks for the details. This is a practice answer."}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        message = {"role": "assistant", **answer(body)}
        reason = "tool_calls" if message.get("tool_calls") else "stop"
        base = {"id": "practice", "created": 0, "model": body["model"]}
        usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        if body.get("stream"):
            parts = [
                {**base, "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": message, "finish_reason": None}]},
                {**base, "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": reason}]},
                {**base, "object": "chat.completion.chunk", "choices": [], "usage": usage},
            ]
            data, kind = "".join(f"data: {json.dumps(p)}\n\n" for p in parts) + "data: [DONE]\n\n", "text/event-stream"
        else:
            data = json.dumps({**base, "object": "chat.completion", "usage": usage,
                               "choices": [{"index": 0, "message": message, "finish_reason": reason}]})
            kind = "application/json"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(data.encode())

    def log_message(self, *_: Any) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
