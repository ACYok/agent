import json
from types import SimpleNamespace

from mini_agent.core.types import Message, ToolCall
from mini_agent.llm.client import parse_message, to_wire_messages


def _raw_call(call_id: str, name: str, arguments: str):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def test_to_wire_messages_basic_roles():
    messages = [
        Message(role="system", content="你是助手"),
        Message(role="user", content="现在几点"),
        Message(role="assistant", content="我查一下"),
        Message(role="tool", content="15:30", tool_call_id="call_1"),
    ]
    assert to_wire_messages(messages) == [
        {"role": "system", "content": "你是助手"},
        {"role": "user", "content": "现在几点"},
        {"role": "assistant", "content": "我查一下"},
        {"role": "tool", "tool_call_id": "call_1", "content": "15:30"},
    ]


def test_to_wire_messages_assistant_tool_calls():
    call = ToolCall(id="call_1", name="calculator", arguments={"expression": "1+1"})
    wire = to_wire_messages([Message(role="assistant", content=None, tool_calls=[call])])
    assert wire == [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "calculator",
                        "arguments": json.dumps({"expression": "1+1"}, ensure_ascii=False),
                    },
                }
            ],
        }
    ]


def test_parse_message_plain_text():
    assert parse_message("你好", None).text == "你好"
    assert parse_message("你好", None).tool_calls == []


def test_parse_message_with_tool_calls():
    response = parse_message(
        None,
        [_raw_call("call_1", "calculator", '{"expression": "1+2"}')],
    )
    assert response.text is None
    assert response.tool_calls == [
        ToolCall(id="call_1", name="calculator", arguments={"expression": "1+2"})
    ]


def test_parse_message_invalid_arguments_becomes_empty_dict():
    response = parse_message(None, [_raw_call("call_1", "calculator", "{oops")])
    assert response.tool_calls[0].arguments == {}

    response = parse_message(None, [_raw_call("call_2", "calculator", "")])
    assert response.tool_calls[0].arguments == {}


def test_parse_message_attaches_usage():
    from types import SimpleNamespace

    usage = SimpleNamespace(model_dump=lambda: {"total_tokens": 3})
    response = parse_message("hi", None, usage)
    assert response.usage == {"total_tokens": 3}
