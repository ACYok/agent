import sys
from pathlib import Path

from mini_agent.tools.mcp import McpManager

DEMO_SERVER = str(Path(__file__).resolve().parents[2] / "examples" / "mcp_demo_server.py")


def _config(command, args, enabled=True):
    return {"command": command, "args": args, "env": {}, "enabled": enabled}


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
    import pytest

    from mini_agent.tools.mcp import McpError

    script = tmp_path / "crash_server.py"
    script.write_text(
        "from mcp.server.fastmcp import FastMCP\n"
        "import os\n"
        "mcp = FastMCP('crash')\n"
        "@mcp.tool()\n"
        "def die() -> str:\n"
        "    os._exit(1)\n"
        "mcp.run()\n",
        encoding="utf-8",
    )
    manager = McpManager(lambda event: None)
    manager.reload(
        {"crash": _config(sys.executable, [str(script)])}
    )
    try:
        manager.wait_ready(timeout=30)
        with pytest.raises(McpError):
            manager.call("crash__die", {})
        status = manager.status()[0]
        assert status["status"] == "error"
        assert status["error"]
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
