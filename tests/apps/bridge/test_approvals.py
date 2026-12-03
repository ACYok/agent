import threading

import pytest

from apps.bridge.sessions import SessionStore
from apps.bridge.server import BridgeServer
from fakes import FakeMcpManager
from mini_agent.core.types import LLMResponse, ToolCall
from mini_agent.llm.client import StreamDelta, StreamDone


class ToolLLM:
    """第一步要求调用一个工具，第二步直接回答。"""

    def __init__(self, call):
        self.call = call
        self.model = "deepseek-chat"
        self.step = 0

    def complete_stream(self, messages, tools):
        if self.step == 0:
            self.step += 1
            yield StreamDone(LLMResponse(None, [self.call]))
        else:
            yield StreamDone(LLMResponse("done", []))


def _service(tmp_path, workspace, llm):
    events = []
    service = BridgeServer(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=llm,
        emit=events.append,
        system_prompt="系统提示",
        mcp_manager=FakeMcpManager(),
    )
    session = service.store.create(str(workspace))
    return service, events, session


def test_read_is_auto_allowed(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("hello", encoding="utf-8")
    call = ToolCall(id="c1", name="read_file", arguments={"path": "a.txt"})
    service, events, session = _service(tmp_path, workspace, ToolLLM(call))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "读"})
    service.wait_idle(timeout=2)
    assert not [e for e in events if e["type"] == "approval.request"]
    results = [e for e in events if e["type"] == "tool.result"]
    assert results[0]["status"] == "ok"
    assert "hello" in results[0]["output"]


def test_write_requires_approval_and_deny_pairs(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call = ToolCall(
        id="c1", name="write_file", arguments={"path": "a.txt", "content": "x"}
    )
    service, events, session = _service(tmp_path, workspace, ToolLLM(call))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = None
    for _ in range(50):
        requests = [e for e in events if e["type"] == "approval.request"]
        if requests:
            request = requests[0]
            break
        threading.Event().wait(0.05)
    assert request is not None
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=2)
    results = [e for e in events if e["type"] == "tool.result"]
    assert results[0]["status"] == "denied"
    assert not (workspace / "a.txt").exists()


def test_allow_session_skips_second_prompt(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()

    class TwoWritesLLM:
        model = "deepseek-chat"

        def __init__(self):
            self.step = 0

        def complete_stream(self, messages, tools):
            if self.step < 2:
                self.step += 1
                yield StreamDone(
                    LLMResponse(
                        None,
                        [ToolCall(id=f"c{self.step}", name="write_file",
                                  arguments={"path": f"f{self.step}.txt", "content": "x"})],
                    )
                )
            else:
                yield StreamDone(LLMResponse("done", []))

    service, events, session = _service(tmp_path, workspace, TwoWritesLLM())
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写两次"})
    request = None
    for _ in range(50):
        requests = [e for e in events if e["type"] == "approval.request"]
        if requests:
            request = requests[0]
            break
        threading.Event().wait(0.05)
    service.respond_approval({"id": request["id"], "decision": "allow_session"})
    service.wait_idle(timeout=2)
    requests = [e for e in events if e["type"] == "approval.request"]
    assert len(requests) == 1
    assert (workspace / "f1.txt").exists() and (workspace / "f2.txt").exists()


def test_legacy_session_without_workspace_errors(tmp_path):
    service, events, session = _service(tmp_path, tmp_path, ToolLLM(ToolCall(id="c1", name="read_file", arguments={"path": "a.txt"})))
    service.store._conn.execute("UPDATE sessions SET workspace = '' WHERE id = ?", (session.id,))
    service.store._conn.commit()
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "读"})
    service.wait_idle(timeout=2)
    assert any("没有工作区" in e.get("message", "") for e in events if e["type"] == "error")
    _, messages = service.store.load(session.id)
    assert messages == []


def test_cancel_while_awaiting_approval_denies(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call = ToolCall(
        id="c1", name="write_file", arguments={"path": "a.txt", "content": "x"}
    )
    service, events, session = _service(tmp_path, workspace, ToolLLM(call))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = None
    for _ in range(50):
        requests = [e for e in events if e["type"] == "approval.request"]
        if requests:
            request = requests[0]
            break
        threading.Event().wait(0.05)
    assert request is not None
    service.cancel(session.id)
    service.wait_idle(timeout=2)
    results = [e for e in events if e["type"] == "tool.result"]
    assert results[0]["status"] == "denied"
    assert not (workspace / "a.txt").exists()


def test_tool_messages_are_persisted(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("hello", encoding="utf-8")
    call = ToolCall(id="c1", name="read_file", arguments={"path": "a.txt"})
    service, events, session = _service(tmp_path, workspace, ToolLLM(call))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "读"})
    service.wait_idle(timeout=2)
    _, messages = service.store.load(session.id)
    assert [m.role for m in messages] == ["user", "assistant", "tool", "assistant"]
    assert messages[1].tool_calls[0].id == "c1"
    assert messages[2].tool_call_id == "c1"
    assert messages[2].content == "hello"


def test_session_allow_is_scoped_to_session(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()

    class TwoWritesLLM:
        model = "deepseek-chat"

        def __init__(self):
            self.step = 0

        def complete_stream(self, messages, tools):
            if self.step % 2 == 0:
                self.step += 1
                yield StreamDone(
                    LLMResponse(
                        None,
                        [ToolCall(id=f"c{self.step}", name="write_file",
                                  arguments={"path": "a.txt", "content": "x"})],
                    )
                )
            else:
                self.step += 1
                yield StreamDone(LLMResponse("done", []))

    service, events, session = _service(tmp_path, workspace, TwoWritesLLM())
    other = service.store.create(str(workspace))

    def wait_requests(count):
        for _ in range(50):
            requests = [e for e in events if e["type"] == "approval.request"]
            if len(requests) >= count:
                return requests
            threading.Event().wait(0.05)
        return [e for e in events if e["type"] == "approval.request"]

    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    requests = wait_requests(1)
    service.respond_approval({"id": requests[0]["id"], "decision": "allow_session"})
    service.wait_idle(timeout=2)

    service.start_turn({"id": "r2", "type": "turn.start", "session_id": other.id, "text": "写"})
    requests = wait_requests(2)
    assert len(requests) == 2
    service.respond_approval({"id": requests[1]["id"], "decision": "deny"})
    service.wait_idle(timeout=2)


def test_write_preview_contains_content(tmp_path):
    service, events, session = _service(
        tmp_path, tmp_path, ToolLLM(ToolCall(id="c1", name="read_file", arguments={"path": "a"}))
    )
    preview = service.approvals.preview("write_file", {"path": "a.txt", "content": "秘密内容"})
    assert "秘密内容" in preview


def _wait_for(events, event_type):
    for _ in range(50):
        found = [e for e in events if e["type"] == event_type]
        if found:
            return found
        threading.Event().wait(0.05)
    return []


@pytest.mark.parametrize(
    "name,arguments,expect_approval",
    [
        ("list_dir", {}, False),
        ("read_file", {"path": "a.txt"}, False),
        ("calculator", {"expression": "1+1"}, False),
        ("get_current_time", {}, False),
        ("write_file", {"path": "w.txt", "content": "x"}, True),
        (
            "edit_file",
            {"path": "a.txt", "old_string": "hello", "new_string": "bye"},
            True,
        ),
        ("run_command", {"command": "echo hi"}, True),
        ("no_such_tool", {}, True),
    ],
)
def test_tool_policy_drives_approval(tmp_path, name, arguments, expect_approval):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("hello", encoding="utf-8")
    call = ToolCall(id="c1", name=name, arguments=arguments)
    service, events, session = _service(tmp_path, workspace, ToolLLM(call))
    service.start_turn(
        {"id": "r1", "type": "turn.start", "session_id": session.id, "text": "执行"}
    )
    if expect_approval:
        requests = _wait_for(events, "approval.request")
        assert requests
        service.respond_approval({"id": requests[0]["id"], "decision": "deny"})
        service.wait_idle(timeout=2)
        results = [e for e in events if e["type"] == "tool.result"]
        assert results[0]["status"] == "denied"
    else:
        service.wait_idle(timeout=2)
        assert not [e for e in events if e["type"] == "approval.request"]
        results = [e for e in events if e["type"] == "tool.result"]
        assert results and results[0]["status"] == "ok"
