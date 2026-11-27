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
