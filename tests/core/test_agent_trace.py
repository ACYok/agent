from mini_agent.context.conversation import Conversation
from mini_agent.core.agent import Agent
from mini_agent.core.types import LLMResponse, ToolCall
from mini_agent.llm.client import StreamDone
from mini_agent.tools.builtin import create_builtin_registry


class ScriptedLLM:
    def __init__(self, scripts):
        self.scripts = list(scripts)

    def complete_stream(self, messages, tools):
        yield from self.scripts.pop(0)


class RecordingTracer:
    def __init__(self):
        self.events = []

    def record(self, event):
        self.events.append(event)


def test_agent_records_trace_events():
    call = ToolCall(id="c1", name="calculator", arguments={"expression": "1+1"})
    llm = ScriptedLLM(
        [
            [StreamDone(LLMResponse(None, [call]))],
            [StreamDone(LLMResponse("2", []))],
        ]
    )
    tracer = RecordingTracer()
    agent = Agent(
        llm=llm,
        tools=create_builtin_registry(),
        system_prompt="s",
        tracer=tracer,
    )
    result = agent.run("1+1", Conversation())
    types = [event.type for event in tracer.events]
    assert types[0] == "turn_start"
    assert types.count("llm_request") == 2
    assert types.count("llm_response") == 2
    assert "tool_call" in types
    assert "tool_result" in types
    assert types[-1] == "turn_end"
    assert tracer.events[-1].data["stop_reason"] == "completed"
    assert tracer.events[-1].data["steps"] == 2
    assert result.text == "2"
