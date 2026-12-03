# ToolSource 抽象设计（短）

- 日期：2026-12-03
- 状态：已获口头批准，待实施

## 意图

把内置、工作区、命令、MCP 四类工具统一到同一个“工具来源”接口，去掉 `apps/bridge/turn.py` 里对 MCP 的特例装配。目标不是增加功能，而是让新增一种工具来源时不需要修改 Agent 循环或宿主装配代码。

## 目标

- 内核新增 `ToolSource` 协议：`tools() -> list[Tool]`。
- 提供 `ToolListSource`（包装任意返回 `list[Tool]` 的工厂）与 `McpToolSource`（把 `McpToolInfo` 转成 `Tool`）。
- `ToolRegistry.from_sources(*sources)` 一次性收集所有来源。
- `turn.py` 与 CLI 改为同一装配路径；MCP 不再有专门循环。
- 行为、事件协议、审批语义、MCP 连接方式保持不变。

## 非目标

- 不改 MCP 传输（仍只有 stdio）、重连、健康检查。
- 不引入 `ToolSpec` / `ToolResult` 或工具注解驱动的审批。
- 不改 `Tool`、`ToolRegistry` 的执行与错误语义。
- 不改会话存储、协议字段、桌面端。

## 设计

```
ToolSource (Protocol)
  tools() -> list[Tool]

ToolListSource(provider: Callable[[], list[Tool]])
McpToolSource(manager: McpManager)

ToolRegistry.from_sources(*sources) -> ToolRegistry
```

装配变为：

```python
registry = ToolRegistry.from_sources(
    ToolListSource(create_builtin_tools),
    ToolListSource(lambda: create_workspace_tools(workspace) + create_shell_tools(workspace)),
    McpToolSource(deps.mcp_manager),
)
```

`McpToolSource.tools()` 每次调用都读取 `manager.tools()`，因此每轮能拿到最新的 MCP 工具；MCP 调用失败时仍由 `McpManager` 抛 `McpError`，`ToolRegistry.execute_result` 继续把它转成工具错误回填给模型。

## 文件改动

- 新增 `src/mini_agent/tools/source.py`
- 修改 `src/mini_agent/tools/registry.py`（`from_sources`）
- 修改 `src/mini_agent/tools/builtin.py`（抽出 `create_builtin_tools`，保留 `create_builtin_registry`）
- 修改 `apps/bridge/turn.py`
- 修改 `apps/cli.py`
- 新增 `tests/tools/test_source.py`

## 验收

- 新增测试覆盖：来源汇总、MCP 工具转换、MCP 调用转发。
- `python -m pytest -q` 全部通过，数量不减少。
- `apps/bridge/turn.py` 中不再出现 `deps.mcp_manager.tools()` 或 MCP 专用的 `Tool(...)` 构造。
- 桌面端测试不受影响，仍通过。
