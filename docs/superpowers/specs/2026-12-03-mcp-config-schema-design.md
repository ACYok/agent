# MCP 配置 schema（短设计）

- 日期：2026-12-03
- 状态：方案 A 已确认，待实施

## 意图

把 MCP server 配置从裸 dict 变成有类型、有校验的数据结构。单个 server 配置错误只影响它自己，不阻塞其他 server。为后续 HTTP 传输与信任模型打基础。

## 目标

- Python 新增 `McpServerConfig`、`McpConfigError`、`parse_server_config`。
- `McpManager.reload` 逐个解析配置；解析失败时该 server 状态为 `error`，其他 server 正常启动。
- 桌面端 `McpServerConfig` 增加可选的 `transport`、`url`、`headers` 字段；`normalizeMcpServers` 保留这些字段。
- stdio 行为、wire 协议、设置界面不变。

## 非目标

- 不实现 HTTP 传输；`transport="http"` 在 Python 侧明确报“暂不支持”。
- 不改桌面端设置界面，不能通过 UI 新建 HTTP server。
- 不引入服务器信任级别。
- 不改状态事件形状与审批语义。

## 设计

```python
@dataclass(frozen=True)
class McpServerConfig:
    name: str
    transport: str = "stdio"
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    enabled: bool = True


class McpConfigError(ValueError):
    pass


def parse_server_config(name: str, raw: object) -> McpServerConfig:
    """校验并归一化；失败抛 McpConfigError。"""
```

校验规则：

- 配置必须是对象；未知字段报错。
- `transport` 只接受 `"stdio"`；`"http"` 报“暂不支持 http 传输”。
- `command` 必须是非空字符串。
- `args` 必须是字符串数组；`env`、`headers` 必须是字符串到字符串的对象。
- `enabled` 必须是布尔值。
- stdio 下 `url` 或非空 `headers` 报错。
- `name` 由外层键注入。

`McpManager.reload`：

- 解析成功：创建正常状态，按 `enabled` 启动或标记 disabled。
- 解析失败：创建 `status="error"`、`ready` 已置位的状态，记录错误；不启动线程。
- 其余 server 不受影响。

桌面端：

```ts
export type McpTransport = "stdio" | "http";

export interface McpServerConfig {
  transport?: McpTransport;
  command: string;
  args: string[];
  env: Record<string, string>;
  url?: string;
  headers?: Record<string, string>;
  enabled: boolean;
}
```

`normalizeMcpServers`：无 `transport` 时按 stdio 处理；显式 stdio 保留字段；http 条目要求非空 `url`，保留 `headers`。现有 stdio 输出形状不变。

## 文件改动

- 新增 `src/mini_agent/tools/mcp_config.py`
- 修改 `src/mini_agent/tools/mcp.py`
- 新增 `tests/tools/test_mcp_config.py`
- 修改 `tests/tools/test_mcp.py`
- 修改 `desktop/src/shared/protocol.ts`、`desktop/src/main/settings.ts`
- 修改 `desktop/src/main/__tests__/settings.test.ts`

## 验收

- 合法 stdio 配置行为不变。
- 非法配置只把该 server 标为 error，其他 server 仍可 ready。
- HTTP 配置在 Python 侧得到明确错误；桌面端能持久化其字段。
- Python 与桌面端全量测试通过，数量不减少。
