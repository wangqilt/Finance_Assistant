from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.agent.tools import PendingAction, ToolBatch, ToolError, ToolRegistry
from backend.providers.openai_compat import ToolCall

SYSTEM_PROMPT = """你是财务发票助手。
- 只通过提供的工具读写数据，不要凭空声称已经读过或写入文件。
- 抽取不到发票字段时留空，不要编造。
- 写台账前先用 find_invoice 查重。
- append_invoice 需要用户确认；如果工具返回 pending_confirmation，请停止并说明等待用户确认。"""


@dataclass
class LoopOutcome:
    content: str | None
    messages: list[dict]
    pending: PendingAction | None


class AgentLoop:
    def __init__(
        self,
        provider: Any,
        registry: ToolRegistry,
        max_turns: int = 8,
        system_prompt: str = SYSTEM_PROMPT,
    ):
        self.provider = provider
        self.registry = registry
        self.max_turns = max_turns
        self.system_prompt = system_prompt

    def _request_messages(self, messages: list[dict]) -> list[dict]:
        if messages and messages[0].get("role") == "system":
            return messages
        return [{"role": "system", "content": self.system_prompt}, *messages]

    def _execute_calls(
        self, messages: list[dict], calls: list[ToolCall], turns_left: int
    ) -> PendingAction | None:
        for index, call in enumerate(calls):
            try:
                result = self.registry.execute(call.name, call.arguments, tool_call_id=call.id)
            except ToolError as exc:
                content = str(exc)
            else:
                if result.pending is not None:
                    result.pending.continuation = ToolBatch(calls[index + 1:], turns_left)
                    return result.pending
                content = result.content
            messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
        return None

    def run(self, messages: list[dict], *, resume: ToolBatch | None = None) -> LoopOutcome:
        turns = self.max_turns
        if resume is not None:
            turns = resume.turns_left
            pending = self._execute_calls(messages, resume.remaining_calls, turns)
            if pending is not None:
                return LoopOutcome(None, messages, pending)

        for turns_left in range(turns - 1, -1, -1):
            reply = self.provider.chat(
                self._request_messages(messages),
                tools=self.registry.schemas(),
            )

            if not reply.tool_calls:
                messages.append({"role": "assistant", "content": reply.content})
                return LoopOutcome(reply.content, messages, None)

            assistant_message = {
                "role": "assistant",
                "content": reply.content,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": call.name, "arguments": call.arguments},
                    }
                    for call in reply.tool_calls
                ],
            }
            messages.append(assistant_message)

            pending = self._execute_calls(messages, reply.tool_calls, turns_left)
            if pending is not None:
                return LoopOutcome(None, messages, pending)

        message = f"已达到单轮工具调用轮数上限（{self.max_turns}），请继续描述或调整"
        messages.append({"role": "assistant", "content": message})
        return LoopOutcome(message, messages, None)
