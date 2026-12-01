# 桌面端工作助手 Phase 3 实现计划（MCP 接入）

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让桌面 agent 连接用户配置的本地 stdio MCP server，自动发现并以 `server__tool` 形式调用其工具，沿用现有审批与工具卡片。

**Architecture:** 每个 MCP server 由独立线程承载一个 asyncio 事件循环与 `ClientSession`；同步侧通过 `run_coroutine_threadsafe` 调用。`McpManager` 负责启动/重载/停止与状态推送，`BridgeService` 每轮把 MCP 工具注册进现有 `ToolRegistry`，审批、事件与持久化全部复用 Phase 2 机制。

**Tech Stack:** Python 官方 `mcp` SDK（FastMCP + ClientSession）、threading/asyncio 桥接、Electron + React + Zustand、pytest / Vitest。

**Spec:** `docs/superpowers/specs/2026-12-01-desktop-agent-phase3-design.md`

## Global Constraints

- 仅支持 stdio MCP；不做远程（HTTP/SSE）、resources/prompts、`tools/list_changed`、自动重启。
- 命名空间 `server__tool`：非 `[A-Za-z0-9_-]` 字符替换为 `_`，总长截断到 64，重名追加 `_2`、`_3`。
- 连接/初始化超时 15 秒；单次 `tools/call` 超时 60 秒；结果超过 64 KB 截断并标注。
- MCP 工具默认询问；「本会话允许」按 会话 + 完整工具名 生效。
- 所有启用服务器**并行**启动；单个失败只标记自身 `error`。
- `settings.update` 首条携带全量 `mcp_servers`；仅配置变化时重载；有对话进行时重载延后到该轮结束。
- MCP 子进程 cwd = Bridge 进程 cwd（仓库根）。
- 子进程环境：剔除名称匹配 `KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL`（不区分大小写）及 `DEEPSEEK_*`，再叠加用户配置 env。
- 新增依赖 `mcp>=1.0`；示例/测试解释器用 `python` / `sys.executable`。
- 测试：`python -m pytest -q`；`cd desktop && npm test`；`npm run build`。提交信息用中文。

## Review Focus

1. 一个坏 server（命令不存在/启动崩溃）不影响其它 server、会话与内置工具 → Task 2 集成测试。
2. MCP 工具默认必须审批；「本会话允许」按会话隔离、不跨会话泄漏 → Task 3 测试。
3. 有对话进行时 `mcp.reload`/配置变更不得打断工具调用，必须延后 → Task 3 测试。
4. 敏感环境变量（含 `DEEPSEEK_*`）不得传给 MCP 子进程 → Task 1 测试。
5. 名称清洗、截断与冲突后仍能正确映射回真实 server/tool → Task 1、Task 2 测试。

---

## 文件结构

| 文件 | 职责 |
|---|---|
| `tools/mcp_tools.py`（新） | 命名清洗/去重、schema 映射、结果拼接、环境过滤 |
| `examples/mcp_demo_server.py`（新） | 示例 MCP server（echo/add） |
| `bridge/mcp_manager.py`（新） | 每 server 线程 + 事件循环，启动/重载/停止/状态/调用 |
| `bridge/tests/test_mcp_tools.py`（新） | 纯函数测试 |
| `bridge/tests/test_mcp_manager.py`（新） | 与示例 server 的集成测试 |
| `bridge/tests/test_mcp_service.py`（新） | Service 集成（fake manager） |
| `bridge/service.py`（改） | 注入 McpManager、注册工具、配置比较、延后重载、审批泛化 |
| `bridge/main.py`（改） | 分发 `mcp.reload` |
| `requirements.txt`（改） | 增加 `mcp>=1.0` |
| `desktop/src/shared/protocol.ts`（改） | MCP 配置/状态类型、settings.update/mcp.reload/mcp.servers |
| `desktop/src/main/settings.ts`（改） | `mcpServers` 默认值、读写、合并保留 |
| `desktop/src/main/index.ts`（改） | 启动握手与保存时携带 `mcp_servers` |
| `desktop/src/renderer/src/store/agentStore.ts`（改） | `mcpServers` 状态、`mcp.servers` 事件、`reloadMcp` |
| `desktop/src/renderer/src/components/SettingsDialog.tsx`（改） | MCP 服务器管理区块 |
| `desktop/src/renderer/src/App.tsx`（改） | 把 MCP 状态/刷新动作传给设置弹窗 |
| 测试 | 对应 `__tests__` |

---

### Task 1: MCP 纯函数（命名、schema、结果、环境）

**Files:**
- Create: `tools/mcp_tools.py`
- Create: `bridge/tests/test_mcp_tools.py`

**Interfaces:**
- Produces:
  - `sanitize_component(value: str) -> str`：非 `[A-Za-z0-9_-]` → `_`；空串返回 `"_"`
  - `make_namespaced_name(server: str, tool: str, used: set[str]) -> str`：生成 `server__tool`，截断到 64；与 `used` 冲突时追加 `_2`、`_3`…；返回并加入 `used`
  - `mcp_schema_to_parameters(schema: dict | None) -> dict`：非 object schema 返回 `{"type": "object", "properties": {}}`
  - `flatten_content(items: list) -> str`：`text` 项按换行拼接；其它类型输出 `[image]`/`[resource]`；超过 64 KB 截断并标注 `…（已截断）`
  - `filtered_env(base: Mapping[str, str], extra: Mapping[str, str]) -> dict[str, str]`

- [ ] **Step 1: 写失败的纯函数测试**

`bridge/tests/test_mcp_tools.py`
```python
from tools.mcp_tools import (
    filtered_env,
    flatten_content,
    make_namespaced_name,
    mcp_schema_to_parameters,
    sanitize_component,
)


def test_sanitize_component():
    assert sanitize_component("my server") == "my_server"
    assert sanitize_component("a.b/c") == "a_b_c"
    assert sanitize_component("") == "_"


def test_namespaced_names_are_unique_and_bounded():
    used: set[str] = set()
    first = make_namespaced_name("srv", "echo", used)
    second = make_namespaced_name("srv", "echo", used)
    assert first == "srv__echo"
    assert second == "srv__echo_2"
    long_name = make_namespaced_name("s" * 80, "t" * 80, set())
    assert len(long_name) <= 64


def test_schema_fallback():
    assert mcp_schema_to_parameters(None) == {"type": "object", "properties": {}}
    assert mcp_schema_to_parameters({"type": "array"}) == {
        "type": "object",
        "properties": {},
    }
    schema = {"type": "object", "properties": {"text": {"type": "string"}}}
    assert mcp_schema_to_parameters(schema) == schema


def test_flatten_content():
    items = [
        {"type": "text", "text": "hello"},
        {"type": "text", "text": "world"},
        {"type": "image", "data": "..."},
    ]
    assert flatten_content(items) == "hello\nworld\n[image]"


def test_flatten_content_truncates():
    result = flatten_content([{"type": "text", "text": "x" * 100_000}])
    assert "已截断" in result
    assert len(result) < 100_000


def test_filtered_env_removes_secrets():
    base = {
        "PATH": "/bin",
        "DEEPSEEK_API_KEY": "sk",
        "GITHUB_TOKEN": "t",
        "DB_PASSWORD": "p",
        "SAFE_VALUE": "ok",
    }
    env = filtered_env(base, {"EXTRA": "1"})
    assert env["PATH"] == "/bin"
    assert env["SAFE_VALUE"] == "ok"
    assert env["EXTRA"] == "1"
    assert "DEEPSEEK_API_KEY" not in env
    assert "GITHUB_TOKEN" not in env
    assert "DB_PASSWORD" not in env
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest bridge/tests/test_mcp_tools.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'tools.mcp_tools'`）

- [ ] **Step 3: 实现 `tools/mcp_tools.py`**

要点：
- 截断逻辑与 Phase 2 一致（`…（已截断）`）；`flatten_content` 同时兼容 SDK 对象与 dict（用 `getattr(item, "type", None)` / `item.get("type")`）
- `filtered_env` 用 `re.search(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)", name, re.I)` 与 `name.startswith("DEEPSEEK_")` 过滤
- `make_namespaced_name` 冲突时截短基础名以容纳后缀

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest bridge/tests/test_mcp_tools.py -v`
Expected: 6 passed

- [ ] **Step 5: 提交**

```bash
git add tools/mcp_tools.py bridge/tests/test_mcp_tools.py
git commit -m "feat: 新增 MCP 命名、schema、结果与环境工具函数"
```

---

### Task 2: 示例 MCP server 与 McpManager

**Files:**
- Create: `examples/mcp_demo_server.py`
- Modify: `requirements.txt`（增加 `mcp>=1.0`）
- Create: `bridge/mcp_manager.py`
- Create: `bridge/tests/test_mcp_manager.py`

**Interfaces:**
- Consumes: Task 1 的 `make_namespaced_name` / `mcp_schema_to_parameters` / `flatten_content` / `filtered_env`
- Produces:
  - `McpToolInfo(namespaced: str, server: str, name: str, description: str, parameters: dict)`
  - `class McpError(RuntimeError)`
  - `McpManager(emit: Callable[[dict], None])`
    - `reload(configs: dict[str, dict]) -> None`：非阻塞；启用的 server 并行启动，禁用的状态为 `disabled`
    - `wait_ready(timeout: float = 20.0) -> None`：等待所有 server 就绪/失败（测试与退出用）
    - `tools() -> list[McpToolInfo]`
    - `call(namespaced: str, arguments: dict) -> str`：失败抛 `McpError`
    - `status() -> list[dict]`：`{name, status, tools, error?}`，`status ∈ ready|error|disabled`
    - `stop() -> None`
  - 事件：每次状态变化推送 `{"type": "mcp.servers", "servers": [...]}`
- 连接超时 15 秒、调用超时 60 秒；子进程 cwd 为当前进程 cwd；env 用 `filtered_env(os.environ, config["env"])`

- [ ] **Step 1: 写示例 server 与失败的集成测试**

`examples/mcp_demo_server.py`
```python
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("demo")


@mcp.tool()
def echo(text: str) -> str:
    """原样返回输入文本。"""
    return text


@mcp.tool()
def add(a: int, b: int) -> int:
    """返回两个整数之和。"""
    return a + b


if __name__ == "__main__":
    mcp.run()
```

`bridge/tests/test_mcp_manager.py`
```python
import sys
from pathlib import Path

from bridge.mcp_manager import McpManager

DEMO_SERVER = str(Path(__file__).resolve().parents[2] / "examples" / "mcp_demo_server.py")


def _config(command, args, enabled=True):
    return {"command": command, "args": args, "env": {}, "enabled": enabled}


def test_manager_discovers_and_calls_demo_server():
    events = []
    manager = McpManager(events.append)
    manager.reload({"demo": _config(sys.executable, [DEMO_SERVER])})
    try:
        manager.wait_ready(timeout=30)
        names = {info.namespaced for info in manager.tools()}
        assert "demo__echo" in names
        assert "demo__add" in names
        assert manager.call("demo__echo", {"text": "hi"}) == "hi"
        assert manager.call("demo__add", {"a": 1, "b": 2}) == "3"
        status = manager.status()[0]
        assert status["status"] == "ready"
        assert status["tools"] == 2
        assert any(e["type"] == "mcp.servers" for e in events)
    finally:
        manager.stop()


def test_bad_command_marks_error_without_raising():
    manager = McpManager(lambda event: None)
    manager.reload(
        {"bad": _config("definitely-not-a-real-command-xyz", []),
         "demo": _config(sys.executable, [DEMO_SERVER])}
    )
    try:
        manager.wait_ready(timeout=30)
        statuses = {s["name"]: s for s in manager.status()}
        assert statuses["bad"]["status"] == "error"
        assert statuses["bad"]["error"]
        assert statuses["demo"]["status"] == "ready"
        names = {info.namespaced for info in manager.tools()}
        assert "demo__echo" in names
    finally:
        manager.stop()


def test_disabled_server_not_started():
    manager = McpManager(lambda event: None)
    manager.reload({"demo": _config(sys.executable, [DEMO_SERVER], enabled=False)})
    try:
        manager.wait_ready(timeout=5)
        assert manager.status()[0]["status"] == "disabled"
        assert manager.tools() == []
    finally:
        manager.stop()
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest bridge/tests/test_mcp_manager.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'bridge.mcp_manager'`）

- [ ] **Step 3: 实现 `bridge/mcp_manager.py`**

要点：
- 每个 server 一个 daemon 线程与其独立 `asyncio` 事件循环；线程内进入 `stdio_client(StdioServerParameters(command, args, env, cwd=os.getcwd()))` 与 `ClientSession`，`initialize()` 后 `list_tools()`，注册 `McpToolInfo`，置 ready，然后等待 stop 事件
- `reload` 先 `stop` 旧状态，再为每个配置创建状态并启动线程（并行）；禁用项直接置 `disabled` 并**同时置 ready**（避免 `wait_ready` 空等）；每次状态变化 `emit({"type": "mcp.servers", "servers": self.status()})`
- `call`：找不到/未就绪抛 `McpError("MCP 工具不可用: ...")`；`asyncio.run_coroutine_threadsafe(session.call_tool(...), loop)` + `future.result(timeout=60)`；结果用 `flatten_content`
- `stop` 用 `loop.call_soon_threadsafe` 触发停止并 join（超时 5 秒）
- 失败详情写入状态 `error`（异常字符串），线程正常结束，不影响其它 server

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest bridge/tests/test_mcp_manager.py -v`
Expected: 3 passed（首次安装 `mcp` 可能较慢）

- [ ] **Step 5: 更新依赖并提交**

将 `mcp>=1.0` 加入 `requirements.txt` 后：

```bash
git add examples/mcp_demo_server.py requirements.txt bridge/mcp_manager.py bridge/tests/test_mcp_manager.py
git commit -m "feat: 新增 MCP 管理器与示例服务器"
```

---

### Task 3: Service 集成（工具注册、配置重载、审批）

**Files:**
- Modify: `bridge/service.py`
- Modify: `bridge/main.py`
- Test: `bridge/tests/test_mcp_service.py`

**Interfaces:**
- Consumes: Task 2 的 `McpManager`、`McpToolInfo`；现有审批与工具事件
- Produces:
  - `BridgeService(..., mcp_manager: McpManager | None = None)`：默认创建 `McpManager(self.emit)`
  - `reload_mcp() -> None`：有活动对话时置延后标志，否则 `mcp_manager.reload(self._mcp_configs)`
  - `settings.update` 的 `mcp_servers` 字段：与上次配置不同才触发 `reload_mcp()`
  - 每轮 registry 注册 `mcp_manager.tools()`（`Tool(name=namespaced, description, parameters, func=lambda **kwargs: manager.call(namespaced, kwargs))`）
  - 审批泛化：任意工具若 `(session_id, 工具名)` 在允许集合中则自动放行；`allow_session` 对非 `run_command` 工具记录 `(session_id, name)`
  - `bridge/main.py`：`mcp.reload` → `service.reload_mcp()`

- [ ] **Step 1: 写失败的 Service 测试**

`bridge/tests/test_mcp_service.py`
```python
import threading

from bridge.mcp_manager import McpToolInfo
from bridge.sessions import SessionStore
from bridge.service import BridgeService
from core.types import LLMResponse, ToolCall
from llm.client import StreamDone


class FakeMcpManager:
    def __init__(self):
        self.reloads = []
        self.calls = []

    def reload(self, configs):
        self.reloads.append(configs)

    def wait_ready(self, timeout=20.0):
        return None

    def tools(self):
        return [
            McpToolInfo(
                namespaced="demo__echo",
                server="demo",
                name="echo",
                description="回显",
                parameters={
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
            )
        ]

    def call(self, namespaced, arguments):
        self.calls.append((namespaced, arguments))
        return str(arguments.get("text", ""))

    def status(self):
        return []

    def stop(self):
        return None


class ToolLLM:
    model = "deepseek-chat"

    def __init__(self, call):
        self.call = call
        self.step = 0

    def complete_stream(self, messages, tools):
        if self.step == 0:
            self.step += 1
            yield StreamDone(LLMResponse(None, [self.call]))
        else:
            yield StreamDone(LLMResponse("done", []))


def _service(tmp_path, llm):
    events = []
    manager = FakeMcpManager()
    service = BridgeService(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=llm,
        emit=events.append,
        system_prompt="系统提示",
        mcp_manager=manager,
    )
    workspace = tmp_path / "ws"
    workspace.mkdir(exist_ok=True)
    session = service.store.create(str(workspace))
    return service, events, session, manager


def _wait_for(events, event_type):
    for _ in range(50):
        found = [e for e in events if e["type"] == event_type]
        if found:
            return found
        threading.Event().wait(0.05)
    return []


def test_mcp_tool_requires_approval_and_executes(tmp_path):
    call = ToolCall(id="c1", name="demo__echo", arguments={"text": "hi"})
    service, events, session, manager = _service(tmp_path, ToolLLM(call))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "回显"})
    request = _wait_for(events, "approval.request")[0]
    service.respond_approval({"id": request["id"], "decision": "allow_once"})
    service.wait_idle(timeout=5)
    assert manager.calls == [("demo__echo", {"text": "hi"})]
    results = [e for e in events if e["type"] == "tool.result"]
    assert results[0]["status"] == "ok"
    assert results[0]["output"] == "hi"


def test_mcp_tool_denied_does_not_call(tmp_path):
    call = ToolCall(id="c1", name="demo__echo", arguments={"text": "hi"})
    service, events, session, manager = _service(tmp_path, ToolLLM(call))
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "回显"})
    request = _wait_for(events, "approval.request")[0]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)
    assert manager.calls == []
    results = [e for e in events if e["type"] == "tool.result"]
    assert results[0]["status"] == "denied"


def test_settings_update_only_reloads_on_change(tmp_path):
    service, events, session, manager = _service(tmp_path, ToolLLM(ToolCall(id="c1", name="demo__echo", arguments={"text": "x"})))
    config = {"demo": {"command": "python", "args": [], "env": {}, "enabled": True}}
    service.handle({"id": "s1", "type": "settings.update", "mcp_servers": config})
    service.handle({"id": "s2", "type": "settings.update", "mcp_servers": config})
    assert manager.reloads == [config]


def test_reload_deferred_while_turn_active(tmp_path):
    class SlowLLM:
        model = "deepseek-chat"

        def __init__(self):
            self.started = threading.Event()
            self.release = threading.Event()

        def complete_stream(self, messages, tools):
            self.started.set()
            self.release.wait(timeout=5)
            yield StreamDone(LLMResponse("done", []))

    llm = SlowLLM()
    service, events, session, manager = _service(tmp_path, llm)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "等"})
    assert llm.started.wait(timeout=5)
    service.handle(
        {"id": "s1", "type": "settings.update",
         "mcp_servers": {"demo": {"command": "python", "args": [], "env": {}, "enabled": True}}}
    )
    assert manager.reloads == []
    llm.release.set()
    service.wait_idle(timeout=5)
    assert len(manager.reloads) == 1
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest bridge/tests/test_mcp_service.py -v`
Expected: FAIL（缺少 mcp_manager 参数/字段处理）

- [ ] **Step 3: 实现**

要点：
- `__init__` 增加 `mcp_manager` 参数与 `_mcp_configs: dict`、`_mcp_reload_pending: bool`；未注入时默认 `McpManager(self.emit)`（无配置时不会启动任何线程）
- `settings.update`：比较 `request.get("mcp_servers")` 与 `_mcp_configs`，变化时保存并在无活动轮次时 `self.mcp_manager.reload(...)`，否则置 pending
- `_run_turn`：registry 注册 MCP 工具；`finally` 清空活动状态后，若 pending 则重载
- 审批：自动集合不变；会话允许判断改为 `(session_id, name) in self._approval_allowed`；`allow_session` 对非 `run_command` 工具记录 `(session_id, name)`
- `main.py`：新增 `mcp.reload` 分支

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest bridge/tests/test_mcp_service.py -v`
Expected: 4 passed
Run: `python -m pytest -q`
Expected: 全部通过

- [ ] **Step 5: 提交**

```bash
git add bridge/service.py bridge/main.py bridge/tests/test_mcp_service.py
git commit -m "feat: 桥接层接入 MCP 工具与配置重载"
```

---

### Task 4: Electron 配置与协议

**Files:**
- Modify: `desktop/src/shared/protocol.ts`
- Modify: `desktop/src/main/settings.ts`
- Modify: `desktop/src/main/index.ts`
- Modify: `desktop/src/main/__tests__/settings.test.ts`

**Interfaces:**
- `McpServerConfig = { command: string; args: string[]; env: Record<string, string>; enabled: boolean }`
- `McpServerStatus = { name: string; status: "ready" | "error" | "disabled"; tools: number; error?: string }`
- `Settings` 增加 `mcpServers: Record<string, McpServerConfig>`
- `AgentRequest`：`settings.update` 增加 `mcp_servers?: Record<string, McpServerConfig>`；新增 `{ id, type: "mcp.reload" }`
- `AgentEvent` 增加 `{ type: "mcp.servers"; servers: McpServerStatus[] }`
- `mergeSettings` 在 `saved.mcpServers` 缺失时保留 previous

- [ ] **Step 1: 写失败的设置测试**

在 `settings.test.ts` 追加：
```ts
it("preserves previous mcp servers when not provided", () => {
  const previous = { ...base, mcpServers: { demo: { command: "python", args: [], env: {}, enabled: true } } };
  const saved = { ...base } as never;
  expect(mergeSettings(previous, saved).mcpServers).toEqual(previous.mcpServers);
});

it("keeps provided mcp servers", () => {
  const next = { ...base, mcpServers: { x: { command: "x", args: [], env: {}, enabled: false } } };
  expect(mergeSettings(base, next).mcpServers).toEqual(next.mcpServers);
});
```
（`base` 增加 `mcpServers: {}`）

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- settings`
Expected: FAIL（类型/合并逻辑缺失）

- [ ] **Step 3: 实现**

- `protocol.ts`：新增类型与字段；`Settings`、`AgentRequest`、`AgentEvent` 按 Interfaces 扩展
- `settings.ts`：`DEFAULTS.mcpServers = {}`；读写包含该字段；`mergeSettings` 保留规则
- `main/index.ts`：启动 `ready` 后的 `settings.update` 与 `settings:set` 后的 `settings.update` 都携带 `mcp_servers: readSettings().mcpServers`

- [ ] **Step 4: 运行测试与构建**

Run: `cd desktop && npm test -- settings`
Expected: 4 passed
Run: `npm run build`
Expected: 成功

- [ ] **Step 5: 提交**

```bash
git add desktop/src/shared/protocol.ts desktop/src/main/settings.ts desktop/src/main/index.ts desktop/src/main/__tests__/settings.test.ts
git commit -m "feat: 桌面端 MCP 配置与协议传递"
```

---

### Task 5: 渲染进程 MCP 状态

**Files:**
- Modify: `desktop/src/renderer/src/store/agentStore.ts`
- Modify: `desktop/src/renderer/src/store/__tests__/agentStore.test.ts`

**Interfaces:**
- 状态新增 `mcpServers: McpServerStatus[]`
- 事件 `mcp.servers` → 更新 `mcpServers`
- 方法 `reloadMcp(): void` → 发送 `{ id: newId(), type: "mcp.reload" }`

- [ ] **Step 1: 写失败的状态测试**

```ts
it("stores mcp server statuses", () => {
  useAgentStore.getState().applyEvent({
    type: "mcp.servers",
    servers: [{ name: "demo", status: "ready", tools: 2 }],
  } as never);
  expect(useAgentStore.getState().mcpServers).toEqual([
    { name: "demo", status: "ready", tools: 2 },
  ]);
});
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- agentStore`
Expected: FAIL（未处理事件）

- [ ] **Step 3: 实现**

- 初始状态 `mcpServers: []`；`applyEvent` 处理 `mcp.servers`；`reloadMcp` 发送请求
- 测试夹具 `reset()` 增加 `mcpServers: []`

- [ ] **Step 4: 运行测试确认通过**

Run: `cd desktop && npm test -- agentStore`
Expected: 11 passed

- [ ] **Step 5: 提交**

```bash
git add desktop/src/renderer/src/store
git commit -m "feat: 渲染进程 MCP 服务器状态"
```

---

### Task 6: 设置弹窗 MCP 区块与接线

**Files:**
- Modify: `desktop/src/renderer/src/components/SettingsDialog.tsx`
- Modify: `desktop/src/renderer/src/App.tsx`
- Test: `desktop/src/renderer/src/components/__tests__/SettingsDialog.test.tsx`

**Interfaces:**
- `SettingsDialog` 新增 props：`serverStatuses: McpServerStatus[]`、`onReloadMcp: () => void`
- 区块行为：显示服务器列表（名称/命令摘要/状态/工具数/启用开关/编辑/删除）；「添加服务器」内联表单（名称、命令、参数每行一个、环境变量每行 `KEY=VALUE`）；「刷新工具」调用 `onReloadMcp`；保存时把编辑后的 `mcpServers` 一起写入 `onSave(settings)`
- `App.tsx`：从 store 取 `mcpServers` 与 `reloadMcp` 传入

- [ ] **Step 1: 写失败的组件测试**

`SettingsDialog.test.tsx`：渲染带一个服务器的设置弹窗，断言出现服务器名；点击启用开关后点击保存，`onSave` 载荷里对应 `enabled` 为 false；点击「刷新工具」触发 `onReloadMcp`；在添加表单填名称/命令并点击「添加」后保存，载荷包含新服务器。

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- SettingsDialog`
Expected: FAIL（组件不存在/缺 props）

- [ ] **Step 3: 实现**

- 设置弹窗内维护 `mcpServers` 本地副本与新增表单状态；保存时合并进 `onSave({ ...settings, mcpServers })`
- 状态徽标：ready 绿、error 红、disabled 灰；显示工具数
- 环境变量与参数用简单文本域解析（按行、忽略空行）

- [ ] **Step 4: 运行测试与构建**

Run: `cd desktop && npm test`
Expected: 全部通过
Run: `npm run build`
Expected: 成功

- [ ] **Step 5: 提交**

```bash
git add desktop/src/renderer/src/components desktop/src/renderer/src/App.tsx
git commit -m "feat: 设置页 MCP 服务器管理界面"
```

---

### Task 7: 端到端验收与文档

**Files:**
- Modify: `README.md`
- Modify: `desktop/README.md`

**Interfaces:**
- Consumes: 前面全部任务

- [ ] **Step 1: 双端全量测试**

Run: `python -m pytest -q`
Run: `cd desktop && npm test && npm run build`
Expected: 全部通过

- [ ] **Step 2: 用户手动验收（由用户执行，结果记入报告）**

```bash
cd desktop && npm run dev
```

1. 设置页添加示例 server（命令 `python`，参数 `examples/mcp_demo_server.py`）→ 状态「运行中」，工具数 2
2. 让 agent 调用 `echo` → 弹审批（显示服务器与工具名）→ 允许 → 卡片显示结果
3. 选择「本会话允许」后，同一 MCP 工具再次调用不再询问
4. 拒绝调用 → 模型收到拒绝并可解释
5. 关闭启用开关 → 工具消失，模型不再能调用
6. 删除服务器 → 列表消失
7. 添加不存在的命令 → 该行「启动失败」+ 错误信息，其它功能正常
8. 点击「刷新工具」→ 重新连接并发现工具
9. 重启应用 → 配置保留，启用的服务器自动连接
10. 重新打开历史会话 → MCP 工具卡片可还原

- [ ] **Step 3: 更新 README**

- 根 README：Phase 3 状态改为完成；桌面能力加入 MCP；增加示例 server 用法
- `desktop/README.md`：MCP 配置格式、示例命令、审批与限制、env 明文提示

- [ ] **Step 4: 提交**

```bash
git add README.md desktop/README.md
git commit -m "docs: 更新 Phase 3 MCP 接入说明"
```

---

## 完成标准

- Python 测试全部通过（Phase 2 的 80 个 + MCP 纯函数/管理器/服务用例）。
- 桌面端测试全部通过；`npm run build` 成功。
- Task 7 的 10 项手动验收由用户执行并通过。
- 设计文档中的协议、命名、审批与安全规则全部实现。
