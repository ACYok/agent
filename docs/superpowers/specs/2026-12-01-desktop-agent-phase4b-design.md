# 桌面端工作助手 Phase 4B 设计（Windows 打包）

日期：2026-12-01
状态：已实现（2026-12-01）

## 1. 背景与目的

Phase 1–4A 已交付完整的桌面 agent（聊天、工作区工具、审批、MCP、diff、主题）。Phase 4B 的目标是把它变成**一个可安装的 Windows 程序**：用户安装后无需自备 Python 或依赖，直接可用。

## 2. 目标

- 产出 Windows x64 安装包（NSIS）
- 内置 Python 运行时：桥进程与用户配置的 MCP 服务器（命令写 `python`）都使用随包运行时
- 内置示例 MCP server（`examples/mcp_demo_server.py`）随包可用
- 开发态启动方式保持不变
- 安装后开箱即用：设置 → 对话 → 工作区工具 → MCP 均可运行

**反目标**：要求用户安装 Python / 手动 `pip install`；把打包脚本做成一次性的手工步骤；为了打包而改动 agent 业务逻辑。

## 3. 非目标

- macOS / Linux 打包
- 代码签名、公证、自动更新
- 安装包体积极致压缩（可后续裁剪）
- 迁移现有用户数据（userData 路径不变）

## 4. 已确定的决策

- **运行时方案：随包 Python embeddable**（python.org 官方 amd64 便携版），而不是 PyInstaller 产物
  - 原因：PyInstaller 的 `bridge.exe` 不能作为通用 `python.exe` 供 MCP 子进程使用；embeddable 运行时可以同时服务桥与 MCP
  - 版本：Python 3.12.8（可被环境变量 `AGENT_PYTHON_EMBED_URL` 覆盖）
- 安装包：Windows x64、NSIS、**不做签名**（README 注明 SmartScreen 提示）、**不做自动更新**
- 应用名：`Mini Agent`（产品名），appId 沿用 `com.studyspace.agent`
- **3.12 兼容修正**：`bridge/sessions.py` 的方法名 `list` 会遮蔽内建类型，3.12 下类定义时注解求值报错（3.14 惰性注解掩盖了此问题）。为该文件加 `from __future__ import annotations`（不改逻辑）；3.12 与 3.14 下测试均通过
- **解释器日志**：`bridge/main.py` 启动时向 stderr 打印一行 `[bridge] python=<sys.executable>`，用于验收确认使用内置运行时（stdout 协议不变）
- 打包布局以 `resources/` 为根：
  - `resources/python/`：embeddable 运行时 + 依赖（openai、python-dotenv、mcp<2）
  - `resources/app/`：Python 源码（bridge/core/llm/tools/context、config.py、prompts.py、examples/）
- 开发态行为不变（仍用系统 `python -m bridge.main`）
- **构建脚本目录用 `scripts/`**（而非 `packaging/`）：仓库根下的 `packaging` 目录会与 PyPI 的 `packaging` 库同名并遮蔽其导入
- **打包态启动方式**：embeddable 的 `._pth` 会启用隔离模式（忽略 cwd、PYTHONPATH），`-m bridge.main` 找不到随包源码，因此打包态改为 `-c` 引导：向 `sys.path` 插入 `resources/app` 后 `runpy.run_module("bridge.main")`；开发态仍用 `-m`
- **userData 固定为 `%APPDATA%\desktop`**：`productName` 变为 `Mini Agent` 会改变 Electron 默认 userData 目录，显式 `app.setPath` 保持现有设置与会话位置

## 5. 打包后架构

```
安装目录/
└── resources/
    ├── app.asar                 # Electron 代码
    ├── python/python.exe        # 内置运行时（含 site-packages）
    └── app/                     # Python 源码
        ├── bridge/ core/ llm/ tools/ context/
        ├── config.py prompts.py
        └── examples/mcp_demo_server.py
```

启动逻辑（`desktop/src/main/index.ts`）：

- 开发态：`python -m bridge.main`，cwd = 仓库根，`python` 可用 `AGENT_PYTHON` 覆盖
- 打包态：
  - 命令：`<resourcesPath>/python/python.exe`
  - 参数：`-c "<bootstrap>"`，bootstrap 向 `sys.path` 插入 `<resourcesPath>/app` 并 `runpy.run_module("bridge.main", run_name="__main__")`（见 §4 隔离模式说明）
  - cwd：`<resourcesPath>/app`
  - 子进程环境：`PATH` 前置 `<resourcesPath>/python`，使 MCP 配置中的 `python` 解析到内置运行时；其余环境同现状
  - `AGENT_DB_PATH` 仍由主进程传 userData 下的 `sessions.db`

## 6. 构建流水线

新增 `scripts/build_runtime.py`（在仓库根运行）：

1. 下载并缓存 embeddable 运行时 zip（`scripts/cache/`；已存在则跳过，损坏的 zip 会重新下载）
2. 解压到 `scripts/runtime/python/`（目录不完整——缺 `python.exe`、stdlib zip 或 `._pth`——会重新解压）
3. 启用 site-packages：向 `python312._pth` 追加 `Lib\site-packages` 并启用 `import site`
4. 用内置 python 安装 pip（`get-pip.py`，缓存文件经语法校验，损坏则重新下载），再安装 `requirements.txt` 中的运行时依赖（openai、python-dotenv、mcp<2；不含 pytest）
5. 清理并复制 Python 源码到 `scripts/runtime/app/`（排除测试、`__pycache__`）
6. 冒烟：用内置解释器以打包态相同的 `-c` 引导运行 `bridge.main`，断言 `ready` 与 `[bridge] python=` 输出
7. 失败时非零退出并打印原因

electron-builder 配置（`desktop/electron-builder.yml`）：

- `extraResources`：`scripts/runtime/python → python`、`scripts/runtime/app → app`
- `win.target: nsis`；`nsis.oneClick: false`、`allowToChangeInstallationDirectory: true`、`createDesktopShortcut: true`
- `artifactName: MiniAgentSetup-${version}.${ext}`
- 图标沿用 `desktop/build/icon.ico`

新增 npm 脚本：

- `npm run build:runtime` → `python ../scripts/build_runtime.py`
- `npm run dist:win` → `npm run build:runtime && npm run build && electron-builder --win`

## 7. 路径解析与可测试性

把启动参数解析抽成纯函数（`desktop/src/main/launch.ts`）：

```ts
resolveBridgeLaunch({
  isPackaged, resourcesPath, appPath, envPython
}) -> { command, args, cwd, pathPrefix }
```

- 开发态：`command = envPython ?? "python"`，`args = ["-m", "bridge.main"]`，`cwd = appPath/..`，`pathPrefix = ""`
- 打包态：`command = resourcesPath/python/python.exe`，`args = ["-c", "<bootstrap>"]`（bootstrap 见 §5），`cwd = resourcesPath/app`，`pathPrefix = resourcesPath/python`；忽略 `envPython`
- `withPathPrefix(pathPrefix, envPath)` 负责 PATH 前缀拼接（无前缀时原样返回，PATH 缺失时只返回前缀）
- `resolveUserDataPath(appData)` 返回 `appData/desktop`，供主进程固定 userData
- 单元测试覆盖两种分支、PATH 前缀拼接、含空格/中文路径

## 8. 安全与限制

- MCP 子进程仍使用现有的环境变量过滤；新增的 `PATH` 前缀不影响过滤规则
- 源码随包可见（Python 源码非机密；密钥仍在 userData + safeStorage）
- 未签名安装包的 SmartScreen 提示写入 README，不做规避
- 构建脚本需要网络（下载 embeddable zip 与 pip 包）；缓存后离线可重复构建

## 9. 测试策略

- Vitest：`resolveBridgeLaunch` 开发态/打包态/PATH 前缀/路径含空格与中文；`resolveUserDataPath`；`buildBridgeEnv`
- Python：构建脚本纯函数（`embed_url`、`runtime_requirements`、`patch_pth` 幂等、`runtime_ready`、`valid_pip_script`、`copy_app_sources`）
- 构建验证：`npm run build:runtime` 内置冒烟（打包态 `-c` 引导跑通 `bridge.main`）
- `pytest.ini` 限定 `testpaths = tests bridge/tests`，避免收集构建产物中的 3.12 扩展模块
- 安装验收：见第 10 节（由用户执行）
- 现有 Python/桌面测试保持全绿

## 10. 验收标准

1. `npm run dist:win` 成功产出 `MiniAgentSetup-*.exe`
2. 在 Windows 上安装（可选自定义目录与桌面快捷方式），启动应用
3. 设置中填入 API Key，聊天流式回复正常
4. 新建对话选工作区，读/写文件与命令审批正常
5. 设置里添加 `python examples/mcp_demo_server.py` → 运行中、2 个工具；调用 echo 正常
6. 主进程日志（`[python]` 转发）中出现 `[bridge] python=...resources\\python\\python.exe`，确认使用内置运行时
7. 重启应用，会话历史、设置、MCP 配置均保留
8. 卸载后 userData 保留（不删除用户数据），再次安装可继续使用

## 11. 留给 builder 的自由

- 构建脚本的具体实现细节与日志措辞
- NSIS 安装界面文案、安装目录默认值
- 运行时依赖裁剪（如移除 uvicorn 未用部分）——v1 不做，仅记录
