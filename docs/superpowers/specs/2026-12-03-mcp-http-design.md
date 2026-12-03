# MCP HTTP 传输与设置 UI（短设计）

- 日期：2026-12-03
- 状态：方案 C2 已确认，待实施

## 意图

在已有配置 schema 与信任模型之上，真正支持远程 MCP 服务器：Python 侧用 Streamable HTTP 建连，桌面端设置页可以创建、编辑 HTTP server。

## 目标

- Python 接受 `transport="http"`，校验 `url` 与 `headers`；stdio 字段在 HTTP 下必须为空。
- `McpManager` 按 transport 分支：stdio 用 `stdio_client`，HTTP 用 `streamablehttp_client`；建连后的初始化、工具安装、监控逻辑共用。
- HTTP server 缺省 `trusted=False`；桌面端新建 HTTP server 时默认不勾选信任。
- 设置页增加传输选择、URL、请求头；HTTP 条目可正常编辑，不再隐藏编辑入口。
- 保留全部现有 stdio 行为。

## 非目标

- 不支持 SSE 传输，只支持 Streamable HTTP。
- 不支持 OAuth/动态客户端注册。
- 不加密 MCP 请求头或环境变量（与现有 settings.json 行为一致）。
- 不改 wire 协议、状态事件形状、工具命名与审批语义。

## 设计

配置：

- `transport` 取 `"stdio"` 或 `"http"`。
- stdio：`command` 必填；`url`、`headers` 必须为空。
- HTTP：`url` 必填且以 `http://` 或 `https://` 开头；`headers` 为字符串映射；`command`、`args`、`env` 必须为空或省略。
- `trusted` 缺省：stdio `True`，HTTP `False`。

传输：

```python
if config.transport == "stdio":
    async with stdio_client(params) as (read, write):
        await self._serve_session(state, read, write)
else:
    async with streamablehttp_client(
        config.url, headers=config.headers or None, timeout=self._connect_timeout
    ) as (read, write, _):
        await self._serve_session(state, read, write)
```

`_serve_session` 负责 initialize、list_tools、安装工具、进入 `_monitor`，与现有逻辑一致。

桌面端：

- 表单增加传输选择（stdio / HTTP）。
- stdio 显示命令、参数、环境变量；HTTP 显示 URL、请求头。
- 新建时选择 HTTP，信任默认不勾选；编辑已有条目时保留其 `trusted`。
- 列表对 HTTP 条目显示 URL，并恢复编辑按钮。

## 文件改动

- `src/mini_agent/tools/mcp_config.py`
- `src/mini_agent/tools/mcp.py`
- `tests/tools/test_mcp_config.py`、`tests/tools/test_mcp.py`
- `desktop/src/renderer/src/components/SettingsDialog.tsx`
- `desktop/src/renderer/src/components/__tests__/SettingsDialog.test.tsx`

## 验收

- 合法 HTTP 配置能连接真实 Streamable HTTP MCP server、发现并调用工具。
- 非法 HTTP 配置（缺 URL、非 http(s)、带 command）逐 server 报错。
- HTTP server 缺省不受信任。
- 设置页能新建、编辑 HTTP server 且不丢字段。
- stdio 与既有测试全部保持通过。
