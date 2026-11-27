# 桌面端工作助手 Phase 1 实现计划（骨架打通）

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有仓库内搭起「Electron 界面 ↔ Python bridge ↔ DeepSeek」的完整链路，实现流式聊天与会话持久化（不含工具/审批/MCP）。

**Architecture:** Electron 主进程 spawn 一个 Python 子进程，双方用 stdio JSON Lines 通信；Python 侧复用现有同步 Agent 核心并新增流式方法，会话存 SQLite；React 渲染进程只通过 preload API 与主进程交互。

**Tech Stack:** Electron-Vite + React + TypeScript + Tailwind CSS + Zustand + react-markdown；Python 3.10+（同步核心） + openai SDK + sqlite3；测试用 pytest 与 Vitest/Testing Library。

**Spec:** `docs/superpowers/specs/2026-11-27-desktop-agent-design.md`

## Global Constraints

- 工程在现有仓库 `D:\studyspace\agent` 内：新增 `desktop/`（Electron）与 `bridge/`（Python 入口）。
- 本阶段**不含**工具、审批、MCP；协议中保留扩展位，相关事件 Phase 2/3 再加。
- 通信只走 stdio JSON Lines；Python 的 stdout 只能输出协议 JSON，日志一律写 stderr。
- Python 保持同步模型；流式由 `complete_stream()` 生成器提供。
- 会话存 SQLite（stdlib `sqlite3`），数据库路径由 Electron 通过环境变量 `AGENT_DB_PATH` 传入。
- 设置唯一事实来源是 Electron：API key 用 `safeStorage` 加密；Python 不持久化设置。改 key 重启 Python，改 model/base_url 走 `settings.update`（内存生效）。
- 模型：DeepSeek（OpenAI 兼容）；流式输出。
- Node 24 / npm 11 已就绪；Windows 为主要开发平台，代码保持跨平台。
- 测试命令：仓库根 `python -m pytest -q`；`desktop/` 下 `npm test`（Vitest）。
- 每个任务单独提交。

## Review Focus

以下是本阶段最容易被使用者踩到、且必须在对应任务里有测试的场景：

1. 切换会话时旧会话的流式事件不能污染新会话 → Task 8 store 测试。
2. Python 崩溃或启动失败 → UI 必须显示可见错误而不是静默 → Task 7 桥接错误转发 + Task 8 store 错误状态测试。
3. 生成中点「停止」 → 部分文本保留并标记 interrupted，不重复写入 → Task 3、Task 5 测试。
4. 空消息 / 并发发起第二轮 → 空消息忽略、并发被拒绝并提示 → Task 5 服务测试、Task 9 Composer 测试。
5. 首次启动没有 API key → 引导打开设置，而不是崩溃 → Task 8 store 状态测试 + Task 9 手动验收。

---

## 文件结构

| 文件 | 职责 |
|---|---|
| `bridge/__init__.py` | Python 桥包标记 |
| `bridge/protocol.py` | JSONL 编解码与请求/事件形状 |
| `bridge/main.py` | 进程入口：读 stdin、分发、写 stdout、ready 事件 |
| `bridge/service.py` | 请求处理：会话管理、turn 线程、事件发射 |
| `bridge/sessions.py` | SQLite 会话与消息存储 |
| `bridge/tests/*.py` | Python 侧测试 |
| `llm/client.py`（修改） | 新增 `complete_stream`、`iter_completion_events`、`StreamDelta/StreamDone` |
| `core/types.py`（修改） | `AgentResult.stop_reason` 增加 `cancelled`；`Message` 增加 `interrupted` |
| `core/agent.py`（修改） | 循环支持流式回调与取消 |
| `context/conversation.py`（修改） | `add_assistant` 支持 `interrupted` |
| `desktop/` | electron-vite（react-ts 模板）脚手架 |
| `desktop/src/shared/protocol.ts` | 前后端共享的请求/事件类型 |
| `desktop/src/shared/line-buffer.ts` | 把 stdout 字节流切成完整 JSON 行 |
| `desktop/src/main/python-bridge.ts` | spawn/管理 Python、收发 JSONL |
| `desktop/src/main/settings.ts` | 设置读写与 safeStorage 加密 |
| `desktop/src/main/index.ts` | 窗口、IPC、生命周期 |
| `desktop/src/preload/index.ts` | `window.api` |
| `desktop/src/renderer/src/store/agentStore.ts` | Zustand 状态与事件处理 |
| `desktop/src/renderer/src/components/*` | 侧边栏、聊天区、输入框、设置弹窗 |
| `desktop/src/renderer/src/App.tsx` | 布局拼装 |

---

### Task 1: 工程脚手架与依赖

**Files:**
- Create: `desktop/`（electron-vite react-ts 模板）
- Create: `bridge/__init__.py`
- Modify: `.gitignore`
- Test: 构建冒烟（无单元测试，脚手架属配置类例外）

**Interfaces:**
- Produces: 可构建的 `desktop/`；可导入的 `bridge` 包；`desktop/package.json` 中的 `dev` / `build` / `test` 脚本

- [ ] **Step 1: 生成 Electron 脚手架**

从仓库根运行（若出现交互提问，全部回车接受默认值：不启用 updater / mirror / pnpm）：

```bash
printf '\n\n\n' | npm create @quick-start/electron@latest desktop -- --template react-ts
```

若脚手架仍进入交互而无法继续，停止并向用户报告，不要手工臆造模板文件。

- [ ] **Step 2: 安装依赖**

```bash
cd desktop
npm install
npm install zustand react-markdown remark-gfm rehype-highlight highlight.js tailwindcss @tailwindcss/vite
npm install -D vitest @testing-library/react @testing-library/jest-dom jsdom
```

- [ ] **Step 3: 配置 Tailwind 与 Vitest**

- `desktop/electron.vite.config.ts`：在 `renderer.plugins` 中加入 `tailwindcss()`（来自 `@tailwindcss/vite`）
- `desktop/src/renderer/src/assets/main.css` 顶部加 `@import "tailwindcss";`
- 新建 `desktop/vitest.config.ts`：`environment: "jsdom"`，并配置 `@renderer` 别名指向 `src/renderer/src`
- `desktop/package.json` 的 `scripts` 增加 `"test": "vitest run"`

- [ ] **Step 4: 创建 Python 桥包与忽略项**

- 新建空文件 `bridge/__init__.py`
- `.gitignore` 追加：`desktop/node_modules/`、`desktop/out/`、`desktop/dist/`、`*.db`、`*.db-journal`

- [ ] **Step 5: 验证构建**

Run: `cd desktop && npm run build`
Expected: 构建成功（退出码 0）
Run: `python -c "import bridge"`
Expected: 无输出、退出码 0

- [ ] **Step 6: 提交（含设计文档）**

```bash
git add .gitignore bridge/__init__.py desktop docs/superpowers/specs/2026-11-27-desktop-agent-design.md
git commit -m "chore: scaffold desktop app and python bridge package"
```

---

### Task 2: Python 流式客户端

**Files:**
- Modify: `llm/client.py`
- Test: `tests/test_streaming.py`

**Interfaces:**
- Produces:
  - `StreamDelta(text: str)`、`StreamDone(response: LLMResponse)`（dataclass）
  - `iter_completion_events(chunks: Iterable) -> Iterator[StreamDelta | StreamDone]`
  - `OpenAICompatClient.complete_stream(messages: list[Message], tools: list[dict]) -> Iterator[StreamDelta | StreamDone]`
  - `LLMClient` Protocol 增加 `complete_stream(...)` 方法
- 工具调用增量按 `index` 累积：`id` 取首次出现值，`function.name` 取首次非空值，`function.arguments` 字符串拼接后解析

- [ ] **Step 1: 写失败的流式解析测试**

`tests/test_streaming.py`
```python
from types import SimpleNamespace

from core.types import LLMResponse, ToolCall
from llm.client import StreamDelta, StreamDone, iter_completion_events


def _chunk(content=None, tool_calls=None):
    delta = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)])


def _tc(index, id=None, name=None, arguments=None):
    return SimpleNamespace(
        index=index, id=id, function=SimpleNamespace(name=name, arguments=arguments)
    )


def test_text_deltas_then_done():
    events = list(iter_completion_events([_chunk("你"), _chunk("好")]))
    assert events == [
        StreamDelta("你"),
        StreamDelta("好"),
        StreamDone(LLMResponse("你好", [])),
    ]


def test_tool_call_accumulated_across_chunks():
    chunks = [
        _chunk(tool_calls=[_tc(0, id="call_1", name="calculator", arguments='{"expr')]),
        _chunk(tool_calls=[_tc(0, arguments='ession": "1+1"}')]),
    ]
    events = list(iter_completion_events(chunks))
    done = events[-1]
    assert isinstance(done, StreamDone)
    assert done.response.tool_calls == [
        ToolCall(id="call_1", name="calculator", arguments={"expression": "1+1"})
    ]


def test_tool_call_without_arguments_uses_empty_dict():
    chunks = [_chunk(tool_calls=[_tc(0, id="c1", name="get_current_time")])]
    done = list(iter_completion_events(chunks))[-1]
    assert done.response.tool_calls == [
        ToolCall(id="c1", name="get_current_time", arguments={})
    ]


def test_empty_stream_returns_empty_response():
    assert list(iter_completion_events([])) == [StreamDone(LLMResponse(None, []))]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_streaming.py -v`
Expected: FAIL（`ImportError: cannot import name 'StreamDelta'`）

- [ ] **Step 3: 实现流式解析与 `complete_stream`**

在 `llm/client.py` 中新增两个 dataclass 与 `iter_completion_events`；`OpenAICompatClient.complete_stream` 调用 `chat.completions.create(..., stream=True)` 并 `yield from` 解析结果。`LLMClient` Protocol 增加 `complete_stream`。解析结束时用已有 `parse_message` 同款逻辑组装 `ToolCall`（arguments 解析失败按 `{}`）。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_streaming.py -v`
Expected: 4 passed
Run: `python -m pytest -q`
Expected: 全部通过（原 31 个 + 新增 4 个）

- [ ] **Step 5: 提交**

```bash
git add llm/client.py tests/test_streaming.py
git commit -m "feat: add streaming completion parsing to llm client"
```

---

### Task 3: Agent 流式与取消

**Files:**
- Modify: `core/types.py`（`stop_reason` 增加 `cancelled`；`Message` 增加 `interrupted: bool = False`）
- Modify: `context/conversation.py`（`add_assistant(..., interrupted: bool = False)`）
- Modify: `core/agent.py`（改用 `complete_stream`，新增回调与取消）
- Modify: `tests/test_agent_loop.py`（FakeLLM 增加 `complete_stream`，兼容既有用例）
- Test: `tests/test_agent_streaming.py`

**Interfaces:**
- Consumes: Task 2 的 `StreamDelta` / `StreamDone` / `complete_stream`
- Produces:
  - `Agent.run(user_input: str, conversation: Conversation, on_delta: Callable[[str], None] | None = None, should_cancel: Callable[[], bool] | None = None) -> AgentResult`
  - 取消时：把已生成的部分文本以 `add_assistant(partial, interrupted=True)` 入历史，返回 `AgentResult(partial, step, "cancelled")`
  - `context.conversation.trim_messages(system_prompt: str, messages: list[Message], max_chars: int = 60000) -> list[Message]`：保留系统提示 + 最近的消息，超出字符预算时从最旧的开始丢弃；每次请求前由 `Agent` 调用
  - 注：Phase 1 只做静默截断，UI 的"较早对话已省略"提示放到 Phase 2

- [ ] **Step 1: 写失败的流式与取消测试**

`tests/test_agent_streaming.py`
```python
from context.conversation import Conversation
from core.agent import Agent
from core.types import LLMResponse, ToolCall
from llm.client import StreamDelta, StreamDone
from tools.builtin import create_builtin_registry


class FakeStreamingLLM:
    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.calls = []

    def complete_stream(self, messages, tools):
        self.calls.append(list(messages))
        yield from self.scripts.pop(0)


def _agent(scripts, **kwargs):
    return Agent(
        llm=FakeStreamingLLM(scripts),
        tools=create_builtin_registry(),
        system_prompt="系统提示",
        **kwargs,
    )


def test_deltas_forwarded_and_final_text_saved():
    agent = _agent(
        [[StreamDelta("你"), StreamDelta("好"), StreamDone(LLMResponse("你好", []))]]
    )
    deltas = []
    conversation = Conversation()
    result = agent.run("嗨", conversation, on_delta=deltas.append)
    assert deltas == ["你", "好"]
    assert result.text == "你好"
    assert conversation.messages[-1].content == "你好"
    assert conversation.messages[-1].interrupted is False


def test_cancel_keeps_partial_text_and_marks_interrupted():
    def should_cancel():
        return len(deltas) >= 1

    deltas = []
    agent = _agent(
        [[StreamDelta("部分"), StreamDelta("内容"), StreamDone(LLMResponse("部分内容", []))]]
    )
    conversation = Conversation()
    result = agent.run(
        "写点什么", conversation, on_delta=deltas.append, should_cancel=should_cancel
    )
    assert result.stop_reason == "cancelled"
    assert result.text == "部分"
    assert conversation.messages[-1].content == "部分"
    assert conversation.messages[-1].interrupted is True


def test_streaming_tool_call_still_executes_tool():
    agent = _agent(
        [
            [StreamDone(LLMResponse(None, [ToolCall(id="c1", name="calculator", arguments={"expression": "1+1"})]))],
            [StreamDone(LLMResponse("2", []))],
        ]
    )
    conversation = Conversation()
    result = agent.run("1+1", conversation)
    assert result.text == "2"
    assert conversation.messages[2].content == "2"
    assert result.stop_reason == "completed"


def test_long_history_is_trimmed_before_request():
    llm = FakeStreamingLLM([[StreamDone(LLMResponse("ok", []))]])
    agent = Agent(llm=llm, tools=create_builtin_registry(), system_prompt="系统提示")
    conversation = Conversation()
    for _ in range(40):
        conversation.add_user("x" * 2000)
        conversation.add_assistant("y" * 2000)
    agent.run("最后的问题", conversation)
    sent = llm.calls[0]
    assert sent[0].role == "system"
    assert sent[-1].content == "最后的问题"
    assert len(sent) < 81
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_agent_streaming.py -v`
Expected: FAIL（`AttributeError: 'Agent' object has no attribute ...` 或取消/流式断言失败）

- [ ] **Step 3: 实现**

- `core/types.py`：`AgentResult.stop_reason` 改为 `Literal["completed", "max_steps", "cancelled"]`；`Message` 末尾加 `interrupted: bool = False`
- `context/conversation.py`：`add_assistant(self, text, tool_calls=None, interrupted=False)` 透传；新增 `trim_messages(system_prompt, messages, max_chars=60000)`：从最新往回累加（每条按 `len(content or "") + 20` 估算），保留系统提示，超预算即停止、丢弃更旧的消息
- `core/agent.py`：把 `self.llm.complete(...)` 换成遍历 `self.llm.complete_stream(...)`；消息组装改用 `trim_messages`；累积文本并调用 `on_delta`；每个事件后检查 `should_cancel()`，为真则截断并返回 `cancelled`；无工具调用时 `add_assistant(text or "")`；取消分支 `add_assistant(partial, interrupted=True)`
- `tests/test_agent_loop.py`：给 `FakeLLM` 增加 `complete_stream`，实现为 `yield StreamDone(self.complete(messages, tools))`

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_agent_streaming.py tests/test_agent_loop.py -v`
Expected: 新增 4 个 + 原 8 个全部通过
Run: `python -m pytest -q`
Expected: 全部通过（39 个用例）

- [ ] **Step 5: 提交**

```bash
git add core/types.py context/conversation.py core/agent.py tests/test_agent_loop.py tests/test_agent_streaming.py
git commit -m "feat: add streaming and cancellation to agent loop"
```

---

### Task 4: SQLite 会话存储

**Files:**
- Create: `bridge/sessions.py`
- Test: `bridge/tests/test_sessions.py`

**Interfaces:**
- Produces:
  - `Session(id: str, title: str, workspace: str, created_at: str, updated_at: str)`（dataclass）
  - `SessionStore(db_path: str)`：`create(workspace: str = "") -> Session`、`list() -> list[Session]`、`load(session_id: str) -> tuple[Session, list[Message]]`、`append(session_id: str, message: Message) -> None`、`delete(session_id: str) -> None`、`touch(session_id: str) -> None`
  - 默认标题为 `"新对话"`；首次 `append` 一条 `role="user"` 消息时，若标题仍为 `"新对话"`，取消息内容前 30 个字符作为标题
  - `interrupted` 与 `tool_calls` 需随消息持久化并能原样读回

- [ ] **Step 1: 写失败的存储测试**

`bridge/tests/test_sessions.py`
```python
from core.types import Message, ToolCall
from bridge.sessions import SessionStore


def test_create_and_list(tmp_path):
    store = SessionStore(str(tmp_path / "sessions.db"))
    first = store.create()
    second = store.create(workspace="D:/work")
    assert first.title == "新对话"
    assert [s.id for s in store.list()] == [second.id, first.id]


def test_first_user_message_sets_title(tmp_path):
    store = SessionStore(str(tmp_path / "sessions.db"))
    session = store.create()
    store.append(session.id, Message(role="user", content="帮我改一下这个项目的登录逻辑，顺便优化一下错误提示文案"))
    assert store.list()[0].title == "帮我改一下这个项目的登录逻辑，顺便优化一下错误提示文案"[:30]


def test_roundtrip_messages_with_tool_calls_and_interrupted(tmp_path):
    store = SessionStore(str(tmp_path / "sessions.db"))
    session = store.create()
    call = ToolCall(id="c1", name="calculator", arguments={"expression": "1+1"})
    store.append(session.id, Message(role="user", content="算一下"))
    store.append(session.id, Message(role="assistant", content="部分", tool_calls=[call], interrupted=True))
    loaded, messages = store.load(session.id)
    assert loaded.id == session.id
    assert messages[0] == Message(role="user", content="算一下")
    assert messages[1].content == "部分"
    assert messages[1].tool_calls == [call]
    assert messages[1].interrupted is True


def test_delete_removes_session_and_messages(tmp_path):
    store = SessionStore(str(tmp_path / "sessions.db"))
    session = store.create()
    store.append(session.id, Message(role="user", content="hi"))
    store.delete(session.id)
    assert store.list() == []
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest bridge/tests/test_sessions.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'bridge.sessions'`）

- [ ] **Step 3: 实现 `bridge/sessions.py`**

建表：`sessions(id TEXT PRIMARY KEY, title TEXT, workspace TEXT, created_at TEXT, updated_at TEXT)`；`messages(id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, content TEXT, tool_calls TEXT, tool_call_id TEXT, interrupted INTEGER, created_at TEXT)`。时间用 `datetime.now().isoformat(timespec="seconds")`；`tool_calls` 存 JSON 字符串或 NULL；连接用 `check_same_thread=False`；`list()` 排序为 `ORDER BY updated_at DESC, rowid DESC`（同一秒创建也有稳定顺序）；`append` / `touch` 都要更新对应 session 的 `updated_at`；`load` 找不到会话时抛 `KeyError`，由服务层转为错误事件。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest bridge/tests/test_sessions.py -v`
Expected: 4 passed

- [ ] **Step 5: 提交**

```bash
git add bridge/sessions.py bridge/tests/test_sessions.py
git commit -m "feat: add sqlite session store for bridge"
```

---

### Task 5: Bridge 协议与服务

**Files:**
- Create: `bridge/protocol.py`
- Create: `bridge/service.py`
- Test: `bridge/tests/test_protocol.py`
- Test: `bridge/tests/test_service.py`

**Interfaces:**
- Consumes: Task 3 的 `Agent.run(..., on_delta, should_cancel)`、Task 4 的 `SessionStore`、Task 2 的流式客户端
- Produces:
  - `protocol.encode_line(obj: dict) -> str`（`json.dumps(ensure_ascii=False, separators=(",", ":"))` + `"\n"`）；`protocol.decode_line(line: str) -> dict`
  - `BridgeService(store, llm, emit: Callable[[dict], None], system_prompt: str, max_steps: int = 8)`
    - 公开属性 `store: SessionStore`（测试直接使用）
    - `handle(request: dict) -> None`：处理 `session.create/list/load/delete`、`settings.update`（字段：`model`、`max_steps`；`base_url` 变更由 Electron 重启 Python 处理）
    - `start_turn(request: dict) -> None`：在后台线程执行一轮对话
    - `cancel(session_id: str) -> None`
    - `wait_idle(timeout: float = 2.0) -> None`：等待当前轮次结束（测试与优雅退出用）
  - 事件：`session.created`、`session.list.result`、`session.load.result`、`session.deleted`、`assistant.delta`、`assistant.done`（含 `interrupted`）、`turn.done`（`stop_reason` ∈ completed/max_steps/cancelled/error）、`error`（含可选 `id`）
  - 并发规则：全局同一时间只允许一轮对话；重复 `turn.start` 返回 `error`（message 含「已有对话在进行中」）

- [ ] **Step 1: 写失败的协议测试**

`bridge/tests/test_protocol.py`
```python
import pytest

from bridge.protocol import decode_line, encode_line


def test_encode_line_is_compact_utf8_json_with_newline():
    assert encode_line({"type": "ready"}) == '{"type":"ready"}\n'
    assert encode_line({"type": "x", "text": "你好"}) == '{"type":"x","text":"你好"}\n'


def test_decode_line_roundtrip():
    assert decode_line(encode_line({"type": "turn.start", "text": "嗨"})) == {
        "type": "turn.start",
        "text": "嗨",
    }


def test_decode_line_rejects_invalid_json():
    with pytest.raises(ValueError):
        decode_line("{oops")
```

- [ ] **Step 2: 写失败的服务测试**

`bridge/tests/test_service.py`
```python
import threading

from bridge.sessions import SessionStore
from bridge.service import BridgeService
from core.types import LLMResponse
from llm.client import StreamDelta, StreamDone


class ScriptedLLM:
    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.model = "deepseek-chat"

    def complete_stream(self, messages, tools):
        yield from self.scripts.pop(0)


class FailingLLM:
    model = "deepseek-chat"

    def complete_stream(self, messages, tools):
        raise RuntimeError("boom")
        yield  # pragma: no cover


def _service(tmp_path, llm):
    events = []
    service = BridgeService(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=llm,
        emit=events.append,
        system_prompt="系统提示",
    )
    return service, events


def test_turn_streams_and_persists(tmp_path):
    llm = ScriptedLLM(
        [[StreamDelta("你"), StreamDelta("好"), StreamDone(LLMResponse("你好", []))]]
    )
    service, events = _service(tmp_path, llm)
    session = service.store.create()
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "嗨"})
    service.wait_idle(timeout=2)
    types = [e["type"] for e in events]
    assert types.count("assistant.delta") == 2
    assert "assistant.done" in types
    assert events[-1] == {
        "type": "turn.done",
        "session_id": session.id,
        "stop_reason": "completed",
        "steps": 1,
    }
    _, messages = service.store.load(session.id)
    assert [m.role for m in messages] == ["user", "assistant"]
    assert messages[1].content == "你好"


def test_cancel_marks_interrupted(tmp_path):
    started = threading.Event()
    release = threading.Event()

    class SlowLLM:
        model = "deepseek-chat"

        def complete_stream(self, messages, tools):
            yield StreamDelta("部分")
            started.set()
            release.wait(timeout=2)
            yield StreamDone(LLMResponse("部分内容", []))

    llm = SlowLLM()
    service, events = _service(tmp_path, llm)
    session = service.store.create()
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    assert started.wait(timeout=2)
    service.cancel(session.id)
    release.set()
    service.wait_idle(timeout=2)
    done = [e for e in events if e["type"] == "assistant.done"][0]
    assert done["interrupted"] is True
    _, messages = service.store.load(session.id)
    assert messages[-1].interrupted is True


def test_concurrent_turn_rejected(tmp_path):
    started = threading.Event()
    release = threading.Event()

    class SlowLLM:
        model = "deepseek-chat"

        def complete_stream(self, messages, tools):
            yield StreamDelta("…")
            started.set()
            release.wait(timeout=2)
            yield StreamDone(LLMResponse("…", []))

    service, events = _service(tmp_path, SlowLLM())
    session = service.store.create()
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "一"})
    assert started.wait(timeout=2)
    service.start_turn({"id": "r2", "type": "turn.start", "session_id": session.id, "text": "二"})
    release.set()
    service.wait_idle(timeout=2)
    errors = [e for e in events if e["type"] == "error"]
    assert any("已有对话" in e["message"] for e in errors)


def test_llm_failure_emits_error(tmp_path):
    service, events = _service(tmp_path, FailingLLM())
    session = service.store.create()
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "嗨"})
    service.wait_idle(timeout=2)
    assert any(e["type"] == "error" for e in events)
```

- [ ] **Step 3: 运行测试确认失败**

Run: `python -m pytest bridge/tests/test_protocol.py bridge/tests/test_service.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'bridge.protocol'`）

- [ ] **Step 4: 实现 `protocol.py` 与 `service.py`**

要点：
- `BridgeService` 持有 `store`、`llm`、`emit`、`system_prompt`、`max_steps`、`_active`（`threading.Event | None`）、`_active_session`、`_thread`
- `start_turn`：若有活动轮次 → `emit({"type": "error", "id": req.get("id"), "message": "已有对话在进行中"})` 并返回；否则建 Event、起 daemon 线程执行 `_run_turn`
- `_run_turn`：加载历史 → `Conversation`；先 `store.append` 用户消息；`Agent(...).run(..., on_delta=lambda d: emit(assistant.delta), should_cancel=event.is_set)`；结束后按 `result.stop_reason == "cancelled"` 持久化 assistant 消息（`interrupted=True`），发 `assistant.done` 与 `turn.done`；异常发 `error` 与 `turn.done(stop_reason="error")`；finally 清空 `_active`
- `wait_idle(timeout)`：join 当前线程（测试用）
- `handle`：session.create/list/load/delete 与 settings.update（更新 `self.llm.model`、`self.max_steps`；base_url 变更时用同一 key 重建 `OpenAICompatClient`——在本任务中若 llm 无 `rebuild` 方法则只更新 model/max_steps 并在文档注明 base_url 变更需重启）
- `cancel(session_id)`：若活动会话匹配则置位 Event

- [ ] **Step 5: 运行测试确认通过**

Run: `python -m pytest bridge/tests/test_protocol.py bridge/tests/test_service.py -v`
Expected: 3 + 4 passed

- [ ] **Step 6: 提交**

```bash
git add bridge/protocol.py bridge/service.py bridge/tests/test_protocol.py bridge/tests/test_service.py
git commit -m "feat: add bridge protocol and turn service"
```

---

### Task 6: Bridge 进程入口

**Files:**
- Create: `bridge/main.py`
- Test: `bridge/tests/test_main.py`（只测纯函数）

**Interfaces:**
- Consumes: Task 5 的 `BridgeService`、`protocol.encode_line/decode_line`
- Produces: 可运行入口 `python -m bridge.main`；环境变量 `AGENT_DB_PATH`（默认 `./sessions.db`）、`DEEPSEEK_API_KEY`（必填）、`AGENT_SYSTEM_PROMPT`（可选）

- [ ] **Step 1: 写失败的行读写测试**

`bridge/tests/test_main.py`
```python
import io

from bridge.main import JsonLineWriter, iter_lines


def test_iter_lines_handles_partial_lines():
    stream = io.StringIO('{"a":1}\n{"b":2}\n')
    assert list(iter_lines(stream)) == ['{"a":1}\n', '{"b":2}\n']


def test_json_line_writer_writes_single_line():
    buffer = io.StringIO()
    writer = JsonLineWriter(buffer)
    writer.send({"type": "ready"})
    assert buffer.getvalue() == '{"type":"ready"}\n'
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest bridge/tests/test_main.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'bridge.main'`）

- [ ] **Step 3: 实现 `bridge/main.py`**

要点：
- `iter_lines(stream)`：逐行产出非空行（stdin 用 `sys.stdin`，按行读取）
- `JsonLineWriter(stream)`：带锁的 `send(obj)`，写入 `encode_line(obj)` 并 flush
- `main()`：`load_dotenv()`；`load_settings()` 取 key（缺失时先 `writer.send({"type":"error","message":"缺少 DEEPSEEK_API_KEY"})` 再退出，退出码 1）；`SessionStore(os.environ.get("AGENT_DB_PATH", "sessions.db"))`；`OpenAICompatClient`；`BridgeService`；`writer.send({"type": "ready"})`；循环读 stdin：
  - `turn.start` / `turn.cancel` → 对应服务方法
  - 其他 → `service.handle(req)`
  - 解码失败 → `error` 事件（message 含「无法解析的请求」）
- EOF 时退出（daemon 线程随进程结束）

- [ ] **Step 4: 运行测试与全量测试**

Run: `python -m pytest bridge/tests/test_main.py -v`
Expected: 2 passed
Run: `python -m pytest -q`
Expected: 全部通过

- [ ] **Step 5: 提交**

```bash
git add bridge/main.py bridge/tests/test_main.py
git commit -m "feat: add python bridge process entry"
```

---

### Task 7: Electron 主进程与 Python 桥接

**Files:**
- Create: `desktop/src/shared/protocol.ts`
- Create: `desktop/src/shared/line-buffer.ts`
- Create: `desktop/src/main/python-bridge.ts`
- Create: `desktop/src/main/settings.ts`
- Modify: `desktop/src/main/index.ts`
- Modify: `desktop/src/preload/index.ts`
- Test: `desktop/src/shared/__tests__/line-buffer.test.ts`

**Interfaces:**
- Consumes: Task 6 的 Python 入口协议
- Produces（renderer 通过 preload 使用）：
  - `window.api.send(request: AgentRequest): void`
  - `window.api.onEvent(callback: (event: AgentEvent) => void): () => void`
  - `window.api.getSettings(): Promise<Settings>`、`window.api.saveSettings(settings: Settings): Promise<void>`
  - `AgentRequest` / `AgentEvent` 类型与 spec 6.2 一致（本阶段子集 + `session.create`）
  - `Settings = { apiKey: string; baseUrl: string; model: string }`

- [ ] **Step 1: 写失败的行缓冲测试**

`desktop/src/shared/__tests__/line-buffer.test.ts`
```ts
import { describe, expect, it } from "vitest";
import { LineBuffer } from "../line-buffer";

describe("LineBuffer", () => {
  it("splits chunks into complete lines and keeps the remainder", () => {
    const buffer = new LineBuffer();
    expect(buffer.push('{"a":1}\n{"b"')).toEqual(['{"a":1}']);
    expect(buffer.push(':2}\n')).toEqual(['{"b":2}']);
  });

  it("ignores empty lines", () => {
    const buffer = new LineBuffer();
    expect(buffer.push("\n\n")).toEqual([]);
  });
});
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- line-buffer`
Expected: FAIL（`Cannot find module '../line-buffer'`）

- [ ] **Step 3: 实现共享类型与行缓冲**

- `shared/protocol.ts`：定义 `AgentRequest`、`AgentEvent`、`SessionMeta`、`Settings`、`ChatMessage` 的 TypeScript 类型（字段与 spec 6.2 对应）
- `shared/line-buffer.ts`：`class LineBuffer { push(chunk: string): string[] }`，内部缓存不完整行，返回去掉空行后的完整行

- [ ] **Step 4: 实现主进程桥接与设置**

- `main/python-bridge.ts`：`class PythonBridge`，构造参数 `{ pythonBin, repoRoot, dbPath, apiKey, baseUrl, model, onEvent, onError }`；`start()` 用 `child_process.spawn`（env 含 `DEEPSEEK_API_KEY`、`AGENT_DB_PATH`、`PYTHONIOENCODING=utf-8`，cwd 为 `repoRoot`）；stdout 经 `LineBuffer` 解析为 JSON 事件；stderr 打到主进程日志；`send(req)` 写一行 JSON；`stop()` kill 子进程；子进程退出时调用 `onError`（含「Python 进程已退出」）
- `main/settings.ts`：`readSettings()` / `writeSettings()`；文件位于 `app.getPath("userData")/settings.json`；API key 用 `safeStorage.encryptString` 存 base64，读取时解密；默认 `baseUrl` = `https://api.deepseek.com/v1`，`model` = `deepseek-chat`
- `main/index.ts`：`app.whenReady()` → 读设置 → 创建 `PythonBridge`（`repoRoot = path.resolve(app.getAppPath(), "..")`，`pythonBin = process.env.AGENT_PYTHON ?? "python"`，db 路径 `path.join(app.getPath("userData"), "sessions.db")`）→ 创建窗口；`ipcMain.on("agent:send", ...)` 转发给 Python；桥事件通过 `webContents.send("agent:event", event)` 推给渲染进程；收到 `ready` 后立即发送 `settings.update`（model / max_steps=8）；`ipcMain.handle("settings:get"/"settings:set")`——仅 model / max_steps 变化时下发 `settings.update`；key 或 base_url 变化时保存后重启 Python；`PythonBridge` 的 `onError` 转成 `{type:"error", message}` 推给渲染进程；`before-quit` 停止子进程
- `PythonBridge` 的环境变量：`DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`AGENT_DB_PATH`、`PYTHONIOENCODING=utf-8`；cwd 为 `repoRoot`
- `preload/index.ts`：通过 `contextBridge.exposeInMainWorld("api", {...})` 暴露上述四个方法

- [ ] **Step 5: 运行测试与构建**

Run: `cd desktop && npm test -- line-buffer`
Expected: 2 passed
Run: `npm run build`
Expected: 构建成功

- [ ] **Step 6: 提交**

```bash
git add desktop/src/shared desktop/src/main desktop/src/preload
git commit -m "feat: add electron main process python bridge and settings"
```

---

### Task 8: 渲染进程状态（Zustand）

**Files:**
- Create: `desktop/src/renderer/src/store/agentStore.ts`
- Test: `desktop/src/renderer/src/store/__tests__/agentStore.test.ts`

**Interfaces:**
- Consumes: Task 7 的 `AgentEvent` / `AgentRequest` / `SessionMeta` / `Settings` 类型
- Produces:
  - `useAgentStore`（Zustand）状态：`sessions`、`activeSessionId`、`messages`（`ChatMessage[]`）、`streamingText`、`isStreaming`、`settings`、`error`
  - 方法：`applyEvent(event)`、`sendTurn(text)`、`cancelTurn()`、`newSession()`、`loadSession(id)`、`deleteSession(id)`、`refreshSessions()`、`loadSettings()`、`saveSettings(s)`
  - 事件路由：只有 `event.session_id === activeSessionId` 的增量才写入当前会话

- [ ] **Step 1: 写失败的状态测试**

`desktop/src/renderer/src/store/__tests__/agentStore.test.ts`
```ts
import { beforeEach, describe, expect, it } from "vitest";
import { useAgentStore } from "../agentStore";

function reset() {
  useAgentStore.setState({
    sessions: [],
    activeSessionId: null,
    messages: [],
    streamingText: "",
    isStreaming: false,
    settings: null,
    error: null,
  });
}

describe("agentStore.applyEvent", () => {
  beforeEach(reset);

  it("routes deltas only to the active session", () => {
    useAgentStore.setState({ activeSessionId: "s1", isStreaming: true });
    useAgentStore.getState().applyEvent({
      type: "assistant.delta", session_id: "s1", text: "你",
    } as never);
    useAgentStore.getState().applyEvent({
      type: "assistant.delta", session_id: "s2", text: "别的",
    } as never);
    expect(useAgentStore.getState().streamingText).toBe("你");
  });

  it("finalizes assistant message on assistant.done", () => {
    useAgentStore.setState({ activeSessionId: "s1", isStreaming: true, streamingText: "你好" });
    useAgentStore.getState().applyEvent({
      type: "assistant.done", session_id: "s1", text: "你好", interrupted: false,
    } as never);
    const state = useAgentStore.getState();
    expect(state.messages.at(-1)).toMatchObject({ role: "assistant", content: "你好" });
    expect(state.streamingText).toBe("");
  });

  it("marks interrupted assistant message", () => {
    useAgentStore.setState({ activeSessionId: "s1", isStreaming: true, streamingText: "部分" });
    useAgentStore.getState().applyEvent({
      type: "assistant.done", session_id: "s1", text: "部分", interrupted: true,
    } as never);
    expect(useAgentStore.getState().messages.at(-1)).toMatchObject({
      content: "部分", interrupted: true,
    });
  });

  it("surfaces error events", () => {
    useAgentStore.getState().applyEvent({ type: "error", message: "Python 进程已退出" } as never);
    expect(useAgentStore.getState().error).toBe("Python 进程已退出");
  });

  it("loads session list and messages", () => {
    useAgentStore.getState().applyEvent({
      type: "session.list.result",
      sessions: [{ id: "s1", title: "t", workspace: "", created_at: "x", updated_at: "y" }],
    } as never);
    useAgentStore.getState().applyEvent({
      type: "session.load.result",
      session: { id: "s1", title: "t", workspace: "", created_at: "x", updated_at: "y" },
      messages: [{ role: "user", content: "嗨", interrupted: false }],
    } as never);
    const state = useAgentStore.getState();
    expect(state.sessions).toHaveLength(1);
    expect(state.activeSessionId).toBe("s1");
    expect(state.messages[0]).toMatchObject({ role: "user", content: "嗨" });
  });
});
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- agentStore`
Expected: FAIL（`Cannot find module '../agentStore'`）

- [ ] **Step 3: 实现 store**

要点：
- 生成消息 id 用 `crypto.randomUUID()`
- `sendTurn(text)`：忽略空白文本；乐观追加用户消息；置 `isStreaming=true`、清空 `streamingText`；`window.api.send({ type: "turn.start", session_id: activeSessionId, text, id: crypto.randomUUID() })`
- `cancelTurn()`：`window.api.send({ type: "turn.cancel", session_id })`
- `assistant.delta`：仅匹配活动会话时追加
- `assistant.done`：追加完整 assistant 消息（含 `interrupted`），清空 `streamingText`，刷新会话列表（标题可能变化）
- `turn.done`：`isStreaming = false`；`stop_reason === "error"` 时设置 error
- `newSession()`：`window.api.send({ type: "session.create", id, workspace: "" })`；收到 `session.created` 后设为活动会话并清空消息
- `loadSession(id)` / `deleteSession(id)` / `refreshSessions()` 发送对应请求
- `loadSettings()` / `saveSettings()` 调 `window.api`；设置加载失败（无 key）时 `settings` 保持 `null`，由 UI 引导打开设置

- [ ] **Step 4: 运行测试确认通过**

Run: `cd desktop && npm test -- agentStore`
Expected: 5 passed

- [ ] **Step 5: 提交**

```bash
git add desktop/src/renderer/src/store
git commit -m "feat: add renderer agent store with streaming event handling"
```

---

### Task 9: 界面与端到端验收

**Files:**
- Create/Modify: `desktop/src/renderer/src/App.tsx`
- Create: `desktop/src/renderer/src/components/Sidebar.tsx`
- Create: `desktop/src/renderer/src/components/Welcome.tsx`
- Create: `desktop/src/renderer/src/components/MessageList.tsx`
- Create: `desktop/src/renderer/src/components/Composer.tsx`
- Create: `desktop/src/renderer/src/components/SettingsDialog.tsx`
- Create: `desktop/src/renderer/src/components/Markdown.tsx`
- Test: `desktop/src/renderer/src/components/__tests__/Composer.test.tsx`
- Test: `desktop/src/renderer/src/components/__tests__/Sidebar.test.tsx`
- Create: `desktop/README.md`

**Interfaces:**
- Consumes: Task 8 的 `useAgentStore`
- Produces: 可运行界面；`npm run dev` 启动后自动拉起 Python

- [ ] **Step 1: 写失败的组件测试**

`desktop/src/renderer/src/components/__tests__/Composer.test.tsx`
```tsx
import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Composer } from "../Composer";

describe("Composer", () => {
  it("sends on Enter and ignores empty input", () => {
    const onSend = vi.fn();
    render(<Composer onSend={onSend} onStop={vi.fn()} isStreaming={false} />);
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: "   " } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(onSend).not.toHaveBeenCalled();
    fireEvent.change(box, { target: { value: "你好" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(onSend).toHaveBeenCalledWith("你好");
  });

  it("inserts newline on Shift+Enter without sending", () => {
    const onSend = vi.fn();
    render(<Composer onSend={onSend} onStop={vi.fn()} isStreaming={false} />);
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: "第一行" } });
    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(onSend).not.toHaveBeenCalled();
  });
});
```

`desktop/src/renderer/src/components/__tests__/Sidebar.test.tsx`
```tsx
import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Sidebar } from "../Sidebar";

const sessions = [
  { id: "s1", title: "会话一", workspace: "", created_at: "2026-11-27T10:00:00", updated_at: "2026-11-27T10:00:00" },
];

describe("Sidebar", () => {
  it("renders sessions and fires select", () => {
    const onSelect = vi.fn();
    render(
      <Sidebar
        sessions={sessions}
        activeId={null}
        onSelect={onSelect}
        onNew={vi.fn()}
        onOpenSettings={vi.fn()}
        onDelete={vi.fn()}
      />
    );
    fireEvent.click(screen.getByText("会话一"));
    expect(onSelect).toHaveBeenCalledWith("s1");
  });
});
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- Composer Sidebar`
Expected: FAIL（找不到组件）

- [ ] **Step 3: 实现界面（DeepSeek 风格）**

视觉规格（Tailwind）：
- 主色 `#4D6BFE`；页面背景 `#F9FAFB`；侧边栏白底 + 右侧 `#E5E7EB` 分隔；用户气泡 `#EFF4FF`、圆角 12px；助手消息无气泡、正文排版；代码块浅灰底 + 复制按钮
- 布局：`h-screen flex`；侧边栏 `w-64`；主区 `flex-1 flex flex-col`；消息区 `max-w-3xl mx-auto`；输入区固定在底部
- 侧边栏：顶部「＋ 新对话」，会话按日期分组，底部「设置」
- 欢迎页：标题「我是你的工作助手」，副标题一行，三个建议问题按钮
- 消息区：用户消息右对齐气泡；助手消息 Markdown 渲染（`react-markdown` + `remark-gfm` + `rehype-highlight`）；流式时显示当前 `streamingText` 与光标
- 输入区：多行 textarea 自动增高；Enter 发送、Shift+Enter 换行；生成中显示「停止」按钮
- 设置弹窗：API key（password 输入）、base_url、model；保存后调用 store
- `App.tsx`：`useEffect` 订阅 `window.api.onEvent(store.applyEvent)`；无 `activeSessionId` 时显示欢迎页；`settings` 为空或 `settings.apiKey` 为空时自动打开设置弹窗（首次启动引导）

- [ ] **Step 4: 运行测试与构建**

Run: `cd desktop && npm test`
Expected: 全部通过
Run: `npm run build`
Expected: 构建成功

- [ ] **Step 5: 端到端手动验收（由用户执行，结果记入报告）**

```bash
cd desktop && npm run dev
```

按顺序验证：
1. 首次启动弹出设置 → 填入 DeepSeek key → 保存
2. 新建对话，发送「你好」→ 回复逐字流式显示
3. 生成中点击「停止」→ 文本停止增长，消息标记为已中断
4. 关闭应用重新打开 → 侧边栏仍有历史，点击可恢复消息
5. 删除一个会话 → 列表消失
6. 故意把 key 改成错误值并重启 → 界面出现可见错误提示，不白屏

- [ ] **Step 6: 写 `desktop/README.md`**

包含：依赖安装、`npm run dev`、Python 路径环境变量 `AGENT_PYTHON`、设置项说明、测试命令。

- [ ] **Step 7: 提交**

```bash
git add desktop/src/renderer desktop/README.md
git commit -m "feat: add deepseek-style chat UI and desktop README"
```

---

## 完成标准

- `python -m pytest -q` 全部通过（原 31 + 新增流式/存储/服务用例）。
- `cd desktop && npm test` 全部通过；`npm run build` 成功。
- Task 9 Step 5 的 6 项端到端验收由用户实际执行并通过。
- 设计文档 6.2 协议子集（含 `session.create`）全部实现；工具/审批/MCP 事件留待 Phase 2/3。
