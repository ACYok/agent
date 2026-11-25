from core.types import Message, ToolCall


class Conversation:
    """生产环境的上下文裁剪/压缩应加在这里。"""

    def __init__(self) -> None:
        self.messages: list[Message] = []

    def add_user(self, text: str) -> None:
        self.messages.append(Message(role="user", content=text))

    def add_assistant(self, text: str | None, tool_calls: list[ToolCall] | None = None) -> None:
        self.messages.append(
            Message(role="assistant", content=text, tool_calls=list(tool_calls or []))
        )

    def add_tool_result(self, tool_call_id: str, content: str) -> None:
        self.messages.append(
            Message(role="tool", content=content, tool_call_id=tool_call_id)
        )
