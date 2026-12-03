# 桌面轨迹查看器（短设计）

- 日期：2026-12-03
- 状态：方案 B 已确认，待实施

## 意图

在已有 JSONL 轨迹之上，提供一个桌面查看器：按会话列出每次执行的轨迹文件，选中后查看事件时间线。

## 目标

- 后端新增 `trace.list` / `trace.load` 两个请求：
  - `trace.list`：返回某会话的全部轨迹文件（名称、大小、修改时间），按时间倒序。
  - `trace.load`：返回指定文件的全部事件。
- 路径安全：只允许读取 `<trace_dir>/<session_id>-*.jsonl`，拒绝路径分隔符与其他会话的文件。
- 桌面端协议增加轨迹请求与结果事件。
- 状态层保存轨迹列表、当前事件、选中文件名与加载状态。
- 新增 `TraceDialog`：左侧轨迹文件列表与刷新按钮，右侧事件时间线。
- 聊天头部增加“轨迹”按钮，仅在选中会话时显示。

## 非目标

- 不做事件筛选、搜索、导出。
- 不做实时追踪（打开时读取一次）。
- 不改 JSONL 格式与现有 trace 写入逻辑。
- 不把轨迹迁入 SQLite。

## 设计

后端：

```python
def list_traces(directory: str | None, session_id: str) -> list[dict]
def load_trace(directory: str | None, session_id: str, name: str) -> list[dict]
```

- `directory` 为空时返回空列表 / 抛“轨迹未启用”。
- 列表只匹配 `f"{session_id}-*.jsonl"`，按 mtime 倒序。
- `load_trace` 校验 `Path(name).name == name`、前缀与后缀，逐行解析，坏行跳过。

`BridgeServer._handle` 增加：

- `trace.list` → `trace.list.result`（`session_id`、`traces`）。
- `trace.load` → `trace.load.result`（`session_id`、`name`、`events`）；失败发 `error`。

桌面协议：

```ts
export interface TraceFile {
  name: string;
  size: number;
  modified_at: string;
}

export interface TraceEventRecord {
  ts: number;
  type: string;
  data: Record<string, unknown>;
}
```

请求/事件：

- `trace.list` / `trace.load`。
- `trace.list.result` / `trace.load.result`。

状态：

- `traceFiles`、`traceEvents`、`traceName`、`traceLoading`。
- `openTraces(sessionId)`：清空并请求列表；列表返回后自动加载最新的一个。
- `loadTraceFile(sessionId, name)`：请求指定文件。

查看器：

- 弹窗标题“执行轨迹”。
- 左侧文件列表（时间 + 大小），点击切换；右侧事件时间线。
- 每个事件显示时间、类型与摘要；没有轨迹时显示空状态。

## 文件改动

- `apps/bridge/tracing.py`、`apps/bridge/server.py`
- `tests/apps/bridge/test_tracing.py`
- `desktop/src/shared/protocol.ts`
- `desktop/src/renderer/src/store/agentStore.ts`、`App.tsx`
- 新增 `desktop/src/renderer/src/components/TraceDialog.tsx`
- 测试：`agentStore.test.ts`、`TraceDialog.test.tsx`

## 验收

- 某会话有轨迹时，弹窗能列出并查看事件。
- 无轨迹或未启用时显示空状态，不报错。
- 非法文件名与其他会话文件被拒绝。
- Python 与桌面端全量测试通过，数量不减少。
