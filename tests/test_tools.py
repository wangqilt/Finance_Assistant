import pytest
from pydantic import BaseModel

from backend.agent.tools import ToolError, ToolRegistry


class EchoArgs(BaseModel):
    text: str


def test_schemas_expose_function_shape():
    reg = ToolRegistry()
    @reg.register("echo", "回显文本", EchoArgs)
    def echo(a: EchoArgs) -> str: return a.text
    schema = reg.schemas()[0]
    assert schema["type"] == "function"
    assert schema["function"]["name"] == "echo"
    assert schema["function"]["description"] == "回显文本"
    assert schema["function"]["parameters"]["properties"]["text"]["type"] == "string"


def test_execute_calls_fn_and_returns_content():
    reg = ToolRegistry()
    @reg.register("echo", "回显文本", EchoArgs)
    def echo(a: EchoArgs) -> str: return a.text
    assert reg.execute("echo", '{"text": "你好"}').content == "你好"


def test_execute_reports_readable_error_on_bad_arguments():
    # Review Focus 5：arguments 不是 JSON / 缺字段
    reg = ToolRegistry()
    @reg.register("echo", "回显文本", EchoArgs)
    def echo(a: EchoArgs) -> str: return a.text
    with pytest.raises(ToolError, match="echo"):
        reg.execute("echo", "{not json")
    with pytest.raises(ToolError, match="text"):
        reg.execute("echo", "{}")


def test_confirmation_tool_returns_pending_without_calling_fn():
    calls = []
    reg = ToolRegistry()
    @reg.register("append_invoice", "写台账", EchoArgs, requires_confirmation=True)
    def append(a: EchoArgs) -> str: calls.append(a.text); return "written"
    res = reg.execute("append_invoice", '{"text": "row"}', tool_call_id="call_9")
    assert calls == []
    assert res.pending is not None
    assert res.pending.tool == "append_invoice"
    assert res.pending.arguments == {"text": "row"}
    assert res.pending.tool_call_id == "call_9"


def test_execute_confirmed_runs_fn_and_take_pending_removes_it():
    reg = ToolRegistry()
    @reg.register("append_invoice", "写台账", EchoArgs, requires_confirmation=True)
    def append(a: EchoArgs) -> str: return "written"
    pending = reg.execute("append_invoice", '{"text": "row"}').pending
    assert reg.execute_confirmed("append_invoice", {"text": "row"}).content == "written"
    assert reg.take_pending(pending.action_id) is not None
    assert reg.take_pending("nope") is None


def test_unknown_tool_raises():
    reg = ToolRegistry()
    with pytest.raises(ToolError, match="未知工具"):
        reg.execute("nope", "{}")


def test_ambiguous_json_cannot_be_offered_for_confirmation():
    reg = ToolRegistry()

    @reg.register("write", "写入", EchoArgs, requires_confirmation=True)
    def write(a):
        return a.text

    with pytest.raises(ToolError, match="重复"):
        reg.execute("write", '{"text":"A","text":"B"}')
