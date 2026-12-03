# 工具策略与注解审批 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让工具自带只读/破坏性策略，MCP 工具从注解映射，审批改为依据策略而非硬编码名字表。

**Architecture:** `Tool` 与 `McpToolInfo` 增加 `read_only` / `destructive`；MCP 注解解析放在 `mcp_tools.py` 纯函数；`ApprovalGate` 接收当前工具并据此放行；`turn.py` 从 registry 取出工具传入。

**Tech Stack:** Python 3.11+、pytest、MCP SDK（已安装版本含 `Tool.annotations`）。

**Spec:** `docs/superpowers/specs/2026-12-03-tool-policy-design.md`

## Global Constraints

- 不改变 wire 协议字段、会话放行与命令放行语义。
- 内核仍不得 import `apps`。
- 只读且非破坏性才自动放行；破坏性或未知一律弹审批。
- 测试数量不减少（当前 Python 131、桌面端 57）。
- 提交信息用中文。

## Review Focus

- **MCP 只读注解自动放行**：`readOnlyHint=True` 且 `destructiveHint=False` 时不弹审批；由 Task 2 的 `test_read_only_mcp_tool_auto_allowed` 钉住。
- **破坏性覆盖只读**：两个注解同时为真时必须弹审批；由 Task 2 的 `test_destructive_mcp_tool_requires_approval` 钉住。
- **注解缺失保持保守**：MCP 无注解时仍需审批；由现有 `test_mcp_tool_requires_approval_and_executes` 钉住。
- **内置读取类行为不变**：`read_file`/`list_dir`/计算器/时间自动放行，写入与命令仍需审批；由现有 `test_approvals.py` 钉住。
- **未知工具保守处理**：registry 找不到工具时不自动放行；由 Task 1 的 `test_registry_get_returns_tool` 与 Task 2 的默认路径共同保证。

---

### Task 1: 工具策略字段与注解解析

**Files:**
- Modify: `src/mini_agent/tools/registry.py`
- Modify: `src/mini_agent/tools/builtin.py`
- Modify: `src/mini_agent/tools/workspace.py`
- Modify: `src/mini_agent/tools/mcp_tools.py`
- Modify: `src/mini_agent/tools/mcp.py`
- Modify: `src/mini_agent/tools/source.py`
- Test: `tests/tools/test_mcp_tools.py`、`tests/tools/test_source.py`、`tests/tools/test_tools.py`

**Interfaces:**
- Produces: `Tool.read_only: bool`、`Tool.destructive: bool`（默认 `False`）。
- Produces: `ToolRegistry.get(name: str) -> Tool | None`。
- Produces: `mini_agent.tools.mcp_tools.tool_annotations(raw: object) -> tuple[bool, bool]`。
- Produces: `McpToolInfo.read_only`、`McpToolInfo.destructive`。

- [ ] **Step 1: 写失败测试**

在 `tests/tools/test_mcp_tools.py` 追加：

```python
from types import SimpleNamespace

from mini_agent.tools.mcp_tools import tool_annotations


def test_tool_annotations_maps_hints():
    raw = SimpleNamespace(
        annotations=SimpleNamespace(readOnlyHint=True, destructiveHint=False)
    )
    assert tool_annotations(raw) == (True, False)
    raw = SimpleNamespace(
        annotations=SimpleNamespace(readOnlyHint=True, destructiveHint=True)
    )
    assert tool_annotations(raw) == (True, True)
    assert tool_annotations(SimpleNamespace(annotations=None)) == (False, False)
    assert tool_annotations(SimpleNamespace()) == (False, False)
```

在 `tests/tools/test_source.py` 中把 `_info` 改为：

```python
def _info(namespaced: str, read_only: bool = False, destructive: bool = False) -> McpToolInfo:
    return McpToolInfo(
        namespaced=namespaced,
        server="demo",
        name=namespaced.split("__", 1)[-1],
        description="回显",
        parameters={"type": "object", "properties": {}},
        read_only=read_only,
        destructive=destructive,
    )
```

并追加：

```python
def test_mcp_source_carries_policy():
    source = McpToolSource(FakeManager([_info("demo__echo", read_only=True)]))
    tool = source.tools()[0]
    assert tool.read_only is True
    assert tool.destructive is False


def test_registry_get_returns_tool():
    registry = ToolRegistry.from_sources(ToolListSource(lambda: [_tool("a")]))
    assert registry.get("a").name == "a"
    assert registry.get("missing") is None
```

在 `tests/tools/test_tools.py` 追加：

```python
def test_builtin_tools_are_read_only():
    registry = create_builtin_registry()
    assert registry.get("calculator").read_only is True
    assert registry.get("get_current_time").read_only is True
    assert registry.get("calculator").destructive is False
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/tools/test_mcp_tools.py tests/tools/test_source.py tests/tools/test_tools.py -q`
Expected: FAIL，缺少 `tool_annotations`、`read_only` 字段或 `registry.get`。

- [ ] **Step 3: 扩展 `Tool` 与 `ToolRegistry`**

`registry.py` 的 `Tool` 增加两个默认字段：

```python
read_only: bool = False
destructive: bool = False
```

`ToolRegistry` 增加：

```python
def get(self, name: str) -> Tool | None:
    return self._tools.get(name)
```

- [ ] **Step 4: 内置与工作区工具声明策略**

- `builtin.py`：`calculator`、`get_current_time` 的 `Tool(...)` 加 `read_only=True`。
- `workspace.py`：`list_dir`、`read_file` 的 `Tool(...)` 加 `read_only=True`；写入与编辑保持默认。

- [ ] **Step 5: 解析 MCP 注解并下沉到信息对象**

`mcp_tools.py` 增加：

```python
def tool_annotations(raw: object) -> tuple[bool, bool]:
    annotations = getattr(raw, "annotations", None)
    if annotations is None:
        return False, False
    return (
        bool(getattr(annotations, "readOnlyHint", False)),
        bool(getattr(annotations, "destructiveHint", False)),
    )
```

`mcp.py` 的 `McpToolInfo` 增加 `read_only: bool = False`、`destructive: bool = False`；`_build_tools` 中调用 `tool_annotations(raw)` 填入。

- [ ] **Step 6: `McpToolSource` 传递策略**

在 `source.py` 构造 `Tool` 时传入 `read_only=info.read_only`、`destructive=info.destructive`。

- [ ] **Step 7: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS，新增测试通过。

- [ ] **Step 8: 提交**

```bash
git add src/mini_agent/tools tests/tools docs/superpowers/specs/2026-12-03-tool-policy-design.md docs/superpowers/plans/2026-12-03-tool-policy.md
git commit -m "feat: 工具携带只读与破坏性策略"
```

---

### Task 2: 审批依据工具策略

**Files:**
- Modify: `apps/bridge/approvals.py`
- Modify: `apps/bridge/turn.py`
- Modify: `tests/apps/bridge/fakes.py`
- Modify: `tests/apps/bridge/test_mcp_service.py`

**Interfaces:**
- Consumes: Task 1 的 `Tool.read_only` / `Tool.destructive`、`ToolRegistry.get`、`McpToolInfo` 字段。
- Produces: `ApprovalGate.request(session_id, call, cancel_event, tool: Tool | None = None) -> bool`；删除 `AUTO_APPROVED`。

- [ ] **Step 1: 写失败测试**

`tests/apps/bridge/fakes.py` 的 `FakeMcpManager` 改为可注入工具列表（默认行为不变）：

```python
class FakeMcpManager:
    def __init__(self, infos=None):
        self.reloads = []
        self.calls = []
        self._infos = list(infos) if infos is not None else None

    def tools(self):
        if self._infos is not None:
            return list(self._infos)
        return [McpToolInfo(...)]  # 保持现有 demo__echo 默认值
```

在 `tests/apps/bridge/test_mcp_service.py` 的 `_service` 增加可选 `manager` 参数，并追加：

```python
def test_read_only_mcp_tool_auto_allowed(tmp_path):
    info = McpToolInfo(
        namespaced="demo__echo", server="demo", name="echo",
        description="回显", parameters={"type": "object", "properties": {}},
        read_only=True,
    )
    call = ToolCall(id="c1", name="demo__echo", arguments={"text": "hi"})
    service, events, session, manager = _service(
        tmp_path, ToolLLM(call), manager=FakeMcpManager([info])
    )
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "回显"})
    service.wait_idle(timeout=5)
    assert not [e for e in events if e["type"] == "approval.request"]
    assert manager.calls == [("demo__echo", {"text": "hi"})]


def test_destructive_mcp_tool_requires_approval(tmp_path):
    info = McpToolInfo(
        namespaced="demo__echo", server="demo", name="echo",
        description="回显", parameters={"type": "object", "properties": {}},
        read_only=True, destructive=True,
    )
    call = ToolCall(id="c1", name="demo__echo", arguments={"text": "hi"})
    service, events, session, manager = _service(
        tmp_path, ToolLLM(call), manager=FakeMcpManager([info])
    )
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "回显"})
    request = _wait_for(events, "approval.request")[0]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)
    assert manager.calls == []
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/apps/bridge/test_mcp_service.py -q`
Expected: FAIL，只读工具仍弹审批（或 `_service` 不接受 manager）。

- [ ] **Step 3: 改造 `ApprovalGate`**

- 删除 `AUTO_APPROVED` 常量。
- `request` 增加 `tool: Tool | None = None` 参数，判断顺序改为：

```python
if tool is not None and tool.read_only and not tool.destructive:
    return True
```

其余按会话放行、命令放行、弹审批的逻辑不变。

- [ ] **Step 4: `turn.py` 传入当前工具**

approval 回调改为：

```python
approval=lambda call: deps.approvals.request(
    session_id, call, cancel_event, registry.get(call.name)
),
```

- [ ] **Step 5: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS（含既有审批与 MCP 用例）。

- [ ] **Step 6: 跑桌面端测试**

Run: `cd desktop && npm test`
Expected: 57 个测试全部 PASS。

- [ ] **Step 7: 提交**

```bash
git add apps/bridge/approvals.py apps/bridge/turn.py tests/apps/bridge/fakes.py tests/apps/bridge/test_mcp_service.py
git commit -m "refactor: 审批依据工具策略"
```

---

## 自审记录

- **Spec 覆盖**：策略字段（Task 1）、注解映射（Task 1）、审批判断（Task 2）、安全说明为非目标外文档，均覆盖。
- **类型一致性**：`Tool.read_only/destructive`、`registry.get`、`tool_annotations`、`McpToolInfo` 字段在 Task 1 定义，Task 2 只消费。
- **Review Focus 对应**：只读放行与破坏性覆盖由 Task 2 新增测试；注解缺失、内置读取、未知工具由现有测试与 Task 1 测试覆盖。
- **比例**：计划长度与改动规模相当。
