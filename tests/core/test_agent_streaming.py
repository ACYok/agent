from mini_agent.context.conversation import Conversation
from mini_agent.core.agent import Agent
from mini_agent.core.types import LLMResponse, Message, ToolCall
from mini_agent.llm.client import StreamDelta, StreamDone
from mini_agent.tools.builtin import create_builtin_registry


class FakeStreamingLLM:
    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.calls = []

    def complete_stream(self, messages, tools):
        self.calls.append(list(messages))
        yield from self.scripts.pop(0)


def _agent(scripts, **kwargs):
    return Agent(
        llm=FakeStreamingLLM(scripts),
        tools=create_builtin_registry(),
        system_prompt="系统提示",
        **kwargs,
    )


def test_deltas_forwarded_and_final_text_saved():
    agent = _agent(
        [[StreamDelta("你"), StreamDelta("好"), StreamDone(LLMResponse("你好", []))]]
    )
    deltas = []
    conversation = Conversation()
    result = agent.run("嗨", conversation, on_delta=deltas.append)
    assert deltas == ["你", "好"]
    assert result.text == "你好"
    assert conversation.messages[-1].content == "你好"
    assert conversation.messages[-1].interrupted is False


def test_cancel_keeps_partial_text_and_marks_interrupted():
    def should_cancel():
        return len(deltas) >= 1

    deltas = []
    agent = _agent(
        [[StreamDelta("部分"), StreamDelta("内容"), StreamDone(LLMResponse("部分内容", []))]]
    )
    conversation = Conversation()
    result = agent.run(
        "写点什么", conversation, on_delta=deltas.append, should_cancel=should_cancel
    )
    assert result.stop_reason == "cancelled"
    assert result.text == "部分"
    assert conversation.messages[-1].content == "部分"
    assert conversation.messages[-1].interrupted is True


def test_streaming_tool_call_still_executes_tool():
    agent = _agent(
        [
            [StreamDone(LLMResponse(None, [ToolCall(id="c1", name="calculator", arguments={"expression": "1+1"})]))],
            [StreamDone(LLMResponse("2", []))],
        ]
    )
    conversation = Conversation()
    result = agent.run("1+1", conversation)
    assert result.text == "2"
    assert conversation.messages[2].content == "2"
    assert result.stop_reason == "completed"


def test_long_history_is_trimmed_before_request():
    llm = FakeStreamingLLM([[StreamDone(LLMResponse("ok", []))]])
    agent = Agent(llm=llm, tools=create_builtin_registry(), system_prompt="系统提示")
    conversation = Conversation()
    for _ in range(40):
        conversation.add_user("x" * 2000)
        conversation.add_assistant("y" * 2000)
    agent.run("最后的问题", conversation)
    sent = llm.calls[0]
    assert sent[0].role == "system"
    assert sent[-1].content == "最后的问题"
    assert len(sent) < 81


def test_trim_never_orphans_tool_messages():
    from mini_agent.context.conversation import trim_messages

    messages = [
        Message(role="user", content="q1"),
        Message(
            role="assistant",
            content="a" * 30_000,
            tool_calls=[ToolCall(id="c1", name="read_file", arguments={})],
        ),
        Message(role="tool", content="x" * 40_000, tool_call_id="c1"),
        Message(role="user", content="q2"),
    ]
    trimmed = trim_messages("系统", messages)
    for index, message in enumerate(trimmed):
        if message.role == "tool":
            assert any(
                prior.role == "assistant" and prior.tool_calls
                for prior in trimmed[:index]
            )


def test_trim_preserves_tool_pair_order():
    from mini_agent.context.conversation import trim_messages

    messages = [
        Message(role="user", content="q1"),
        Message(
            role="assistant",
            content=None,
            tool_calls=[ToolCall(id="c1", name="echo", arguments={})],
        ),
        Message(role="tool", content="hello", tool_call_id="c1"),
        Message(role="user", content="q2"),
    ]
    trimmed = trim_messages("系统", messages)
    assert [m.role for m in trimmed] == ["system", "user", "assistant", "tool", "user"]
