from mini_agent.context.conversation import Conversation
from mini_agent.core.agent import Agent
from mini_agent.core.types import LLMResponse, ToolCall
from mini_agent.llm.client import StreamDone
from mini_agent.tools.registry import Tool, ToolRegistry


class FakeLLM:
    def __init__(self, scripts):
        self.scripts = list(scripts)

    def complete_stream(self, messages, tools):
        yield from self.scripts.pop(0)


def _registry():
    registry = ToolRegistry()
    registry.register(Tool(name="echo", description="", parameters={}, func=lambda text: text))
    return registry


def _agent(scripts, registry=None):
    return Agent(
        llm=FakeLLM(scripts),
        tools=registry or _registry(),
        system_prompt="系统提示",
    )


def _tool_response(*calls):
    return [StreamDone(LLMResponse(None, list(calls)))]


def test_tool_events_and_status():
    call = ToolCall(id="c1", name="echo", arguments={"text": "hi"})
    agent = _agent([_tool_response(call), [StreamDone(LLMResponse("done", []))]])
    starts, results = [], []
    conversation = Conversation()
    agent.run(
        "go",
        conversation,
        on_tool_start=starts.append,
        on_tool_result=lambda call, output, status: results.append((output, status)),
    )
    assert starts == [call]
    assert results == [("hi", "ok")]
    assert conversation.messages[2].content == "hi"


def test_denied_tool_still_pairs_and_continues():
    calls = [
        ToolCall(id="c1", name="echo", arguments={"text": "a"}),
        ToolCall(id="c2", name="echo", arguments={"text": "b"}),
    ]
    agent = _agent([_tool_response(*calls), [StreamDone(LLMResponse("done", []))]])
    conversation = Conversation()
    results = []
    agent.run(
        "go",
        conversation,
        approval=lambda call: call.id != "c1",
        on_tool_result=lambda call, output, status: results.append(status),
    )
    assert results == ["denied", "ok"]
    tool_messages = [m for m in conversation.messages if m.role == "tool"]
    assert [m.content for m in tool_messages] == ["用户拒绝了此操作", "b"]


def test_cancel_during_tools_pairs_remaining_calls():
    calls = [
        ToolCall(id="c1", name="echo", arguments={"text": "a"}),
        ToolCall(id="c2", name="echo", arguments={"text": "b"}),
    ]
    agent = _agent([_tool_response(*calls)])
    conversation = Conversation()
    state = {"cancelled": False}

    def on_tool_start(call):
        state["cancelled"] = True

    agent.run(
        "go",
        conversation,
        should_cancel=lambda: state["cancelled"],
        on_tool_start=on_tool_start,
    )
    tool_messages = [m for m in conversation.messages if m.role == "tool"]
    assert [m.content for m in tool_messages] == ["本轮已取消", "本轮已取消"]
    assert conversation.messages[-1].role == "tool"
