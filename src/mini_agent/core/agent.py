from typing import Callable

from mini_agent.context.conversation import Conversation, trim_messages
from mini_agent.core.trace import NullTracer, TraceEvent, Tracer
from mini_agent.core.types import AgentResult, ToolCall
from mini_agent.llm.client import LLMClient, StreamDelta
from mini_agent.tools.registry import ToolRegistry


class Agent:
    def __init__(
        self,
        llm: LLMClient,
        tools: ToolRegistry,
        system_prompt: str,
        max_steps: int = 8,
        on_event: Callable[[str], None] | None = None,
        tracer: Tracer | None = None,
    ) -> None:
        self.llm = llm
        self.tools = tools
        self.system_prompt = system_prompt
        self.max_steps = max_steps
        self.on_event = on_event
        self.tracer = tracer or NullTracer()

    def _emit(self, event: str) -> None:
        if self.on_event is not None:
            self.on_event(event)

    def run(
        self,
        user_input: str,
        conversation: Conversation,
        on_delta: Callable[[str], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
        approval: Callable[[ToolCall], bool] | None = None,
        on_tool_start: Callable[[ToolCall], None] | None = None,
        on_tool_result: Callable[[ToolCall, str, str], None] | None = None,
    ) -> AgentResult:
        self.tracer.record(
            TraceEvent(
                "turn_start",
                {"input": user_input, "history_len": len(conversation.messages)},
            )
        )
        conversation.add_user(user_input)
        for step in range(1, self.max_steps + 1):
            messages = trim_messages(self.system_prompt, conversation.messages)
            tool_specs = self.tools.specs()
            self.tracer.record(
                TraceEvent(
                    "llm_request",
                    {
                        "step": step,
                        "messages": len(messages),
                        "tools": len(tool_specs),
                    },
                )
            )
            text_parts: list[str] = []
            response = None
            for event in self.llm.complete_stream(messages, tool_specs):
                if isinstance(event, StreamDelta):
                    text_parts.append(event.text)
                    if on_delta is not None:
                        on_delta(event.text)
                else:
                    response = event.response
                if should_cancel is not None and should_cancel():
                    partial = "".join(text_parts)
                    conversation.add_assistant(partial, interrupted=True)
                    self.tracer.record(
                        TraceEvent(
                            "turn_end",
                            {
                                "stop_reason": "cancelled",
                                "steps": step,
                                "text": partial,
                            },
                        )
                    )
                    return AgentResult(partial, step, "cancelled")
            if response is None:
                raise RuntimeError("模型没有返回完整结果")
            self.tracer.record(
                TraceEvent(
                    "llm_response",
                    {
                        "step": step,
                        "text": response.text,
                        "tool_calls": [
                            {
                                "id": call.id,
                                "name": call.name,
                                "arguments": call.arguments,
                            }
                            for call in response.tool_calls
                        ],
                        "usage": getattr(response, "usage", None),
                    },
                )
            )
            if not response.tool_calls:
                conversation.add_assistant(response.text or "")
                self.tracer.record(
                    TraceEvent(
                        "turn_end",
                        {
                            "stop_reason": "completed",
                            "steps": step,
                            "text": response.text or "",
                        },
                    )
                )
                return AgentResult(response.text or "", step, "completed")
            conversation.add_assistant(response.text, tool_calls=response.tool_calls)
            calls = response.tool_calls
            for index, call in enumerate(calls):
                self.tracer.record(
                    TraceEvent(
                        "tool_call",
                        {
                            "step": step,
                            "name": call.name,
                            "arguments": call.arguments,
                            "call_id": call.id,
                        },
                    )
                )
                if on_tool_start is not None:
                    on_tool_start(call)
                if should_cancel is not None and should_cancel():
                    for position, remaining in enumerate(calls[index:]):
                        if position > 0 and on_tool_start is not None:
                            on_tool_start(remaining)
                        conversation.add_tool_result(remaining.id, "本轮已取消")
                        if on_tool_result is not None:
                            on_tool_result(remaining, "本轮已取消", "cancelled")
                    text = "".join(text_parts)
                    self.tracer.record(
                        TraceEvent(
                            "turn_end",
                            {
                                "stop_reason": "cancelled",
                                "steps": step,
                                "text": text,
                            },
                        )
                    )
                    return AgentResult(text, step, "cancelled")
                if approval is not None and not approval(call):
                    result, status = "用户拒绝了此操作", "denied"
                    self.tracer.record(
                        TraceEvent(
                            "tool_denied",
                            {"step": step, "name": call.name, "call_id": call.id},
                        )
                    )
                else:
                    result, ok = self.tools.execute_result(call.name, call.arguments)
                    status = "ok" if ok else "error"
                self.tracer.record(
                    TraceEvent(
                        "tool_result",
                        {
                            "step": step,
                            "name": call.name,
                            "call_id": call.id,
                            "status": status,
                            "output": result,
                        },
                    )
                )
                self._emit(f"调用工具 {call.name}({call.arguments})")
                self._emit(f"工具结果: {result}")
                conversation.add_tool_result(call.id, result)
                if on_tool_result is not None:
                    on_tool_result(call, result, status)
                if should_cancel is not None and should_cancel():
                    for remaining in calls[index + 1 :]:
                        if on_tool_start is not None:
                            on_tool_start(remaining)
                        conversation.add_tool_result(remaining.id, "本轮已取消")
                        if on_tool_result is not None:
                            on_tool_result(remaining, "本轮已取消", "cancelled")
                    text = "".join(text_parts)
                    self.tracer.record(
                        TraceEvent(
                            "turn_end",
                            {
                                "stop_reason": "cancelled",
                                "steps": step,
                                "text": text,
                            },
                        )
                    )
                    return AgentResult(text, step, "cancelled")
        text = "已达到最大步数限制，任务未完成"
        self.tracer.record(
            TraceEvent(
                "turn_end",
                {
                    "stop_reason": "max_steps",
                    "steps": self.max_steps,
                    "text": text,
                },
            )
        )
        return AgentResult(text, self.max_steps, "max_steps")
