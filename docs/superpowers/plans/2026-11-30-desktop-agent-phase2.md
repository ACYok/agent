# 桌面端工作助手 Phase 2 实现计划（工作区工具与审批）

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让桌面 agent 在会话工作区内读取、创建、修改文件并执行命令，所有危险操作经用户审批，界面以工具卡片呈现过程。

**Architecture:** Python 侧新增工作区/命令工具并接入现有 `ToolRegistry`；`Agent` 增加工具钩子与审批回调，保证每个 tool_call 都有配对结果；`BridgeService` 负责审批策略、阻塞等待与事件发射；Electron/React 增加工作区选择、工具卡片与审批弹窗；会话表沿用现有结构。

**Tech Stack:** 现有 Python 同步核心 + sqlite3；Electron + React + TypeScript + Zustand + Tailwind；测试 pytest / Vitest。

**Spec:** `docs/superpowers/specs/2026-11-30-desktop-agent-phase2-design.md`

## Global Constraints

- 仅实现 Phase 2 范围；MCP、diff 视图、打包不在本计划。
- 所有文件与命令操作限制在会话工作区内；`realpath` + 前缀校验，拒绝 `..` 与符号链接逃逸。
- 上限：`read_file` 100 KB、`list_dir` 500 条、`write_file` 2 MB、命令输出 64 KB、命令超时 120 秒。
- 每个 `tool_call` 都必须得到配对的 `tool` 消息并持久化，包括被拒绝/被取消的调用。
- 审批在 worker 线程阻塞等待；等待期间 `turn.cancel` 视为拒绝并结束本轮。
- 审批作用域：读自动；写/编辑按工具；命令按完整命令字符串；「本会话允许」仅内存。
- 工作区按会话固定；新建会话必须带合法工作区；旧会话 `workspace=""` 发送时报错不崩溃。
- 测试命令：仓库根 `python -m pytest -q`；`desktop/` 下 `npm test`；构建 `npm run build`。
- 每个任务单独提交，提交信息用中文。

## Review Focus

1. 路径逃逸（`../`、符号链接）必须被拒绝，且错误回填给模型而不是抛异常 → Task 1 测试。
2. 被拒绝/被取消的工具调用仍写入配对 `tool` 消息并持久化，下一轮消息序列合法 → Task 3、Task 4 测试。
3. 审批等待中取消 → 视为拒绝、结束本轮、不悬挂 → Task 4 测试。
4. 同一条回复多个工具调用：逐个审批，某个被拒不影响其余；每个都有配对结果 → Task 3、Task 4 测试。
5. 旧会话无工作区时发送 → 明确错误、不落用户消息、不崩溃 → Task 4 测试。

---

## 文件结构

| 文件 | 职责 |
|---|---|
| `tools/workspace.py`（新） | 路径解析与 `list_dir/read_file/write_file/edit_file` + 工具注册 |
| `tools/shell.py`（新） | `run_command` + 工具注册 |
| `tools/registry.py`（改） | 新增 `execute_result(name, arguments) -> tuple[str, bool]`，`execute` 委托它 |
| `core/agent.py`（改） | 工具钩子、审批回调、拒绝/取消配对、多调用处理 |
| `bridge/service.py`（改） | 工作区校验、工具装配、审批策略与阻塞、事件发射、审批响应处理 |
| `bridge/main.py`（改） | 分发 `approval.response` |
| `bridge/tests/test_workspace.py`（新） | 工作区工具测试 |
| `bridge/tests/test_shell.py`（新） | 命令工具测试 |
| `tests/test_agent_tools.py`（新） | Agent 钩子与配对测试 |
| `bridge/tests/test_approval.py`（新） | 审批流程测试 |
| `desktop/src/shared/protocol.ts`（改） | 新事件类型、`Settings.lastWorkspace`、工具时间线类型 |
| `desktop/src/main/settings.ts`（改） | `lastWorkspace` 读写与保存时保留 |
| `desktop/src/main/index.ts`（改） | 目录选择 IPC、`workspace:pick` |
| `desktop/src/preload/index.ts`（改） | `pickWorkspace` |
| `desktop/src/renderer/src/store/agentStore.ts`（改） | 工具卡片时间线、审批状态、`newSession(workspace)` |
| `desktop/src/renderer/src/components/ToolCard.tsx`（新） | 工具卡片 |
| `desktop/src/renderer/src/components/ApprovalDialog.tsx`（新） | 审批弹窗 |
| `desktop/src/renderer/src/components/MessageList.tsx`（改） | 渲染工具卡片 |
| `desktop/src/renderer/src/App.tsx`（改） | 新建对话先选目录 |
| 测试 | 对应 `__tests__` |

---

### Task 1: 工作区工具

**Files:**
- Create: `tools/workspace.py`
- Create: `bridge/tests/test_workspace.py`

**Interfaces:**
- Produces:
  - `resolve_workspace_path(root: str, path: str) -> Path`：绝对化 + `realpath` + 前缀校验，逃逸时抛 `ValueError`
  - `list_dir(root: str, path: str = ".") -> str`
  - `read_file(root: str, path: str) -> str`
  - `write_file(root: str, path: str, content: str) -> str`
  - `edit_file(root: str, path: str, old_string: str, new_string: str) -> str`
  - `create_workspace_tools(root: str) -> list[Tool]`
- 常量：`READ_LIMIT = 100_000`、`LIST_LIMIT = 500`、`WRITE_LIMIT = 2_000_000`

- [ ] **Step 1: 写失败的工作区工具测试**

`bridge/tests/test_workspace.py`
```python
import os

import pytest

from tools.workspace import (
    edit_file,
    list_dir,
    read_file,
    resolve_workspace_path,
    write_file,
)


def test_resolve_rejects_escape(tmp_path):
    with pytest.raises(ValueError):
        resolve_workspace_path(str(tmp_path), "../outside.txt")


def test_list_dir_shows_entries(tmp_path):
    (tmp_path / "a.txt").write_text("hi", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    output = list_dir(str(tmp_path), ".")
    assert "a.txt" in output
    assert "sub" in output


def test_read_file_returns_content(tmp_path):
    (tmp_path / "a.txt").write_text("你好", encoding="utf-8")
    assert read_file(str(tmp_path), "a.txt") == "你好"


def test_read_file_truncates_large_file(tmp_path):
    (tmp_path / "big.txt").write_text("x" * 200_000, encoding="utf-8")
    output = read_file(str(tmp_path), "big.txt")
    assert "已截断" in output
    assert len(output) < 200_000


def test_write_file_creates_parent_dirs(tmp_path):
    write_file(str(tmp_path), "sub/new.txt", "内容")
    assert (tmp_path / "sub" / "new.txt").read_text(encoding="utf-8") == "内容"


def test_write_file_guard_message(tmp_path):
    result = write_file(str(tmp_path), "a.txt", "内容")
    assert "已写入" in result


def test_edit_file_replaces_unique_occurrence(tmp_path):
    (tmp_path / "a.txt").write_text("timeout = 60\nother = 1\n", encoding="utf-8")
    edit_file(str(tmp_path), "a.txt", "timeout = 60", "timeout = 90")
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "timeout = 90\nother = 1\n"


def test_edit_file_rejects_missing_or_ambiguous(tmp_path):
    (tmp_path / "a.txt").write_text("a a", encoding="utf-8")
    with pytest.raises(ValueError):
        edit_file(str(tmp_path), "a.txt", "b", "c")
    with pytest.raises(ValueError):
        edit_file(str(tmp_path), "a.txt", "a", "c")
    with pytest.raises(ValueError):
        edit_file(str(tmp_path), "a.txt", "", "c")


def test_path_escape_via_nested_path(tmp_path):
    with pytest.raises(ValueError):
        read_file(str(tmp_path), "sub/../../secret.txt")


def test_symlink_escape_rejected(tmp_path):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    link = tmp_path / "link.txt"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlink not available")
    with pytest.raises(ValueError):
        read_file(str(tmp_path), "link.txt")
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest bridge/tests/test_workspace.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'tools.workspace'`）

- [ ] **Step 3: 实现 `tools/workspace.py`**

要点：
- `resolve_workspace_path`：`Path(root).resolve()` 为根；`(root / path).resolve(strict=False)`；用 `os.path.commonpath([root, candidate]) == root` 校验；否则 `raise ValueError(f"路径超出工作区: {path}")`
- `list_dir`：排序条目，输出 `名称\t类型\tsize`，超过 500 条截断并标注 `…（已截断）`
- `read_file`：读取字节，`utf-8` 解码失败则报 `ValueError("不是文本文件")`；超过 `READ_LIMIT` 截断并标注
- `write_file`：`content` 超 `WRITE_LIMIT` 抛 `ValueError`；`parent.mkdir(parents=True, exist_ok=True)`；返回 `已写入 {path}`
- `edit_file`：`old_string` 为空或出现次数 != 1 抛 `ValueError`（区分“未找到”与“出现多次”文案）；替换后写回；返回 `已修改 {path}`
- `create_workspace_tools(root)`：为四个函数用 `functools.partial` 绑定 root，注册成 `Tool`（name/description/parameters JSON Schema）

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest bridge/tests/test_workspace.py -v`
Expected: 10 passed（symlink 不可用时为 9 passed + 1 skipped）

- [ ] **Step 5: 提交**

```bash
git add tools/workspace.py bridge/tests/test_workspace.py
git commit -m "feat: 新增工作区文件工具与路径防护"
```

---

### Task 2: 命令工具

**Files:**
- Create: `tools/shell.py`
- Create: `bridge/tests/test_shell.py`

**Interfaces:**
- Produces:
  - `run_command(root: str, command: str, timeout: float = 120.0) -> str`
  - `create_shell_tools(root: str) -> list[Tool]`
- 行为：系统 shell 执行（Windows `cmd.exe /c`，POSIX `/bin/sh -c`）；cwd 为 root；合并 stdout/stderr；返回 `退出码: N\n输出`；超时返回 `命令超时（120 秒）`；输出超过 64 KB 截断

- [ ] **Step 1: 写失败的命令工具测试**

`bridge/tests/test_shell.py`
```python
import sys

import pytest

from tools.shell import run_command


def test_run_command_returns_output_and_exit_code(tmp_path):
    result = run_command(str(tmp_path), f'"{sys.executable}" -c "print(123)"')
    assert "123" in result
    assert "退出码: 0" in result


def test_run_command_captures_nonzero_exit(tmp_path):
    result = run_command(str(tmp_path), f'"{sys.executable}" -c "import sys; sys.exit(3)"')
    assert "退出码: 3" in result


def test_run_command_timeout(tmp_path):
    result = run_command(
        str(tmp_path), f'"{sys.executable}" -c "import time; time.sleep(5)"', timeout=0.5
    )
    assert "超时" in result


def test_run_command_truncates_large_output(tmp_path):
    result = run_command(
        str(tmp_path), f'"{sys.executable}" -c "print(\'x\' * 200000)"'
    )
    assert "已截断" in result
    assert len(result) < 100_000
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest bridge/tests/test_shell.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'tools.shell'`）

- [ ] **Step 3: 实现 `tools/shell.py`**

要点：
- `subprocess.run(command, shell=True, cwd=root, capture_output=True, timeout=timeout)`；`shell=True` 在 Windows 走 `cmd.exe /c`，POSIX 走 `/bin/sh -c`
- 输出解码：先 `utf-8`，失败回退 `gbk`（Windows 中文控制台），再失败用 `errors="replace"`
- `subprocess.TimeoutExpired` → 返回 `命令超时（{timeout} 秒）`
- 合并 stdout + stderr，超过 `64_000` 字符截断并标注 `…（已截断）`
- `create_shell_tools(root)` 注册 `run_command`，参数 `command: str`

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest bridge/tests/test_shell.py -v`
Expected: 4 passed

- [ ] **Step 5: 提交**

```bash
git add tools/shell.py bridge/tests/test_shell.py
git commit -m "feat: 新增工作区命令执行工具"
```

---

### Task 3: Agent 工具钩子与配对

**Files:**
- Modify: `tools/registry.py`（新增 `execute_result`）
- Modify: `core/agent.py`
- Test: `tests/test_agent_tools.py`

**Interfaces:**
- `ToolRegistry.execute_result(name: str, arguments: dict) -> tuple[str, bool]`：`(output, ok)`；未知工具/异常 → `(错误文本, False)`；`execute()` 返回 `execute_result()[0]`
- `Agent.run(..., approval: Callable[[ToolCall], bool] | None = None, on_tool_start: Callable[[ToolCall], None] | None = None, on_tool_result: Callable[[ToolCall, str, str], None] | None = None)`；`status ∈ {"ok","error","denied","cancelled"}`
- 规则：每个 call 先 `on_tool_start`；**执行前**检查 `should_cancel()`，为真则当前及剩余 call 全部写 `本轮已取消`、status `cancelled`，返回 `AgentResult(partial_text, step, "cancelled")`；审批拒绝 → 结果 `用户拒绝了此操作`、status `denied`，继续后续 call；执行结果按 ok/error 发 `on_tool_result`；每个 call 都 `conversation.add_tool_result`

- [ ] **Step 1: 写失败的 Agent 工具测试**

`tests/test_agent_tools.py`
```python
from context.conversation import Conversation
from core.agent import Agent
from core.types import LLMResponse, ToolCall
from llm.client import StreamDone
from tools.registry import Tool, ToolRegistry


class FakeLLM:
    def __init__(self, scripts):
        self.scripts = list(scripts)

    def complete_stream(self, messages, tools):
        yield from self.scripts.pop(0)


def _registry():
    registry = ToolRegistry()
    registry.register(Tool(name="echo", description="", parameters={}, func=lambda text: text))
    return registry


def _agent(scripts, registry=None):
    return Agent(
        llm=FakeLLM(scripts),
        tools=registry or _registry(),
        system_prompt="系统提示",
    )


def _tool_response(*calls):
    return [StreamDone(LLMResponse(None, list(calls)))]


def test_tool_events_and_status():
    call = ToolCall(id="c1", name="echo", arguments={"text": "hi"})
    agent = _agent([_tool_response(call), [StreamDone(LLMResponse("done", []))]])
    starts, results = [], []
    conversation = Conversation()
    agent.run(
        "go",
        conversation,
        on_tool_start=starts.append,
        on_tool_result=lambda call, output, status: results.append((output, status)),
    )
    assert starts == [call]
    assert results == [("hi", "ok")]
    assert conversation.messages[2].content == "hi"


def test_denied_tool_still_pairs_and_continues():
    calls = [
        ToolCall(id="c1", name="echo", arguments={"text": "a"}),
        ToolCall(id="c2", name="echo", arguments={"text": "b"}),
    ]
    agent = _agent([_tool_response(*calls), [StreamDone(LLMResponse("done", []))]])
    conversation = Conversation()
    results = []
    agent.run(
        "go",
        conversation,
        approval=lambda call: call.id != "c1",
        on_tool_result=lambda call, output, status: results.append(status),
    )
    assert results == ["denied", "ok"]
    tool_messages = [m for m in conversation.messages if m.role == "tool"]
    assert [m.content for m in tool_messages] == ["用户拒绝了此操作", "b"]


def test_cancel_during_tools_pairs_remaining_calls():
    calls = [
        ToolCall(id="c1", name="echo", arguments={"text": "a"}),
        ToolCall(id="c2", name="echo", arguments={"text": "b"}),
    ]
    agent = _agent([_tool_response(*calls)])
    conversation = Conversation()
    agent.run("go", conversation, should_cancel=lambda: True)
    tool_messages = [m for m in conversation.messages if m.role == "tool"]
    assert [m.content for m in tool_messages] == ["本轮已取消", "本轮已取消"]
    assert conversation.messages[-1].role == "tool"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_agent_tools.py -v`
Expected: FAIL（`Agent.run` 不接受新参数）

- [ ] **Step 3: 实现**

- `tools/registry.py`：新增 `execute_result`，`execute` 委托
- `core/agent.py`：按 Interfaces 扩展 `run`；工具阶段循环中：`on_tool_start` → 检查 `should_cancel()`（为真则把当前及剩余 call 逐个写 `本轮已取消`/`cancelled` 后返回）→ 审批（False 则 denied）→ 执行 `execute_result` → `on_tool_result` → `add_tool_result`

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_agent_tools.py -v`
Expected: 3 passed
Run: `python -m pytest -q`
Expected: 全部通过（原 53 + 新增 3）

- [ ] **Step 5: 提交**

```bash
git add tools/registry.py core/agent.py tests/test_agent_tools.py
git commit -m "feat: agent 工具钩子与审批/取消配对"
```

---

### Task 4: Service 审批与工具装配

**Files:**
- Modify: `bridge/service.py`
- Modify: `bridge/main.py`
- Create: `bridge/tests/test_approval.py`
- Modify: `bridge/tests/test_service.py`（如接口变化需要）

**Interfaces:**
- `BridgeService` 新增：
  - `respond_approval(request: dict) -> None`
  - 内部 `_approval_allowed: set[str]`（write_file/edit_file）、`_allowed_commands: set[str]`、`_pending_approvals: dict[str, _Pending]`
  - `_run_turn` 按会话 workdir 构建工具：`create_builtin_registry()` + `create_workspace_tools(workspace)` + `create_shell_tools(workspace)`
  - 审批策略：`list_dir/read_file/calculator/get_current_time` 自动；`write_file/edit_file` 按工具；`run_command` 按完整命令字符串
  - 事件：`tool.started`、`tool.result`、`approval.request`（含 `call_id`）
  - `session.create` 校验 workspace 存在且是目录；`turn.start` 前校验，旧会话空工作区返回 `error`「该会话没有工作区，请新建会话」且**不落用户消息**
- `bridge/main.py`：分发 `approval.response` 到 `respond_approval`

- [ ] **Step 1: 写失败的审批测试**

`bridge/tests/test_approval.py`
```python
import threading

from bridge.sessions import SessionStore
from bridge.service import BridgeService
from core.types import LLMResponse, ToolCall
from llm.client import StreamDelta, StreamDone


class ToolLLM:
    """第一步要求调用一个工具，第二步直接回答。"""

    def __init__(self, call):
        self.call = call
        self.model = "deepseek-chat"
        self.step = 0

    def complete_stream(self, messages, tools):
        if self.step == 0:
            self.step += 1
            yield StreamDone(LLMResponse(None, [self.call]))
        else:
            yield StreamDone(LLMResponse("done", []))


def _service(tmp_path, workspace, llm):
    events = []
    service = BridgeService(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=llm,
        emit=events.append,
        system_prompt="系统提示",
    )
    session = service.store.create(str(workspace))
    return service, events, session


def test_read_is_auto_allowed(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("hello", encoding="utf-8")
    call = ToolCall(id="c1", name="read_file", arguments={"path": "a.txt"})
    service, events, session = _service(tmp_path, workspace, ToolLLM(call))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "读"})
    service.wait_idle(timeout=2)
    assert not [e for e in events if e["type"] == "approval.request"]
    results = [e for e in events if e["type"] == "tool.result"]
    assert results[0]["status"] == "ok"
    assert "hello" in results[0]["output"]


def test_write_requires_approval_and_deny_pairs(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call = ToolCall(
        id="c1", name="write_file", arguments={"path": "a.txt", "content": "x"}
    )
    service, events, session = _service(tmp_path, workspace, ToolLLM(call))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = None
    for _ in range(50):
        requests = [e for e in events if e["type"] == "approval.request"]
        if requests:
            request = requests[0]
            break
        threading.Event().wait(0.05)
    assert request is not None
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=2)
    results = [e for e in events if e["type"] == "tool.result"]
    assert results[0]["status"] == "denied"
    assert not (workspace / "a.txt").exists()


def test_allow_session_skips_second_prompt(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()

    class TwoWritesLLM:
        model = "deepseek-chat"

        def __init__(self):
            self.step = 0

        def complete_stream(self, messages, tools):
            if self.step < 2:
                self.step += 1
                yield StreamDone(
                    LLMResponse(
                        None,
                        [ToolCall(id=f"c{self.step}", name="write_file",
                                  arguments={"path": f"f{self.step}.txt", "content": "x"})],
                    )
                )
            else:
                yield StreamDone(LLMResponse("done", []))

    service, events, session = _service(tmp_path, workspace, TwoWritesLLM())
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写两次"})
    request = None
    for _ in range(50):
        requests = [e for e in events if e["type"] == "approval.request"]
        if requests:
            request = requests[0]
            break
        threading.Event().wait(0.05)
    service.respond_approval({"id": request["id"], "decision": "allow_session"})
    service.wait_idle(timeout=2)
    requests = [e for e in events if e["type"] == "approval.request"]
    assert len(requests) == 1
    assert (workspace / "f1.txt").exists() and (workspace / "f2.txt").exists()


def test_legacy_session_without_workspace_errors(tmp_path):
    service, events, session = _service(tmp_path, tmp_path, ToolLLM(ToolCall(id="c1", name="read_file", arguments={"path": "a.txt"})))
    service.store._conn.execute("UPDATE sessions SET workspace = '' WHERE id = ?", (session.id,))
    service.store._conn.commit()
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "读"})
    service.wait_idle(timeout=2)
    assert any("没有工作区" in e.get("message", "") for e in events if e["type"] == "error")
    _, messages = service.store.load(session.id)
    assert messages == []


def test_cancel_while_awaiting_approval_denies(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call = ToolCall(
        id="c1", name="write_file", arguments={"path": "a.txt", "content": "x"}
    )
    service, events, session = _service(tmp_path, workspace, ToolLLM(call))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = None
    for _ in range(50):
        requests = [e for e in events if e["type"] == "approval.request"]
        if requests:
            request = requests[0]
            break
        threading.Event().wait(0.05)
    assert request is not None
    service.cancel(session.id)
    service.wait_idle(timeout=2)
    results = [e for e in events if e["type"] == "tool.result"]
    assert results[0]["status"] == "denied"
    assert not (workspace / "a.txt").exists()
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest bridge/tests/test_approval.py -v`
Expected: FAIL（缺少审批实现）

- [ ] **Step 3: 实现**

要点：
- `_run_turn`：`session, history = store.load`；`workspace = session.workspace`；若空或非目录 → `emit error` + `turn.done(stop_reason="error")`，不 append 用户消息，直接返回
- 构建 registry：`create_builtin_registry()`，再把 `create_workspace_tools(workspace)`、`create_shell_tools(workspace)` 注册进去
- `_request_approval(session_id, call) -> bool`：按策略自动放行；否则生成 `request_id = uuid4().hex`，登记 `_PendingApproval(event, decision)`，`emit approval.request`（含 `call_id`），循环 `wait(0.1)` 直到有响应或取消事件；取消时移除并返回 False；响应后按 decision 更新会话允许集合并返回是否允许
- `respond_approval`：按 id 找到 pending，写入 decision 并 `event.set()`
- Agent 回调：`on_tool_start`/`on_tool_result` 发 `tool.started`/`tool.result`；`approval` 回调转 `_request_approval`
- `session.create`：校验 workspace 是目录，否则 `emit error` 不创建
- `bridge/main.py`：`approval.response` → `service.respond_approval(request)`

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest bridge/tests/test_approval.py -v`
Expected: 5 passed
Run: `python -m pytest -q`
Expected: 全部通过

- [ ] **Step 5: 提交**

```bash
git add bridge/service.py bridge/main.py bridge/tests/test_approval.py
git commit -m "feat: 桥接层审批流程与工作区工具装配"
```

---

### Task 5: Electron 目录选择与 lastWorkspace

**Files:**
- Modify: `desktop/src/shared/protocol.ts`（`Settings.lastWorkspace`、事件类型、`ChatMessage` 工具变体）
- Modify: `desktop/src/main/settings.ts`
- Modify: `desktop/src/main/index.ts`
- Modify: `desktop/src/preload/index.ts`
- Modify: `desktop/src/renderer/src/components/SettingsDialog.tsx`（保存时保留 `lastWorkspace`）
- Test: `desktop/src/main/__tests__/settings.test.ts`（纯函数部分）

**Interfaces:**
- `Settings = { apiKey, baseUrl, model, lastWorkspace: string }`
- `settings.ts` 导出 `mergeSettings(previous: Settings, saved: Settings): Settings`：保留 `previous.lastWorkspace`（设置弹窗不传该字段时）
- `window.api.pickWorkspace(): Promise<string | null>`；主进程 `ipcMain.handle("workspace:pick")` 用 `dialog.showOpenDialog`（`openDirectory`，`defaultPath = lastWorkspace`），选中后写入 `lastWorkspace`

- [ ] **Step 1: 写失败的设置合并测试**

`desktop/src/main/__tests__/settings.test.ts`
```ts
import { describe, expect, it } from "vitest";
import { mergeSettings } from "../settings";

const base = {
  apiKey: "",
  baseUrl: "https://api.deepseek.com/v1",
  model: "deepseek-chat",
  lastWorkspace: ""
};

describe("mergeSettings", () => {
  it("preserves the previous workspace when saving from the dialog", () => {
    expect(mergeSettings({ ...base, lastWorkspace: "D:/work" }, base).lastWorkspace).toBe(
      "D:/work"
    );
  });

  it("keeps explicitly provided workspace", () => {
    expect(
      mergeSettings(base, { ...base, lastWorkspace: "D:/new" }).lastWorkspace
    ).toBe("D:/new");
  });
});
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- settings`
Expected: FAIL（`mergeSettings` 不存在）

- [ ] **Step 3: 实现**

- `settings.ts`：`Settings` 增加 `lastWorkspace`；`readSettings` 默认 `""`；`mergeSettings` 按 Interfaces；`writeSettings` 写全部字段
- `main/index.ts`：`settings:set` 使用 `mergeSettings(previous, settings)` 后写入；新增 `workspace:pick`：打开目录选择器 → 取消返回 `null`；选中则 `writeSettings({ ...readSettings(), lastWorkspace: path })` 并返回路径
- `preload`：暴露 `pickWorkspace`
- `protocol.ts`：`Settings` 增加 `lastWorkspace`；`DesktopApi` 增加 `pickWorkspace`
- `SettingsDialog.tsx`：`onSave({ ...settings, apiKey, baseUrl, model })`，确保 `lastWorkspace` 不被清空

- [ ] **Step 4: 运行测试与构建**

Run: `cd desktop && npm test -- settings`
Expected: 2 passed
Run: `npm run build`
Expected: 成功

- [ ] **Step 5: 提交**

```bash
git add desktop/src/shared/protocol.ts desktop/src/main/settings.ts desktop/src/main/index.ts desktop/src/preload/index.ts desktop/src/main/__tests__/settings.test.ts
git commit -m "feat: 桌面端目录选择与上次工作区记忆"
```

---

### Task 6: 渲染进程工具时间线与审批状态

**Files:**
- Modify: `desktop/src/renderer/src/store/agentStore.ts`
- Modify: `desktop/src/renderer/src/store/__tests__/agentStore.test.ts`

**Interfaces:**
- `ChatMessage` 增加工具变体：`{ id, role: "tool", callId, name, arguments, status, output? }`（`status ∈ running | awaiting_approval | ok | error | denied | cancelled`）
- store 新增 `pendingApproval: { id, callId, tool, arguments, preview } | null`；方法 `respondApproval(decision: "allow_once" | "allow_session" | "deny")`
- `newSession(workspace: string)`；`sendTurn` 开始时清空上轮遗留的工具卡片？否，卡片随消息保留
- 事件处理：`tool.started` 追加卡片（running）；`approval.request` 按 `call_id` 置 awaiting 并设置 `pendingApproval`；`tool.result` 更新状态/输出并清除匹配的 `pendingApproval`；`turn.done` 清除 `pendingApproval`
- 会话加载：配对还原工具卡片（assistant 的 tool_calls → 卡片；后续 tool 消息按 `tool_call_id` 更新状态/输出）

- [ ] **Step 1: 写失败的状态测试**

在 `agentStore.test.ts` 追加：
```ts
it("tracks tool cards through approval lifecycle", () => {
  useAgentStore.setState({ activeSessionId: "s1", messages: [] });
  useAgentStore.getState().applyEvent({
    type: "tool.started", session_id: "s1", call_id: "c1",
    name: "write_file", arguments: { path: "a.txt", content: "x" },
  } as never);
  useAgentStore.getState().applyEvent({
    type: "approval.request", id: "a1", session_id: "s1", call_id: "c1",
    tool: "write_file", arguments: { path: "a.txt", content: "x" }, preview: "写 a.txt",
  } as never);
  let card = useAgentStore.getState().messages.at(-1) as never as { status: string };
  expect(card.status).toBe("awaiting_approval");
  expect(useAgentStore.getState().pendingApproval?.id).toBe("a1");

  useAgentStore.getState().applyEvent({
    type: "tool.result", session_id: "s1", call_id: "c1",
    name: "write_file", status: "ok", output: "已写入 a.txt",
  } as never);
  card = useAgentStore.getState().messages.at(-1) as never as { status: string; output: string };
  expect(card.status).toBe("ok");
  expect(card.output).toBe("已写入 a.txt");
  expect(useAgentStore.getState().pendingApproval).toBeNull();
});

it("filters tool events from other sessions", () => {
  useAgentStore.setState({ activeSessionId: "s1", messages: [] });
  useAgentStore.getState().applyEvent({
    type: "tool.started", session_id: "s2", call_id: "c1",
    name: "read_file", arguments: { path: "a.txt" },
  } as never);
  expect(useAgentStore.getState().messages).toHaveLength(0);
});
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- agentStore`
Expected: FAIL（事件未处理）

- [ ] **Step 3: 实现 store**

要点：
- 测试夹具的 `reset()` 需加入 `pendingApproval: null`
- 扩展 `ChatMessage` 联合类型；工具卡片 id 用 `call_id`，避免重复
- `tool.started`：仅活动会话；追加卡片 `status: "running"`
- `approval.request`：仅活动会话；找到卡片置 `awaiting_approval`；`pendingApproval` 存 id/callId/tool/arguments/preview
- `tool.result`：找卡片按 `callId` 更新 `status`/`output`；若 `pendingApproval?.callId === callId` 清空
- `turn.done`/`error`：清空 `pendingApproval`
- `respondApproval(decision)`：有 pending 时发送 `{ type: "approval.response", id, decision }` 并清空 `pendingApproval`
- `newSession(workspace)`：发送 `session.create` 携带 workspace
- `session.load.result`：先清空消息；遍历存储消息：assistant 的 `tool_calls` 生成卡片（初始状态按后续工具消息确定，默认 `ok`）；`role="tool"` 时按 `tool_call_id` 更新状态（内容以「用户拒绝」开头 → denied；「本轮已取消」→ cancelled；「工具执行出错」→ error；否则 ok）和输出

- [ ] **Step 4: 运行测试确认通过**

Run: `cd desktop && npm test -- agentStore`
Expected: 8 passed（原 6 + 新增 2）

- [ ] **Step 5: 提交**

```bash
git add desktop/src/renderer/src/store
git commit -m "feat: 渲染进程工具卡片时间线与审批状态"
```

---

### Task 7: 工具卡片、审批弹窗与新建对话选目录

**Files:**
- Create: `desktop/src/renderer/src/components/ToolCard.tsx`
- Create: `desktop/src/renderer/src/components/ApprovalDialog.tsx`
- Modify: `desktop/src/renderer/src/components/MessageList.tsx`
- Modify: `desktop/src/renderer/src/App.tsx`
- Test: `desktop/src/renderer/src/components/__tests__/ToolCard.test.tsx`
- Test: `desktop/src/renderer/src/components/__tests__/ApprovalDialog.test.tsx`

**Interfaces:**
- `ToolCard({ message })`：工具名、参数摘要、状态徽标；点击展开输出；五种状态文案
- `ApprovalDialog({ pending, onDecide })`：展示工具名/参数/预览；按钮「允许一次 / 本会话允许 / 拒绝」；Esc 触发拒绝
- `MessageList` 渲染 `role === "tool"` 为 `ToolCard`
- `App.tsx` 新建对话：`await window.api.pickWorkspace()` → 取消则返回；成功则 `newSession(path)`；欢迎页建议问题在无会话时同样先选目录再排队发送

- [ ] **Step 1: 写失败的组件测试**

`ToolCard.test.tsx`：渲染 `status: "denied"` 的卡片，断言出现「已拒绝」；渲染 `status: "ok"` 且 `output: "hello"`，点击展开后出现「hello」。

`ApprovalDialog.test.tsx`：渲染 pending，点击「允许一次」→ `onDecide("allow_once")`；点击「本会话允许」→ `onDecide("allow_session")`；按 Esc → `onDecide("deny")`。

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- ToolCard ApprovalDialog`
Expected: FAIL（组件不存在）

- [ ] **Step 3: 实现界面**

- ToolCard：卡片样式（圆角边框、白底）；状态颜色：running 蓝、awaiting 琥珀、ok 绿、error 红、denied/cancelled 灰；参数摘要：命令显示完整命令；文件显示路径；内容可展开（等宽、限高滚动）
- ApprovalDialog：居中模态，标题「需要你的确认」，展示工具名与预览（pre 块），三个按钮；`useEffect` 监听 Esc
- MessageList：`message.role === "tool"` 时渲染 ToolCard
- App：`handleNewChat` 与 `handleSend` 的首次会话分支改为异步选目录；顶栏显示工作区目录名（`activeSession?.workspace` 的 basename，空则「未选择工作区」）

- [ ] **Step 4: 运行测试与构建**

Run: `cd desktop && npm test`
Expected: 全部通过
Run: `npm run build`
Expected: 成功

- [ ] **Step 5: 提交**

```bash
git add desktop/src/renderer/src
git commit -m "feat: 工具卡片、审批弹窗与工作区选择界面"
```

---

### Task 8: 端到端验收与文档

**Files:**
- Modify: `README.md`（桌面端能力与工作区说明）
- Modify: `desktop/README.md`（Phase 2 功能与审批说明）

**Interfaces:**
- Consumes: 前面全部任务
- Produces: 可验收的 Phase 2

- [ ] **Step 1: 双端全量测试**

Run: `python -m pytest -q`
Run: `cd desktop && npm test && npm run build`
Expected: 全部通过

- [ ] **Step 2: 用户手动验收（由用户执行，结果记入报告）**

```bash
cd desktop && npm run dev
```

1. 新建对话 → 弹目录选择器（默认上次目录）；取消不创建；选择后顶栏显示目录名
2. 让 agent 列目录/读文件 → 不询问，出现工具卡片与内容
3. 让 agent 创建文件 → 弹审批（路径+预览）；允许一次 → 落盘；拒绝 → 模型收到拒绝
4. 让 agent 修改已有文件一行 → 只替换目标片段
5. 让 agent 执行命令 → 弹审批展示完整命令；允许 → 输出卡片；拒绝 → 未执行
6. 选「本会话允许」后，同类写文件/同一命令不再询问
7. 让 agent 读 `../` 之外的文件 → 返回错误，不泄露
8. 执行超过 120 秒的命令 → 超时提示
9. 重启并打开历史会话 → 工具卡片可还原
10. 打开 Phase 1 的旧会话（无工作区）发送 → 提示新建会话，不崩溃

- [ ] **Step 3: 更新 README**

- 根 README：桌面端能力加入「工作区工具与审批」；补充 Phase 2 完成状态
- `desktop/README.md`：说明工作区选择、审批交互、工具类型与限制

- [ ] **Step 4: 提交**

```bash
git add README.md desktop/README.md
git commit -m "docs: 更新 Phase 2 工作区与审批说明"
```

---

## 完成标准

- Python 测试全部通过（Phase 1 的 53 个 + 新增工具/审批用例）。
- 桌面端测试全部通过；`npm run build` 成功。
- Task 8 的 10 项手动验收由用户执行并通过。
- 设计文档中的协议扩展与安全规则全部实现。
