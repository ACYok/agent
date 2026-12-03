# Agent 轨迹（Trace）短设计

- 日期：2026-12-03
- 状态：方案 A 已确认，待实施

## 意图

让每一轮 Agent 执行都能回放：模型请求与响应、工具调用与结果、耗时、token 用量、停止原因。先可靠落盘，之后再做查看器。

## 目标

- 内核新增 `TraceEvent`、`Tracer` 协议、`NullTracer`。
- Agent 在关键点发出结构化事件：`turn_start`、`llm_request`、`llm_response`、`tool_call`、`tool_denied`、`tool_result`、`turn_end`。
- `LLMResponse` 携带 `usage`；流式请求打开 `include_usage` 并采集最后一个 chunk 的用量。
- 外壳按轮写入 JSONL：一行一个事件，包含时间戳、类型、数据；文件放在 `AGENT_TRACE_DIR`。
- 桌面端把 `AGENT_TRACE_DIR` 指向 userData/traces。

## 非目标

- 不做桌面轨迹查看器（方案 B）。
- 不把 trace 存进 SQLite，不做查询接口与迁移。
- 不做采样、脱敏、保留期限管理。
- 不改 wire 协议与现有事件形状。

## 设计

```python
@dataclass(frozen=True)
class TraceEvent:
    type: str
    data: dict

class Tracer(Protocol):
    def record(self, event: TraceEvent) -> None: ...

class NullTracer:
    def record(self, event: TraceEvent) -> None: pass
```

Agent 增加可选 `tracer`，默认 `NullTracer`。事件数据：

- `turn_start`：用户输入、历史消息数。
- `llm_request`：step、消息数、工具数。
- `llm_response`：step、文本、工具调用列表、usage。
- `tool_call`：step、工具名、参数、call_id。
- `tool_denied`：工具名、call_id。
- `tool_result`：工具名、call_id、状态、输出。
- `turn_end`：stop_reason、steps、文本。

LLM：

- `LLMResponse` 增加 `usage: dict | None`。
- 非流式从 `completion.usage` 取；流式请求加 `stream_options={"include_usage": True}`，在最后一个无 choices 的 chunk 上取 usage。
- `usage` 保存为普通 dict，不绑定厂商字段。

落盘：

```python
class JsonlTracer:
    def __init__(self, directory: str, session_id: str) -> None: ...
    def record(self, event: TraceEvent) -> None: ...
```

- 文件：`<AGENT_TRACE_DIR>/<session_id>-<unix_ts>-<short_id>.jsonl`。
- 每行：`{"ts": ..., "type": ..., "data": {...}}`，UTF-8，append。
- 线程安全：写文件时加锁。

桥接：

- `BridgeServer` 接收可选 `trace_dir`；`run_turn` 每轮创建 `JsonlTracer`，传给 Agent。
- `apps/bridge/main.py` 从 `AGENT_TRACE_DIR` 读取。
- Electron 在 `buildBridgeEnv` 中设置 `AGENT_TRACE_DIR` 为 `userData/traces`。

隐私：trace 包含用户输入、模型输出与工具结果，仅存本机 userData，不加密、不上传。

## 文件改动

- 新增 `src/mini_agent/core/trace.py`
- 修改 `src/mini_agent/core/agent.py`、`core/types.py`、`llm/client.py`
- 新增 `apps/bridge/tracing.py`
- 修改 `apps/bridge/{server,turn,main}.py`
- 修改 `desktop/src/main/python-bridge.ts`
- 测试：`tests/core/`、`tests/llm/`、`tests/apps/bridge/`、桌面端桥接测试

## 验收

- 一轮对话产生一份 JSONL，事件顺序与内容正确。
- 流式与非流式响应都能记录 usage（缺失时为 `None`）。
- 未配置 trace 目录时行为不变。
- Python 与桌面端全量测试通过，数量不减少。
