import threading

from apps.bridge.sessions import SessionStore
from apps.bridge.server import BridgeServer
from fakes import FakeMcpManager
from mini_agent.core.types import LLMResponse
from mini_agent.llm.client import StreamDelta, StreamDone


class ScriptedLLM:
    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.model = "deepseek-chat"

    def complete_stream(self, messages, tools):
        yield from self.scripts.pop(0)


class FailingLLM:
    model = "deepseek-chat"

    def complete_stream(self, messages, tools):
        raise RuntimeError("boom")
        yield  # pragma: no cover


def _service(tmp_path, llm):
    events = []
    service = BridgeServer(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=llm,
        emit=events.append,
        system_prompt="系统提示",
        mcp_manager=FakeMcpManager(),
    )
    return service, events


def test_turn_streams_and_persists(tmp_path):
    llm = ScriptedLLM(
        [[StreamDelta("你"), StreamDelta("好"), StreamDone(LLMResponse("你好", []))]]
    )
    service, events = _service(tmp_path, llm)
    session = service.store.create(str(tmp_path))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "嗨"})
    service.wait_idle(timeout=2)
    types = [e["type"] for e in events]
    assert types.count("assistant.delta") == 2
    assert "assistant.done" in types
    assert events[-1] == {
        "type": "turn.done",
        "session_id": session.id,
        "stop_reason": "completed",
        "steps": 1,
    }
    _, messages = service.store.load(session.id)
    assert [m.role for m in messages] == ["user", "assistant"]
    assert messages[1].content == "你好"


def test_cancel_marks_interrupted(tmp_path):
    started = threading.Event()
    release = threading.Event()

    class SlowLLM:
        model = "deepseek-chat"

        def complete_stream(self, messages, tools):
            yield StreamDelta("部分")
            started.set()
            release.wait(timeout=2)
            yield StreamDone(LLMResponse("部分内容", []))

    llm = SlowLLM()
    service, events = _service(tmp_path, llm)
    session = service.store.create(str(tmp_path))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    assert started.wait(timeout=2)
    service.cancel(session.id)
    release.set()
    service.wait_idle(timeout=2)
    done = [e for e in events if e["type"] == "assistant.done"][0]
    assert done["interrupted"] is True
    _, messages = service.store.load(session.id)
    assert messages[-1].interrupted is True


def test_concurrent_turn_rejected(tmp_path):
    started = threading.Event()
    release = threading.Event()

    class SlowLLM:
        model = "deepseek-chat"

        def complete_stream(self, messages, tools):
            yield StreamDelta("…")
            started.set()
            release.wait(timeout=2)
            yield StreamDone(LLMResponse("…", []))

    service, events = _service(tmp_path, SlowLLM())
    session = service.store.create(str(tmp_path))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "一"})
    assert started.wait(timeout=2)
    service.start_turn({"id": "r2", "type": "turn.start", "session_id": session.id, "text": "二"})
    release.set()
    service.wait_idle(timeout=2)
    errors = [e for e in events if e["type"] == "error"]
    assert any("已有对话" in e["message"] for e in errors)
    assert any(
        e["type"] == "turn.done" and e.get("stop_reason") == "rejected"
        for e in events
    )


def test_llm_failure_emits_error(tmp_path):
    service, events = _service(tmp_path, FailingLLM())
    session = service.store.create(str(tmp_path))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "嗨"})
    service.wait_idle(timeout=2)
    assert any(e["type"] == "error" for e in events)


def test_malformed_requests_do_not_crash(tmp_path):
    service, events = _service(tmp_path, ScriptedLLM([]))
    service.handle([1, 2])  # type: ignore[arg-type]
    service.handle({"id": "r2", "type": "session.delete"})
    service.handle({"id": "r3", "type": "settings.update", "max_steps": "abc"})
    service.start_turn({"id": "r4", "type": "turn.start", "text": "hi"})
    assert len([e for e in events if e["type"] == "error"]) >= 4
