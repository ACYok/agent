import asyncio
import socket
import subprocess
import sys
import time
from types import SimpleNamespace
from pathlib import Path

import httpx2
import pytest
from oauth_test_server import start_oauth_server

from mini_agent.tools.mcp import McpError, McpManager

DEMO_SERVER = str(Path(__file__).resolve().parents[2] / "examples" / "mcp_demo_server.py")


def _config(command, args, enabled=True):
    return {"command": command, "args": args, "env": {}, "enabled": enabled}


def _wait_until(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _flaky_server(tmp_path):
    script = tmp_path / "flaky_server.py"
    script.write_text(
        "import runpy, sys\n"
        "from pathlib import Path\n"
        "marker = Path(sys.argv[1])\n"
        "if not marker.exists():\n"
        "    marker.write_text('1')\n"
        "    sys.exit(1)\n"
        "runpy.run_path(sys.argv[2], run_name='__main__')\n",
        encoding="utf-8",
    )
    return script


def test_manager_discovers_and_calls_demo_server():
    events = []
    manager = McpManager(
        lambda servers: events.append({"type": "mcp.servers", "servers": servers})
    )
    manager.reload({"demo": _config(sys.executable, [DEMO_SERVER])})
    try:
        manager.wait_ready(timeout=30)
        names = {info.namespaced for info in manager.tools()}
        assert "demo__echo" in names
        assert "demo__add" in names
        assert manager.call("demo__echo", {"text": "hi"}) == "hi"
        assert manager.call("demo__add", {"a": 1, "b": 2}) == "3"
        status = manager.status()[0]
        assert status["status"] == "ready"
        assert status["tools"] == 2
        assert any(e["type"] == "mcp.servers" for e in events)
    finally:
        manager.stop()


def test_negotiates_2026_07_28_protocol():
    manager = McpManager(lambda servers: None)
    manager.reload({"demo": _config(sys.executable, [DEMO_SERVER])})
    try:
        manager.wait_ready(timeout=30)
        status = manager.status()[0]
        assert status["status"] == "ready"
        assert status["protocol"] == "2026-07-28"
    finally:
        manager.stop()


def test_bad_command_marks_error_without_raising():
    manager = McpManager(lambda event: None)
    manager.reload(
        {"bad": _config("definitely-not-a-real-command-xyz", []),
         "demo": _config(sys.executable, [DEMO_SERVER])}
    )
    try:
        manager.wait_ready(timeout=30)
        statuses = {s["name"]: s for s in manager.status()}
        assert statuses["bad"]["status"] == "error"
        assert statuses["bad"]["error"]
        assert statuses["demo"]["status"] == "ready"
        names = {info.namespaced for info in manager.tools()}
        assert "demo__echo" in names
    finally:
        manager.stop()


def test_disabled_server_not_started():
    manager = McpManager(lambda event: None)
    manager.reload({"demo": _config(sys.executable, [DEMO_SERVER], enabled=False)})
    try:
        manager.wait_ready(timeout=5)
        assert manager.status()[0]["status"] == "disabled"
        assert manager.tools() == []
    finally:
        manager.stop()


def test_call_failure_marks_server_error(tmp_path):
    statuses = []
    script = tmp_path / "crash_server.py"
    script.write_text(
        "from mcp.server.mcpserver import MCPServer\n"
        "import os\n"
        "mcp = MCPServer('crash')\n"
        "@mcp.tool()\n"
        "def die() -> str:\n"
        "    os._exit(1)\n"
        "mcp.run()\n",
        encoding="utf-8",
    )
    manager = McpManager(
        lambda servers: statuses.append(servers),
        reconnect_initial=0.05,
        reconnect_max=0.2,
        call_timeout=2.0,
    )
    manager.reload(
        {"crash": _config(sys.executable, [str(script)])}
    )
    try:
        manager.wait_ready(timeout=30)
        with pytest.raises(McpError):
            manager.call("crash__die", {})
        assert any(
            entry["status"] == "error"
            for snapshot in statuses
            for entry in snapshot
        )
    finally:
        manager.stop()


def test_stop_is_bounded_with_silent_server():
    import time

    manager = McpManager(lambda event: None)
    manager.reload(
        {"silent": _config(sys.executable, ["-c", "import time; time.sleep(60)"])}
    )
    time.sleep(0.5)
    started = time.monotonic()
    manager.stop()
    assert time.monotonic() - started < 3.0


def test_status_callback_receives_plain_server_list():
    seen = []
    manager = McpManager(seen.append)
    manager.reload({"demo": _config(sys.executable, [DEMO_SERVER], enabled=False)})
    try:
        manager.wait_ready(timeout=5)
        assert isinstance(seen[-1], list)
        assert seen[-1][0]["name"] == "demo"
        assert seen[-1][0]["status"] == "disabled"
    finally:
        manager.stop()


def test_reconnects_after_initial_start_failure(tmp_path):
    marker = tmp_path / "started"
    script = _flaky_server(tmp_path)
    manager = McpManager(
        lambda servers: None,
        reconnect_initial=0.05,
        reconnect_max=0.2,
    )
    manager.reload(
        {"flaky": _config(sys.executable, [str(script), str(marker), DEMO_SERVER])}
    )
    try:
        assert _wait_until(
            lambda: manager.status()
            and manager.status()[0]["status"] == "ready"
            and {i.namespaced for i in manager.tools()}
            == {"flaky__echo", "flaky__add"},
            timeout=15,
        )
        assert marker.exists()
    finally:
        manager.stop()


def test_call_failure_recovers_and_keeps_names(tmp_path):
    script = tmp_path / "crash_server.py"
    script.write_text(
        "from mcp.server.mcpserver import MCPServer\n"
        "import os\n"
        "mcp = MCPServer('crash')\n"
        "@mcp.tool()\n"
        "def die() -> str:\n"
        "    os._exit(1)\n"
        "mcp.run()\n",
        encoding="utf-8",
    )
    manager = McpManager(
        lambda servers: None,
        reconnect_initial=0.05,
        reconnect_max=0.2,
        call_timeout=2.0,
    )
    manager.reload({"crash": _config(sys.executable, [str(script)])})
    try:
        manager.wait_ready(timeout=30)
        with pytest.raises(McpError):
            manager.call("crash__die", {})
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "ready"
            and {i.namespaced for i in manager.tools()} == {"crash__die"},
            timeout=15,
        )
    finally:
        manager.stop()


def test_monitor_raises_on_health_check_failure():
    from mini_agent.tools.mcp import _ServerState

    manager = McpManager(
        lambda servers: None, health_interval=0.05, health_timeout=0.05
    )
    state = _ServerState(name="x", config=None)
    state.wake = asyncio.Event()

    class BadClient:
        async def list_tools(self):
            raise RuntimeError("dead")

    with pytest.raises(RuntimeError, match="健康检查失败"):
        asyncio.run(manager._monitor(state, BadClient()))


def test_monitor_times_out_on_unresponsive_session():
    from mini_agent.tools.mcp import _ServerState

    manager = McpManager(
        lambda servers: None, health_interval=0.05, health_timeout=0.05
    )
    state = _ServerState(name="x", config=None)
    state.wake = asyncio.Event()

    class SlowClient:
        async def list_tools(self):
            await asyncio.sleep(1)

    with pytest.raises(RuntimeError, match="健康检查失败"):
        asyncio.run(manager._monitor(state, SlowClient()))


def test_late_call_failure_ignored_when_session_replaced():
    from mini_agent.tools.mcp import _ServerState

    manager = McpManager(lambda servers: None)
    state = _ServerState(name="x", config=None, status="ready")
    new_client = object()
    state.client = new_client
    assert manager._mark_call_failure(state, object(), RuntimeError("late")) is False
    assert state.status == "ready"
    assert state.client is new_client


def test_call_failure_marks_current_session_error():
    from mini_agent.tools.mcp import _ServerState

    statuses = []
    manager = McpManager(lambda servers: statuses.append(servers))
    state = _ServerState(name="x", config=None, status="ready")
    client = object()
    state.client = client
    assert manager._mark_call_failure(state, client, RuntimeError("boom")) is True
    assert state.status == "error"
    assert state.error == "boom"
    assert statuses


def test_invalid_config_marks_error_without_blocking_others():
    manager = McpManager(lambda servers: None)
    manager.reload(
        {
            "bad": {"command": ""},
            "demo": _config(sys.executable, [DEMO_SERVER]),
        }
    )
    try:
        manager.wait_ready(timeout=30)
        statuses = {s["name"]: s for s in manager.status()}
        assert statuses["bad"]["status"] == "error"
        assert "command" in statuses["bad"]["error"]
        assert statuses["demo"]["status"] == "ready"
        assert {info.server for info in manager.tools()} == {"demo"}
    finally:
        manager.stop()


def test_untrusted_config_propagates_to_tools():
    manager = McpManager(lambda servers: None)
    manager.reload(
        {"demo": {**_config(sys.executable, [DEMO_SERVER]), "trusted": False}}
    )
    try:
        manager.wait_ready(timeout=30)
        infos = {info.namespaced: info for info in manager.tools()}
        assert infos["demo__echo"].trusted is False
    finally:
        manager.stop()


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_port(port, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.05)
    return False


def test_http_transport_discovers_and_calls(tmp_path):
    script = tmp_path / "http_server.py"
    port = _free_port()
    script.write_text(
        "import sys\n"
        "from mcp.server.mcpserver import MCPServer\n"
        "mcp = MCPServer('web')\n"
        "@mcp.tool()\n"
        "def echo(text: str) -> str:\n"
        "    return text\n"
        "mcp.run(transport='streamable-http', host='127.0.0.1', port=int(sys.argv[1]))\n",
        encoding="utf-8",
    )
    proc = subprocess.Popen(
        [sys.executable, str(script), str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert _wait_port(port)
    manager = McpManager(
        lambda servers: None,
        reconnect_initial=0.05,
        reconnect_max=0.5,
        connect_timeout=2.0,
    )
    manager.reload(
        {
            "web": {
                "transport": "http",
                "url": f"http://127.0.0.1:{port}/mcp",
                "headers": {},
                "enabled": True,
            }
        }
    )
    try:
        manager.wait_ready(timeout=20)
        infos = {info.namespaced: info for info in manager.tools()}
        assert "web__echo" in infos
        assert infos["web__echo"].trusted is False
        assert manager.call("web__echo", {"text": "hi"}) == "hi"
    finally:
        manager.stop()
        proc.terminate()
        proc.wait(timeout=10)


def test_resource_discovered_as_read_only_tool(tmp_path):
    script = tmp_path / "resource_server.py"
    script.write_text(
        "from mcp.server.mcpserver import MCPServer\n"
        "mcp = MCPServer('demo')\n"
        "@mcp.tool()\n"
        "def echo(text: str) -> str:\n"
        "    return text\n"
        "@mcp.resource('demo://greeting')\n"
        "def greeting() -> str:\n"
        "    return 'hello'\n"
        "mcp.run()\n",
        encoding="utf-8",
    )
    manager = McpManager(lambda servers: None)
    manager.reload({"demo": _config(sys.executable, [str(script)])})
    try:
        manager.wait_ready(timeout=30)
        infos = {info.namespaced: info for info in manager.tools()}
        assert "demo__echo" in infos
        resource = infos["demo__res_greeting"]
        assert resource.read_only is True
        assert resource.trusted is True
        assert manager.call("demo__res_greeting", {}) == "hello"
    finally:
        manager.stop()


def test_http_timeout_uses_call_timeout_for_read():
    manager = McpManager(
        lambda servers: None, connect_timeout=3.0, call_timeout=45.0
    )
    timeout = manager._http_timeout()
    assert timeout.connect == 3.0
    assert timeout.read == 45.0


def test_list_resources_returns_empty_on_error():
    manager = McpManager(lambda servers: None)

    class BadSession:
        async def list_resources(self):
            raise RuntimeError("nope")

    assert asyncio.run(manager._list_resources(BadSession())) == []


def test_list_resources_times_out():
    manager = McpManager(
        lambda servers: None, resource_list_timeout=0.05, connect_timeout=5.0
    )

    class SlowSession:
        async def list_resources(self):
            await asyncio.sleep(1)
            return SimpleNamespace(resources=[])

    started = time.monotonic()
    assert asyncio.run(manager._list_resources(SlowSession())) == []
    assert time.monotonic() - started < 1.0


def test_oauth_without_token_waits_for_authorize(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MCP_TOKEN_DIR", str(tmp_path / "tokens"))
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    events = []
    manager = McpManager(
        lambda servers: events.append(servers),
        connect_timeout=0.5,
        reconnect_initial=0.05,
        reconnect_max=0.1,
    )
    manager.reload(
        {
            "gh": {
                "transport": "http",
                "url": "http://127.0.0.1:1/mcp",
                "auth": "oauth",
                "enabled": True,
            }
        }
    )
    try:
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required"
        )
        assert opened == []
        assert manager.tools() == []

        manager.authorize("gh")
        assert manager.status()[0]["status"] == "authorizing"
    finally:
        manager.stop()


def test_authorize_rejects_non_oauth_server(tmp_path):
    manager = McpManager(lambda servers: None)
    manager.reload({"demo": _config(sys.executable, [DEMO_SERVER])})
    try:
        with pytest.raises(McpError, match="OAuth"):
            manager.authorize("demo")
        with pytest.raises(McpError, match="OAuth"):
            manager.authorize("missing")
    finally:
        manager.stop()


def test_interactive_auth_uses_auth_timeout():
    manager = McpManager(lambda servers: None, auth_connect_timeout=123.0)
    assert manager._auth_connect_timeout == 123.0


def test_oauth_dcr_flow_authorizes_and_persists_token(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MCP_TOKEN_DIR", str(tmp_path / "tokens"))
    server = start_oauth_server()
    opened = []

    def browser(url):
        opened.append(url)
        httpx2.get(url, follow_redirects=True, timeout=10)
        return True

    monkeypatch.setattr("webbrowser.open", browser)
    manager = McpManager(
        lambda servers: None,
        connect_timeout=2.0,
        auth_connect_timeout=10.0,
        reconnect_initial=0.05,
        reconnect_max=0.1,
    )
    manager.reload(
        {
            "oauth": {
                "transport": "http",
                "url": f"{server.base_url}/mcp",
                "auth": "oauth",
                "oauth_redirect_port": _free_port(),
                "enabled": True,
            }
        }
    )
    try:
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required"
        )
        assert opened == []
        manager.authorize("oauth")
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "ready", 15
        )
        assert opened and server.authorize_hits == 1
        assert manager.call("oauth__echo", {"text": "hi"}) == "hi"
        assert server.token_accept_headers[-1] == "application/json"
        assert list((tmp_path / "tokens").glob("*.json"))
    finally:
        manager.stop()
        server.stop()


def _oauth_config(name, url, **over):
    config = {
        "transport": "http",
        "url": url,
        "auth": "oauth",
        "oauth_redirect_port": _free_port(),
        "enabled": True,
    }
    config.update(over)
    return {name: config}


def _oauth_manager(**over):
    options = {
        "connect_timeout": 2.0,
        "auth_connect_timeout": 10.0,
        "reconnect_initial": 0.05,
        "reconnect_max": 0.1,
    }
    options.update(over)
    return McpManager(lambda servers: None, **options)


def _approve(monkeypatch, opened=None):
    def browser(url):
        if opened is not None:
            opened.append(url)
        httpx2.get(url, follow_redirects=True, timeout=10)
        return True

    monkeypatch.setattr("webbrowser.open", browser)


def test_static_client_form_encoded_token(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MCP_TOKEN_DIR", str(tmp_path / "tokens"))
    server = start_oauth_server(register=False, form_encoded_token=True)
    _approve(monkeypatch)
    manager = _oauth_manager()
    manager.reload(
        _oauth_config(
            "gh",
            f"{server.base_url}/mcp",
            oauth_client_id="static",
            oauth_client_secret="secret",
        )
    )
    try:
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required"
        )
        manager.authorize("gh")
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "ready", 15
        )
        assert server.token_accept_headers[-1] == "application/json"
    finally:
        manager.stop()
        server.stop()


def test_slow_authorization_exceeds_connect_timeout(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MCP_TOKEN_DIR", str(tmp_path / "tokens"))
    server = start_oauth_server()

    def slow_browser(url):
        time.sleep(1.5)  # 超过 connect_timeout=0.5
        httpx2.get(url, follow_redirects=True, timeout=10)
        return True

    monkeypatch.setattr("webbrowser.open", slow_browser)
    manager = _oauth_manager(connect_timeout=0.5)
    manager.reload(_oauth_config("oauth", f"{server.base_url}/mcp"))
    try:
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required"
        )
        manager.authorize("oauth")
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "ready", 15
        )
    finally:
        manager.stop()
        server.stop()


def test_restart_refreshes_expired_token(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MCP_TOKEN_DIR", str(tmp_path / "tokens"))
    server = start_oauth_server(expires_in=1)
    opened = []
    _approve(monkeypatch, opened)
    manager = _oauth_manager()
    config = _oauth_config("oauth", f"{server.base_url}/mcp")
    manager.reload(config)
    manager.authorize("oauth")
    assert _wait_until(lambda: manager.status()[0]["status"] == "ready", 15)
    manager.stop()
    time.sleep(1.2)
    opened.clear()

    restarted = _oauth_manager()
    restarted.reload(config)
    try:
        assert _wait_until(
            lambda: restarted.status()[0]["status"] == "ready", 15
        )
        assert opened == []
        assert server.refresh_hits == 1
    finally:
        restarted.stop()
        server.stop()


def test_revoked_token_returns_to_auth_required(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MCP_TOKEN_DIR", str(tmp_path / "tokens"))
    server = start_oauth_server()
    opened = []
    _approve(monkeypatch, opened)
    manager = _oauth_manager()
    manager.reload(_oauth_config("oauth", f"{server.base_url}/mcp"))
    try:
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required"
        )
        manager.authorize("oauth")
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "ready", 15
        )
        opened.clear()
        server.revoke()
        with pytest.raises(McpError, match="授权"):
            manager.call("oauth__echo", {"text": "hi"})
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required"
        )
        assert manager.tools() == []
        assert opened == []
    finally:
        manager.stop()
        server.stop()


def test_oauth_denial_returns_to_auth_required(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MCP_TOKEN_DIR", str(tmp_path / "tokens"))
    server = start_oauth_server(deny=True)
    opened = []
    _approve(monkeypatch, opened)
    manager = _oauth_manager()
    manager.reload(_oauth_config("oauth", f"{server.base_url}/mcp"))
    try:
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required"
        )
        manager.authorize("oauth")
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required", 10
        )
        time.sleep(2.0)
        assert len(opened) == 1
        assert server.authorize_hits == 1
    finally:
        manager.stop()
        server.stop()


def test_oauth_callback_timeout_returns_to_auth_required(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("AGENT_MCP_TOKEN_DIR", str(tmp_path / "tokens"))
    server = start_oauth_server()
    monkeypatch.setattr("webbrowser.open", lambda url: True)
    manager = _oauth_manager(callback_timeout=0.5)
    manager.reload(_oauth_config("oauth", f"{server.base_url}/mcp"))
    try:
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required"
        )
        manager.authorize("oauth")
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required", 10
        )
    finally:
        manager.stop()
        server.stop()


def test_idle_revocation_returns_to_auth_required(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MCP_TOKEN_DIR", str(tmp_path / "tokens"))
    server = start_oauth_server()
    opened = []
    _approve(monkeypatch, opened)
    manager = _oauth_manager(health_interval=0.2, health_timeout=2.0)
    manager.reload(_oauth_config("oauth", f"{server.base_url}/mcp"))
    try:
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required"
        )
        manager.authorize("oauth")
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "ready", 15
        )
        opened.clear()
        server.revoke()
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "auth_required", 10
        )
        assert opened == []
    finally:
        manager.stop()
        server.stop()


def test_refresh_failure_returns_to_auth_required(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MCP_TOKEN_DIR", str(tmp_path / "tokens"))
    server = start_oauth_server(expires_in=1, reject_refresh=True)
    opened = []
    _approve(monkeypatch, opened)
    manager = _oauth_manager()
    config = _oauth_config("oauth", f"{server.base_url}/mcp")
    manager.reload(config)
    manager.authorize("oauth")
    assert _wait_until(lambda: manager.status()[0]["status"] == "ready", 15)
    manager.stop()
    time.sleep(1.2)
    opened.clear()

    restarted = _oauth_manager()
    restarted.reload(config)
    try:
        assert _wait_until(
            lambda: restarted.status()[0]["status"] == "auth_required", 10
        )
        assert opened == []
    finally:
        restarted.stop()
        server.stop()
