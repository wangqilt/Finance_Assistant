from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from typing import Any

import requests


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class ChatReply:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


class ProviderError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def parse_model_object(text: str) -> dict[str, Any]:
    def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"JSON 字段重复：{key}")
            result[key] = value
        return result

    def invalid_number(value: str) -> None:
        raise ValueError(f"JSON 数值无效：{value}")

    data = json.loads(text, object_pairs_hook=unique_fields, parse_constant=invalid_number)
    if not isinstance(data, dict):
        raise ValueError("必须是 JSON 对象")
    return data


class OpenAICompatProvider:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 60.0,
        http: requests.Session | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.http = http if http is not None else requests.Session()
        self._lock = threading.Lock()

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> ChatReply:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools

        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            with self._lock:
                response = self.http.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers=headers,
                    timeout=self.timeout,
                )
        except requests.RequestException as exc:
            raise ProviderError(f"请求模型服务失败: {exc}") from exc

        if not (200 <= response.status_code < 300):
            body = (response.text or "")[:300]
            raise ProviderError(f"{response.status_code}: {body}", status_code=response.status_code)

        try:
            data = response.json()
            message = data["choices"][0]["message"]
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise ProviderError("模型响应不是有效的聊天结果，请检查模型配置") from exc
        if not isinstance(message, dict):
            raise ProviderError("模型响应中的 message 无效")
        content = message.get("content")
        tool_calls: list[ToolCall] = []
        calls = message.get("tool_calls")
        if calls is not None and not isinstance(calls, list):
            raise ProviderError("模型返回的 tool_calls 必须为列表")
        ids: set[str] = set()
        for item in calls or []:
            if not isinstance(item, dict) or not isinstance(item.get("function"), dict):
                raise ProviderError("模型返回的工具调用格式错误")
            call_id = item.get("id")
            name = item["function"].get("name")
            arguments = item["function"].get("arguments")
            if not isinstance(call_id, str) or not call_id.strip() or call_id in ids:
                raise ProviderError("模型工具调用 ID 缺失或重复")
            if not isinstance(name, str) or not name.strip() or not isinstance(arguments, str):
                raise ProviderError("模型工具调用缺少名称或参数字符串")
            ids.add(call_id)
            tool_calls.append(ToolCall(id=call_id, name=name, arguments=arguments))
        if content is not None and not isinstance(content, str):
            raise ProviderError("模型返回了不支持的消息类型")
        if not tool_calls and not (content or "").strip():
            raise ProviderError("模型未返回文本或工具调用")
        return ChatReply(content=content, tool_calls=tool_calls, raw=data)
