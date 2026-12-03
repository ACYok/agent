# MCP Resources 作为只读工具（短设计）

- 日期：2026-12-03
- 状态：方案 A 已确认，待实施

## 意图

让 Agent 能读取 MCP 服务器提供的 resources，而不只是调用 tools。把每个 resource 映射成一个只读工具，复用现有工具循环、信任模型与审批流程。

## 目标

- 连接时除 `list_tools` 外调用 `list_resources`；服务器不支持时静默为空。
- 每个 resource 变成一个只读工具，命名为 `server__res_<name>`。
- 调用该工具时执行 `read_resource(uri)`，把内容扁平化为文本。
- 资源工具继承 server 的 `trusted`；受信任时自动放行，不受信任仍弹审批。
- 断线重连时资源与工具一起刷新，命名复用规则不变。
- 不改桌面 UI、wire 协议与状态事件形状。

## 非目标

- 不做 MCP prompts（用户模板）。
- 不做 resource templates、subscriptions、分页游标。
- 不解析二进制资源内容，只标记为 `[binary resource]`。
- 不改审批与工具注册结构。

## 设计

`McpToolInfo` 增加：

```python
kind: str = "tool"          # "tool" | "resource"
uri: str = ""
```

发现：

- `_serve_session` 在 `list_tools` 之后尝试 `list_resources`，异常时资源列表为空。
- `_build_resources(server, raw_resources, trusted)`：
  - 名字：`make_namespaced_name(server, f"res_{name}", used_names)`，`name` 为空时用 URI。
  - `parameters` 固定为无参对象。
  - `read_only=True`、`destructive=False`、`trusted` 来自 server 配置。
  - `description` 包含资源名与 URI。

调用：

- `McpManager.call` 按 `kind` 分支：
  - `tool`：`session.call_tool(name, arguments)`，用 `flatten_content`。
  - `resource`：`session.read_resource(uri)`，用新的 `flatten_resource_contents(contents)`。
- 资源内容：文本拼接；`blob` 标记为 `[binary resource]`；其余标记为 `[resource]`；总长按现有上限截断。

命名与生命周期：

- 资源与工具共用 `_used_names`，跨 server 不冲突。
- `_mark_disconnected` 已按 `state.tools` 释放名字，资源自动包含在内。

## 文件改动

- `src/mini_agent/tools/mcp_tools.py`：`flatten_resource_contents`
- `src/mini_agent/tools/mcp.py`：`McpToolInfo` 字段、资源发现、调用分支
- `tests/tools/test_mcp_tools.py`、`tests/tools/test_mcp.py`

## 验收

- 带 resource 的 server 会暴露只读资源工具，调用返回内容。
- 没有 resource 的 server 行为不变（现有用例继续通过）。
- 二进制资源不崩溃，返回占位标记。
- 资源工具受信任策略与普通工具一致。
- Python 全量测试通过，数量不减少。
