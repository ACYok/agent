# Mini Agent（CLI + 桌面工作助手）

一个从零手写、用于学习 agent 原理的项目，包含两个可运行形态：

- **CLI 版**：Python 命令行 agent，手写 tool-use 循环，带计算器与查时间工具
- **桌面版**：Electron + React 界面（DeepSeek 风格），通过 stdio JSONL 驱动同一套 Python agent 核心；支持工作区文件操作、命令执行与 MCP 工具（危险操作需审批），并提供审批 diff 视图与三档主题

不依赖任何 agent 框架，核心循环、工具协议、消息转换都是手写的。

## 目录结构

```
agent/
├── pyproject.toml                       # 包元数据与 pytest 配置
├── src/mini_agent/                      # 内核：不依赖 UI / 传输 / 存储
│   ├── core/                            #   主循环与数据类型
│   ├── llm/                             #   模型客户端（OpenAI 兼容，流式）
│   ├── tools/                           #   工具注册表、工作区/命令/MCP
│   ├── context/                         #   上下文管理与截断
│   ├── prompts/                         #   系统提示词（Markdown 资源）
│   └── config/                          #   设置加载
├── apps/                                # 外壳：宿主适配
│   ├── cli.py                           #   CLI 入口
│   └── bridge/                          #   stdio JSONL、会话存储、审批、turn 执行
├── scripts/                             # Windows 打包：内置 Python 运行时构建
├── desktop/                             # Electron 桌面应用
│   └── src/
│       ├── main/                        #   主进程：窗口、Python 桥接、设置
│       ├── preload/                     #   window.api
│       ├── shared/                      #   共享类型、行缓冲、启动事件缓存
│       └── renderer/                    #   React 界面（侧边栏/消息流/输入框/设置）
├── tests/                               # Python 测试（镜像 src 与 apps）
└── docs/                                # 设计与实现计划
```

## 运行方式

### CLI 版

```bash
pip install -e .            # 以可编辑方式安装 mini_agent 包
cp .env.example .env        # 填入 DEEPSEEK_API_KEY
python -m apps.cli
```

不想安装时可用 `PYTHONPATH=src python -m apps.cli` 兜底；桌面版仍建议安装。

### 桌面版

开发机需先在仓库根执行 `pip install -e .`，bridge 以 `python -m apps.bridge.main` 启动，需要能导入 `mini_agent`。

```bash
cd desktop
npm install
npm run dev
```

启动后自动拉起 `python -m apps.bridge.main`。首次打开会提示填写 API Key；之后可在「设置」里修改。

- API Key：用系统 `safeStorage` 加密，存在 Electron `userData/settings.json`
- 会话历史：SQLite，存在 `userData/sessions.db`
- Python 解释器：默认 PATH 上的 `python`，可用 `AGENT_PYTHON` 指定
- 工作区：新建对话时选择目录（默认上次目录）；所有文件与命令操作限制在该目录内
- MCP：设置页添加本地 stdio 服务器（命令/参数/环境变量），自动发现工具；工具调用默认需审批
- 主题：亮色 / 深色 / 跟随系统，在设置中切换并持久化
- 审批 diff：写文件、编辑文件时在审批弹窗中展示改动（`+/-` 着色）

### 打包 Windows 安装包

构建机需要 Node.js、npm 与 Python 3.x（仅构建时需要，装好后的用户不需要 Python）：

```bash
cd desktop
npm run dist:win
```

产物为 `desktop/dist/MiniAgentSetup-1.0.0.exe`。安装包内置 Python 3.12.8 运行时与依赖（`resources/python`），桥进程与 MCP 服务器（命令写 `python`）都使用它；Python 源码位于 `resources/app`（包含 `src/` 内核与 `apps/` 外壳）。

- 安装包未签名，首次运行会有 SmartScreen 提示：点「更多信息 → 仍要运行」
- 安装目录可自选，默认创建桌面快捷方式
- 卸载不会删除用户数据（`%APPDATA%\desktop` 下的会话与设置）
- 构建脚本把运行时缓存在 `scripts/cache/`、产出在 `scripts/runtime/`，重复构建会复用缓存

### MCP 示例

仓库自带一个极简 MCP server：

```bash
python examples/mcp_demo_server.py
```

在桌面版「设置 → MCP 服务器」添加：名称 `demo`、命令 `python`、参数 `examples/mcp_demo_server.py`。保存后状态变为「运行中」，工具数为 2（`echo`、`add`）。

## 当前进度

| 阶段 | 内容 | 状态 |
|---|---|---|
| Phase 0 | Python CLI agent：循环、工具、上下文、流式 | ✅ 完成 |
| Phase 1 | 桌面端骨架：Electron 壳、Python 桥接、流式聊天、会话持久化、设置 | ✅ 完成 |
| Phase 2 | 工作区工具（读/写/编辑文件、执行命令）、审批弹窗、工具卡片、工作区选择 | ✅ 完成 |
| Phase 3 | MCP 接入（stdio server 配置、工具发现、审批） | ✅ 完成 |
| Phase 4A | diff 视图、深色模式、交互修复 | ✅ 完成 |
| Phase 4B | 打包 Windows 安装包（内置 Python 运行时 + electron-builder） | ✅ 完成 |

## 组成部件对照

| 部件 | CLI 版 | 桌面版 |
|---|---|---|
| 模型调用 | `src/mini_agent/llm/client.py` | 同一个客户端，经 `apps/bridge/` 转发 |
| 主循环 | `src/mini_agent/core/agent.py` | 复用，运行在 Python 桥进程里 |
| 工具 | `src/mini_agent/tools/registry.py`、`builtin.py` | 复用（工作区工具 / MCP 工具） |
| 上下文 | `src/mini_agent/context/conversation.py` | 复用 + SQLite 持久化（`apps/bridge/sessions.py`） |
| 配置 | `.env` / `src/mini_agent/config/settings.py` | Electron 设置弹窗 → userData |
| 交互界面 | 命令行 | Electron + React（`desktop/src/renderer`） |
| 进程边界 | 单进程 | Electron 主进程 ↔ Python 子进程（stdio JSONL） |

## 配置项

CLI 版读取环境变量：

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | （必填） | 平台 API key |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 兼容接口地址 |
| `DEEPSEEK_MODEL` | `deepseek-chat` | 模型名 |
| `MAX_STEPS` | `8` | 单轮最多 tool-use 步数 |

桌面版的同名配置由设置界面管理，不需要 `.env`。

## 测试

```bash
# Python（CLI + 桥接层）
python -m pytest -q

# 桌面端
cd desktop
npm test
npm run build
```

Python 测试约 119 个，桌面端 57 个，全部离线运行（用假模型驱动循环），不需要网络或 key。

## 换模型 / 换平台

`src/mini_agent/llm/client.py` 是唯一接触厂商接口的文件。接其他 OpenAI 兼容平台只需改配置；接非兼容协议时，新增一个实现 `LLMClient` 的类即可，其他文件不动。

## 设计文档

- 内核与外壳重构设计：`docs/superpowers/specs/2026-12-03-agent-kernel-shell-design.md`
- 重构实施计划：`docs/superpowers/plans/2026-12-03-agent-kernel-shell.md`
- 桌面端设计：`docs/superpowers/specs/2026-11-27-desktop-agent-design.md`
- Phase 1 实现计划：`docs/superpowers/plans/2026-11-27-desktop-agent-phase1.md`
