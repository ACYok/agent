from core.types import Message, ToolCall


class Conversation:
    """生产环境的上下文裁剪/压缩应加在这里。"""

    def __init__(self) -> None:
        self.messages: list[Message] = []

    def add_user(self, text: str) -> None:
        self.messages.append(Message(role="user", content=text))

    def add_assistant(
        self,
        text: str | None,
        tool_calls: list[ToolCall] | None = None,
        interrupted: bool = False,
    ) -> None:
        self.messages.append(
            Message(
                role="assistant",
                content=text,
                tool_calls=list(tool_calls or []),
                interrupted=interrupted,
            )
        )

    def add_tool_result(self, tool_call_id: str, content: str) -> None:
        self.messages.append(
            Message(role="tool", content=content, tool_call_id=tool_call_id)
        )


def _message_size(message: Message) -> int:
    return len(message.content or "") + 20


def _group_messages(messages: list[Message]) -> list[list[Message]]:
    groups: list[list[Message]] = []
    index = 0
    while index < len(messages):
        message = messages[index]
        group = [message]
        index += 1
        if message.role == "assistant" and message.tool_calls:
            while index < len(messages) and messages[index].role == "tool":
                group.append(messages[index])
                index += 1
        groups.append(group)
    return groups


def trim_messages(
    system_prompt: str, messages: list[Message], max_chars: int = 60000
) -> list[Message]:
    budget = max_chars - len(system_prompt)
    kept: list[Message] = []
    total = 0
    for group in reversed(_group_messages(messages)):
        size = sum(_message_size(message) for message in group)
        if kept and total + size > budget:
            break
        kept.extend(group)
        total += size
    kept.reverse()
    return [Message(role="system", content=system_prompt), *kept]
