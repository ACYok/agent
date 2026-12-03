import threading

from apps.bridge.sessions import SessionStore
from apps.bridge.server import BridgeServer
from fakes import FakeMcpManager
from mini_agent.core.types import LLMResponse, ToolCall
from mini_agent.llm.client import StreamDone


class ToolLLM:
    model = "deepseek-chat"

    def __init__(self, call):
        self.call = call
        self.step = 0

    def complete_stream(self, messages, tools):
        if self.step == 0:
            self.step += 1
            yield StreamDone(LLMResponse(None, [self.call]))
        else:
            yield StreamDone(LLMResponse("done", []))


def _service(tmp_path, workspace, call):
    events = []
    service = BridgeServer(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=ToolLLM(call),
        emit=events.append,
        system_prompt="系统提示",
        mcp_manager=FakeMcpManager(),
    )
    session = service.store.create(str(workspace))
    return service, events, session


def _wait_requests(events, count):
    for _ in range(50):
        requests = [e for e in events if e["type"] == "approval.request"]
        if len(requests) >= count:
            return requests
        threading.Event().wait(0.05)
    return [e for e in events if e["type"] == "approval.request"]


def test_write_new_file_diff(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call = ToolCall(id="c1", name="write_file", arguments={"path": "a.txt", "content": "hello"})
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = _wait_requests(events, 1)[0]
    assert "+hello" in request["diff"]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)


def test_write_overwrite_diff(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("old\n", encoding="utf-8")
    call = ToolCall(id="c1", name="write_file", arguments={"path": "a.txt", "content": "new\n"})
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = _wait_requests(events, 1)[0]
    assert "-old" in request["diff"]
    assert "+new" in request["diff"]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)


def test_edit_snippet_diff(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("timeout = 60\n", encoding="utf-8")
    call = ToolCall(
        id="c1",
        name="edit_file",
        arguments={"path": "a.txt", "old_string": "timeout = 60", "new_string": "timeout = 90"},
    )
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "改"})
    request = _wait_requests(events, 1)[0]
    assert "- timeout = 60" in request["diff"]
    assert "+ timeout = 90" in request["diff"]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)


def test_outside_path_has_no_diff(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call = ToolCall(id="c1", name="write_file", arguments={"path": "../x.txt", "content": "x"})
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = _wait_requests(events, 1)[0]
    assert "diff" not in request
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)


def test_invalid_decision_errors_and_reemits(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call = ToolCall(id="c1", name="write_file", arguments={"path": "a.txt", "content": "x"})
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    first = _wait_requests(events, 1)[0]
    service.respond_approval({"id": first["id"], "decision": "bogus"})
    requests = _wait_requests(events, 2)
    assert len(requests) == 2
    assert requests[1]["id"] == first["id"]
    assert any("无效的审批响应" in e.get("message", "") for e in events if e["type"] == "error")
    service.respond_approval({"id": first["id"], "decision": "deny"})
    service.wait_idle(timeout=5)


def test_write_large_old_file_marks_truncation(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "big.txt").write_text("x" * 120_000, encoding="utf-8")
    call = ToolCall(
        id="c1", name="write_file", arguments={"path": "big.txt", "content": "new"}
    )
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = _wait_requests(events, 1)[0]
    assert "仅比较前 100 KB" in request["diff"]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)


def test_outside_existing_file_not_read(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (tmp_path / "outside.txt").write_text("TOP_SECRET_CONTENT", encoding="utf-8")
    call = ToolCall(
        id="c1", name="write_file", arguments={"path": "../outside.txt", "content": "x"}
    )
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = _wait_requests(events, 1)[0]
    assert "diff" not in request
    assert "TOP_SECRET_CONTENT" not in str(request)
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)
