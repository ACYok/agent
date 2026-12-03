# Agent 内核与应用外壳分离 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把现有 agent 项目重构为 `src/mini_agent`（内核）+ `apps/`（外壳）的标准结构，不改变任何用户可见行为。

**Architecture:** 内核只依赖 `llm / tools / context / prompts / config`，通过回调与宿主交互；`apps/bridge` 只做协议分发、审批策略、存储与启动接线。`bridge/service.py` 拆为 `server`、`turn`、`approvals` 三个文件。

**Tech Stack:** Python 3.11+、setuptools、pytest、OpenAI 兼容 SDK、MCP SDK、Electron + TypeScript、electron-builder。

**Spec:** `docs/superpowers/specs/2026-12-03-agent-kernel-shell-design.md`

## Global Constraints

- Python `>=3.11`；`requirements.txt` 内容不变，继续作为运行时依赖的唯一来源。
- 不改变 wire 协议字段、事件名、消息格式与任何用户可见行为。
- 依赖方向单向：`apps → mini_agent`；`src/mini_agent` 内不得 import `apps`。
- 测试数量不减少（当前 Python 119 个、桌面端 57 个）。
- 提交信息用中文，可保留 `refactor:` / `test:` / `docs:` 前缀。
- 系统提示词内容必须与现 `prompts.py` 完全一致。
- 所有路径改动必须同时覆盖开发态与 Windows 打包态（embeddable Python 的 `._pth` 隔离模式）。

## Review Focus

- **全新环境未执行 `pip install -e .`**：`python -m apps.cli` 与 bridge 应通过 `PYTHONPATH` 兜底可用；由 Task 6 的 `test_main` 子进程测试钉住。
- **Windows 打包态 `._pth` 隔离**：引导脚本必须同时加入应用根与 `src`；由 Task 6 的 `runtime_builder` 冒烟测试钉住。
- **路径含空格或中文（Windows 用户名）**：启动参数不得被截断；由 Task 6 的 `launch.test.ts` 钉住。
- **会话进行中修改 MCP 配置**：reload 必须延后到本轮结束；由 Task 5 的 `test_mcp_service.py::test_reload_deferred_while_turn_active` 钉住。
- **无效或取消的审批响应**：不得崩溃，且工具结果必须与调用配对；由 Task 5 的 `test_approvals.py` 钉住。

---

### Task 1: 建立包根并迁移内核

**Files:**
- Create: `pyproject.toml`
- Create: `src/mini_agent/__init__.py`、`src/mini_agent/config/__init__.py`
- Move: `core/` → `src/mini_agent/core/`；`llm/` → `src/mini_agent/llm/`；`tools/` → `src/mini_agent/tools/`；`context/` → `src/mini_agent/context/`；`config.py` → `src/mini_agent/config/settings.py`
- Modify: `main.py`、`bridge/service.py`、`bridge/main.py`、`bridge/mcp_manager.py`、`tests/*.py`、`bridge/tests/*.py` 中的导入
- Delete: `pytest.ini`

**Interfaces:**
- Produces: 包 `mini_agent`，导入形如 `from mini_agent.core.agent import Agent`、`from mini_agent.config.settings import load_settings`。
- Produces: `pyproject.toml` 中的 pytest 配置 `pythonpath = ["src", "."]`，后续任务依赖它在未安装状态下运行测试。

- [ ] **Step 1: 创建 `pyproject.toml`**

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "mini-agent"
version = "0.1.0"
requires-python = ">=3.11"
dynamic = ["dependencies"]

[tool.setuptools.dynamic]
dependencies = {file = ["requirements.txt"]}

[tool.setuptools]
package-dir = {"" = "src"}

[tool.setuptools.packages.find]
where = ["src"]

[tool.setuptools.package-data]
"mini_agent.prompts" = ["*.md"]

[tool.pytest.ini_options]
testpaths = ["tests", "bridge/tests"]
pythonpath = ["src", "."]
```

- [ ] **Step 2: 移动内核文件并建包**

```bash
mkdir -p src/mini_agent/config
git mv core src/mini_agent/core
git mv llm src/mini_agent/llm
git mv tools src/mini_agent/tools
git mv context src/mini_agent/context
git mv config.py src/mini_agent/config/settings.py
touch src/mini_agent/__init__.py src/mini_agent/config/__init__.py
rm pytest.ini
```

- [ ] **Step 3: 跑测试确认进入红态**

Run: `python -m pytest -q`
Expected: 大量 `ModuleNotFoundError`（旧顶层导入已失效）。

- [ ] **Step 4: 更新全部导入**

规则：内核内部与外部一律用绝对导入，映射如下：

| 旧导入 | 新导入 |
|---|---|
| `from core.types import ...` | `from mini_agent.core.types import ...` |
| `from core.agent import Agent` | `from mini_agent.core.agent import Agent` |
| `from llm.client import ...` | `from mini_agent.llm.client import ...` |
| `from context.conversation import ...` | `from mini_agent.context.conversation import ...` |
| `from tools.registry import ...` | `from mini_agent.tools.registry import ...` |
| `from tools.builtin import ...` | `from mini_agent.tools.builtin import ...` |
| `from tools.workspace import ...` | `from mini_agent.tools.workspace import ...` |
| `from tools.shell import ...` | `from mini_agent.tools.shell import ...` |
| `from tools.mcp_tools import ...` | `from mini_agent.tools.mcp_tools import ...` |
| `from config import load_settings` | `from mini_agent.config.settings import load_settings` |

覆盖范围：`src/mini_agent/**/*.py`、`bridge/**/*.py`、`main.py`、`tests/**/*.py`。`from prompts import SYSTEM_PROMPT` 本任务不动（Task 3 处理）。

- [ ] **Step 5: 确认旧顶层导入清零**

Run: `grep -rnE "^(from|import) (core|llm|tools|context|config)(\b|\.)" --include='*.py' .`
Expected: 无输出（`from prompts` 允许存在）。

- [ ] **Step 6: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS，数量与改造前一致。

- [ ] **Step 7: 提交**

```bash
git add pyproject.toml src bridge main.py tests \
  docs/superpowers/specs/2026-12-03-agent-kernel-shell-design.md \
  docs/superpowers/plans/2026-12-03-agent-kernel-shell.md
git commit -m "refactor: 迁移内核到 src/mini_agent 包"
```

---

### Task 2: 测试目录镜像源码结构（内核部分）

**Files:**
- Move: `tests/test_agent_loop.py`、`tests/test_agent_streaming.py`、`tests/test_agent_tools.py` → `tests/core/`
- Move: `tests/test_client_mapping.py`、`tests/test_streaming.py` → `tests/llm/`
- Move: `tests/test_conversation.py` → `tests/context/`
- Move: `tests/test_tools.py` → `tests/tools/`
- Move: `tests/test_config.py` → `tests/config/`
- Move: `tests/test_runtime_builder.py` → `tests/scripts/`

**Interfaces:**
- Consumes: Task 1 的包与导入。
- Produces: `tests/` 镜像结构；`bridge/tests/` 暂时保留，Task 6 再迁。

- [ ] **Step 1: 建目录并移动**

```bash
mkdir -p tests/core tests/llm tests/context tests/tools tests/config tests/scripts
git mv tests/test_agent_loop.py tests/test_agent_streaming.py tests/test_agent_tools.py tests/core/
git mv tests/test_client_mapping.py tests/test_streaming.py tests/llm/
git mv tests/test_conversation.py tests/context/
git mv tests/test_tools.py tests/tools/
git mv tests/test_config.py tests/config/
git mv tests/test_runtime_builder.py tests/scripts/
```

- [ ] **Step 2: 跑测试**

Run: `python -m pytest -q`
Expected: 全部 PASS；pytest 能同时收集 `tests/` 与 `bridge/tests/`。

- [ ] **Step 3: 提交**

```bash
git add tests
git commit -m "test: 测试目录镜像源码结构"
```

---

### Task 3: 系统提示词资源化

**Files:**
- Create: `tests/prompts/test_loader.py`
- Create: `src/mini_agent/prompts/loader.py`
- Create: `src/mini_agent/prompts/system.md`
- Create: `src/mini_agent/prompts/__init__.py`
- Modify: `main.py`、`bridge/main.py`
- Delete: `prompts.py`

**Interfaces:**
- Produces: `mini_agent.prompts.loader.load_prompt(name: str) -> str`；缺失文件时抛 `FileNotFoundError`。
- Produces: `system.md` 为默认系统提示词资源。

- [ ] **Step 1: 写失败测试**

```bash
mkdir -p tests/prompts
```

`tests/prompts/test_loader.py`：

```python
import pytest

from mini_agent.prompts.loader import load_prompt


def test_load_system_prompt_returns_markdown():
    text = load_prompt("system")
    assert "不要编造工具没有返回的信息" in text


def test_missing_prompt_raises_file_not_found():
    with pytest.raises(FileNotFoundError):
        load_prompt("not_exists")
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/prompts/test_loader.py -q`
Expected: FAIL，`ModuleNotFoundError: mini_agent.prompts.loader`。

- [ ] **Step 3: 实现 loader 与资源文件**

```bash
mkdir -p src/mini_agent/prompts
```

`src/mini_agent/prompts/loader.py`：

```python
from importlib.resources import files


def load_prompt(name: str) -> str:
    return files("mini_agent.prompts").joinpath(f"{name}.md").read_text(encoding="utf-8")
```

`src/mini_agent/prompts/system.md` 内容（必须与旧常量逐字一致）：

```markdown
你是一个简洁、可靠的助手。当用户询问当前时间或需要精确计算时，必须调用对应的工具，不要凭空猜测。拿到工具结果后，用中文直接回答用户。不要编造工具没有返回的信息。
```

- [ ] **Step 4: 替换调用点并删除旧模块**

`main.py` 与 `bridge/main.py`：删除 `from prompts import SYSTEM_PROMPT`，改为 `from mini_agent.prompts.loader import load_prompt`，把 `SYSTEM_PROMPT` 替换为 `load_prompt("system")`。`bridge/main.py` 中 `os.environ.get("AGENT_SYSTEM_PROMPT", ...)` 改为：

```python
system_prompt=os.environ.get("AGENT_SYSTEM_PROMPT") or load_prompt("system"),
```

然后 `git rm prompts.py`。

- [ ] **Step 5: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS，新增 2 个测试。

- [ ] **Step 6: 提交**

```bash
git add src/mini_agent/prompts tests/prompts main.py bridge/main.py
git commit -m "refactor: 系统提示词改为资源文件"
```

---

### Task 4: MCP 管理器下沉到工具层

**Files:**
- Move: `bridge/mcp_manager.py` → `src/mini_agent/tools/mcp.py`
- Move: `bridge/tests/test_mcp_manager.py` → `tests/tools/test_mcp.py`
- Move: `bridge/tests/test_mcp_tools.py` → `tests/tools/test_mcp_tools.py`
- Modify: `bridge/service.py`、`bridge/main.py`、`bridge/tests/test_mcp_service.py`、`bridge/tests/test_service.py`、`bridge/tests/test_approval.py`
- Create: `bridge/tests/fakes.py`

**Interfaces:**
- Produces: `mini_agent.tools.mcp.McpManager(on_status: Callable[[list[dict]], None])`；`on_status` 收到 `status()` 的裸列表，不再收到协议 dict。
- Produces: `BridgeService.__init__(..., mcp_manager)` 中 `mcp_manager` 改为必填。

- [ ] **Step 1: 移动测试文件并改成新导入，补一条失败测试**

```bash
git mv bridge/tests/test_mcp_manager.py tests/tools/test_mcp.py
git mv bridge/tests/test_mcp_tools.py tests/tools/test_mcp_tools.py
```

把 `tests/tools/test_mcp.py` 的导入改为 `from mini_agent.tools.mcp import McpManager`（`McpError` 同文件内局部导入处同理），并在文件中新增：

```python
def test_status_callback_receives_plain_server_list():
    seen = []
    manager = McpManager(seen.append)
    manager.reload({"demo": _config(sys.executable, [DEMO_SERVER], enabled=False)})
    try:
        manager.wait_ready(timeout=5)
        assert isinstance(seen[-1], list)
        assert seen[-1][0]["name"] == "demo"
        assert seen[-1][0]["status"] == "disabled"
    finally:
        manager.stop()
```

同时把该文件既有用例的 `McpManager(events.append)` 改为：

```python
McpManager(lambda servers: events.append({"type": "mcp.servers", "servers": servers}))
```

`tests/tools/test_mcp_tools.py` 的导入改为 `from mini_agent.tools.mcp_tools import ...`。

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/tools/test_mcp.py -q`
Expected: FAIL，`ModuleNotFoundError: mini_agent.tools.mcp`。

- [ ] **Step 3: 移动并改造 McpManager**

```bash
git mv bridge/mcp_manager.py src/mini_agent/tools/mcp.py
```

在 `src/mini_agent/tools/mcp.py` 中：

- 导入改为 `from mini_agent.tools.mcp_tools import ...`。
- 构造函数签名改为 `def __init__(self, on_status: Callable[[list[dict]], None]) -> None`，保存为 `self._on_status`。
- `_emit_status` 改为：

```python
def _emit_status(self) -> None:
    try:
        self._on_status(self.status())
    except Exception:
        pass
```

`tests/tools/test_mcp_tools.py` 的导入改为 `from mini_agent.tools.mcp_tools import ...`。

- [ ] **Step 4: 显式注入并去掉默认兜底**

`bridge/main.py` 构造并注入：

```python
mcp_manager = McpManager(
    on_status=lambda servers: writer.send({"type": "mcp.servers", "servers": servers})
)
service = BridgeService(..., mcp_manager=mcp_manager)
```

`bridge/service.py` 中 `self.mcp_manager = mcp_manager or McpManager(self.emit)` 改为 `self.mcp_manager = mcp_manager`，并把参数移到必填位置。

`bridge/tests/fakes.py` 新增可复用假实现（从 `test_mcp_service.py` 的 `FakeMcpManager` 原样提取）：

```python
from mini_agent.tools.mcp import McpToolInfo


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
```

`test_service.py`、`test_approval.py` 的 `_service` 增加 `mcp_manager=FakeMcpManager()`；`test_mcp_service.py` 删除本地类，改为 `from fakes import FakeMcpManager`（pytest 会把测试文件所在目录加入 `sys.path`），并把 `McpToolInfo` 导入改为 `from mini_agent.tools.mcp import McpToolInfo`。

- [ ] **Step 5: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS（含真实 MCP 子进程用例）。

- [ ] **Step 6: 提交**

```bash
git add src/mini_agent/tools bridge bridge/tests tests/tools
git commit -m "refactor: MCP 管理器下沉到工具层"
```

---

### Task 5: 拆分 bridge 服务为 server / turn / approvals

**Files:**
- Create: `bridge/approvals.py`
- Create: `bridge/turn.py`
- Create: `bridge/server.py`
- Delete: `bridge/service.py`
- Modify: `bridge/main.py`
- Rename/Rewrite: `bridge/tests/test_service.py` → `bridge/tests/test_server.py`；`bridge/tests/test_approval.py` → `bridge/tests/test_approvals.py`
- Modify: `bridge/tests/test_mcp_service.py`

**Interfaces:**
- Produces: `bridge.server.BridgeServer(store, llm, emit, system_prompt, mcp_manager, max_steps=8)`；公开属性 `store`、`approvals`；方法 `handle`、`start_turn`、`cancel`、`wait_idle`、`respond_approval`、`reload_mcp`。
- Produces: `bridge.approvals.ApprovalGate(emit, session_workspace)`；方法 `request(session_id, call, cancel_event) -> bool`、`respond(request_id, decision) -> None`、`preview(name, arguments) -> str`；常量 `AUTO_APPROVED`。
- Produces: `bridge.turn.TurnDeps`（字段 `store`、`llm`、`mcp_manager`、`system_prompt`、`max_steps`、`emit`、`approvals`）与 `run_turn(deps, session_id, text, request_id, cancel_event) -> None`。

- [ ] **Step 1: 确认基线为绿**

Run: `python -m pytest -q`
Expected: 全部 PASS，作为拆分前基线。

- [ ] **Step 2: 创建 `bridge/approvals.py`**

从 `bridge/service.py` 原样搬入：

- `_PendingApproval` 类。
- `AUTO_APPROVED` 常量。
- `_preview` 与 `_build_diff` 方法。
- `_request_approval` 方法体，改为 `ApprovalGate.request`。
- `respond_approval` 方法体，改为 `ApprovalGate.respond`（保留无效 decision 时报错并重发 pending.payload 的行为）。

构造函数：

```python
class ApprovalGate:
    def __init__(self, emit: Callable[[dict], None], session_workspace: Callable[[str], str]) -> None:
        self._emit = emit
        self._session_workspace = session_workspace
        self._approval_allowed: set[tuple[str, str]] = set()
        self._allowed_commands: set[tuple[str, str]] = set()
        self._pending: dict[str, _PendingApproval] = {}
```

`_build_diff` 用 `self._session_workspace(session_id)` 取工作区，替代原来的 `self.store.load(...)`。

- [ ] **Step 3: 创建 `bridge/turn.py`**

把 `BridgeService._run_turn` 的主体原样搬入 `run_turn`：加载会话、校验工作区、装配工具、构造 `Agent`、发事件、持久化新增消息、发 `assistant.done` 与 `turn.done`、异常时发 `error` + `turn.done`。映射规则：

| 原引用 | 新引用 |
|---|---|
| `self.store` | `deps.store` |
| `self.llm` | `deps.llm` |
| `self.mcp_manager` | `deps.mcp_manager` |
| `self.system_prompt` | `deps.system_prompt` |
| `self.max_steps` | `deps.max_steps` |
| `self.emit` | `deps.emit` |
| `self._request_approval(...)` | `deps.approvals.request(...)` |

删除原方法末尾的 `finally`（状态复位与延后 reload 留在 server）。

- [ ] **Step 4: 创建 `bridge/server.py` 并删除 `service.py`**

`BridgeServer` 保留：`handle`/`_handle`、`start_turn`、`cancel`、`wait_idle`、`reload_mcp`、`_schedule_mcp_reload`，以及 `_active`、`_active_session`、`_thread`、`_mcp_configs`、`_mcp_reload_pending` 状态。

构造时创建 `TurnDeps` 与 `ApprovalGate`：

```python
self.approvals = ApprovalGate(emit, self._session_workspace)
self._deps = TurnDeps(
    store=store, llm=llm, mcp_manager=mcp_manager,
    system_prompt=system_prompt, max_steps=max_steps,
    emit=emit, approvals=self.approvals,
)

def _session_workspace(self, session_id: str) -> str:
    return self.store.load(session_id)[0].workspace
```

线程 target 改为包装器，负责收尾：

```python
def _run_turn(self, request: dict) -> None:
    try:
        run_turn(self._deps, request["session_id"], request["text"],
                  request.get("id"), self._active)
    finally:
        with self._lock:
            self._active = None
            self._active_session = None
            self._thread = None
            pending = self._mcp_reload_pending
            self._mcp_reload_pending = False
        if pending:
            self.mcp_manager.reload(self._mcp_configs)
```

`respond_approval` 改为 `self.approvals.respond(request.get("id"), request.get("decision"))`。

然后 `git rm bridge/service.py`。

- [ ] **Step 5: 更新入口与测试**

`bridge/main.py`：`from bridge.service import BridgeService` → `from bridge.server import BridgeServer`，构造类名同步替换。

测试：

- `git mv bridge/tests/test_service.py bridge/tests/test_server.py`，`git mv bridge/tests/test_approval.py bridge/tests/test_approvals.py`。
- 两个文件与 `test_mcp_service.py`：`BridgeService` → `BridgeServer`，导入路径改为 `bridge.server`。
- `test_approvals.py` 末尾的 `service._preview(...)` 改为 `service.approvals.preview(...)`。
- 其余断言与事件内容一律不动。

- [ ] **Step 6: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS，数量与基线一致。

- [ ] **Step 7: 提交**

```bash
git add bridge
git commit -m "refactor: 拆分 bridge 服务为 server/turn/approvals"
```

---

### Task 6: 外壳迁入 apps 并更新启动与打包

**Files:**
- Move: `bridge/` → `apps/bridge/`；`main.py` → `apps/cli.py`
- Create: `apps/__init__.py`
- Move: `bridge/tests/*` → `tests/apps/bridge/`
- Modify: `apps/bridge/**/*.py`、`tests/apps/bridge/*.py`、`tests/tools/test_mcp.py`（若仍引用旧路径）
- Modify: `desktop/src/main/launch.ts`、`desktop/src/main/__tests__/launch.test.ts`
- Modify: `scripts/runtime_builder.py`、`tests/scripts/test_runtime_builder.py`
- Modify: `pyproject.toml` 的 `testpaths`

**Interfaces:**
- Produces: 入口模块 `apps.bridge.main` 与 `apps.cli`；开发态 `python -m apps.bridge.main`、`python -m apps.cli`。
- Produces: 打包态 bootstrap 同时把 `app` 与 `app/src` 加入 `sys.path`。

- [ ] **Step 1: 移动外壳与测试**

```bash
git mv bridge apps/bridge
git mv main.py apps/cli.py
touch apps/__init__.py
mkdir -p tests/apps
git mv apps/bridge/tests tests/apps/bridge
```

检查 `tests/apps/bridge/tests` 是否有多余嵌套，确保最终路径是 `tests/apps/bridge/*.py`。

- [ ] **Step 2: 更新导入与路径假设**

- `apps/bridge/*.py`、`apps/cli.py`：`from bridge.x` → `from apps.bridge.x`。
- `tests/apps/bridge/*.py`：同样替换；`from fakes import FakeMcpManager` 保持不变（pytest 会把该目录加入 `sys.path`）。
- `test_main.py`：
  - `REPO_ROOT = Path(__file__).resolve().parents[3]`。
  - 子进程命令改为 `[sys.executable, "-m", "apps.bridge.main"]`。
  - 子进程 env 增加 `env["PYTHONPATH"] = os.pathsep.join([str(REPO_ROOT), str(REPO_ROOT / "src")])`。
  - 源码路径断言改为 `REPO_ROOT / "apps" / "bridge" / "sessions.py"`。

- [ ] **Step 3: 更新开发态与打包态启动**

`desktop/src/main/launch.ts` 开发态：`args: ["-m", "apps.bridge.main"]`。

打包态 bootstrap：

```ts
const srcDir = join(appDir, "src");
const bootstrap =
  `import sys, runpy, os; ` +
  `sys.path.insert(0, ${JSON.stringify(appDir)}); ` +
  `sys.path.insert(0, ${JSON.stringify(srcDir)}); ` +
  `runpy.run_module("apps.bridge.main", run_name="__main__")`;
```

`launch.test.ts` 同步更新两处断言：开发态 `args`，打包态 `args` 字符串。

- [ ] **Step 4: 更新运行时构建脚本**

`scripts/runtime_builder.py`：

- `SOURCE_ENTRIES = ["src", "apps", "examples"]`。
- `_smoke_test` 的 bootstrap 改为：

```python
bootstrap = (
    "import sys, runpy, os; "
    f"app = {str(app_dir)!r}; "
    "sys.path.insert(0, app); "
    "sys.path.insert(0, os.path.join(app, 'src')); "
    'runpy.run_module("apps.bridge.main", run_name="__main__")'
)
```

`tests/scripts/test_runtime_builder.py` 的 `test_copy_app_sources_skips_tests_and_pycache` 夹具改为：

```python
(src / "src" / "mini_agent").mkdir(parents=True)
(src / "src" / "mini_agent" / "agent.py").write_text("x", encoding="utf-8")
(src / "src" / "mini_agent" / "system.md").write_text("x", encoding="utf-8")
(src / "src" / "mini_agent" / "__pycache__").mkdir()
(src / "apps" / "bridge").mkdir(parents=True)
(src / "apps" / "bridge" / "main.py").write_text("x", encoding="utf-8")
(src / "apps" / "bridge" / "tests").mkdir()
(src / "apps" / "bridge" / "tests" / "test_x.py").write_text("x", encoding="utf-8")
(src / "examples").mkdir()
(src / "examples" / "mcp_demo_server.py").write_text("x", encoding="utf-8")
(src / "desktop").mkdir()
(src / "desktop" / "package.json").write_text("{}", encoding="utf-8")
```

断言改为：`dest/src/mini_agent/agent.py`、`dest/src/mini_agent/system.md`、`dest/apps/bridge/main.py`、`dest/examples/mcp_demo_server.py` 存在；`dest/apps/bridge/tests`、`dest/src/mini_agent/__pycache__`、`dest/desktop` 不存在。

`pyproject.toml` 的 `testpaths` 改为 `["tests"]`。

- [ ] **Step 5: 跑 Python 测试**

Run: `python -m pytest -q`
Expected: 全部 PASS（含子进程 `apps.bridge.main` 用例与 MCP 用例）。

- [ ] **Step 6: 跑桌面端测试**

Run: `cd desktop && npm test`
Expected: 全部 PASS，`launch.test.ts` 断言已更新。

- [ ] **Step 7: 验证打包冒烟**

Run: `python scripts/build_runtime.py`
Expected: 输出 `[runtime] 冒烟通过：内置解释器可运行 bridge.main`（实现时应把提示文案同步改为 `apps.bridge.main`），退出码 0。

- [ ] **Step 8: 提交**

```bash
git add apps tests scripts/runtime_builder.py desktop/src/main pyproject.toml
git commit -m "refactor: 外壳迁入 apps 并更新启动与打包"
```

---

### Task 7: README 与全量验收

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: Task 1–6 的最终结构。

- [ ] **Step 1: 更新 README**

更新：目录结构树、CLI 运行方式（`pip install -e .` 后 `python -m apps.cli`）、桌面端前置条件（开发机需 `pip install -e .`）、打包说明。保留现有功能与进度表内容。

- [ ] **Step 2: 执行验收清单**

```bash
pip install -e .
python -m pytest -q
cd desktop && npm test
cd desktop && npm run build
python scripts/build_runtime.py
```

Expected：全部成功；Python 与桌面端测试数量不少于改造前。

- [ ] **Step 3: 结构检查**

```bash
grep -rn "from apps\|import apps" src/mini_agent
ls core llm tools context config.py prompts.py bridge 2>/dev/null
```

Expected：第一条无输出；第二条全部报 “No such file or directory”。

- [ ] **Step 4: 提交**

```bash
git add README.md
git commit -m "docs: 更新目录结构与运行说明"
```

---

## 自审记录

- **Spec 覆盖**：目标结构（Task 1/6）、分层规则（Task 4/5）、文件映射（Task 1–6）、bridge 拆分（Task 5）、MCP 下沉（Task 4）、提示词资源化（Task 3）、pyproject 与测试（Task 1/2）、启动与打包（Task 6）、完成标准（Task 7）均有用例或步骤承接。
- **类型一致性**：`BridgeServer`、`ApprovalGate.preview/request/respond`、`TurnDeps`、`run_turn` 在 Task 5 定义，Task 6 仅改导入路径，不改签名。
- **Review Focus 对应**：五项分别由 Task 6 `test_main`、Task 6 runtime 冒烟、Task 6 `launch.test.ts`、Task 5 `test_mcp_service`、Task 5 `test_approvals` 覆盖。
- **非目标**：未安排配置重设计、观测、evals、schema 生成、数据迁移。
