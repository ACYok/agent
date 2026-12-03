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
from dataclasses import dataclass
from typing import Iterable, Iterator, Protocol

from openai import BadRequestError, OpenAI

from mini_agent.core.types import LLMResponse, Message, ToolCall


@dataclass
class StreamDelta:
    text: str


@dataclass
class StreamDone:
    response: LLMResponse


class LLMClient(Protocol):
    def complete(self, messages: list[Message], tools: list[dict]) -> LLMResponse: ...

    def complete_stream(
        self, messages: list[Message], tools: list[dict]
    ) -> Iterator[StreamDelta | StreamDone]: ...


def usage_to_dict(usage) -> dict | None:
    if usage is None:
        return None
    if hasattr(usage, "model_dump"):
        return usage.model_dump()
    if isinstance(usage, dict):
        return dict(usage)
    return None


def iter_completion_events(
    chunks: Iterable,
) -> Iterator[StreamDelta | StreamDone]:
    text_parts: list[str] = []
    tool_parts: dict[int, dict] = {}
    usage_payload: dict | None = None
    for chunk in chunks:
        usage = getattr(chunk, "usage", None)
        if usage is not None:
            usage_payload = usage_to_dict(usage)
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        content = getattr(delta, "content", None)
        if content:
            text_parts.append(content)
            yield StreamDelta(content)
        for raw in getattr(delta, "tool_calls", None) or []:
            index = getattr(raw, "index", 0)
            part = tool_parts.setdefault(index, {"id": "", "name": "", "arguments": ""})
            if getattr(raw, "id", None):
                part["id"] = raw.id
            function = getattr(raw, "function", None)
            if function is not None:
                if getattr(function, "name", None):
                    part["name"] = function.name
                if getattr(function, "arguments", None):
                    part["arguments"] += function.arguments
    calls: list[ToolCall] = []
    for index in sorted(tool_parts):
        part = tool_parts[index]
        try:
            arguments = json.loads(part["arguments"] or "{}")
        except json.JSONDecodeError:
            arguments = {}
        calls.append(ToolCall(id=part["id"], name=part["name"], arguments=arguments))
    yield StreamDone(
        LLMResponse(
            text="".join(text_parts) if text_parts else None,
            tool_calls=calls,
            usage=usage_payload,
        )
    )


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


def parse_message(
    text: str | None, raw_tool_calls: list | None, usage=None
) -> LLMResponse:
    calls: list[ToolCall] = []
    for raw in raw_tool_calls or []:
        try:
            arguments = json.loads(raw.function.arguments or "{}")
        except json.JSONDecodeError:
            arguments = {}
        calls.append(ToolCall(id=raw.id, name=raw.function.name, arguments=arguments))
    return LLMResponse(text=text, tool_calls=calls, usage=usage_to_dict(usage))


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
        return parse_message(message.content, message.tool_calls, completion.usage)

    def complete_stream(
        self, messages: list[Message], tools: list[dict]
    ) -> Iterator[StreamDelta | StreamDone]:
        options = dict(
            model=self.model,
            messages=to_wire_messages(messages),
            tools=tools or None,
            stream=True,
        )
        try:
            stream = self._client.chat.completions.create(
                **options, stream_options={"include_usage": True}
            )
        except BadRequestError:
            stream = self._client.chat.completions.create(**options)
        yield from iter_completion_events(stream)
