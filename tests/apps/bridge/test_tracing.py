import json

from apps.bridge.sessions import SessionStore
from apps.bridge.server import BridgeServer
from apps.bridge.tracing import JsonlTracer, list_traces, load_trace
from fakes import FakeMcpManager
from mini_agent.core.trace import TraceEvent
from mini_agent.core.types import LLMResponse
from mini_agent.llm.client import StreamDelta, StreamDone


def test_jsonl_tracer_writes_events(tmp_path):
    tracer = JsonlTracer(str(tmp_path), "s1")
    tracer.record(TraceEvent("turn_start", {"input": "hi"}))
    lines = [
        json.loads(line)
        for line in open(tracer.path, encoding="utf-8").read().splitlines()
    ]
    assert lines[0]["type"] == "turn_start"
    assert lines[0]["data"] == {"input": "hi"}
    assert "ts" in lines[0]


class ScriptedLLM:
    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.model = "deepseek-chat"

    def complete_stream(self, messages, tools):
        yield from self.scripts.pop(0)


def test_turn_writes_trace_file(tmp_path):
    events = []
    service = BridgeServer(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=ScriptedLLM(
            [[StreamDelta("hi"), StreamDone(LLMResponse("hi", []))]]
        ),
        emit=events.append,
        system_prompt="s",
        mcp_manager=FakeMcpManager(),
        trace_dir=str(tmp_path / "traces"),
    )
    session = service.store.create(str(tmp_path))
    service.start_turn(
        {"id": "r1", "type": "turn.start", "session_id": session.id, "text": "hi"}
    )
    service.wait_idle(timeout=2)
    files = list((tmp_path / "traces").glob("*.jsonl"))
    assert len(files) == 1
    lines = [
        json.loads(line)
        for line in files[0].read_text(encoding="utf-8").splitlines()
    ]
    types = [line["type"] for line in lines]
    assert types[0] == "turn_start"
    assert types[-1] == "turn_end"


def test_record_failure_is_swallowed(tmp_path):
    from pathlib import Path

    tracer = JsonlTracer(str(tmp_path), "s1")
    Path(tracer.path).mkdir()
    tracer.record(TraceEvent("x", {}))


def test_failed_turn_records_error_end(tmp_path):
    class FailingLLM:
        model = "x"

        def complete_stream(self, messages, tools):
            raise RuntimeError("boom")
            yield

    events = []
    service = BridgeServer(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=FailingLLM(),
        emit=events.append,
        system_prompt="s",
        mcp_manager=FakeMcpManager(),
        trace_dir=str(tmp_path / "traces"),
    )
    session = service.store.create(str(tmp_path))
    service.start_turn(
        {"id": "r1", "type": "turn.start", "session_id": session.id, "text": "hi"}
    )
    service.wait_idle(timeout=2)
    files = list((tmp_path / "traces").glob("*.jsonl"))
    assert len(files) == 1
    lines = [
        json.loads(line)
        for line in files[0].read_text(encoding="utf-8").splitlines()
    ]
    assert lines[-1]["type"] == "turn_end"
    assert lines[-1]["data"]["stop_reason"] == "error"


def _write_trace(path, events):
    path.write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )


def test_list_traces_filters_and_sorts(tmp_path):
    import os

    first = tmp_path / "s1-100-a.jsonl"
    second = tmp_path / "s1-200-b.jsonl"
    other = tmp_path / "s2-300-c.jsonl"
    for path in (first, second, other):
        _write_trace(path, [{"ts": 1, "type": "turn_start", "data": {}}])
    os.utime(first, (1000, 1000))
    os.utime(second, (2000, 2000))
    os.utime(other, (3000, 3000))
    files = list_traces(str(tmp_path), "s1")
    assert [item["name"] for item in files] == [
        "s1-200-b.jsonl",
        "s1-100-a.jsonl",
    ]


def test_load_trace_reads_events_and_rejects_invalid(tmp_path):
    import pytest

    path = tmp_path / "s1-100-a.jsonl"
    _write_trace(path, [{"ts": 1, "type": "turn_start", "data": {"input": "hi"}}])
    events = load_trace(str(tmp_path), "s1", path.name)
    assert events[0]["type"] == "turn_start"
    with pytest.raises(ValueError):
        load_trace(str(tmp_path), "s1", "../s1-100-a.jsonl")
    with pytest.raises(ValueError):
        load_trace(str(tmp_path), "s1", "s2-300-c.jsonl")


def test_trace_requests_return_results(tmp_path):
    trace_dir = tmp_path / "traces"
    trace_dir.mkdir()
    _write_trace(
        trace_dir / "s1-100-a.jsonl",
        [{"ts": 1, "type": "turn_start", "data": {}}],
    )
    events = []
    service = BridgeServer(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=object(),
        emit=events.append,
        system_prompt="s",
        mcp_manager=FakeMcpManager(),
        trace_dir=str(trace_dir),
    )
    service.handle({"id": "r1", "type": "trace.list", "session_id": "s1"})
    listing = [e for e in events if e["type"] == "trace.list.result"][0]
    assert listing["traces"][0]["name"] == "s1-100-a.jsonl"

    service.handle(
        {
            "id": "r2",
            "type": "trace.load",
            "session_id": "s1",
            "name": "s1-100-a.jsonl",
        }
    )
    result = [e for e in events if e["type"] == "trace.load.result"][0]
    assert result["events"][0]["type"] == "turn_start"


def test_list_traces_rejects_glob_and_path_session_ids(tmp_path):
    import pytest

    _write_trace(tmp_path / "s1-1-a.jsonl", [{"ts": 1, "type": "x", "data": {}}])
    assert list_traces(str(tmp_path), "*") == []
    assert list_traces(str(tmp_path), "../x") == []
    with pytest.raises(ValueError):
        load_trace(str(tmp_path), "*", "s1-1-a.jsonl")
