# Agent 轨迹（Trace）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让每一轮 Agent 执行产生可回放的 JSONL 轨迹，包含事件、耗时与 token 用量。

**Architecture:** 内核定义 `TraceEvent` / `Tracer` / `NullTracer`，Agent 在关键点记录；`LLMResponse` 携带 usage；外壳的 `JsonlTracer` 按轮写文件，桌面端通过 `AGENT_TRACE_DIR` 指定目录。

**Tech Stack:** Python 3.11+、pytest、OpenAI 兼容客户端的 usage 字段、Electron 环境变量。

**Spec:** `docs/superpowers/specs/2026-12-03-agent-trace-design.md`

## Global Constraints

- 不改 wire 协议、状态事件形状与审批语义。
- 未配置 trace 目录时行为完全不变。
- trace 仅存本机 userData，不加密、不上传。
- 测试数量不减少（当前 Python 181、桌面端 63）。
- 提交信息用中文。

## Review Focus

- **事件顺序与字段**：`turn_start` → `llm_request`/`llm_response` → 工具事件 → `turn_end`；由 Task 1 测试钉住。
- **流式 usage 采集**：最后一个无 choices 的 chunk 携带 usage；由 Task 2 测试钉住。
- **非流式 usage**：`complete` 也能记录 usage；由 Task 2 测试钉住。
- **每轮一份 JSONL**：文件可解析、首尾事件正确；由 Task 3 测试钉住。
- **未配置目录不产生文件**：现有测试与 Task 3 的默认路径覆盖。

---

### Task 1: 内核 Tracer 与 Agent 事件

**Files:**
- Create: `src/mini_agent/core/trace.py`
- Modify: `src/mini_agent/core/agent.py`
- Test: `tests/core/test_agent_trace.py`

**Interfaces:**
- Produces: `TraceEvent(type: str, data: dict)`。
- Produces: `Tracer` Protocol（`record(event)`）、`NullTracer`。
- Produces: `Agent(..., tracer: Tracer | None = None)`。

- [ ] **Step 1: 写失败测试**

`tests/core/test_agent_trace.py`：

```python
from mini_agent.context.conversation import Conversation
from mini_agent.core.agent import Agent
from mini_agent.core.types import LLMResponse, ToolCall
from mini_agent.llm.client import StreamDone
from mini_agent.tools.builtin import create_builtin_registry


class ScriptedLLM:
    def __init__(self, scripts):
        self.scripts = list(scripts)

    def complete_stream(self, messages, tools):
        yield from self.scripts.pop(0)


class RecordingTracer:
    def __init__(self):
        self.events = []

    def record(self, event):
        self.events.append(event)


def test_agent_records_trace_events():
    call = ToolCall(id="c1", name="calculator", arguments={"expression": "1+1"})
    llm = ScriptedLLM(
        [
            [StreamDone(LLMResponse(None, [call]))],
            [StreamDone(LLMResponse("2", []))],
        ]
    )
    tracer = RecordingTracer()
    agent = Agent(
        llm=llm,
        tools=create_builtin_registry(),
        system_prompt="s",
        tracer=tracer,
    )
    result = agent.run("1+1", Conversation())
    types = [event.type for event in tracer.events]
    assert types[0] == "turn_start"
    assert types.count("llm_request") == 2
    assert types.count("llm_response") == 2
    assert "tool_call" in types
    assert "tool_result" in types
    assert types[-1] == "turn_end"
    assert tracer.events[-1].data["stop_reason"] == "completed"
    assert tracer.events[-1].data["steps"] == 2
    assert result.text == "2"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/core/test_agent_trace.py -q`
Expected: FAIL，`TraceEvent`/`tracer` 参数不存在。

- [ ] **Step 3: 实现 `trace.py`**

```python
@dataclass(frozen=True)
class TraceEvent:
    type: str
    data: dict

class Tracer(Protocol):
    def record(self, event: TraceEvent) -> None: ...

class NullTracer:
    def record(self, event: TraceEvent) -> None: ...
```

- [ ] **Step 4: Agent 记录事件**

`Agent.__init__` 增加 `tracer` 并默认 `NullTracer`。在 `run` 中：

- 开始记录 `turn_start`（输入、历史长度）。
- 每步构造 tool specs 后记录 `llm_request`（step、消息数、工具数）；响应完成后记录 `llm_response`（step、文本、工具调用、usage）。
- 每次工具执行前记录 `tool_call`；拒绝时记录 `tool_denied`；结果记录 `tool_result`。
- 所有返回路径记录 `turn_end`（stop_reason、steps、文本），包括取消与最大步数。

- [ ] **Step 5: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: 提交**

```bash
git add src/mini_agent/core/trace.py src/mini_agent/core/agent.py tests/core/test_agent_trace.py \
  docs/superpowers/specs/2026-12-03-agent-trace-design.md \
  docs/superpowers/plans/2026-12-03-agent-trace.md
git commit -m "feat: Agent 轨迹事件"
```

---

### Task 2: LLM 用量采集

**Files:**
- Modify: `src/mini_agent/core/types.py`
- Modify: `src/mini_agent/llm/client.py`
- Test: `tests/llm/test_streaming.py`、`tests/llm/test_client_mapping.py`

**Interfaces:**
- Produces: `LLMResponse.usage: dict | None`。
- Produces: `parse_message(text, raw_tool_calls, usage=None)`。

- [ ] **Step 1: 写失败测试**

`tests/llm/test_streaming.py` 追加：

```python
def test_streaming_usage_is_captured():
    class Usage:
        def model_dump(self):
            return {
                "prompt_tokens": 1,
                "completion_tokens": 2,
                "total_tokens": 3,
            }

    class Delta:
        content = None
        tool_calls = None

    class Choice:
        def __init__(self):
            self.delta = Delta()

    class Chunk:
        def __init__(self, choices=(), usage=None):
            self.choices = list(choices)
            self.usage = usage

    events = list(
        iter_completion_events([Chunk([Choice()]), Chunk([], Usage())])
    )
    assert events[-1].response.usage == {
        "prompt_tokens": 1,
        "completion_tokens": 2,
        "total_tokens": 3,
    }
```

`tests/llm/test_client_mapping.py` 追加：

```python
def test_parse_message_attaches_usage():
    from types import SimpleNamespace

    usage = SimpleNamespace(model_dump=lambda: {"total_tokens": 3})
    response = parse_message("hi", None, usage)
    assert response.usage == {"total_tokens": 3}
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/llm/test_streaming.py::test_streaming_usage_is_captured tests/llm/test_client_mapping.py::test_parse_message_attaches_usage -q`
Expected: FAIL，`usage` 字段或参数不存在。

- [ ] **Step 3: 实现 usage**

- `LLMResponse` 增加 `usage: dict | None = None`。
- 新增 `usage_to_dict(usage) -> dict | None`：优先 `model_dump()`，否则 dict，再否则 `None`。
- `parse_message` 增加可选 `usage` 参数并写入响应。
- `complete`：从 `completion.usage` 取并传入。
- `complete_stream`：创建请求时加 `stream_options={"include_usage": True}`；`iter_completion_events` 在无 choices 的 chunk 上读取 `chunk.usage`，附加到最终 `StreamDone.response`。

- [ ] **Step 4: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add src/mini_agent/core/types.py src/mini_agent/llm/client.py \
  tests/llm/test_streaming.py tests/llm/test_client_mapping.py
git commit -m "feat: 记录 LLM token 用量"
```

---

### Task 3: 桥接层 JSONL 落盘

**Files:**
- Create: `apps/bridge/tracing.py`
- Modify: `apps/bridge/server.py`、`apps/bridge/turn.py`、`apps/bridge/main.py`
- Modify: `desktop/src/main/python-bridge.ts`、`desktop/src/main/__tests__/python-bridge.test.ts`
- Test: `tests/apps/bridge/test_tracing.py`

**Interfaces:**
- Consumes: Task 1 的 `TraceEvent` / `Tracer`、Task 2 的 `LLMResponse.usage`。
- Produces: `JsonlTracer(directory: str, session_id: str)`，含 `.path`。
- Produces: `BridgeServer(..., trace_dir: str | None = None)`。

- [ ] **Step 1: 写失败测试**

`tests/apps/bridge/test_tracing.py`：

```python
import json
import threading

from apps.bridge.sessions import SessionStore
from apps.bridge.server import BridgeServer
from apps.bridge.tracing import JsonlTracer
from fakes import FakeMcpManager
from mini_agent.core.trace import TraceEvent
from mini_agent.core.types import LLMResponse
from mini_agent.llm.client import StreamDelta, StreamDone


def test_jsonl_tracer_writes_events(tmp_path):
    tracer = JsonlTracer(str(tmp_path), "s1")
    tracer.record(TraceEvent("turn_start", {"input": "hi"}))
    lines = [
        json.loads(line)
        for line in open(tracer.path, encoding="utf-8").read().splitlines()
    ]
    assert lines[0]["type"] == "turn_start"
    assert lines[0]["data"] == {"input": "hi"}
    assert "ts" in lines[0]


class ScriptedLLM:
    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.model = "deepseek-chat"

    def complete_stream(self, messages, tools):
        yield from self.scripts.pop(0)


def test_turn_writes_trace_file(tmp_path):
    events = []
    service = BridgeServer(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=ScriptedLLM(
            [[StreamDelta("hi"), StreamDone(LLMResponse("hi", []))]]
        ),
        emit=events.append,
        system_prompt="s",
        mcp_manager=FakeMcpManager(),
        trace_dir=str(tmp_path / "traces"),
    )
    session = service.store.create(str(tmp_path))
    service.start_turn(
        {"id": "r1", "type": "turn.start", "session_id": session.id, "text": "hi"}
    )
    service.wait_idle(timeout=2)
    files = list((tmp_path / "traces").glob("*.jsonl"))
    assert len(files) == 1
    lines = [
        json.loads(line)
        for line in files[0].read_text(encoding="utf-8").splitlines()
    ]
    types = [line["type"] for line in lines]
    assert types[0] == "turn_start"
    assert types[-1] == "turn_end"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/apps/bridge/test_tracing.py -q`
Expected: FAIL，`apps.bridge.tracing` 不存在或 `trace_dir` 不被接受。

- [ ] **Step 3: 实现 JsonlTracer**

`apps/bridge/tracing.py`：

- 构造函数创建目录，文件名 `<session_id>-<unix_ts>-<short_id>.jsonl`。
- `record` 写一行 `{"ts": time.time(), "type": ..., "data": ...}`，加锁并 flush。
- `.path` 返回文件路径。

- [ ] **Step 4: 接线**

- `TurnDeps` 增加 `trace_dir: str | None`。
- `BridgeServer.__init__` 增加 `trace_dir: str | None = None`，传给 `TurnDeps`。
- `run_turn` 在构造 Agent 前创建 `JsonlTracer`；创建失败时降级为 `None`，不影响本轮。
- `Agent(..., tracer=tracer)`。
- `apps/bridge/main.py`：`BridgeServer(..., trace_dir=os.environ.get("AGENT_TRACE_DIR"))`。

- [ ] **Step 5: 桌面端环境变量**

- `python-bridge.ts`：在 `buildBridgeEnv` 中加入 `AGENT_TRACE_DIR: join(dirname(options.dbPath), "traces")`。
- 更新 `python-bridge.test.ts` 的 env 断言。

- [ ] **Step 6: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 7: 跑桌面端测试**

Run: `cd desktop && npm test`
Expected: 全部 PASS。

- [ ] **Step 8: 提交**

```bash
git add apps/bridge desktop/src/main/python-bridge.ts desktop/src/main/__tests__/python-bridge.test.ts tests/apps/bridge/test_tracing.py
git commit -m "feat: 每轮写入 JSONL 轨迹"
```

---

## 自审记录

- **Spec 覆盖**：事件与协议（Task 1）、usage（Task 2）、JSONL 与接线（Task 3）均覆盖。
- **类型一致性**：`TraceEvent`/`Tracer` 在 Task 1 定义，Task 3 消费；`LLMResponse.usage` 在 Task 2 定义，Agent 事件在 Task 1 已预留字段。
- **Review Focus 对应**：五项分别由 Task 1、Task 2 两个测试、Task 3 两个测试与现有用例覆盖。
- **比例**：计划与三个独立变更单元相当。
