# MCP 服务器信任模型（短设计）

- 日期：2026-12-03
- 状态：方案 C1 已确认，待实施

## 意图

MCP 注解由服务器自报，只读声明可能被伪造。在接入 HTTP 远程服务器之前，先在审批层建立信任边界：只有“受信任”服务器声明的只读工具才自动放行；不受信任的服务器一律弹审批。

## 目标

- `McpServerConfig` 增加 `trusted`，默认 stdio 为 `True`、HTTP 为 `False`。
- `McpToolInfo` 与 `Tool` 增加 `trusted`；MCP 工具从所属 server 继承信任标记。
- 审批规则改为：`trusted AND read_only AND NOT destructive` 才自动放行。
- 桌面端配置增加 `trusted` 字段与开关；默认新 server 受信任。
- stdio 与既有内置工具行为不变。

## 非目标

- 不实现 HTTP 传输（`transport="http"` 仍明确报错）。
- 不改状态事件、wire 协议、工具命名与 MCP 生命周期。
- 不引入按工具粒度的信任配置。

## 设计

配置：

```python
@dataclass(frozen=True)
class McpServerConfig:
    ...
    trusted: bool = True
```

- `trusted` 必须是布尔值；缺省时 stdio 为 `True`、HTTP 为 `False`。
- 桌面端 `McpServerConfig` 增加可选 `trusted?: boolean`；`normalizeMcpServers` 保留显式值，stdio 缺省保持不写键（与现有输出形状兼容），HTTP 条目输出 `trusted: true/false`。

审批：

```python
if tool is not None and tool.trusted and tool.read_only and not tool.destructive:
    return True
```

工具链：

- `Tool.trusted` 默认 `True`（内置、工作区、命令工具视为受信任）。
- `McpToolInfo.trusted` 默认 `True`；`_build_tools` 从 server 配置注入。
- `McpToolSource` 把 `trusted` 传给 `Tool`。

桌面端：

- 编辑/添加 server 时增加“信任此服务器”复选框；保存时写入 `trusted`。
- 列表仍显示状态与工具数，不新增展示列。

## 文件改动

- `src/mini_agent/tools/mcp_config.py`
- `src/mini_agent/tools/mcp.py`
- `src/mini_agent/tools/registry.py`
- `src/mini_agent/tools/source.py`
- `apps/bridge/approvals.py`
- `desktop/src/shared/protocol.ts`
- `desktop/src/main/settings.ts`
- `desktop/src/renderer/src/components/SettingsDialog.tsx`
- 对应测试

## 验收

- 受信任 server 的只读工具仍自动放行；不受信任 server 的只读工具必须弹审批。
- 内置读取类工具行为不变。
- 桌面端能保存并读回 `trusted`。
- Python 与桌面端全量测试通过，数量不减少。
