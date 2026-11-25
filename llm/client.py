"""模型客户端：内部消息格式与 OpenAI 兼容 wire 格式之间的翻译层。

SDK 底层等价于下面这样的裸 HTTP 请求（教学对照，不用实际执行）：

POST {base_url}/chat/completions
Authorization: Bearer {api_key}
{
  "model": "deepseek-chat",
  "messages": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "现在几点？"}
  ],
  "tools": [
    {"type": "function",
     "function": {"name": "get_current_time", "description": "...", "parameters": {...}}}
  ]
}

响应：
{
  "choices": [{"message": {
    "role": "assistant",
    "content": null,
    "tool_calls": [
      {"id": "call_1", "type": "function",
       "function": {"name": "get_current_time", "arguments": "{}"}}
    ]
  }}]
}

换平台时，只需在本文件新增一个实现 LLMClient 的类，其他模块不动。
"""

import json
from typing import Protocol

from openai import OpenAI

from core.types import LLMResponse, Message, ToolCall


class LLMClient(Protocol):
    def complete(self, messages: list[Message], tools: list[dict]) -> LLMResponse: ...


def to_wire_messages(messages: list[Message]) -> list[dict]:
    wire: list[dict] = []
    for message in messages:
        if message.role == "tool":
            wire.append(
                {
                    "role": "tool",
                    "tool_call_id": message.tool_call_id,
                    "content": message.content,
                }
            )
        elif message.role == "assistant" and message.tool_calls:
            wire.append(
                {
                    "role": "assistant",
                    "content": message.content,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(call.arguments, ensure_ascii=False),
                            },
                        }
                        for call in message.tool_calls
                    ],
                }
            )
        else:
            wire.append({"role": message.role, "content": message.content})
    return wire


def parse_message(text: str | None, raw_tool_calls: list | None) -> LLMResponse:
    calls: list[ToolCall] = []
    for raw in raw_tool_calls or []:
        try:
            arguments = json.loads(raw.function.arguments or "{}")
        except json.JSONDecodeError:
            arguments = {}
        calls.append(ToolCall(id=raw.id, name=raw.function.name, arguments=arguments))
    return LLMResponse(text=text, tool_calls=calls)


class OpenAICompatClient:
    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        self.model = model
        self._client = OpenAI(api_key=api_key, base_url=base_url)

    def complete(self, messages: list[Message], tools: list[dict]) -> LLMResponse:
        completion = self._client.chat.completions.create(
            model=self.model,
            messages=to_wire_messages(messages),
            tools=tools or None,
        )
        message = completion.choices[0].message
        return parse_message(message.content, message.tool_calls)
