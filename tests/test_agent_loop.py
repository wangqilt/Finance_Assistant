from pydantic import BaseModel

from backend.agent.loop import AgentLoop
from backend.agent.tools import ToolRegistry
from backend.providers.openai_compat import ChatReply, ToolCall
from conftest import ScriptedProvider


class EchoArgs(BaseModel):
    text: str


def _echo_registry():
    reg = ToolRegistry()

    @reg.register("echo", "回显", EchoArgs)
    def echo(a):
        return a.text

    return reg


def _confirm_registry():
    reg = ToolRegistry()

    @reg.register("append_invoice", "写台账", EchoArgs, requires_confirmation=True)
    def append(a):
        return "written"

    return reg


def test_returns_content_when_no_tool_calls():
    out = AgentLoop(ScriptedProvider([ChatReply("你好", [], {})]), ToolRegistry()).run(
        [{"role": "user", "content": "hi"}])
    assert out.content == "你好" and out.pending is None
    assert [m["role"] for m in out.messages] == ["user", "assistant"]


def test_executes_tool_and_feeds_result_back():
    provider = ScriptedProvider([
        ChatReply(None, [ToolCall("c1", "echo", '{"text": "hi"}')], {}),
        ChatReply("完成", [], {}),
    ])
    reg = _echo_registry()
    out = AgentLoop(provider, reg).run([{"role": "user", "content": "hi"}])
    assert out.content == "完成"
    tool_msgs = [m for m in out.messages if m["role"] == "tool"]
    assert tool_msgs[0]["tool_call_id"] == "c1"
    assert tool_msgs[0]["content"] == "hi"
    assert out.messages[1]["tool_calls"][0]["id"] == "c1"


def test_stops_after_max_turns_with_readable_message():
    always_tool = ScriptedProvider([ChatReply(None, [ToolCall("c", "echo", '{"text":"x"}')], {})] * 5)
    out = AgentLoop(always_tool, _echo_registry(), max_turns=2).run([{"role": "user", "content": "hi"}])
    assert "工具调用轮数" in out.content


def test_returns_pending_and_does_not_call_provider_again():
    provider = ScriptedProvider([
        ChatReply(None, [ToolCall("c1", "append_invoice", '{"text": "x"}')], {}),
        ChatReply("不应被调用", [], {}),
    ])
    out = AgentLoop(provider, _confirm_registry()).run([{"role": "user", "content": "hi"}])
    assert out.pending is not None and out.content is None
    assert provider.calls == 1


def test_tool_errors_are_fed_back_as_text_not_raised():
    provider = ScriptedProvider([
        ChatReply(None, [ToolCall("c1", "echo", "{bad json")], {}),
        ChatReply("我改用正确参数", [], {}),
    ])
    out = AgentLoop(provider, _echo_registry()).run([{"role": "user", "content": "hi"}])
    assert out.content == "我改用正确参数"
    assert "参数" in [m for m in out.messages if m["role"] == "tool"][0]["content"]
