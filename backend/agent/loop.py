from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.agent.tools import PendingAction, ToolError, ToolRegistry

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

    def run(self, messages: list[dict]) -> LoopOutcome:
        for _ in range(self.max_turns):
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

            pending: PendingAction | None = None
            for call in reply.tool_calls:
                try:
                    result = self.registry.execute(call.name, call.arguments, tool_call_id=call.id)
                except ToolError as exc:
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.id,
                            "content": str(exc),
                        }
                    )
                    continue

                if result.pending is not None:
                    pending = result.pending
                    break

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": result.content,
                    }
                )

            if pending is not None:
                return LoopOutcome(None, messages, pending)

        message = f"已达到单轮工具调用轮数上限（{self.max_turns}），请继续描述或调整"
        messages.append({"role": "assistant", "content": message})
        return LoopOutcome(message, messages, None)
