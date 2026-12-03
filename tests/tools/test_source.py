from mini_agent.tools.mcp import McpError, McpToolInfo
from mini_agent.tools.registry import Tool, ToolRegistry
from mini_agent.tools.source import McpToolSource, ToolListSource


def _tool(name: str, result: str = "ok") -> Tool:
    return Tool(
        name=name,
        description="回显",
        parameters={"type": "object", "properties": {}},
        func=lambda: result,
    )


def _info(
    namespaced: str,
    read_only: bool = False,
    destructive: bool = False,
    trusted: bool = True,
) -> McpToolInfo:
    return McpToolInfo(
        namespaced=namespaced,
        server="demo",
        name=namespaced.split("__", 1)[-1],
        description="回显",
        parameters={"type": "object", "properties": {}},
        read_only=read_only,
        destructive=destructive,
        trusted=trusted,
    )


class FakeManager:
    def __init__(self, infos=None):
        self.infos = list(infos or [])
        self.calls = []
        self.error = None

    def tools(self):
        return list(self.infos)

    def call(self, namespaced, arguments):
        self.calls.append((namespaced, arguments))
        if self.error is not None:
            raise self.error
        return "ok"


def test_registry_from_sources_collects_tools():
    registry = ToolRegistry.from_sources(
        ToolListSource(lambda: [_tool("a")]),
        ToolListSource(lambda: [_tool("b")]),
    )
    assert {spec["function"]["name"] for spec in registry.specs()} == {"a", "b"}
    assert registry.execute("a", {}) == "ok"


def test_empty_source_yields_empty_registry():
    assert ToolRegistry.from_sources(ToolListSource(lambda: [])).specs() == []


def test_duplicate_names_last_source_wins():
    registry = ToolRegistry.from_sources(
        ToolListSource(lambda: [_tool("x", "first")]),
        ToolListSource(lambda: [_tool("x", "second")]),
    )
    assert registry.execute("x", {}) == "second"


def test_mcp_source_converts_and_delegates_call():
    manager = FakeManager([_info("demo__echo")])
    registry = ToolRegistry.from_sources(McpToolSource(manager))
    assert [spec["function"]["name"] for spec in registry.specs()] == ["demo__echo"]
    assert registry.execute("demo__echo", {"text": "hi"}) == "ok"
    assert manager.calls == [("demo__echo", {"text": "hi"})]


def test_mcp_source_reflects_manager_changes():
    manager = FakeManager([_info("demo__a")])
    source = McpToolSource(manager)
    assert [tool.name for tool in source.tools()] == ["demo__a"]
    manager.infos.append(_info("demo__b"))
    assert [tool.name for tool in source.tools()] == ["demo__a", "demo__b"]


def test_mcp_call_failure_becomes_tool_error():
    manager = FakeManager([_info("demo__echo")])
    manager.error = McpError("boom")
    registry = ToolRegistry.from_sources(McpToolSource(manager))
    output, ok = registry.execute_result("demo__echo", {})
    assert ok is False
    assert "boom" in output


def test_mcp_source_carries_policy():
    source = McpToolSource(FakeManager([_info("demo__echo", read_only=True)]))
    tool = source.tools()[0]
    assert tool.read_only is True
    assert tool.destructive is False


def test_registry_get_returns_tool():
    registry = ToolRegistry.from_sources(ToolListSource(lambda: [_tool("a")]))
    assert registry.get("a").name == "a"
    assert registry.get("missing") is None


def test_mcp_source_carries_trust():
    source = McpToolSource(
        FakeManager([_info("demo__echo", read_only=True, trusted=False)])
    )
    tool = source.tools()[0]
    assert tool.trusted is False
