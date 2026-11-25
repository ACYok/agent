from typing import Callable

from context.conversation import Conversation
from core.types import AgentResult, Message
from llm.client import LLMClient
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

    def run(self, user_input: str, conversation: Conversation) -> AgentResult:
        conversation.add_user(user_input)
        for step in range(1, self.max_steps + 1):
            messages = [
                Message(role="system", content=self.system_prompt),
                *conversation.messages,
            ]
            response = self.llm.complete(messages, self.tools.specs())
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
