import json

import pytest

from backend.providers.openai_compat import OpenAICompatProvider, ProviderError, ToolCall


class _Response:
    def __init__(self, payload, status=200):
        self.status_code = status
        self._payload = payload
        self.text = json.dumps(payload, ensure_ascii=False)

    def json(self):
        return self._payload


class DummyHttp:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status
        self.last_url = None
        self.last_json = None
        self.last_headers = None
        self.last_timeout = None

    def post(self, url, json=None, headers=None, timeout=None):
        self.last_url = url
        self.last_json = json
        self.last_headers = headers or {}
        self.last_timeout = timeout
        return _Response(self.payload, self.status)


def _text_reply(text):
    return {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}


def test_chat_parses_content_and_tool_calls():
    http = DummyHttp({"choices": [{"message": {
        "content": None,
        "tool_calls": [{"id": "call_1", "type": "function",
                        "function": {"name": "parse_invoice", "arguments": '{"image_id": "abc"}'}}],
    }, "finish_reason": "tool_calls"}], "usage": {"total_tokens": 12}})
    p = OpenAICompatProvider("http://h/v1", "k", "m", http=http)
    reply = p.chat([{"role": "user", "content": "hi"}])
    assert reply.content is None
    assert reply.tool_calls == [ToolCall("call_1", "parse_invoice", '{"image_id": "abc"}')]
    assert reply.raw["choices"][0]["finish_reason"] == "tool_calls"


def test_request_payload_and_auth_header():
    http = DummyHttp(_text_reply("ok"))
    p = OpenAICompatProvider("http://h/v1", "secret", "gpt-x", http=http)
    p.chat([{"role": "user", "content": "hi"}], tools=[{"type": "function"}])
    assert http.last_url == "http://h/v1/chat/completions"
    assert http.last_headers["Authorization"] == "Bearer secret"
    assert http.last_json["model"] == "gpt-x"
    assert http.last_json["tools"] == [{"type": "function"}]
    assert http.last_json["stream"] is False


def test_non_2xx_raises_provider_error_with_status_and_snippet():
    http = DummyHttp({"error": "bad key"}, status=401)
    with pytest.raises(ProviderError, match="401"):
        OpenAICompatProvider("http://h/v1", "k", "m", http=http).chat([{"role": "user", "content": "hi"}])


def test_missing_tool_calls_key_returns_empty_list():
    http = DummyHttp(_text_reply("hello"))
    reply = OpenAICompatProvider("http://h/v1", "", "m", http=http).chat([{"role": "user", "content": "hi"}])
    assert reply.content == "hello" and reply.tool_calls == []


def test_empty_api_key_sends_no_auth_header():
    http = DummyHttp(_text_reply("ok"))
    OpenAICompatProvider("http://localhost:11434/v1", "", "qwen", http=http).chat([{"role": "user", "content": "hi"}])
    assert "Authorization" not in http.last_headers


@pytest.mark.parametrize("payload", [
    {"choices": []},
    {"choices": [{"message": {"content": None}}]},
    {"choices": [{"message": {"tool_calls": [{"function": {"name": "find_invoice", "arguments": "{}"}}]}}]},
    {"choices": [{"message": {"tool_calls": [
        {"id": "c", "function": {"name": "x", "arguments": "{}"}},
        {"id": "c", "function": {"name": "y", "arguments": "{}"}},
    ]}}]},
])
def test_malformed_response_is_a_readable_provider_error(payload):
    with pytest.raises(ProviderError, match="模型"):
        OpenAICompatProvider("http://h/v1", "", "m", http=DummyHttp(payload)).chat([])
