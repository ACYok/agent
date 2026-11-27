from typing import Callable

from context.conversation import Conversation, trim_messages
from core.types import AgentResult
from llm.client import LLMClient, StreamDelta
from tools.registry import ToolRegistry


class Agent:
    def __init__(
        self,
        llm: LLMClient,
        tools: ToolRegistry,
        system_prompt: str,
        max_steps: int = 8,
        on_event: Callable[[str], None] | None = None,
    ) -> None:
        self.llm = llm
        self.tools = tools
        self.system_prompt = system_prompt
        self.max_steps = max_steps
        self.on_event = on_event

    def _emit(self, event: str) -> None:
        if self.on_event is not None:
            self.on_event(event)

    def run(
        self,
        user_input: str,
        conversation: Conversation,
        on_delta: Callable[[str], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> AgentResult:
        conversation.add_user(user_input)
        for step in range(1, self.max_steps + 1):
            messages = trim_messages(self.system_prompt, conversation.messages)
            text_parts: list[str] = []
            response = None
            for event in self.llm.complete_stream(messages, self.tools.specs()):
                if isinstance(event, StreamDelta):
                    text_parts.append(event.text)
                    if on_delta is not None:
                        on_delta(event.text)
                else:
                    response = event.response
                if should_cancel is not None and should_cancel():
                    partial = "".join(text_parts)
                    conversation.add_assistant(partial, interrupted=True)
                    return AgentResult(partial, step, "cancelled")
            if response is None:
                raise RuntimeError("模型没有返回完整结果")
            if not response.tool_calls:
                conversation.add_assistant(response.text or "")
                return AgentResult(response.text or "", step, "completed")
            conversation.add_assistant(response.text, tool_calls=response.tool_calls)
            for call in response.tool_calls:
                self._emit(f"调用工具 {call.name}({call.arguments})")
                result = self.tools.execute(call.name, call.arguments)
                self._emit(f"工具结果: {result}")
                conversation.add_tool_result(call.id, result)
        return AgentResult(
            "已达到最大步数限制，任务未完成", self.max_steps, "max_steps"
        )
