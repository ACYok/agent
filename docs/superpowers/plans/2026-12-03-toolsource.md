# ToolSource 抽象 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 引入统一的 `ToolSource` 接口，让内置、工作区、命令、MCP 工具走同一装配路径，移除 `turn.py` 中的 MCP 特例。

**Architecture:** 内核新增 `tools/source.py`（协议 + 两个适配器），`ToolRegistry` 增加 `from_sources`；外壳 `turn.py` 与 CLI 改为一次调用装配所有来源。执行、审批、事件协议不变。

**Tech Stack:** Python 3.11+、pytest、现有 `mini_agent` 包结构。

**Spec:** `docs/superpowers/specs/2026-12-03-toolsource-design.md`

## Global Constraints

- 不改变任何用户可见行为、wire 协议、审批语义与 MCP 连接方式。
- 依赖方向不变：`apps → mini_agent`，内核不得 import `apps`。
- 测试数量不减少（当前 Python 125、桌面端 57）。
- 提交信息用中文。
- `Tool` 与 `ToolRegistry` 的执行/错误语义保持不变。

## Review Focus

- **运行中 MCP 工具列表变化**：每轮装配必须重新读取 `manager.tools()`；由 Task 1 的 `test_mcp_source_reflects_manager_changes` 钉住。
- **MCP 调用抛错**：必须转成工具错误回填，循环不崩溃；由 Task 1 的 `test_mcp_call_failure_becomes_tool_error` 钉住。
- **空来源 / 无工具**：registry 仍可用；由 Task 1 的 `test_empty_source_yields_empty_registry` 钉住。
- **跨来源同名工具**：保持现有“后注册覆盖”语义；由 Task 1 的 `test_duplicate_names_last_source_wins` 钉住。
- **桌面端 MCP 走审批与执行**：行为不变；由 Task 2 全量运行现有 `test_mcp_service.py` 钉住。

---

### Task 1: 内核 ToolSource 与适配器

**Files:**
- Create: `src/mini_agent/tools/source.py`
- Modify: `src/mini_agent/tools/registry.py`
- Modify: `src/mini_agent/tools/builtin.py`
- Create: `tests/tools/test_source.py`

**Interfaces:**
- Produces: `ToolSource` Protocol，方法 `tools() -> list[Tool]`。
- Produces: `ToolListSource(provider: Callable[[], list[Tool]])`。
- Produces: `McpToolSource(manager: McpManager)`。
- Produces: `ToolRegistry.from_sources(*sources: ToolSource) -> ToolRegistry`。
- Produces: `create_builtin_tools() -> list[Tool]`；`create_builtin_registry()` 保留。

- [ ] **Step 1: 写失败测试**

`tests/tools/test_source.py`：

```python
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


def _info(namespaced: str) -> McpToolInfo:
    return McpToolInfo(
        namespaced=namespaced,
        server="demo",
        name=namespaced.split("__", 1)[-1],
        description="回显",
        parameters={"type": "object", "properties": {}},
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
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/tools/test_source.py -q`
Expected: FAIL，`ModuleNotFoundError: mini_agent.tools.source`。

- [ ] **Step 3: 实现 `src/mini_agent/tools/source.py`**

```python
class ToolSource(Protocol):
    def tools(self) -> list[Tool]: ...    # 协议，只要这一个方法


class ToolListSource:
    def __init__(self, provider: Callable[[], list[Tool]]) -> None: ...
    def tools(self) -> list[Tool]: ...    # 每次调用都执行 provider


class McpToolSource:
    def __init__(self, manager: McpManager) -> None: ...
    def tools(self) -> list[Tool]: ...    # 每次读取 manager.tools() 并转成 Tool
```

`McpToolSource.tools()` 把 `McpToolInfo` 的 `namespaced/description/parameters` 原样搬进 `Tool`，`func` 用闭包固定 `namespaced` 后调用 `manager.call(namespaced, kwargs)`。

- [ ] **Step 4: 给 `ToolRegistry` 加 `from_sources`**

在 `registry.py` 中新增类方法：

```python
@classmethod
def from_sources(cls, *sources: "ToolSource") -> "ToolRegistry": ...
```

实现为：新建 registry，依次遍历每个 source 的 `tools()`，逐个 `register`。`ToolSource` 仅在 `TYPE_CHECKING` 下导入，避免循环依赖。

- [ ] **Step 5: 抽出 `create_builtin_tools`**

在 `builtin.py` 中把现有两条 `Tool(...)` 移入 `create_builtin_tools() -> list[Tool]`；`create_builtin_registry()` 改为遍历该列表注册后返回，行为不变。

- [ ] **Step 6: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS，新增 6 个测试。

- [ ] **Step 7: 提交**

```bash
git add src/mini_agent/tools/source.py src/mini_agent/tools/registry.py \
  src/mini_agent/tools/builtin.py tests/tools/test_source.py \
  docs/superpowers/specs/2026-12-03-toolsource-design.md \
  docs/superpowers/plans/2026-12-03-toolsource.md
git commit -m "feat: 引入 ToolSource 抽象"
```

---

### Task 2: 装配改造

**Files:**
- Modify: `apps/bridge/turn.py:61-78`
- Modify: `apps/cli.py`

**Interfaces:**
- Consumes: Task 1 的 `ToolSource`、`ToolListSource`、`McpToolSource`、`ToolRegistry.from_sources`、`create_builtin_tools`。
- Produces: `turn.py` 中不再有 MCP 特例装配。

- [ ] **Step 1: 确认基线为绿**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 2: 改造 `turn.py`**

删除 `create_builtin_registry`、`Tool` 的导入（如不再使用），新增 `ToolListSource`、`McpToolSource`、`create_builtin_tools`、`ToolRegistry` 导入。把三段注册改为：

```python
registry = ToolRegistry.from_sources(
    ToolListSource(create_builtin_tools),
    ToolListSource(
        lambda: create_workspace_tools(workspace) + create_shell_tools(workspace)
    ),
    McpToolSource(deps.mcp_manager),
)
```

- [ ] **Step 3: 改造 `apps/cli.py`**

把 `create_builtin_registry()` 替换为：

```python
ToolRegistry.from_sources(ToolListSource(create_builtin_tools))
```

同步调整导入。

- [ ] **Step 4: 结构检查**

Run: `grep -n "mcp_manager.tools()" apps/bridge/turn.py`
Expected: 无输出。

- [ ] **Step 5: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS（含 `test_mcp_service.py` 等桌面端行为用例）。

- [ ] **Step 6: 跑桌面端测试**

Run: `cd desktop && npm test`
Expected: 57 个测试全部 PASS。

- [ ] **Step 7: 提交**

```bash
git add apps/bridge/turn.py apps/cli.py
git commit -m "refactor: 工具装配统一走 ToolSource"
```

---

## 自审记录

- **Spec 覆盖**：协议与适配器（Task 1）、registry 装配（Task 1）、turn/CLI 改造（Task 2）、非目标均未越界。
- **类型一致性**：`ToolSource.tools`、`ToolListSource`、`McpToolSource`、`from_sources`、`create_builtin_tools` 在 Task 1 定义，Task 2 仅消费。
- **Review Focus 对应**：前四项由 Task 1 测试钉住；第五项由 Task 2 运行现有 MCP 服务测试覆盖。
- **比例**：计划长度与变更规模相当，未复述实现细节。
