# MCP 配置 Schema Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 MCP server 配置从裸 dict 改为有类型、逐 server 校验的 `McpServerConfig`，并同步桌面端类型。

**Architecture:** 内核新增 `tools/mcp_config.py`（类型 + 解析 + 错误），`McpManager.reload` 逐个解析；失败只把该 server 标 error。桌面端类型增加可选传输字段，`normalizeMcpServers` 保留它们。

**Tech Stack:** Python 3.11+ dataclasses、pytest、TypeScript、Vitest。

**Spec:** `docs/superpowers/specs/2026-12-03-mcp-config-schema-design.md`

## Global Constraints

- 不实现 HTTP 传输；`transport="http"` 在 Python 侧明确报错。
- 不改桌面端设置界面、wire 协议、状态事件形状与审批语义。
- 合法 stdio 配置的行为保持不变。
- 测试数量不减少（当前 Python 151、桌面端 57）。
- 提交信息用中文。

## Review Focus

- **单个 server 配置错误不阻塞其他 server**：非法配置标 error，其他 server 仍 ready；由 Task 1 的 `test_invalid_config_marks_error_without_blocking_others` 钉住。
- **字段类型严格**：`args` 非字符串、`env` 值非字符串、`enabled` 非布尔、未知字段都必须报错；由 Task 1 的解析测试钉住。
- **HTTP 配置明确拒绝**：`transport="http"` 必须得到“暂不支持”的明确错误，不能静默当 stdio；由 Task 1 的 `test_parse_rejects_http_transport` 钉住。
- **stdio 形状不变**：现有 MCP 用例与桌面端 `normalizeMcpServers` 的既有断言必须继续通过；由 Task 1 全量测试与 Task 2 既有用例钉住。
- **HTTP 字段可持久化**：桌面端能保留 `transport/url/headers`；由 Task 2 的 `normalizes http mcp servers` 钉住。

---

### Task 1: Python 配置类型与校验

**Files:**
- Create: `src/mini_agent/tools/mcp_config.py`
- Modify: `src/mini_agent/tools/mcp.py`
- Create: `tests/tools/test_mcp_config.py`
- Modify: `tests/tools/test_mcp.py`

**Interfaces:**
- Produces: `McpServerConfig`（`name`、`transport`、`command`、`args`、`env`、`url`、`headers`、`enabled`）。
- Produces: `McpConfigError(ValueError)`。
- Produces: `parse_server_config(name: str, raw: object) -> McpServerConfig`。
- Produces: `_ServerState.config: McpServerConfig | None`。

- [ ] **Step 1: 写失败测试**

`tests/tools/test_mcp_config.py`：

```python
import pytest

from mini_agent.tools.mcp_config import McpConfigError, parse_server_config


def test_parse_stdio_config_defaults():
    config = parse_server_config(
        "demo", {"command": "python", "args": ["a"], "env": {"K": "V"}}
    )
    assert config.name == "demo"
    assert config.transport == "stdio"
    assert config.command == "python"
    assert config.args == ["a"]
    assert config.env == {"K": "V"}
    assert config.enabled is True
    assert config.url == ""
    assert config.headers == {}


def test_parse_rejects_missing_command():
    with pytest.raises(McpConfigError, match="command"):
        parse_server_config("x", {"args": []})


def test_parse_rejects_unknown_fields():
    with pytest.raises(McpConfigError, match="未知字段"):
        parse_server_config("x", {"command": "python", "bogus": 1})


def test_parse_rejects_non_string_args():
    with pytest.raises(McpConfigError, match="args"):
        parse_server_config("x", {"command": "python", "args": ["a", 1]})


def test_parse_rejects_non_string_env():
    with pytest.raises(McpConfigError, match="env"):
        parse_server_config("x", {"command": "python", "env": {"A": 1}})


def test_parse_rejects_http_transport():
    with pytest.raises(McpConfigError, match="http"):
        parse_server_config(
            "x", {"transport": "http", "url": "https://example.com/mcp"}
        )


def test_parse_rejects_stdio_url():
    with pytest.raises(McpConfigError, match="url"):
        parse_server_config(
            "x", {"command": "python", "url": "https://example.com/mcp"}
        )


def test_parse_rejects_non_object():
    with pytest.raises(McpConfigError, match="对象"):
        parse_server_config("x", ["command"])
```

在 `tests/tools/test_mcp.py` 追加：

```python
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
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/tools/test_mcp_config.py tests/tools/test_mcp.py::test_invalid_config_marks_error_without_blocking_others -q`
Expected: FAIL，`ModuleNotFoundError: mini_agent.tools.mcp_config`。

- [ ] **Step 3: 实现 `mcp_config.py`**

按 spec 的字段与规则实现：未知字段、transport、command、args、env、enabled、url/headers 校验；错误信息包含字段名或“未知字段”“暂不支持 http 传输”“stdio 配置不能包含 url/headers”。

- [ ] **Step 4: 让 `McpManager.reload` 逐 server 解析**

- `_ServerState.config` 改为 `McpServerConfig | None`。
- 解析成功：按 `enabled` 建正常状态或 disabled。
- 解析失败：建 `status="error"`、`error=str(exc)`、`ready` 已置位的状态，不启动线程。
- `_connect_once` 使用 `config.command/args/env` 构造 `StdioServerParameters`。
- 测试里直接构造 `_ServerState(name="x", config={})` 的用例改为 `config=None`。

- [ ] **Step 5: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: 提交**

```bash
git add src/mini_agent/tools/mcp_config.py src/mini_agent/tools/mcp.py \
  tests/tools/test_mcp_config.py tests/tools/test_mcp.py \
  docs/superpowers/specs/2026-12-03-mcp-config-schema-design.md \
  docs/superpowers/plans/2026-12-03-mcp-config-schema.md
git commit -m "feat: MCP 配置加类型与校验"
```

---

### Task 2: 桌面端类型与 normalize 同步

**Files:**
- Modify: `desktop/src/shared/protocol.ts`
- Modify: `desktop/src/main/settings.ts`
- Modify: `desktop/src/main/__tests__/settings.test.ts`

**Interfaces:**
- Consumes: 无（与 Task 1 的字段名保持一致）。
- Produces: `McpTransport = "stdio" | "http"`；`McpServerConfig` 可选 `transport/url/headers`。

- [ ] **Step 1: 写失败测试**

在 `settings.test.ts` 追加：

```ts
it("normalizes http mcp servers and keeps reserved fields", () => {
  expect(
    normalizeMcpServers({
      remote: {
        transport: "http",
        url: "https://example.com/mcp",
        headers: { A: "1", B: 2 },
        enabled: true
      }
    })
  ).toEqual({
    remote: {
      transport: "http",
      command: "",
      args: [],
      env: {},
      url: "https://example.com/mcp",
      headers: { A: "1" },
      enabled: true
    }
  });
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd desktop && npm test -- settings`
Expected: FAIL，http 条目被丢弃或类型缺字段。

- [ ] **Step 3: 扩展类型与 normalize**

- `protocol.ts`：增加 `McpTransport`；`McpServerConfig` 增加可选 `transport`、`url`、`headers`。
- `settings.ts`：抽出字符串映射归一化；无 `transport` 按 stdio；stdio 输出保持既有形状（不主动加 `transport`，除非输入显式给了）；http 条目要求非空 `url`，输出 `transport:"http"`、空 command/args/env、保留 headers。

- [ ] **Step 4: 跑桌面端测试**

Run: `cd desktop && npm test`
Expected: 全部 PASS。

- [ ] **Step 5: 跑 Python 全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: 提交**

```bash
git add desktop/src/shared/protocol.ts desktop/src/main/settings.ts \
  desktop/src/main/__tests__/settings.test.ts
git commit -m "feat: 桌面端 MCP 配置类型支持传输字段"
```

---

## 自审记录

- **Spec 覆盖**：类型与校验（Task 1）、逐 server 隔离（Task 1）、HTTP 预留字段（Task 2）、非目标均未越界。
- **类型一致性**：`McpServerConfig` 字段在 Python 与 TS 中同名；`transport` 取值一致。
- **Review Focus 对应**：前四项由 Task 1，最后一项由 Task 2。
- **比例**：计划与变更规模相当。
