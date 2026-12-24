"""OpenAIChat against a small local server, so the real HTTP traffic is what gets tested."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from askdb.llm import DailyLimitReached, OpenAIChat, ToolCall, TooLong


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            server.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            status, body = server.answer
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.requests = []
    server.url = f"http://127.0.0.1:{server.server_port}/v1"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


def completion(content=None, tool_calls=None):
    return 200, {"id": "1", "object": "chat.completion", "created": 0, "model": "m",
                 "choices": [{"index": 0, "finish_reason": "stop",
                              "message": {"role": "assistant", "content": content, "tool_calls": tool_calls}}],
                 "usage": {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19}}


def test_asks_at_temperature_zero_and_counts_tokens(server):
    server.answer = completion("hello")
    chat = OpenAIChat(server.url, "m", extra_body={"chat_template_kwargs": {"enable_thinking": False}})
    reply = chat.ask([{"role": "user", "content": "hi"}])
    sent = server.requests[0]
    assert (sent["model"], sent["temperature"]) == ("m", 0)
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}
    assert "tools" not in sent
    assert (reply.text, reply.tool_calls, reply.tokens_in, reply.tokens_out) == ("hello", [], 12, 7)


def test_reads_tool_calls_and_flags_broken_ones(server):
    server.answer = completion(tool_calls=[
        {"id": "a", "type": "function", "function": {"name": "run_sql", "arguments": '{"sql": "SELECT 1"}'}},
        {"id": "b", "type": "function", "function": {"name": "run_sql", "arguments": '{"sql": "SELE'}},
        {"id": "c", "type": "function", "function": {"name": "submit", "arguments": ""}}])
    reply = OpenAIChat(server.url, "m").ask([{"role": "user", "content": "hi"}], tools=[{"type": "function"}])
    assert reply.tool_calls == [ToolCall("a", "run_sql", {"sql": "SELECT 1"}),
                                ToolCall("b", "run_sql", None), ToolCall("c", "submit", {})]


def test_daily_limit_has_its_own_error(server):
    server.answer = 429, {"error": {"message": "Rate limit reached for model on requests per day (RPD): Limit 100"}}
    with pytest.raises(DailyLimitReached):
        OpenAIChat(server.url, "m").ask([{"role": "user", "content": "hi"}])


def test_a_conversation_that_is_too_long_has_its_own_error(server):
    server.answer = 400, {"error": {"message": "This model's maximum context length is 16384 tokens. However, you requested 17000."}}
    with pytest.raises(TooLong):
        OpenAIChat(server.url, "m").ask([{"role": "user", "content": "hi"}])


def test_a_request_too_large_for_groqs_free_plan_counts_as_too_long(server):
    server.answer = 413, {"error": {"message": "Request too large on tokens per minute (TPM): Limit 8000, Requested 9500"}}
    with pytest.raises(TooLong):
        OpenAIChat(server.url, "m").ask([{"role": "user", "content": "hi"}])
