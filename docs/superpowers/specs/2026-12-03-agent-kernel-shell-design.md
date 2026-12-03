# Agent 内核与应用外壳分离（方案二）设计

- 日期：2026-12-03
- 状态：待批准
- 目标读者：接手实施的工程师

## 1. 意图与目标

这是一个用于学习 agent 原理的项目。本次改造不增加功能、不改用户可见行为，只调整代码的物理边界，使“agent 内核”和“运行外壳”一眼可分。

成功标准：一个读者想学 agent 原理时，只需要读 `src/mini_agent/` 下的约 10 个文件；想知道 agent 如何被界面驱动时，再进入 `apps/bridge/`。读完内核后，不再需要翻阅任何与 Electron、stdio JSONL、SQLite 相关的代码。

判断是否达标的两个问题：

1. 新增一个工具、换一个模型厂商，是否完全不需要碰 `apps/`？
2. `src/mini_agent/` 里是否没有任何一处知道 Electron、JSONL、SQLite 或审批弹窗？

## 2. 现状与问题

当前结构（简化）：

```
agent/
├── main.py  config.py  prompts.py
├── core/  llm/  tools/  context/
├── bridge/
│   ├── main.py  protocol.py  service.py  sessions.py
│   ├── mcp_manager.py  diffing.py
│   └── tests/
├── tests/
└── desktop/
```

已经做得好的部分（本次保留）：

- `core/agent.py` 只做循环和依赖注入，不直接依赖厂商 SDK。
- `llm/client.py` 是唯一接触 OpenAI 兼容接口的文件。
- 工具注册、上下文裁剪、协议编解码各自独立。

偏离标准的地方（本次要解决）：

1. **没有包根**。顶层模块名 `core`、`tools`、`context`、`config` 过于通用，依赖“在仓库根运行”才能导入，也无法作为可安装包存在。
2. **`bridge/service.py` 是上帝对象**。同一文件承担传输分发、会话读写、审批策略、每轮工具装配、MCP 生命周期、diff 预览、线程与取消，约 455 行。
3. **内核与外壳边界模糊**。MCP manager 属于“工具来源”，却住在 bridge；审批策略属于宿主，却与协议分发混在一起；`McpManager` 直接发射协议形状的 dict。
4. **提示词是代码常量**。`prompts.py` 只有一个字符串，改措辞会进代码 diff。

## 3. 目标结构

```
agent/
├── pyproject.toml                      # 新增：包元数据、pytest 配置
├── requirements.txt                    # 保留：运行时依赖的唯一来源
├── src/
│   └── mini_agent/                     # 内核包：不依赖任何 UI / 传输 / 存储
│       ├── __init__.py
│       ├── core/
│       │   ├── __init__.py
│       │   ├── agent.py                # 原 core/agent.py
│       │   └── types.py                # 原 core/types.py
│       ├── llm/
│       │   ├── __init__.py
│       │   └── client.py               # 原 llm/client.py
│       ├── tools/
│       │   ├── __init__.py
│       │   ├── registry.py             # 原 tools/registry.py
│       │   ├── builtin.py              # 原 tools/builtin.py
│       │   ├── workspace.py            # 原 tools/workspace.py
│       │   ├── shell.py                # 原 tools/shell.py
│       │   ├── mcp_tools.py            # 原 tools/mcp_tools.py
│       │   └── mcp.py                  # 原 bridge/mcp_manager.py
│       ├── context/
│       │   ├── __init__.py
│       │   └── conversation.py         # 原 context/conversation.py
│       ├── prompts/
│       │   ├── __init__.py
│       │   ├── loader.py               # 新增：load_prompt(name) -> str
│       │   └── system.md               # 原 prompts.SYSTEM_PROMPT
│       └── config/
│           ├── __init__.py
│           └── settings.py             # 原 config.py
├── apps/                               # 外壳：宿主适配，不参与打包安装
│   ├── __init__.py
│   ├── cli.py                          # 原 main.py
│   └── bridge/
│       ├── __init__.py
│       ├── main.py                     # 原 bridge/main.py（入口与接线）
│       ├── protocol.py                 # 原 bridge/protocol.py
│       ├── server.py                   # 新：请求分发、会话 CRUD、turn 生命周期
│       ├── turn.py                     # 新：一轮 turn 的完整执行
│       ├── approvals.py                # 新：审批策略、预览与 diff 载荷
│       ├── sessions.py                 # 原 bridge/sessions.py
│       ├── diffing.py                  # 原 bridge/diffing.py
│       └── tests/                      # 原 bridge/tests/（MCP 相关测试除外）
├── tests/                              # 镜像源码结构
│   ├── core/  llm/  tools/  context/  config/  scripts/
│   └── apps/bridge/
├── desktop/                            # 不动
├── scripts/                            # 打包脚本，按新源码位置调整
├── examples/                           # 不动
└── docs/
```

## 4. 分层规则

三条硬规则，评审时逐条检查：

1. **依赖方向单向**：`apps → mini_agent`。`mini_agent` 内部任何文件都不得 import `apps`。
2. **内核不认识传输与存储**：内核里不出现 Electron、JSONL、SQLite、`session_id`、审批弹窗、事件名（如 `"tool.started"`）。内核只通过回调把“发生了什么”交给宿主。
3. **宿主策略留在外壳**：自动批准名单、按会话记住的放行、diff 预览、取消语义、事件形状，全部在 `apps/bridge/`。

## 5. 文件映射

| 现路径 | 新路径 | 改动 |
|---|---|---|
| `main.py` | `apps/cli.py` | 改 import，提示词改 `load_prompt("system")` |
| `config.py` | `src/mini_agent/config/settings.py` | 逻辑不变，仅移动 |
| `prompts.py` | `src/mini_agent/prompts/system.md` + `loader.py` | 字符串变成资源文件 |
| `core/agent.py` | `src/mini_agent/core/agent.py` | 仅改 import |
| `core/types.py` | `src/mini_agent/core/types.py` | 仅移动 |
| `llm/client.py` | `src/mini_agent/llm/client.py` | 仅改 import |
| `context/conversation.py` | `src/mini_agent/context/conversation.py` | 仅改 import |
| `tools/registry.py` 等 5 个文件 | `src/mini_agent/tools/` 同名 | 仅改 import |
| `bridge/mcp_manager.py` | `src/mini_agent/tools/mcp.py` | 构造参数改为 `on_status` 回调，去掉协议 dict |
| `bridge/main.py` | `apps/bridge/main.py` | 改 import 与接线 |
| `bridge/protocol.py` | `apps/bridge/protocol.py` | 原样 |
| `bridge/sessions.py` | `apps/bridge/sessions.py` | 原样 |
| `bridge/diffing.py` | `apps/bridge/diffing.py` | 原样 |
| `bridge/service.py` | `apps/bridge/server.py` + `turn.py` + `approvals.py` | 拆分，见第 6 节 |
| `bridge/tests/test_mcp_manager.py` | `tests/tools/test_mcp.py` | 改 import 与构造参数 |
| `bridge/tests/test_mcp_tools.py` | `tests/tools/test_mcp_tools.py` | 仅移动 |
| `bridge/tests/` 其余 | `tests/apps/bridge/` | 仅移动与改 import |
| `tests/test_agent_*.py` | `tests/core/` | 仅移动与改 import |
| `tests/test_client_mapping.py`、`test_streaming.py` | `tests/llm/` | 仅移动与改 import |
| `tests/test_conversation.py` | `tests/context/` | 仅移动与改 import |
| `tests/test_tools.py` | `tests/tools/` | 仅移动与改 import |
| `tests/test_config.py` | `tests/config/` | 仅移动与改 import |
| `tests/test_runtime_builder.py` | `tests/scripts/` | 仅移动与改 import |
| `pytest.ini` | 删除 | 配置移入 `pyproject.toml` |

## 6. bridge 拆分设计

`bridge/service.py` 的职责按“一个文件只回答一个问题”拆成三块，会话存储和 diff 工具保持独立。

### `server.py` — 对外协议与生命周期

- 保留 `BridgeService` 的请求分发：`session.create/list/load/delete`、`settings.update`、`mcp.reload`。
- 持有 `SessionStore`、`LLMClient`、`McpManager`、`ApprovalGate`。
- 负责“同一时刻只允许一轮对话”：`_active` 事件、`_active_session`、`_thread` 保留在这里。
- **一轮对话的收尾也在这里**：线程 target 由 server 包装成 `wrapper()`，在 `finally` 中复位 `_active`、`_active_session`、`_thread`，并执行延后的 MCP reload。`turn.py` 不触碰这些状态。
- `approval.response` 转发给 `ApprovalGate.respond(request_id, decision)`。
- 不在本文件里构造 `Agent`、不装配工具、不处理 diff。

### `turn.py` — 一轮对话的完整执行

- 从原 `_run_turn` 抽取，职责只有一个：给定 `session_id + 用户文本 + cancel_event`，把这一轮跑完。
- 装配 `ToolRegistry`：`create_builtin_registry()` + `create_workspace_tools(workspace)` + `create_shell_tools(workspace)` + MCP 工具。
- 构造 `Agent`，接好 `on_delta`、`on_tool_start`、`on_tool_result`、`approval`、`should_cancel` 回调。
- 只持久化本轮新增的消息（沿用现有的 `history` 长度切片逻辑）。
- 发出 `assistant.done`、`turn.done`；异常路径发出 `error` + `turn.done`。
- 只负责“跑完并上报”，返回结果或抛异常；不复位 server 状态，也不决定何时 reload MCP。

### `approvals.py` — 审批策略

- `ApprovalGate(emit, session_workspace)`：`session_workspace(session_id) -> str` 由 server 提供，用于生成写文件 diff。
- 保留现有语义：`AUTO_APPROVED`、按会话记住的 `allow_session`、按命令记住的放行、`allow_once`、`deny`、取消时返回 `False`。
- `request(session_id, call, cancel_event) -> bool`：阻塞等待桌面端响应。
- `respond(request_id, decision)`：唤醒等待中的请求；无效 decision 的报错行为与现在一致。
- 审批载荷（`approval.request` 的 `preview` 与 `diff`）在本文件生成，diff 的具体计算调用 `diffing.py`。

### 边界说明

- `server.py` 不知道工具如何执行；`turn.py` 不知道请求如何解码；`approvals.py` 不知道 Agent 循环。三者通过构造函数注入协作。
- `sessions.py`、`protocol.py`、`diffing.py` 原样保留。

## 7. MCP 下沉到工具层

`McpManager` 迁到 `src/mini_agent/tools/mcp.py`，并把“协议”从其中拿掉：

- 构造参数从 `emit: Callable[[dict], None]` 改为 `on_status: Callable[[list[dict]], None]`。
- `_emit_status()` 改为 `self._on_status(self.status())`。
- 协议形状 `{"type": "mcp.servers", "servers": [...]}` 只在 `apps/bridge/main.py` 接线处产生：

```python
mcp_manager = McpManager(
    on_status=lambda servers: emit({"type": "mcp.servers", "servers": servers})
)
```

- `BridgeServer` 的 `mcp_manager` 参数改为**必填**，删除现在 `mcp_manager or McpManager(self.emit)` 的兜底（见 `bridge/service.py:68`）。否则 server 内部会退化成用 `emit` 直接发裸 list，破坏 wire 协议。`test_service`、`test_approval` 等不传 manager 的用例统一改为传入一个测试用 `McpManager` 或空的 no-op 实现。

- 对外行为保持：`reload`、`tools`、`call`、`status`、`wait_ready`、`stop` 的语义不变；状态字符串（`connecting` / `ready` / `error` / `disabled`）不变。

## 8. 提示词资源化

- 新增 `src/mini_agent/prompts/loader.py`：

```python
from importlib.resources import files

def load_prompt(name: str) -> str:
    return files("mini_agent.prompts").joinpath(f"{name}.md").read_text(encoding="utf-8")
```

- `system.md` 内容等于现 `prompts.SYSTEM_PROMPT` 的拼接结果，改为普通 Markdown 段落。
- `apps/cli.py` 与 `apps/bridge/main.py` 的默认系统提示词改为 `load_prompt("system")`；环境变量 `AGENT_SYSTEM_PROMPT` 覆盖逻辑保留。
- 打包时 `prompts/*.md` 必须被复制；`pyproject.toml` 需声明 package data，`runtime_builder` 复制 `src/` 时自然带上。

## 9. 包、依赖与测试配置

新增 `pyproject.toml`：

- 构建后端：setuptools。
- `[project] name = "mini-agent"`，`requires-python = ">=3.11"`。
- 依赖不另写一遍，动态读取 `requirements.txt`（`[tool.setuptools.dynamic] dependencies = {file = ["requirements.txt"]}`），保持运行时依赖只有一个来源。
- `[tool.setuptools] package-dir = {"" = "src"}`，`packages.find` 只在 `src` 下查找。
- `[tool.setuptools.package-data] "mini_agent.prompts" = ["*.md"]`。
- `[tool.pytest.ini_options] testpaths = ["tests"]`，`pythonpath = ["src", "."]`。

`pytest.ini` 删除。`requirements.txt` 内容不变。

开发环境约定：在仓库根执行 `pip install -e .` 后，`python -m apps.cli` 与 `python -m apps.bridge.main` 可直接运行。未安装时可用 `PYTHONPATH=src` 兜底，README 写明这一点。

## 10. 启动与打包路径

三项必须同步修改，否则打包态启动失败：

1. **桌面端开发启动**（`desktop/src/main/launch.ts`）：`args` 从 `["-m", "bridge.main"]` 改为 `["-m", "apps.bridge.main"]`，`cwd` 仍是仓库根。
2. **桌面端打包启动**：引导脚本同时加入应用根与 `src`：

```python
import sys, runpy, os
app = <appDir>
sys.path.insert(0, app)
sys.path.insert(0, os.path.join(app, "src"))
runpy.run_module("apps.bridge.main", run_name="__main__")
```

3. **`scripts/runtime_builder.py`**：
   - `SOURCE_ENTRIES` 改为 `["src", "apps", "examples"]`。
   - `_smoke_test` 的 bootstrap 与第 2 条保持一致。
   - `IGNORE` 继续排除 `tests` 目录与 `__pycache__`。

对应更新 `desktop/src/main/__tests__/launch.test.ts` 的断言。

## 11. 非目标

本次明确不做：

- 不改任何用户可见行为、wire 协议字段、事件名或消息格式。
- 不重新设计配置（不引入分层覆盖、pydantic、配置文件），`Settings` 仅移动。
- 不迁移运行时数据位置（`sessions.db` 的默认路径保持不变）。
- 不新增观测层、tracing、token 统计。
- 不新增 evals。
- 不自动生成工具 schema，`Tool(parameters=...)` 的写法保留。
- 不新增 memory / 长期记忆层。
- 不改桌面端源码结构（`desktop/` 只改 `launch.ts` 与它的测试）。

## 12. 约束与风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| 开发机未执行 `pip install -e .` | `apps` 启动时报 `ModuleNotFoundError: mini_agent` | README 明确作为第一步；报错信息中提示安装命令 |
| 打包态 `._pth` 隔离模式 | `-m` 找不到包，启动失败 | 引导脚本显式加入 `app` 与 `app/src`；`runtime_builder` 冒烟测试覆盖 |
| import 改漏 | 测试或运行期报错 | 用 `git mv` 保留历史，全局搜索旧顶层导入 `from core` / `from tools` / `from bridge` / `from config` / `from prompts` 清零 |
| 测试模块重名 | pytest 收集冲突 | 保持文件名唯一；若出现重名，加目录级 `__init__.py` 或改名 |
| 出现反向依赖 | 内核被外壳污染 | 评审时执行 `grep -r "from apps\|import apps" src/mini_agent`，必须为空 |

## 13. 完成标准

按顺序全部满足：

1. `pip install -e .` 成功。
2. `python -m pytest -q` 全部通过（现有 119 个测试，数量不减少）。
3. `cd desktop && npm test` 全部通过（含更新后的 `launch.test.ts`，现有 57 个）。
4. `python scripts/build_runtime.py` 冒烟通过（内置解释器能运行 `apps.bridge.main` 并输出 `{"type":"ready"}`）。
5. `python -m apps.cli` 能启动并完成一轮真实对话（需要 key；至少验证启动与提示词加载）。
6. `cd desktop && npm run dev` 能拉起 bridge 并完成一轮对话。
7. 目录检查：仓库根不再存在 `core/`、`llm/`、`tools/`、`context/`、`config.py`、`prompts.py`、`bridge/`。
8. 依赖方向检查：`src/mini_agent` 内不存在对 `apps` 的 import。
9. README 的目录结构、运行方式、打包说明与新结构一致。

## 14. 留给构建者的决定

- 用 `git mv` 逐个移动文件以保留历史；拆分的三个新文件用普通新增。
- **测试体允许随结构修改**：路径计算、模块名、子进程命令与断言（如 `bridge/tests/test_main.py`、`tests/test_runtime_builder.py`）按新结构更新，保持测试数量不减少即可。
- **子进程测试不依赖 editable install**：在子进程 env 中显式注入 `PYTHONPATH=<仓库根>;<仓库根>/src`（pytest 的 `pythonpath` 不会传递给子进程），保证全新环境可直接跑通。
- `pyproject.toml` 的具体字段写法，按第 9 节约束自行确定。
- `apps/bridge/tests/` 是否进一步并入 `tests/apps/bridge/`：本设计选择并入，便于“测试镜像源码”这一规则完整成立。
- README 的措辞与示例命令。
- 迁移顺序：先建包根与 `pyproject`、再移内核、再移外壳、最后改启动与打包；每步后跑一次测试，保证任一中间状态可回退。

## 15. 已考虑但未选用的方案

- **方案一：最小移动**。只加 `src/` 包根，`bridge/service.py` 原样保留。改动小，但内核与外壳的边界仍然模糊，学习价值最低。未选。
- **方案三：生产式拆分**。在方案二基础上再拆 `transport/`、`runner/`、`policy/`、`storage/`，并加观测与 evals。对“学原理”而言间接层过多，阅读一条调用链要跨更多目录。未选。
