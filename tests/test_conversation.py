from mini_agent.context.conversation import Conversation
from mini_agent.core.types import Message, ToolCall


def test_add_user():
    conversation = Conversation()
    conversation.add_user("你好")
    assert conversation.messages == [Message(role="user", content="你好")]


def test_add_assistant_with_tool_calls():
    conversation = Conversation()
    call = ToolCall(id="call_1", name="calculator", arguments={"expression": "1+1"})
    conversation.add_assistant(None, tool_calls=[call])
    assert conversation.messages == [
        Message(role="assistant", content=None, tool_calls=[call])
    ]


def test_add_assistant_plain_text():
    conversation = Conversation()
    conversation.add_assistant("好的")
    assert conversation.messages == [Message(role="assistant", content="好的")]


def test_add_tool_result():
    conversation = Conversation()
    conversation.add_tool_result("call_1", "2")
    assert conversation.messages == [
        Message(role="tool", content="2", tool_call_id="call_1")
    ]


def test_messages_preserve_order():
    conversation = Conversation()
    conversation.add_user("q")
    conversation.add_assistant(None, tool_calls=[ToolCall(id="c1", name="t", arguments={})])
    conversation.add_tool_result("c1", "r")
    conversation.add_assistant("a")
    assert [m.role for m in conversation.messages] == ["user", "assistant", "tool", "assistant"]
