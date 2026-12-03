# 桌面轨迹查看器 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在桌面端按会话查看 JSONL 执行轨迹，提供文件列表与事件时间线。

**Architecture:** 后端新增 `trace.list` / `trace.load` 请求，读取 `trace_dir` 下会话对应的 JSONL；桌面协议与状态层保存列表、事件与加载状态；新增 `TraceDialog` 与聊天头部入口。

**Tech Stack:** Python 3.11+、pytest、TypeScript、React、Zustand、Vitest。

**Spec:** `docs/superpowers/specs/2026-12-03-trace-viewer-design.md`

## Global Constraints

- 只读取 `<trace_dir>/<session_id>-*.jsonl`，拒绝路径分隔符与其他会话文件。
- 不改 JSONL 格式、wire 事件形状与 trace 写入逻辑。
- 无轨迹或未启用目录时显示空状态，不报错。
- 测试数量不减少（当前 Python 186、桌面端 63）。
- 提交信息用中文。

## Review Focus

- **路径安全**：`../` 与其他会话文件名必须被拒绝；由 Task 1 的 `test_load_trace_reads_events_and_rejects_invalid` 钉住。
- **列表过滤与排序**：只列当前会话、按修改时间倒序；由 Task 1 的 `test_list_traces_filters_and_sorts` 钉住。
- **请求结果接线**：`trace.list` / `trace.load` 返回正确事件；由 Task 1 的 `test_trace_requests_return_results` 钉住。
- **空状态**：无轨迹时查看器显示提示；由 Task 2 的 `shows an empty state` 钉住。
- **状态层保存结果**：列表与事件进入 store；由 Task 2 的 store 测试钉住。

---

### Task 1: 后端轨迹查询

**Files:**
- Modify: `apps/bridge/tracing.py`
- Modify: `apps/bridge/server.py`
- Test: `tests/apps/bridge/test_tracing.py`

**Interfaces:**
- Produces: `list_traces(directory: str | None, session_id: str) -> list[dict]`。
- Produces: `load_trace(directory: str | None, session_id: str, name: str) -> list[dict]`。
- Produces: `trace.list` / `trace.load` 请求与结果事件。

- [ ] **Step 1: 写失败测试**

在 `tests/apps/bridge/test_tracing.py` 追加：

```python
import os

import pytest

from apps.bridge.tracing import list_traces, load_trace


def _write_trace(path, events):
    path.write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )


def test_list_traces_filters_and_sorts(tmp_path):
    first = tmp_path / "s1-100-a.jsonl"
    second = tmp_path / "s1-200-b.jsonl"
    other = tmp_path / "s2-300-c.jsonl"
    for path in (first, second, other):
        _write_trace(path, [{"ts": 1, "type": "turn_start", "data": {}}])
    os.utime(first, (1000, 1000))
    os.utime(second, (2000, 2000))
    os.utime(other, (3000, 3000))
    files = list_traces(str(tmp_path), "s1")
    assert [item["name"] for item in files] == [
        "s1-200-b.jsonl",
        "s1-100-a.jsonl",
    ]


def test_load_trace_reads_events_and_rejects_invalid(tmp_path):
    path = tmp_path / "s1-100-a.jsonl"
    _write_trace(path, [{"ts": 1, "type": "turn_start", "data": {"input": "hi"}}])
    events = load_trace(str(tmp_path), "s1", path.name)
    assert events[0]["type"] == "turn_start"
    with pytest.raises(ValueError):
        load_trace(str(tmp_path), "s1", "../s1-100-a.jsonl")
    with pytest.raises(ValueError):
        load_trace(str(tmp_path), "s1", "s2-300-c.jsonl")


def test_trace_requests_return_results(tmp_path):
    trace_dir = tmp_path / "traces"
    trace_dir.mkdir()
    _write_trace(
        trace_dir / "s1-100-a.jsonl",
        [{"ts": 1, "type": "turn_start", "data": {}}],
    )
    events = []
    service = BridgeServer(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=object(),
        emit=events.append,
        system_prompt="s",
        mcp_manager=FakeMcpManager(),
        trace_dir=str(trace_dir),
    )
    service.handle({"id": "r1", "type": "trace.list", "session_id": "s1"})
    listing = [e for e in events if e["type"] == "trace.list.result"][0]
    assert listing["traces"][0]["name"] == "s1-100-a.jsonl"

    service.handle(
        {
            "id": "r2",
            "type": "trace.load",
            "session_id": "s1",
            "name": "s1-100-a.jsonl",
        }
    )
    result = [e for e in events if e["type"] == "trace.load.result"][0]
    assert result["events"][0]["type"] == "turn_start"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/apps/bridge/test_tracing.py -q`
Expected: FAIL，`list_traces` / `load_trace` 不存在或请求未处理。

- [ ] **Step 3: 实现查询函数**

`apps/bridge/tracing.py`：

- `list_traces`：目录为空或不存在时返回 `[]`；只匹配 `f"{session_id}-*.jsonl"`，按 mtime 倒序，返回 `name/size/modified_at`。
- `load_trace`：目录为空时抛 `FileNotFoundError("轨迹未启用")`；校验 `Path(name).name == name`、前缀与 `.jsonl` 后缀，不合法抛 `ValueError`；逐行解析，坏行跳过。

- [ ] **Step 4: 接入请求分发**

`apps/bridge/server.py` 的 `_handle` 增加：

- `trace.list` → 发出 `trace.list.result`。
- `trace.load` → 成功发出 `trace.load.result`；`OSError`/`ValueError` 发出 `error`，消息为 `读取轨迹失败: ...`。

- [ ] **Step 5: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: 提交**

```bash
git add apps/bridge/tracing.py apps/bridge/server.py tests/apps/bridge/test_tracing.py \
  docs/superpowers/specs/2026-12-03-trace-viewer-design.md \
  docs/superpowers/plans/2026-12-03-trace-viewer.md
git commit -m "feat: 轨迹列表与读取接口"
```

---

### Task 2: 桌面查看器

**Files:**
- Modify: `desktop/src/shared/protocol.ts`
- Modify: `desktop/src/renderer/src/store/agentStore.ts`
- Modify: `desktop/src/renderer/src/App.tsx`
- Create: `desktop/src/renderer/src/components/TraceDialog.tsx`
- Test: `desktop/src/renderer/src/store/__tests__/agentStore.test.ts`、`desktop/src/renderer/src/components/__tests__/TraceDialog.test.tsx`

**Interfaces:**
- Consumes: Task 1 的 `trace.list` / `trace.load` 结果。
- Produces: `TraceFile`、`TraceEventRecord` 类型；store 的 `traceFiles`、`traceEvents`、`traceName`、`traceLoading`、`openTraces`、`loadTraceFile`。

- [ ] **Step 1: 写失败测试**

`agentStore.test.ts` 的 `reset()` 增加新字段，并追加：

```ts
it("stores trace list and events", () => {
  useAgentStore.getState().applyEvent({
    type: "trace.list.result",
    session_id: "s1",
    traces: [
      { name: "s1-1-a.jsonl", size: 10, modified_at: "2026-01-01T00:00:00" }
    ]
  } as never);
  expect(useAgentStore.getState().traceFiles).toHaveLength(1);

  useAgentStore.getState().applyEvent({
    type: "trace.load.result",
    session_id: "s1",
    name: "s1-1-a.jsonl",
    events: [{ ts: 1, type: "turn_start", data: {} }]
  } as never);
  expect(useAgentStore.getState().traceEvents).toHaveLength(1);
});
```

`TraceDialog.test.tsx`：

```tsx
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TraceDialog } from "../TraceDialog";

const traces = [
  { name: "s1-1-a.jsonl", size: 10, modified_at: "2026-01-01T00:00:00" }
];
const events = [
  { ts: 1, type: "turn_start", data: { input: "hi" } },
  { ts: 2, type: "turn_end", data: { stop_reason: "completed", steps: 1 } }
];

describe("TraceDialog", () => {
  it("renders events and handles actions", () => {
    const onRefresh = vi.fn();
    const onSelect = vi.fn();
    render(
      <TraceDialog
        open
        sessionId="s1"
        traces={traces}
        events={events}
        selectedName="s1-1-a.jsonl"
        loading={false}
        onClose={vi.fn()}
        onRefresh={onRefresh}
        onSelect={onSelect}
      />
    );
    expect(screen.getByText(/turn_start/)).toBeTruthy();
    expect(screen.getByText(/输入：hi/)).toBeTruthy();
    fireEvent.click(screen.getByText("刷新"));
    expect(onRefresh).toHaveBeenCalled();
    fireEvent.click(screen.getByText("s1-1-a.jsonl"));
    expect(onSelect).toHaveBeenCalledWith("s1-1-a.jsonl");
  });

  it("shows an empty state", () => {
    render(
      <TraceDialog
        open
        sessionId="s1"
        traces={[]}
        events={[]}
        selectedName={null}
        loading={false}
        onClose={vi.fn()}
        onRefresh={vi.fn()}
        onSelect={vi.fn()}
      />
    );
    expect(screen.getByText("还没有轨迹")).toBeTruthy();
  });
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd desktop && npm test`
Expected: FAIL，类型/状态字段/组件不存在。

- [ ] **Step 3: 协议与状态**

- `protocol.ts`：增加 `TraceFile`、`TraceEventRecord`；请求/事件联合类型增加四个成员。
- `agentStore.ts`：
  - 状态字段与默认值。
  - `openTraces(sessionId)`：清空并发送 `trace.list`。
  - `loadTraceFile(sessionId, name)`：设置选中并发送 `trace.load`。
  - `trace.list.result`：保存列表；有文件时自动加载第一个。
  - `trace.load.result`：保存事件与选中名。
  - `error` 事件时把 `traceLoading` 置 `false`。

- [ ] **Step 4: 查看器组件**

新建 `TraceDialog.tsx`：

- 空 `open` 返回 `null`。
- 标题“执行轨迹”，关闭按钮。
- 左侧：刷新按钮、轨迹文件列表（名称 + 时间/大小），点击触发 `onSelect`。
- 右侧：加载中提示；无事件提示“选择一份轨迹查看”；事件时间线显示时间、类型与摘要。
- 摘要规则：`turn_start` 显示输入；`llm_request` 显示 step/消息数/工具数；`llm_response` 显示文本与 usage；`tool_call` 显示名称与参数；`tool_result` 显示状态；`tool_denied` 显示已拒绝；`turn_end` 显示 stop_reason 与 steps；其余显示 JSON。

- [ ] **Step 5: 接入 App**

- 聊天头部在 `activeSessionId` 存在时显示“轨迹”按钮。
- 新增 `traceOpen` 状态；打开时调用 `openTraces(activeSessionId)`。
- 渲染 `TraceDialog`，从 store 取列表、事件、选中名、加载状态。

- [ ] **Step 6: 跑桌面端测试与构建**

Run: `cd desktop && npm test && npm run build`
Expected: 全部 PASS。

- [ ] **Step 7: 跑 Python 全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 8: 提交**

```bash
git add desktop/src/shared/protocol.ts desktop/src/renderer/src/store/agentStore.ts \
  desktop/src/renderer/src/App.tsx desktop/src/renderer/src/components/TraceDialog.tsx \
  desktop/src/renderer/src/store/__tests__/agentStore.test.ts \
  desktop/src/renderer/src/components/__tests__/TraceDialog.test.tsx
git commit -m "feat: 桌面执行轨迹查看器"
```

---

## 自审记录

- **Spec 覆盖**：后端查询与安全（Task 1）、协议/状态/UI（Task 2）均覆盖。
- **类型一致性**：`TraceFile`/`TraceEventRecord` 与后端返回字段一致。
- **Review Focus 对应**：前两项 Task 1 测试，后三项 Task 1/2 测试。
- **比例**：计划与变更规模相当。
