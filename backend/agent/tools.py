from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from backend.providers.openai_compat import ToolCall, parse_model_object


class ToolError(Exception):
    """工具调用错误：未知工具、参数非法或工具执行失败。"""


@dataclass
class ToolBatch:
    remaining_calls: list[ToolCall]
    turns_left: int


@dataclass
class PendingAction:
    action_id: str
    tool: str
    arguments: dict[str, Any]
    tool_call_id: str
    continuation: ToolBatch = field(default_factory=lambda: ToolBatch([], 0))


@dataclass
class ToolResult:
    content: str
    pending: PendingAction | None = None


@dataclass
class ToolSpec:
    name: str
    description: str
    args_model: type[BaseModel] | None
    fn: Callable[[Any], str]
    requires_confirmation: bool = False


class _NoArgs(BaseModel):
    pass


class ToolRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}
        self._pending: dict[str, PendingAction] = {}

    def register(
        self,
        name: str,
        description: str,
        args_model: type[BaseModel] | None = None,
        *,
        requires_confirmation: bool = False,
    ):
        def decorator(fn: Callable[[Any], str]) -> Callable[[Any], str]:
            self._specs[name] = ToolSpec(
                name=name,
                description=description,
                args_model=args_model,
                fn=fn,
                requires_confirmation=requires_confirmation,
            )
            return fn

        return decorator

    def schemas(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for spec in self._specs.values():
            if spec.args_model is not None:
                parameters = spec.args_model.model_json_schema()
                parameters.pop("title", None)
            else:
                parameters = {"type": "object", "properties": {}}
            result.append(
                {
                    "type": "function",
                    "function": {
                        "name": spec.name,
                        "description": spec.description,
                        "parameters": parameters,
                    },
                }
            )
        return result

    def _parse_arguments(self, name: str, arguments: str | dict[str, Any]) -> dict[str, Any]:
        if isinstance(arguments, str):
            try:
                return parse_model_object(arguments)
            except ValueError as exc:
                raise ToolError(f"{name}: 参数不是合法 JSON 对象：{exc}") from exc
        if not isinstance(arguments, dict):
            raise ToolError(f"{name}: 参数必须是 JSON 对象")
        return arguments

    def _validate(self, spec: ToolSpec, data: dict[str, Any]) -> Any:
        if spec.args_model is None:
            return data
        try:
            return spec.args_model.model_validate(data)
        except ValidationError as exc:
            raise ToolError(f"{spec.name}: {exc}") from exc

    def _call(self, spec: ToolSpec, args: Any) -> str:
        try:
            result = spec.fn(args)
        except Exception as exc:
            raise ToolError(f"{spec.name}: {exc}") from exc
        return result if isinstance(result, str) else str(result)

    def execute(self, name: str, arguments: str | dict[str, Any], tool_call_id: str = "") -> ToolResult:
        spec = self._specs.get(name)
        if spec is None:
            raise ToolError(f"未知工具: {name}")

        data = self._parse_arguments(name, arguments)
        args = self._validate(spec, data)

        if spec.requires_confirmation:
            action = PendingAction(
                action_id=uuid.uuid4().hex,
                tool=name,
                arguments=dict(data),
                tool_call_id=tool_call_id,
            )
            self._pending[action.action_id] = action
            return ToolResult(
                content=json.dumps({"status": "pending_confirmation"}, ensure_ascii=False),
                pending=action,
            )

        return ToolResult(content=self._call(spec, args))

    def execute_confirmed(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        spec = self._specs.get(name)
        if spec is None:
            raise ToolError(f"未知工具: {name}")
        data = self._parse_arguments(name, arguments)
        args = self._validate(spec, data)
        return ToolResult(content=self._call(spec, args))

    def take_pending(self, action_id: str) -> PendingAction | None:
        return self._pending.pop(action_id, None)
