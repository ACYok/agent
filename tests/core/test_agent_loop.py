from mini_agent.context.conversation import Conversation
from mini_agent.core.agent import Agent
from mini_agent.core.types import LLMResponse, ToolCall
from mini_agent.llm.client import StreamDone
from mini_agent.tools.builtin import create_builtin_registry
from mini_agent.tools.registry import Tool, ToolRegistry


class FakeLLM:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def complete(self, messages, tools):
        self.calls.append(list(messages))
        return self._responses.pop(0)

    def complete_stream(self, messages, tools):
        yield StreamDone(self.complete(messages, tools))


def _agent(responses, max_steps=8, on_event=None):
    return Agent(
        llm=FakeLLM(responses),
        tools=create_builtin_registry(),
        system_prompt="系统提示",
        max_steps=max_steps,
        on_event=on_event,
    )


def test_returns_text_when_no_tool_calls():
    agent = _agent([LLMResponse("你好", [])])
    conversation = Conversation()
    result = agent.run("嗨", conversation)
    assert result.text == "你好"
    assert result.steps == 1
    assert result.stop_reason == "completed"


def test_empty_text_becomes_empty_string():
    agent = _agent([LLMResponse(None, [])])
    result = agent.run("嗨", Conversation())
    assert result.text == ""
    assert result.stop_reason == "completed"


def test_executes_tool_and_feeds_result_back():
    agent = _agent(
        [
            LLMResponse(None, [ToolCall(id="c1", name="calculator", arguments={"expression": "123*456"})]),
            LLMResponse("答案是 56088", []),
        ]
    )
    conversation = Conversation()
    result = agent.run("帮我算 123*456", conversation)
    assert result.text == "答案是 56088"
    assert result.steps == 2
    assert [m.role for m in conversation.messages] == ["user", "assistant", "tool", "assistant"]
    assert conversation.messages[2].content == "56088"
    assert conversation.messages[2].tool_call_id == "c1"


def test_multiple_tool_calls_in_one_response():
    agent = _agent(
        [
            LLMResponse(
                None,
                [
                    ToolCall(id="c1", name="calculator", arguments={"expression": "1+1"}),
                    ToolCall(id="c2", name="calculator", arguments={"expression": "2+2"}),
                ],
            ),
            LLMResponse("结果分别是 2 和 4", []),
        ]
    )
    conversation = Conversation()
    agent.run("算两个", conversation)
    tool_messages = [m for m in conversation.messages if m.role == "tool"]
    assert [m.content for m in tool_messages] == ["2", "4"]
    assert [m.tool_call_id for m in tool_messages] == ["c1", "c2"]


def test_system_prompt_is_first_message_sent_to_llm():
    llm = FakeLLM([LLMResponse("ok", [])])
    agent = Agent(llm=llm, tools=create_builtin_registry(), system_prompt="系统提示")
    agent.run("嗨", Conversation())
    sent = llm.calls[0]
    assert sent[0].role == "system"
    assert sent[0].content == "系统提示"
    assert sent[1].role == "user"


def test_max_steps_stops_safely():
    responses = [
        LLMResponse(None, [ToolCall(id=f"c{i}", name="get_current_time", arguments={})])
        for i in range(3)
    ]
    agent = _agent(responses, max_steps=2)
    result = agent.run("一直查时间", Conversation())
    assert result.stop_reason == "max_steps"
    assert result.steps == 2


def test_on_event_reports_tool_call_and_result():
    events = []
    agent = _agent(
        [
            LLMResponse(None, [ToolCall(id="c1", name="calculator", arguments={"expression": "1+1"})]),
            LLMResponse("2", []),
        ],
        on_event=events.append,
    )
    agent.run("1+1", Conversation())
    assert events == ["调用工具 calculator({'expression': '1+1'})", "工具结果: 2"]


def test_tool_error_does_not_crash_loop():
    registry = ToolRegistry()
    registry.register(Tool(name="boom", description="", parameters={}, func=lambda: 1 / 0))
    agent = Agent(
        llm=FakeLLM(
            [
                LLMResponse(None, [ToolCall(id="c1", name="boom", arguments={})]),
                LLMResponse("工具失败了", []),
            ]
        ),
        tools=registry,
        system_prompt="系统提示",
    )
    conversation = Conversation()
    result = agent.run("试试", conversation)
    assert result.text == "工具失败了"
    assert "工具执行出错" in conversation.messages[2].content


def test_empty_text_is_stored_as_empty_string():
    agent = _agent([LLMResponse(None, [])])
    conversation = Conversation()
    agent.run("嗨", conversation)
    assert conversation.messages[-1].role == "assistant"
    assert conversation.messages[-1].content == ""
