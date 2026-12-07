# 桌面端侧边栏工作区交互设计

日期：2026-12-07
状态：已与用户对齐方案（"就按推荐做"），待实施

## 目标

桌面端左侧会话列表已按工作区（文件夹）分组。本次把工作区组头从静态标题升级为可交互，参照 Claude Code Desktop 的文件夹分组体验：

1. 点击组头折叠/展开该工作区的会话，折叠状态持久化。
2. 组头提供「＋」：直接在该工作区新建对话，跳过文件夹选择器。
3. 组头提供「⋯」菜单：在资源管理器中打开该文件夹、复制路径。
4. 会话行右侧显示相对时间，悬停时替换为删除按钮。

## 非目标

- 拖拽会话跨工作区移动：需要新增 `session.update` 协议与后端修改 workspace 的接口，本次不做。
- 删除整个工作区组：破坏性操作，不提供。
- 工作区置顶/重命名。

## 现状

- `Sidebar.tsx` 按 `session.workspace` 分组，组头为纯文本 `<p>`。
- 新建对话必经文件夹选择器（`App.tsx` 的 `startNewChat`）。
- `session.create` 已接受 `workspace`；后端校验目录存在，不存在时返回错误「工作区不存在或不是目录」（`apps/bridge/server.py`），现有错误条会展示。
- IPC 已有 `workspace:pick`；新增 `workspace:reveal` 走 `shell.openPath`。
- `SessionMeta` 已包含 `workspace`、`updated_at`，无需改协议事件。

## 交互细节

### 组头

布局：`[箭头] 文件夹名  …  [＋] [⋯]`

- 箭头 `▸`/`▾`；点击组头整行切换折叠。
- 折叠时隐藏该组会话行，保留组头（不显示会话数量）。
- 折叠集合存 `localStorage`，key 为 `sidebar.collapsedWorkspaces`，值为工作区路径（按全路径；空工作区用空字符串）的 JSON 数组；解析失败按空数组处理。
- 新出现的分组默认展开。
- 「未选择工作区」组（workspace 为空）：不显示「＋」「⋯」，仍可折叠，计数照常。
- 组标题可悬停显示完整路径（`title`），解决同名文件夹歧义。

### 「＋」新建对话

- 仅组头 hover 或键盘聚焦时显示，`aria-label` 说明。
- 点击调用 `newSession(workspace)`，不弹选择器。
- 文件夹已被删除时，后端错误显示在现有错误条，不做额外处理。

### 「⋯」菜单

- 仅组头 hover 或键盘聚焦时显示。
- 点击弹出小菜单，页面内绝对定位；点击外部或按 Esc 关闭。
- 菜单项：
  - 在资源管理器中打开 → `workspace:reveal` IPC → `shell.openPath`
  - 复制路径 → `navigator.clipboard.writeText`，菜单项短暂显示「已复制」后关闭
- 空工作区组不显示该菜单。

### 会话行时间

- 右侧显示相对时间：当天为 `今天 HH:mm`，昨天为 `昨天`，更早为 `YYYY-MM-DD`。
- hover 或聚焦时时间替换为现有删除按钮 `×`。

## 技术方案

- `Sidebar` props 新增：
  - `onNewInWorkspace(workspace: string): void`
  - `onRevealWorkspace(workspace: string): void`
- `App.tsx` 接线：`onNewInWorkspace` → `newSession(workspace)`；`onRevealWorkspace` → `window.api?.revealWorkspace(workspace)`。
- `protocol.ts` 的 `DesktopApi` 增加 `revealWorkspace(path: string): Promise<void>`；`preload/index.ts` 增加 `ipcRenderer.invoke("workspace:reveal", path)`；`main/index.ts` 增加 `ipcMain.handle("workspace:reveal", (_event, path) => shell.openPath(path))`。
- 同步更新 `preload/index.d.ts` 类型声明。
- 复制路径在 `Sidebar` 内部完成；测试环境无 clipboard 时静默忽略。

## 测试与验证

- `Sidebar.test.tsx`：
  - 点击组头折叠后会话行隐藏，localStorage 写入；重新渲染保持折叠。
  - 点击「＋」调用 `onNewInWorkspace` 且参数为该工作区。
  - 「⋯」菜单渲染、点击「在资源管理器中打开」调用 `onRevealWorkspace`，复制路径调用 clipboard。
  - 「未选择工作区」组不渲染「＋」「⋯」。
  - 会话行相对时间文案（今天/昨天/日期）。
- main 进程：按现有 `src/main/__tests__` 风格测试 reveal handler（如可行）。
- 运行 `npm run typecheck` 与 `npm test`。

## 取舍说明（实现者自行决定的事项）

- 折叠状态放 localStorage 而非设置文件：纯 UI 偏好，避免扩展 `Settings`。
- 复制成功反馈用菜单项文字短暂变化，不引入 toast 体系。
- 错误提示复用现有错误条，不新增组件。
