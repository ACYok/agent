# 桌面端工作助手设计（Electron + Python 核心）

日期：2026-11-27
状态：待确认

## 1. 背景与目的

用户已有一个 Python mini agent（手写循环、工具注册表、对话上下文、DeepSeek 客户端），希望做成**桌面端对话式工作助手**：能操作工作区文件与命令、能接入 MCP 工具，界面风格参照 DeepSeek，形态接近 Claude Code desktop / Codex。前端技术栈指定 Electron-Vite。

已选定**方案二**：Python 核心继续作为 agent 大脑，Electron 只做壳与界面，不在 TypeScript 中重写核心。

## 2. 目标

- 桌面应用可运行（dev 模式），对话**流式**输出
- 会话持久化，侧边栏可查看/切换历史
- 工作区工具：列目录、读文件、写文件、执行 shell 命令
- 工具审批：危险操作弹窗确认，可拒绝，模型能收到拒绝结果
- MCP 接入：设置页配置本地 stdio MCP server，自动发现工具并供模型调用
- 界面接近 DeepSeek：侧边栏、欢迎页、消息气泡、Markdown/代码块、工具卡片
- 复用现有 Python 核心与测试，不重写语言

**反目标**：做成只能聊天、不能真正操作文件/命令的“套壳”；界面风格与 DeepSeek 明显不符；为了炫技引入多 agent/RAG 而拖慢第一版。

## 3. 非目标（v1）

- 打包安装包（PyInstaller + electron-builder）留到 Phase 4
- 多 agent、RAG/代码库索引、图片/语音输入、云同步、团队协作
- 远程 MCP（HTTP/SSE）；v1 仅本地 stdio
- 自动更新、多平台签名公证
- 完整 diff 视图（v1 用文本/终端卡片展示改动）

## 4. 约束

- Electron-Vite + React + TypeScript；Tailwind CSS；Zustand；react-markdown + remark-gfm + rehype-highlight
- Python 3.10+；保留现有**同步**核心；新增依赖 `mcp`
- 通信：Electron 主进程 ↔ Python 子进程，**stdio JSON Lines**（不占端口）
- 会话存储：Python 侧 SQLite（stdlib `sqlite3`），数据库位于 Electron `app.getPath('userData')`
- 模型：DeepSeek（OpenAI 兼容），复用现有客户端；新增流式方法
- 先在 Windows 开发机跑通，代码保持跨平台

## 5. 方案选择

- 方案一（Electron 全 TS）：单语言、打包简单，但需重写核心 —— 未采用
- **方案二（采用）：Python 核心 + Electron 壳** —— 复用现有核心与测试，代价是双语言与打包较重
- 方案三（本地服务 + 壳）：流式与 Web 化容易，但多端口/安全成本 —— 未采用
- **传输选型（作者裁决）**：stdio JSONL，优于本地 WebSocket —— 无端口冲突，进程生命周期由主进程掌控，边界更清晰
- **工程位置（作者裁决）**：在现有仓库内新增 `desktop/`（Electron）与 `bridge/`（Python 入口），避免复制核心产生两份代码

## 6. 架构

### 6.1 进程与通信

```
Renderer (React) ──preload API──▶ Electron main ──stdin/stdout JSONL──▶ Python bridge
        ▲                                   │                              │
        └────────── IPC 事件 ◀──────────────┘                              ▼
                                                              Agent 循环 / 工具 / MCP / SQLite
```

- Electron main 负责 spawn Python 子进程，renderer 不直接碰进程
- Python 的 **stdout 只输出 JSONL 协议消息**，日志一律走 stderr
- preload 通过 `contextBridge` 暴露类型安全的 `window.api`

### 6.2 消息协议（v1）

Electron → Python（请求）：`turn.start`、`turn.cancel`、`approval.response`、`session.list`、`session.load`、`session.delete`、`settings.update`、`mcp.reload`

Python → Electron（事件）：`ready`、`assistant.delta`、`assistant.done`、`tool.started`、`tool.result`、`approval.request`、`turn.done`、`error`、`session.list.result`、`session.load.result`、`mcp.servers`、`mcp.error`

所有请求带 `id` 用于关联响应；流式增量以事件推送。

### 6.3 Python 侧改造（保留同步模型）

- **流式**：`llm/client.py` 增加 `complete_stream()`（openai `stream=True`），产出文本增量与最终 tool_calls
- **循环**：`Agent` 增加可选的流式回调与审批回调，主体逻辑不变
- **工作区工具**（新增 `tools/workspace.py`）：`list_dir`、`read_file`、`write_file`；路径解析后必须落在工作区内
- **命令工具**（新增 `tools/shell.py`）：`run_command(command: str)` 接收**一条命令字符串**，交给系统 shell 执行（Windows 用 `cmd.exe /c`，POSIX 用 `/bin/sh -c`）；cwd 为会话工作区；捕获 stdout/stderr，返回退出码与输出；默认超时 120 秒
- **取消语义**：流式生成中立即中断；步与步之间生效；已在执行的命令**不强制终止**（靠超时兜底）；待审批状态下的取消视为「拒绝」并结束本轮；已生成的部分回复保存入库并标记 `interrupted`
- **上下文保护**：v1 做简单截断——超出预算时保留系统提示 + 最近的消息，丢弃较早历史；不做摘要，UI 对用户提示"较早的对话已省略"
- **审批**：`approval_handler(tool_name, arguments) -> "allow_once" | "allow_session" | "deny"`；bridge 阻塞等待 UI 回执
- **会话**：`bridge/sessions.py` 用 SQLite 存 session/message（含 tool_calls JSON）
- **MCP**：`bridge/mcp_manager.py` 用官方 `mcp` SDK；因 SDK 为异步，采用**专用 asyncio 事件循环线程**跑会话，工具调用经 `run_coroutine_threadsafe` 桥接；工具注册进现有 `ToolRegistry`，命名为 `server__tool`
- **并发模型**：bridge 主线程读 stdin；agent 在 worker 线程运行；stdout 写入加锁。该模型作为教学重点写入注释
- **审批策略**：读取类（列目录/读文件）自动允许且限制在工作区内；写入、命令、MCP 工具默认询问；"本会话允许"仅记在内存

### 6.4 Electron 侧

- **main**：窗口管理、spawn/重启 Python、IPC 转发、文件夹选择对话框、退出时清理子进程
- **设置归属（唯一事实来源 = Electron）**：API key 用 `safeStorage` 加密存储；base_url / model / mcp_servers 存在 userData 下的设置文件。启动时 key 经环境变量、其余配置经首条 `settings.update` 传给 Python；修改 key 需重启 Python 子进程，修改 MCP 配置触发 `mcp.reload`；Python 侧不持久化任何设置
- **preload**：`window.api`（类型定义共享）
- **renderer（DeepSeek 风格）**：
  - 左侧边栏：新对话、按日期分组的历史会话、设置入口、当前工作区
  - 主区：欢迎页 + 建议问题；消息流（用户右侧气泡、助手左侧 Markdown、代码块带复制）；流式光标
  - 工具卡片：工具名、参数摘要、状态（运行中/等待审批/成功/失败）、可展开输出；命令输出用等宽字体
  - 审批弹窗：展示工具、参数、工作目录/风险提示，按钮「允许一次 / 本会话允许 / 拒绝」
  - 输入区：多行输入、发送/停止按钮、工作区指示、模型名显示
  - 设置弹窗：API key、base_url、model、MCP servers 列表（增删改：命令/参数/环境变量）
- **样式**：主色 `#4D6BFE`，浅色主题为默认；深色模式 Phase 4

### 6.5 数据模型

- `Session(id, title, workspace, created_at, updated_at)` —— **workspace 在创建会话时确定，整个会话固定**；换工作区 = 新建会话；工具与命令的根目录都取自会话的 workspace
- `Message(id, session_id, role, content, tool_calls JSON, tool_call_id, created_at)`
- `Settings` 仅存在于 Electron 侧（API key 加密 + userData 设置文件），**不写入 Python 数据库**

### 6.6 MCP

- 配置格式：`{"name": {"command": "...", "args": [...], "env": {...}}}`
- 启动与 reload 时：spawn → initialize → `tools/list` → 注册进 ToolRegistry
- 工具调用：`tools/call`，结果转文本回填
- 单个 server 失败：UI 提示，不影响其他 server 与会话

### 6.7 审批与安全

- 路径安全：`realpath` 前缀校验，拒绝 `../` 与符号链接逃逸
- 命令执行：展示完整命令与工作目录后再询问
- MCP 工具：展示服务器名、工具名、参数
- API key 不落盘明文；不写入会话数据库
- 工具输出只作为内容展示，不作为指令执行

## 7. 分期（每期结束可独立验收）

- **Phase 1：骨架打通** — Electron 壳 + Python bridge + 流式聊天 + 会话列表与持久化（不含工具）
- **Phase 2：工作区工具** — 文件读取/写入/列举 + shell + 审批弹窗 + 工作区选择 + 工具卡片
- **Phase 3：MCP** — 设置页 + stdio 客户端 + 工具发现 + 命名空间 + 审批
- **Phase 4：打磨** — 深色模式、diff 视图、取消/错误态完善、PyInstaller + electron-builder 打包

## 8. 验收标准（全部满足）

1. `npm run dev` 自动拉起 Python，聊天流式输出
2. 重启应用后历史会话仍在
3. 读文件自动允许，工具卡片显示内容
4. 写文件弹审批；允许则落盘，拒绝则模型收到拒绝并解释
5. 执行命令弹审批，输出可见
6. 设置页添加 stdio MCP server 后，其工具可被模型调用
7. 停止按钮能中断生成
8. 界面具备 DeepSeek 风格（侧边栏、欢迎页、气泡、Markdown 代码块）

## 9. 留给 builder 的自由

- 具体组件拆分、CSS 细节、协议字段命名、错误文案
- MCP 异步桥接的具体实现细节（专用事件循环线程的封装方式）
- 测试组织（pytest 覆盖 Python 侧；Vitest + Testing Library 覆盖审批弹窗与流式状态）
