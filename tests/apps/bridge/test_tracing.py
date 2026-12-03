import json

from apps.bridge.sessions import SessionStore
from apps.bridge.server import BridgeServer
from apps.bridge.tracing import JsonlTracer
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
