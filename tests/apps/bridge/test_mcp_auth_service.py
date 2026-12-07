from apps.bridge.sessions import SessionStore
from apps.bridge.server import BridgeServer
from fakes import FakeMcpManager
from mini_agent.tools.mcp import McpError


def _service(tmp_path, manager):
    events = []
    service = BridgeServer(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=object(),
        emit=events.append,
        system_prompt="s",
        mcp_manager=manager,
    )
    return service, events


def test_mcp_authorize_forwards_to_manager(tmp_path):
    manager = FakeMcpManager()
    service, events = _service(tmp_path, manager)
    service.handle({"id": "r1", "type": "mcp.authorize", "server": "demo"})
    assert manager.authorized == ["demo"]
    assert events == []


def test_mcp_authorize_reports_errors(tmp_path):
    manager = FakeMcpManager()
    manager.authorize_error = McpError("服务器不支持 OAuth: demo")
    service, events = _service(tmp_path, manager)
    service.handle({"id": "r1", "type": "mcp.authorize", "server": "demo"})
    assert events[0]["type"] == "error"
    assert events[0]["id"] == "r1"
    assert "OAuth" in events[0]["message"]
