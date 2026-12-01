# 桌面端工作助手 Phase 3 设计（MCP 接入）

日期：2026-12-01
状态：待确认

## 1. 背景与目的

Phase 2 让 agent 能在工作区内读写文件、执行命令。Phase 3 的目标是接入 **MCP（Model Context Protocol）**：用户可以配置本地 stdio MCP server，agent 自动发现并调用它们提供的工具，从而在不改代码的情况下扩展能力。

## 2. 目标

- 设置页管理 MCP 服务器（新增/编辑/删除/启用停用）
- 启动与保存配置后自动连接启用的服务器、发现工具
- MCP 工具以 `server__tool` 命名注册，供模型调用
- MCP 工具调用沿用现有审批流程（默认询问、支持「本会话允许」）
- 每个服务器显示状态（运行中/启动失败）与工具数量；支持「刷新工具」
- 单个服务器失败不影响其他服务器、会话或内置工具
- 附带一个极简示例 MCP server，验收不依赖网络

**反目标**：让模型绕过审批直接调用 MCP 工具；一个坏 server 拖垮整个应用；把 MCP 做成不可配置的黑盒。

## 3. 非目标（Phase 3）

- 远程 MCP（HTTP/SSE）、OAuth、MCP 资源（resources）与提示（prompts）
- 监听 `tools/list_changed` 通知（用「刷新工具」代替）
- 服务器崩溃自动重启（手动刷新；v1 不做守护）
- 每个工具的单独启用/禁用
- MCP 服务器市场、模板下载

## 4. 已确定的决策

- **管理界面深度：B 级**——列表 + 状态 + 启用开关 + 手动刷新；不做日志查看/测试连接/工具浏览
- **服务器配置存在 Electron 设置中**，格式：
  ```json
  {
    "mcpServers": {
      "demo": { "command": "python", "args": ["examples/mcp_demo_server.py"], "env": {}, "enabled": true }
    }
  }
  ```
- **示例 server**：`examples/mcp_demo_server.py`（基于官方 SDK，提供 `echo`、`add` 两个工具）
- **启动握手**：Electron 收到 `ready` 后发送的首条 `settings.update` 包含 `model`、`max_steps` 与 **`mcp_servers` 全量配置**；Bridge 据此自动连接
- **子进程工作目录**：MCP 子进程沿用 Bridge 进程的 cwd（仓库根），不受会话工作区影响；示例的相对路径因此可用
- **启动方式**：所有启用的服务器**并行**启动，`ready` 事件先于 MCP 连接完成发出；每个服务器就绪/失败时单独推送状态
- **重载时机**：仅当 `mcp_servers` 配置发生变化时才重载 MCP；若当前有对话在进行，重载**推迟到该轮结束**后执行
- **环境变量过滤**：MCP 子进程环境 = 系统环境去掉敏感变量（名称匹配 `KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL`，以及 `DEEPSEEK_*`），再叠加用户配置的 env
- **依赖**：`requirements.txt` 新增官方 `mcp` 包；示例与测试用当前解释器（测试用 `sys.executable`，README 示意用 `python`）
- 仅支持 stdio；MCP 工具默认需要审批
- `env` 中的值以明文存在 settings.json（README 注明不要放长期密钥）
- MCP 结果按文本拼接；非文本内容用占位符表示

## 5. 架构

```
Electron 设置页 ──settings.update{mcp_servers}──▶ Bridge
                                                  │
                                          McpManager（每个 server 一个线程 + asyncio 循环）
                                                  │  stdio
                                          MCP server 子进程
                                                  │
ToolRegistry ← mcp 工具（server__tool） ← tools/list
```

- **每个 MCP server 一个独立线程**，线程内跑 asyncio 事件循环并持有 `ClientSession`；同步侧通过 `run_coroutine_threadsafe` 调用，超时用 `future.result(timeout)`
- 服务器生命周期：`start/reload` 时**并行**启动所有 `enabled` 的服务器；`stop` 时结束会话与线程
- 单个服务器启动失败（命令不存在、超时、协议错误）→ 状态 `error`，记录错误信息；其他服务器照常
- 状态推送：每个服务器独立就绪/失败后立即推送 `mcp.servers`（含全部服务器的当前状态）
- 若重载请求到达时正在执行一轮对话，延迟到该轮结束后执行；期间 UI 上的刷新按钮可显示“等待当前对话结束”
- 工具注册：每轮对话构建 registry 时，把当前可用的 MCP 工具与内置/工作区工具一起注册
- 调用失败（会话已死/超时）→ 返回错误字符串给模型，并把该服务器标记为 `error`，提示用户刷新

## 6. 命名与协议映射

- 命名空间：`{server}__{tool}`；server/tool 中非 `[A-Za-z0-9_-]` 字符替换为 `_`；总长截断到 64；重名时追加 `_2`、`_3`（确定性）
- 维护 `namespaced -> (server, tool)` 映射，调用时还原真实工具名
- 参数 schema：直接使用 MCP `inputSchema`；缺失或非 object 时用 `{"type": "object", "properties": {}}`
- 结果：`content` 中所有 `type == "text"` 的文本按换行拼接；其他类型输出 `[image]`/`[resource]` 占位；总长超过 64 KB 截断并标注
- 超时：连接/初始化 15 秒；单次 `tools/call` 60 秒

## 7. 审批

- MCP 工具默认**询问**（与写文件/命令一致），审批弹窗展示服务器名、工具名与参数
- 「本会话允许」按 **会话 + 完整工具名** 记忆（复用现有会话级允许集合）
- 拒绝时返回 `用户拒绝了此操作`，模型可换方案
- 审批等待中取消沿用现有语义：视为拒绝并结束本轮

## 8. 协议扩展

Electron → Python：

- `settings.update` 增加字段 `mcp_servers`（对象，结构见 §4）；首条 `settings.update` 即携带全量配置用于启动；仅当该字段变化时重载（进行中的对话结束后执行）
- `mcp.reload`：使用当前配置重新连接所有服务器（刷新按钮；同样在有对话进行时延后）

Python → Electron：

- `mcp.servers`：`{servers: [{name, status, tools, error?}]}`，`status ∈ "ready" | "error" | "disabled"`，`tools` 为工具数量；启动、重载、失败时推送

其余事件（tool.started/tool.result/approval.*）不变，MCP 调用复用。

## 9. 界面

- **设置弹窗新增「MCP 服务器」区块**：
  - 列表行：名称、命令摘要、状态徽标（运行中/启动失败/已停用）、工具数、启用开关、编辑、删除
  - 「添加服务器」打开内联表单：名称、命令、参数（每行一个）、环境变量（`KEY=VALUE` 每行一个）
  - 「刷新工具」按钮 → 发送 `mcp.reload`
  - 保存后写回设置并触发重载
- **聊天区**：MCP 工具调用卡片沿用现有工具卡片；参数摘要显示工具名与主要参数
- **状态来源**：`mcp.servers` 事件存入渲染进程状态；重启后由启动连接重新推送

## 10. 安全与限制

- 服务器命令由用户显式配置；设置页展示完整命令，审批弹窗展示工具与参数
- MCP 返回值只作为内容回填，不执行
- 环境变量明文存储的提示写入 README
- 单个服务器输出/超时受 §6 限制
- 不继承敏感环境变量：构造 MCP 子进程环境时，剔除名称匹配 `KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL`（不区分大小写）的系统变量及 `DEEPSEEK_*`，再叠加用户为该服务器配置的 env

## 11. 示例 server

`examples/mcp_demo_server.py`：

- 使用官方 SDK（`mcp.server.fastmcp.FastMCP`），依赖加入 `requirements.txt`
- 工具：`echo(text: str) -> str`、`add(a: int, b: int) -> int`
- 运行方式：`python examples/mcp_demo_server.py`（stdio）；测试用 `sys.executable` 启动，避免依赖 PATH
- README 同时给出现实例子：`npx -y @modelcontextprotocol/server-filesystem <目录>`

## 12. 测试策略

- 纯函数单元测试：命名清洗/去重、schema 映射、结果拼接与截断
- McpManager 集成测试：用 `sys.executable` 启动示例 server（subprocess），断言发现 2 个工具、`echo`/`add` 调用结果正确；错误命令 → 状态 `error` 且不阻塞其他 server
- BridgeService：注入 fake McpManager，断言 MCP 工具进入 registry、默认询问、拒绝/允许一次/本会话允许、结果持久化
- 桌面端：设置合并保留 mcpServers、store 处理 `mcp.servers` 与启用开关动作、SettingsDialog MCP 区块的增删改与刷新（Vitest）
- 手动验收见 §13

## 13. 验收标准

1. 设置页添加示例 server（`python examples/mcp_demo_server.py`）→ 状态「运行中」，工具数 2
2. 让 agent 调用 `echo` → 弹审批（显示服务器与工具名）→ 允许 → 卡片显示结果，模型给出回答
3. 选择「本会话允许」后，同一 MCP 工具再次调用不再询问
4. 拒绝调用 → 模型收到拒绝并可解释
5. 关闭该服务器的启用开关 → 工具消失，模型不再能调用
6. 删除服务器 → 列表消失
7. 添加一个不存在的命令 → 该行显示「启动失败」及错误信息，应用与其它服务器正常
8. 点击「刷新工具」→ 服务器重启并重新发现工具
9. 重启应用 → 配置保留，启用的服务器自动连接
10. 对话结束后重新打开历史会话 → MCP 工具卡片可还原

## 14. 留给 builder 的自由

- 设置弹窗 MCP 区块的具体布局与表单校验细节
- 状态徽标颜色、错误文案措辞
- 假 McpManager 与示例 server 测试的组织方式
