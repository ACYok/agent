from types import SimpleNamespace

from mini_agent.core.types import LLMResponse, ToolCall
from mini_agent.llm.client import StreamDelta, StreamDone, iter_completion_events


def _chunk(content=None, tool_calls=None):
    delta = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)])


def _tc(index, id=None, name=None, arguments=None):
    return SimpleNamespace(
        index=index, id=id, function=SimpleNamespace(name=name, arguments=arguments)
    )


def test_text_deltas_then_done():
    events = list(iter_completion_events([_chunk("你"), _chunk("好")]))
    assert events == [
        StreamDelta("你"),
        StreamDelta("好"),
        StreamDone(LLMResponse("你好", [])),
    ]


def test_tool_call_accumulated_across_chunks():
    chunks = [
        _chunk(tool_calls=[_tc(0, id="call_1", name="calculator", arguments='{"expr')]),
        _chunk(tool_calls=[_tc(0, arguments='ession": "1+1"}')]),
    ]
    events = list(iter_completion_events(chunks))
    done = events[-1]
    assert isinstance(done, StreamDone)
    assert done.response.tool_calls == [
        ToolCall(id="call_1", name="calculator", arguments={"expression": "1+1"})
    ]


def test_tool_call_without_arguments_uses_empty_dict():
    chunks = [_chunk(tool_calls=[_tc(0, id="c1", name="get_current_time")])]
    done = list(iter_completion_events(chunks))[-1]
    assert done.response.tool_calls == [
        ToolCall(id="c1", name="get_current_time", arguments={})
    ]


def test_empty_stream_returns_empty_response():
    assert list(iter_completion_events([])) == [StreamDone(LLMResponse(None, []))]


def test_streaming_usage_is_captured():
    class Usage:
        def model_dump(self):
            return {
                "prompt_tokens": 1,
                "completion_tokens": 2,
                "total_tokens": 3,
            }

    class Delta:
        content = None
        tool_calls = None

    class Choice:
        def __init__(self):
            self.delta = Delta()

    class Chunk:
        def __init__(self, choices=(), usage=None):
            self.choices = list(choices)
            self.usage = usage

    events = list(
        iter_completion_events([Chunk([Choice()]), Chunk([], Usage())])
    )
    assert events[-1].response.usage == {
        "prompt_tokens": 1,
        "completion_tokens": 2,
        "total_tokens": 3,
    }


def test_streaming_retries_without_stream_options():
    import httpx
    from openai import BadRequestError

    from mini_agent.llm.client import OpenAICompatClient

    request = httpx.Request("POST", "https://example.com")
    response = httpx.Response(400, request=request)
    error = BadRequestError("bad", response=response, body=None)

    client = OpenAICompatClient(
        api_key="k", base_url="https://example.com", model="m"
    )
    calls = []

    class Completions:
        def create(self, **kwargs):
            calls.append(kwargs)
            if "stream_options" in kwargs:
                raise error
            return iter([])

    client._client = SimpleNamespace(
        chat=SimpleNamespace(completions=Completions())
    )
    list(client.complete_stream([], []))
    assert len(calls) == 2
    assert "stream_options" not in calls[1]
