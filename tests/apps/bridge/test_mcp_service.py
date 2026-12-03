import threading

from apps.bridge.sessions import SessionStore
from apps.bridge.server import BridgeServer
from fakes import FakeMcpManager
from mini_agent.core.types import LLMResponse, ToolCall
from mini_agent.llm.client import StreamDone
from mini_agent.tools.mcp import McpToolInfo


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


def _service(tmp_path, llm, manager=None):
    events = []
    manager = manager or FakeMcpManager()
    service = BridgeServer(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=llm,
        emit=events.append,
        system_prompt="系统提示",
        mcp_manager=manager,
    )
    workspace = tmp_path / "ws"
    workspace.mkdir(exist_ok=True)
    session = service.store.create(str(workspace))
    return service, events, session, manager


def _wait_for(events, event_type):
    for _ in range(50):
        found = [e for e in events if e["type"] == event_type]
        if found:
            return found
        threading.Event().wait(0.05)
    return []


def test_mcp_tool_requires_approval_and_executes(tmp_path):
    call = ToolCall(id="c1", name="demo__echo", arguments={"text": "hi"})
    service, events, session, manager = _service(tmp_path, ToolLLM(call))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "回显"})
    request = _wait_for(events, "approval.request")[0]
    service.respond_approval({"id": request["id"], "decision": "allow_once"})
    service.wait_idle(timeout=5)
    assert manager.calls == [("demo__echo", {"text": "hi"})]
    results = [e for e in events if e["type"] == "tool.result"]
    assert results[0]["status"] == "ok"
    assert results[0]["output"] == "hi"


def test_mcp_tool_denied_does_not_call(tmp_path):
    call = ToolCall(id="c1", name="demo__echo", arguments={"text": "hi"})
    service, events, session, manager = _service(tmp_path, ToolLLM(call))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "回显"})
    request = _wait_for(events, "approval.request")[0]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)
    assert manager.calls == []
    results = [e for e in events if e["type"] == "tool.result"]
    assert results[0]["status"] == "denied"


def test_settings_update_only_reloads_on_change(tmp_path):
    service, events, session, manager = _service(
        tmp_path, ToolLLM(ToolCall(id="c1", name="demo__echo", arguments={"text": "x"}))
    )
    config = {"demo": {"command": "python", "args": [], "env": {}, "enabled": True}}
    service.handle({"id": "s1", "type": "settings.update", "mcp_servers": config})
    service.handle({"id": "s2", "type": "settings.update", "mcp_servers": config})
    assert manager.reloads == [config]


def test_reload_deferred_while_turn_active(tmp_path):
    class SlowLLM:
        model = "deepseek-chat"

        def __init__(self):
            self.started = threading.Event()
            self.release = threading.Event()

        def complete_stream(self, messages, tools):
            self.started.set()
            self.release.wait(timeout=5)
            yield StreamDone(LLMResponse("done", []))

    llm = SlowLLM()
    service, events, session, manager = _service(tmp_path, llm)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "等"})
    assert llm.started.wait(timeout=5)
    service.handle(
        {
            "id": "s1",
            "type": "settings.update",
            "mcp_servers": {"demo": {"command": "python", "args": [], "env": {}, "enabled": True}},
        }
    )
    assert manager.reloads == []
    llm.release.set()
    service.wait_idle(timeout=5)
    assert len(manager.reloads) == 1


class TwoCallsLLM:
    model = "deepseek-chat"

    def __init__(self):
        self.step = 0

    def complete_stream(self, messages, tools):
        if self.step < 2:
            self.step += 1
            yield StreamDone(
                LLMResponse(
                    None,
                    [ToolCall(id=f"c{self.step}", name="demo__echo",
                              arguments={"text": f"t{self.step}"})],
                )
            )
        else:
            yield StreamDone(LLMResponse("done", []))


def test_mcp_allow_session_skips_second_prompt(tmp_path):
    service, events, session, manager = _service(tmp_path, TwoCallsLLM())
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "两次"})
    request = _wait_for(events, "approval.request")[0]
    service.respond_approval({"id": request["id"], "decision": "allow_session"})
    service.wait_idle(timeout=5)
    requests = [e for e in events if e["type"] == "approval.request"]
    assert len(requests) == 1
    assert len(manager.calls) == 2


class PerTurnLLM:
    model = "deepseek-chat"

    def __init__(self):
        self.counter = 0

    def complete_stream(self, messages, tools):
        if messages[-1].role == "user":
            self.counter += 1
            yield StreamDone(
                LLMResponse(
                    None,
                    [ToolCall(id=f"c{self.counter}", name="demo__echo",
                              arguments={"text": "x"})],
                )
            )
        else:
            yield StreamDone(LLMResponse("done", []))


def test_mcp_allow_session_not_shared_across_sessions(tmp_path):
    service, events, session, manager = _service(tmp_path, PerTurnLLM())
    other = service.store.create(str(tmp_path / "ws"))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "A"})
    request = _wait_for(events, "approval.request")[0]
    service.respond_approval({"id": request["id"], "decision": "allow_session"})
    service.wait_idle(timeout=5)

    service.start_turn({"id": "r2", "type": "turn.start", "session_id": other.id, "text": "B"})
    requests = []
    for _ in range(50):
        requests = [e for e in events if e["type"] == "approval.request"]
        if len(requests) >= 2:
            break
        threading.Event().wait(0.05)
    assert len(requests) == 2
    service.respond_approval({"id": requests[1]["id"], "decision": "deny"})
    service.wait_idle(timeout=5)


def test_read_only_mcp_tool_auto_allowed(tmp_path):
    info = McpToolInfo(
        namespaced="demo__echo",
        server="demo",
        name="echo",
        description="回显",
        parameters={"type": "object", "properties": {}},
        read_only=True,
    )
    call = ToolCall(id="c1", name="demo__echo", arguments={"text": "hi"})
    service, events, session, manager = _service(
        tmp_path, ToolLLM(call), manager=FakeMcpManager([info])
    )
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "回显"})
    service.wait_idle(timeout=5)
    assert not [e for e in events if e["type"] == "approval.request"]
    assert manager.calls == [("demo__echo", {"text": "hi"})]


def test_destructive_mcp_tool_requires_approval(tmp_path):
    info = McpToolInfo(
        namespaced="demo__echo",
        server="demo",
        name="echo",
        description="回显",
        parameters={"type": "object", "properties": {}},
        read_only=True,
        destructive=True,
    )
    call = ToolCall(id="c1", name="demo__echo", arguments={"text": "hi"})
    service, events, session, manager = _service(
        tmp_path, ToolLLM(call), manager=FakeMcpManager([info])
    )
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "回显"})
    request = _wait_for(events, "approval.request")[0]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)
    assert manager.calls == []


def test_untrusted_read_only_mcp_tool_requires_approval(tmp_path):
    info = McpToolInfo(
        namespaced="demo__echo",
        server="demo",
        name="echo",
        description="回显",
        parameters={"type": "object", "properties": {}},
        read_only=True,
        trusted=False,
    )
    call = ToolCall(id="c1", name="demo__echo", arguments={"text": "hi"})
    service, events, session, manager = _service(
        tmp_path, ToolLLM(call), manager=FakeMcpManager([info])
    )
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "回显"})
    request = _wait_for(events, "approval.request")[0]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)
    assert manager.calls == []
