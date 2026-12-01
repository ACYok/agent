# 桌面端工作助手 Phase 4A 设计（UI 与交互打磨）

日期：2026-12-01
状态：待确认

## 1. 背景与目的

Phase 1–3 已交付可用的桌面 agent（聊天、工作区工具、审批、MCP）。Phase 4A 聚焦界面与交互的打磨，让产品“好用、看得懂、出错可恢复”。打包（PyInstaller + electron-builder）单独作为后续阶段，不在本设计内。

## 2. 目标

- **Diff 视图**：写文件/编辑文件的审批弹窗展示改动（统一 diff，`+/-` 着色）
- **深色模式**：亮色 / 深色 / 跟随系统 三档，持久化
- **交互修复**（审查延后项中选定的 5 项）：
  1. 点击审批后工具卡片立即回到「运行中」
  2. 取消目录选择时保留输入框内容
  3. 设置保存失败时显示错误
  4. 非法审批响应提示并允许重试
  6. 畸形设置/MCP 配置读取时归一化，避免渲染崩溃

**反目标**：改动 agent 循环、审批语义或工具行为；把打包混进来；顺带做未选中的打磨项。

## 3. 非目标

- 打包（独立阶段）
- 审查延后项 5（设置变更重启桥的提示）、7（空 assistant 气泡）、8（盘符根显示）以及后端类小问题
- 主题跟随系统之外的自定义配色、字体大小设置

## 4. 已确定的方案

- Diff 在后端用 `difflib.unified_diff` 生成，随 `approval.request` 下发；前端只渲染
- 主题用 CSS 变量（`:root` / `.dark` 两套值）+ `html.dark` 类切换；三档设置存 Electron 设置
- 交互项按第 6 节实现

## 5. Diff 视图

### 5.1 生成

新增 `bridge/diffing.py`：

- `unified_diff_text(old: str, new: str, path: str, limit: int = 20_000) -> str`：`difflib.unified_diff`，`lineterm=""`；`limit` 为**字符数**，超过截断并标注 `…（已截断）`
- `snippet_diff(old_string: str, new_string: str, limit: int = 20_000) -> str`：旧文本每行前缀 `- `、新文本每行前缀 `+ `，用于 `edit_file`；同样按字符数截断

### 5.2 服务端注入

`_request_approval` 生成审批请求时为写/编辑工具附带 `diff` 字段：

- `write_file`：在工作区内解析路径；文件存在则读取文本（>100 KB 只取前 100 KB，标注），不存在视为新文件；生成 old→new 的统一 diff
- `edit_file`：用 `snippet_diff(old_string, new_string)`
- 生成失败（路径非法、非文本、IO 错误）不影响审批：不带 `diff`，仍带 `preview`
- `preview` 保留现有文案；`diff` 为可选的纯文本

### 5.3 协议与前端

- `approval.request` 增加可选 `diff?: string`
- store 的 `pendingApproval` 增加 `diff?: string`
- `ApprovalDialog`：有 `diff` 时按行渲染，`+` 行绿色、`-` 行红色、`@@` 行灰色；无 `diff` 时展示现有 `preview`
- 回填给模型的结果不含 diff

## 6. 深色模式

### 6.1 设置

- `Settings.theme: "light" | "dark" | "system"`，默认 `"system"`
- 设置弹窗增加「主题」下拉；保存沿用现有设置保存流程
- 读取时非法值归一化为 `"system"`

### 6.2 应用

- 新增 `desktop/src/shared/theme.ts`：`resolveTheme(theme, systemPrefersDark) -> "light" | "dark"`（纯函数，可测试）
- `App` 用 `matchMedia("(prefers-color-scheme: dark)")` 监听系统变化；计算生效主题后切换 `document.documentElement.classList` 的 `dark` 类
- `main.css`：定义语义变量（背景、面板、边框、正文、次要文字、用户气泡、代码块底色等）在 `:root` 与 `.dark` 下的两套值；`body` 使用变量
- 各组件把硬编码颜色替换为变量类（如 `bg-[var(--panel)]`、`text-[var(--text)]`、`border-[var(--border)]`）
- 代码块：浅色沿用 github.css；深色下用自定义覆盖设置 `.dark .hljs` 的底色与常见 token 颜色，保证可读

## 7. 交互修复

### 7.1 审批后卡片复位

store `respondApproval` 发送响应后，把对应工具卡片状态置为 `running`，再清空 `pendingApproval`；后续 `tool.result` 更新最终状态。

### 7.2 取消选目录保留输入

- `Composer` 的 `onSend` 改为可返回 `boolean` 或 `Promise<boolean>`：仅在结果不为 `false` 时清空输入
- `App.handleSend` 改为异步且返回布尔：已有会话直接发送返回 `true`；无会话时先选目录，取消返回 `false`，选中则排队并返回 `true`
- 现有组件的测试同步调整；新增「返回 false 时保留输入」用例

### 7.3 设置保存失败提示

- `SettingsDialog` 的 `onSave` 改为返回 `Promise<void>`；弹窗内部维护 `saveError`：保存失败时在弹窗内显示红色错误并保持打开，成功后自行关闭
- 全局顶部错误横幅保留给其他错误；弹窗内的错误优先显示在对话框内部（模态遮罩会盖住顶部横幅）

### 7.4 非法审批响应提示与重试

- `BridgeService.respond_approval`：decision 不在 `allow_once / allow_session / deny` 时，发 `error`（message 含「无效的审批响应」）并**重新发送同一条 `approval.request`**（`_PendingApproval` 保存原始请求载荷，复用原 id），等待用户重试
- 前端 `respondApproval` 清空 pending 后，收到新的 `approval.request` 会重新弹窗；`ApprovalDialog` 新增 `error?: string | null` prop，在弹窗内部显示红色提示（顶部横幅在模态下不可见）

### 7.5 配置归一化

`settings.ts` 新增纯函数并在读取时使用：

- `normalizeMcpServers(value: unknown) -> Record<string, McpServerConfig>`：丢弃非对象项；`command` 转字符串；`args` 过滤为非空字符串数组；`env` 过滤为字符串键值；`enabled` 缺省 `true`；无 `command` 的条目丢弃
- `normalizeTheme(value: unknown) -> Theme`：非法值 → `"system"`

## 8. 协议与数据变化

| 位置 | 变化 |
|---|---|
| `approval.request` | 增加 `diff?: string` |
| `Settings` | 增加 `theme` |
| store `pendingApproval` | 增加 `diff?` |
| 无其他协议变化 | |

## 9. 测试策略

- Python：
  - `unified_diff_text` / `snippet_diff` 的标记、截断
  - service 审批请求：write 新文件/已有文件带 diff；edit 带片段 diff；路径非法时不带 diff 且不报错
  - `respond_approval` 非法 decision → error + 重新发 approval.request
- 桌面端（Vitest）：
  - `resolveTheme` 三档 × 系统偏好
  - `normalizeMcpServers` / `normalizeTheme` 的容错
  - store：审批后卡片置 running；approval.request 带 diff 存入 pending
  - Composer：`onSend` 返回 false 时输入保留；返回 true 时清空
  - ApprovalDialog：diff 行着色渲染；`error` prop 在弹窗内显示
  - SettingsDialog：`onSave` reject 时显示弹窗内错误且不关闭
- 手动验收见第 10 节

## 10. 验收标准

1. 深色模式：设置三档均生效；重启后保留；系统切换时「跟随系统」自动变化
2. 写新文件：审批弹窗显示全 `+` 的 diff
3. 覆盖已有文件：审批弹窗显示 `+/-` 改动
4. 编辑文件：审批弹窗显示旧/新片段
5. 点击审批后，卡片立即从「等待审批」变为「运行中」，最终变为成功/失败
6. 新建对话时取消目录选择，输入框内容仍在
7. 模拟设置保存失败（如临时改权限或注入错误），能看到红色错误提示且弹窗不关闭
8. 非法审批响应（可临时构造）会提示「无效的审批响应」，弹窗重新出现
9. 手工把 `settings.json` 的 `mcpServers` 改成畸形内容，应用启动不崩溃，设置页可正常打开
10. 浅色模式下的现有界面无明显回归

## 11. 留给 builder 的自由

- CSS 变量的具体色值（参照 DeepSeek 深色观感）
- diff 行配色深浅、弹窗排版
- 归一化函数的实现细节与错误文案
