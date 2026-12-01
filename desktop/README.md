# Desktop Agent（Phase 1）

Electron + React 桌面端工作助手。界面风格参照 DeepSeek，后端是仓库根目录的 Python agent 核心（通过 stdio JSONL 通信）。本阶段实现：流式聊天、会话持久化、设置管理；工具、审批与 MCP 在后续阶段加入。

## 运行

```bash
cd desktop
npm install
npm run dev
```

启动后自动拉起 Python 进程（`python -m bridge.main`）。首次打开会提示填写 API Key。

### Python 解释器

默认使用 PATH 上的 `python`。如果要用虚拟环境或其他解释器：

```bash
AGENT_PYTHON=D:/path/to/python.exe npm run dev
```

## 设置

保存在 Electron 的 `userData/settings.json`，API Key 用系统 `safeStorage` 加密。

| 项 | 默认值 | 说明 |
|---|---|---|
| API Key | （空） | DeepSeek 平台 key |
| 接口地址 | `https://api.deepseek.com/v1` | OpenAI 兼容接口 |
| 模型 | `deepseek-chat` | 模型名 |

修改 API Key 或接口地址会重启 Python 子进程；仅修改模型会热更新。

## 工作区工具与审批（Phase 2）

新建对话时选择工作区目录（默认为上次使用的目录）。所有文件与命令操作都被限制在该目录内。

| 工具 | 说明 | 审批 |
|---|---|---|
| `list_dir` | 列出目录内容 | 自动允许 |
| `read_file` | 读取文本文件 | 自动允许 |
| `write_file` | 创建/覆盖文件 | 每次询问 |
| `edit_file` | 精确替换文件中的唯一文本 | 每次询问 |
| `run_command` | 在工作区执行命令 | 每次询问 |

- 审批弹窗提供「允许一次 / 本会话允许 / 拒绝」；Esc 等同拒绝
- 「本会话允许」仅本次运行有效：写/编辑按工具，命令按完整命令字符串
- 限制：读取 100 KB、目录 500 条、写入 2 MB、命令输出 64 KB、命令超时 120 秒
- 路径逃逸（`../`、符号链接）会被拒绝
- 工具调用过程以卡片展示：运行中 / 等待审批 / 成功 / 失败 / 已拒绝 / 已取消

## MCP 服务器（Phase 3）

在设置弹窗的「MCP 服务器」区块添加本地 stdio 服务器：

- 填写名称、命令、参数（每行一个）、环境变量（每行 `KEY=VALUE`）
- 保存后自动连接并发现工具，工具以 `server__tool` 命名
- 状态：「连接中 / 运行中 / 启动失败 / 已停用」，可启用停用、编辑、删除、手动「刷新工具」
- MCP 工具调用默认需要审批（与写文件/命令一致，支持「本会话允许」）
- 子进程不继承敏感环境变量（名称含 `KEY/TOKEN/SECRET/PASSWORD` 等及 `DEEPSEEK_*`）
- 环境变量以明文保存在 `settings.json`，请勿放置长期密钥

示例：命令 `python`，参数 `examples/mcp_demo_server.py`（仓库自带，提供 `echo`、`add` 两个工具）。

## 主题与审批 diff（Phase 4A）

- 设置里可切换「亮色 / 深色 / 跟随系统」，重启后保留
- 写文件 / 编辑文件的审批弹窗展示统一 diff（`+` 绿、`-` 红）；无法生成 diff 时回退为文本预览
- 点击审批后工具卡片立即回到「运行中」
- 取消目录选择时输入框内容保留；设置保存失败在弹窗内提示并保持打开
- 非法审批响应会提示「无效的审批响应」并重新弹出审批

## 测试

```bash
npm test        # Vitest（组件 + store + 协议解析）
npm run build   # 类型检查 + 构建
```

Python 侧测试在仓库根目录运行：

```bash
python -m pytest -q
```

## 目录

| 目录 | 作用 |
|---|---|
| `src/main` | Electron 主进程：窗口、Python 桥接、设置 |
| `src/preload` | `window.api` |
| `src/shared` | 前后端共享类型与行缓冲 |
| `src/renderer` | React 界面（侧边栏、消息流、输入框、设置弹窗） |

## 与 Python 核心的通信

主进程 spawn `python -m bridge.main`，双方以一行一条 JSON 通信；Python 的 stdout 只输出协议消息，日志走 stderr。协议定义见 `src/shared/protocol.ts`。
