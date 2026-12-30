from __future__ import annotations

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

        data = response.json()
        message = data["choices"][0]["message"]
        content = message.get("content")
        tool_calls: list[ToolCall] = []
        for item in message.get("tool_calls") or []:
            function = item.get("function", {})
            tool_calls.append(
                ToolCall(
                    id=item.get("id", ""),
                    name=function.get("name", ""),
                    arguments=function.get("arguments", ""),
                )
            )
        return ChatReply(content=content, tool_calls=tool_calls, raw=data)
