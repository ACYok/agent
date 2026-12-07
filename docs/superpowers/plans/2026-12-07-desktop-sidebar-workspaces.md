# 桌面端侧边栏工作区交互 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让桌面端侧边栏的工作区（文件夹）分组可折叠、可在组内直接新建对话、可打开文件夹/复制路径，并在会话行显示相对时间。

**Architecture:** 交互全部落在渲染进程的 `Sidebar.tsx`，由 `App.tsx` 通过 props 注入新建与打开文件夹的回调；打开文件夹新增一条 `workspace:reveal` IPC（preload → main → `shell.openPath`）；折叠状态存 localStorage；相对时间做成可单测的纯函数。

**Tech Stack:** Electron 44 + React 19 + TypeScript + zustand + Tailwind 4 + vitest/jsdom + @testing-library/react

**Spec:** `docs/superpowers/specs/2026-12-07-desktop-sidebar-workspaces-design.md`

## Global Constraints

- 用户当前要求暂不提交：执行时不运行 `git commit`；全部任务完成后由用户决定是否提交。
- 所有新增 UI 文案用中文。
- 组件测试使用 vitest + @testing-library/react（jsdom，globals 开启）；不要使用 `toBeInTheDocument` 等 jest-dom 匹配器，项目未配置 setup 文件，使用 `toBeNull` / `toBeTruthy` / `toHaveBeenCalledWith`。
- 所有命令在 `D:\studyspace\agent\desktop` 下执行。
- 折叠状态 key 固定为 `sidebar.collapsedWorkspaces`，值为工作区全路径的 JSON 字符串数组。
- 空工作区组（`workspace === ""`）不显示「＋」和「⋯」。

## Review Focus

- localStorage 中该 key 的值被写坏（非 JSON 或非数组）时，侧边栏必须照常渲染，不得崩溃。—— Task 3 的测试覆盖。
- 两个不同路径但同名（basename 相同）的文件夹必须独立分组、独立折叠。—— Task 3 的测试覆盖。
- 菜单打开后点击外部或按 Esc 必须关闭。—— Task 4 的测试覆盖。
- 时间跨天边界（23:59 的会话在次日 00:01 显示为「昨天」）。—— Task 1 的测试覆盖。
- 「＋」必须直接以该工作区创建对话，不经过文件夹选择器。—— Task 3 的测试覆盖（断言回调参数为工作区全路径）。

---

### Task 1: 相对时间格式化函数

**Files:**
- Modify: `src/renderer/src/components/Sidebar.tsx`
- Test: `src/renderer/src/components/__tests__/Sidebar.test.tsx`

**Interfaces:**
- Produces: `formatSessionTime(iso: string, now?: Date): string`——当天返回 `今天 HH:mm`，昨天返回 `昨天`，更早返回 `YYYY-MM-DD`。`now` 默认为 `new Date()`，测试注入固定时间。

- [ ] **Step 1: 写失败的测试**

在 `Sidebar.test.tsx` 中新增（放在文件顶部 import 里加上 `formatSessionTime`）：

```tsx
describe("formatSessionTime", () => {
  const now = new Date("2026-12-07T15:30:00");

  it("formats today with HH:mm", () => {
    expect(formatSessionTime("2026-12-07T09:05:00", now)).toBe("今天 09:05");
  });

  it("formats yesterday", () => {
    expect(formatSessionTime("2026-12-06T23:59:00", now)).toBe("昨天");
  });

  it("formats older dates as YYYY-MM-DD", () => {
    expect(formatSessionTime("2026-11-28T09:00:00", now)).toBe("2026-11-28");
  });

  it("treats a session from just after midnight as today", () => {
    const justAfterMidnight = new Date("2026-12-08T00:01:00");
    expect(formatSessionTime("2026-12-07T23:59:00", justAfterMidnight)).toBe("昨天");
  });
});
```

- [ ] **Step 2: 运行测试确认失败**

Run: `npx vitest run src/renderer/src/components/__tests__/Sidebar.test.tsx`
Expected: FAIL — `formatSessionTime` 未从 `../Sidebar` 导出。

- [ ] **Step 3: 实现函数**

在 `Sidebar.tsx` 的 `workspaceLabel` 之后新增导出函数，逻辑为：用 `toDateString()` 与 `now` 比较；同一天返回 `今天 HH:mm`（小时、分钟补零到两位）；`now` 减一天再比较，相同返回「昨天」；否则返回 `YYYY-MM-DD`（月、日补零）。

- [ ] **Step 4: 运行测试确认通过**

Run: `npx vitest run src/renderer/src/components/__tests__/Sidebar.test.tsx`
Expected: PASS（原有 3 个用例 + 新增 4 个）。

---

### Task 2: `workspace:reveal` IPC 接线

**Files:**
- Modify: `src/shared/protocol.ts`（`DesktopApi` 接口）
- Modify: `src/preload/index.ts`
- Modify: `src/main/index.ts`
- `src/preload/index.d.ts` 无需改动（它引用 `DesktopApi` 类型）。

**Interfaces:**
- Produces: `DesktopApi.revealWorkspace(path: string): Promise<void>`；渲染进程通过 `window.api.revealWorkspace(path)` 调用。

- [ ] **Step 1: 在 `DesktopApi` 中加方法**

`protocol.ts` 的 `DesktopApi` 接口中加一行：`revealWorkspace(path: string): Promise<void>;`。

- [ ] **Step 2: preload 暴露调用**

`preload/index.ts` 的 `api` 对象中加：`revealWorkspace: (path: string): Promise<void> => ipcRenderer.invoke("workspace:reveal", path),`。

- [ ] **Step 3: main 进程注册 handler**

`main/index.ts` 在 `workspace:pick` 的 `ipcMain.handle` 之后加：`ipcMain.handle("workspace:reveal", (_event, path: string) => shell.openPath(path));`（`shell` 已导入）。

- [ ] **Step 4: 类型检查**

Run: `npm run typecheck`
Expected: PASS（node 与 web 两段均无错误）。该任务为纯接线，无单测；见 spec 测试说明。

---

### Task 3: 折叠/展开 + 「＋」在组内新建对话

**Files:**
- Modify: `src/renderer/src/components/Sidebar.tsx`
- Modify: `src/renderer/src/App.tsx`
- Test: `src/renderer/src/components/__tests__/Sidebar.test.tsx`

**Interfaces:**
- Consumes: `SessionMeta`（含 `workspace`、`updated_at`）；`useAgentStore.getState().newSession(workspace)`。
- Produces: `Sidebar` 新增必填 prop `onNewInWorkspace(workspace: string): void`；折叠状态读写函数 `loadCollapsedWorkspaces()` / `saveCollapsedWorkspaces(collapsed: Set<string>)`。

- [ ] **Step 1: 更新测试并写新增用例**

`Sidebar.test.tsx` 中所有 `<Sidebar ... />` 渲染补上 `onNewInWorkspace={vi.fn()}`；在 `describe("Sidebar")` 内加：

```tsx
beforeEach(() => {
  localStorage.clear();
});

function renderSidebar(overrides: Partial<React.ComponentProps<typeof Sidebar>> = {}) {
  return render(
    <Sidebar
      sessions={sessions}
      activeId={null}
      onSelect={vi.fn()}
      onNew={vi.fn()}
      onNewInWorkspace={vi.fn()}
      onOpenSettings={vi.fn()}
      onDelete={vi.fn()}
      {...overrides}
    />
  );
}

it("collapses a workspace and persists it in localStorage", () => {
  const first = renderSidebar();
  expect(screen.queryByText("新会话")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /alpha/ }));
  expect(screen.queryByText("新会话")).toBeNull();
  expect(
    JSON.parse(localStorage.getItem("sidebar.collapsedWorkspaces") ?? "[]")
  ).toContain("D:\\ws\\alpha");
  first.unmount();
  renderSidebar();
  expect(screen.queryByText("新会话")).toBeNull();
});

it("creates a new conversation in that workspace via the plus button", () => {
  const onNewInWorkspace = vi.fn();
  renderSidebar({ onNewInWorkspace });
  fireEvent.click(screen.getByRole("button", { name: "在 alpha 新建对话" }));
  expect(onNewInWorkspace).toHaveBeenCalledWith("D:\\ws\\alpha");
});

it("hides plus button for sessions without a workspace", () => {
  renderSidebar();
  expect(screen.queryByRole("button", { name: "在 未选择工作区 新建对话" })).toBeNull();
});

it("survives corrupted localStorage", () => {
  localStorage.setItem("sidebar.collapsedWorkspaces", "{not json");
  renderSidebar();
  expect(screen.queryByText("新会话")).toBeTruthy();
});

it("treats same-named workspaces at different paths as separate groups", () => {
  const sameName = [
    { id: "x1", title: "A会话", workspace: "D:\\ws\\a\\alpha", created_at: "2026-11-27T10:00:00", updated_at: "2026-11-27T10:00:00" },
    { id: "x2", title: "B会话", workspace: "D:\\ws\\b\\alpha", created_at: "2026-11-27T11:00:00", updated_at: "2026-11-27T11:00:00" }
  ];
  renderSidebar({ sessions: sameName });
  const headers = screen.getAllByRole("button", { name: /alpha/ });
  fireEvent.click(headers[0]);
  const hiddenCount = [screen.queryByText("A会话"), screen.queryByText("B会话")].filter(Boolean).length;
  expect(hiddenCount).toBe(1);
});
```

注意：`React.ComponentProps` 需在文件顶部 `import type { ComponentProps } from "react";` 或直接展开写成对象，保持现有导入风格即可。

- [ ] **Step 2: 运行测试确认失败**

Run: `npx vitest run src/renderer/src/components/__tests__/Sidebar.test.tsx`
Expected: FAIL — 缺少 `onNewInWorkspace` prop 类型错误 / 找不到按名字定位的按钮。

- [ ] **Step 3: 实现折叠与「＋」**

`Sidebar.tsx`：

1. 新增模块级常量和读写函数：

```ts
const COLLAPSED_KEY = "sidebar.collapsedWorkspaces";

function loadCollapsedWorkspaces(): Set<string> {
  try {
    const raw = localStorage.getItem(COLLAPSED_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(parsed)) return new Set();
    return new Set(parsed.filter((value): value is string => typeof value === "string"));
  } catch {
    return new Set();
  }
}

function saveCollapsedWorkspaces(collapsed: Set<string>): void {
  localStorage.setItem(COLLAPSED_KEY, JSON.stringify([...collapsed]));
}
```

2. Props 加 `onNewInWorkspace: (workspace: string) => void`，组件内 `const [collapsed, setCollapsed] = useState<Set<string>>(loadCollapsedWorkspaces);`，切换函数复制旧 Set 修改后 `setCollapsed` 并 `saveCollapsedWorkspaces`。

3. 组头改为 `div`（`group/header relative flex items-center`），内部结构：
   - 切换按钮：`<button type="button" aria-expanded={!isCollapsed} onClick={toggle} className="flex min-w-0 flex-1 items-center gap-1 rounded-md px-2 py-1 text-xs text-[var(--muted)] hover:bg-[var(--code)]">`，内容为箭头（`isCollapsed ? "▸" : "▾"`，`aria-hidden`）+ 组名（`truncate`，`title={group.key || undefined}`）+ 会话数 `<span>{group.items.length}</span>`。
   - 仅当 `group.key` 非空时渲染「＋」按钮：`aria-label={`在 ${group.label} 新建对话`}`，`onClick={() => onNewInWorkspace(group.key)}`，class 含 `opacity-0 transition group-hover/header:opacity-100 focus:opacity-100 text-[var(--muted)] hover:text-[var(--accent)]`。
   - 折叠时用 `{!collapsed.has(group.key) && group.items.map(...)}` 包裹会话行。

4. `App.tsx` 的 `<Sidebar />` 增加 `onNewInWorkspace={(workspace) => useAgentStore.getState().newSession(workspace)}`。

- [ ] **Step 4: 运行测试确认通过**

Run: `npx vitest run src/renderer/src/components/__tests__/Sidebar.test.tsx`
Expected: PASS。

---

### Task 4: 「⋯」工作区菜单（打开文件夹 / 复制路径）

**Files:**
- Modify: `src/renderer/src/components/Sidebar.tsx`
- Modify: `src/renderer/src/App.tsx`
- Test: `src/renderer/src/components/__tests__/Sidebar.test.tsx`

**Interfaces:**
- Consumes: `DesktopApi.revealWorkspace`（Task 2）。
- Produces: `Sidebar` 新增必填 prop `onRevealWorkspace(workspace: string): void`。

- [ ] **Step 1: 更新测试并写新增用例**

所有 `<Sidebar ... />` 渲染（含 `renderSidebar` 助手）补 `onRevealWorkspace={vi.fn()}`。新增：

```tsx
it("opens the workspace actions menu and reveals the folder", () => {
  const onRevealWorkspace = vi.fn();
  renderSidebar({ onRevealWorkspace });
  fireEvent.click(screen.getByRole("button", { name: "alpha 工作区操作" }));
  fireEvent.click(screen.getByText("在资源管理器中打开"));
  expect(onRevealWorkspace).toHaveBeenCalledWith("D:\\ws\\alpha");
  expect(screen.queryByText("在资源管理器中打开")).toBeNull();
});

it("copies the workspace path", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    value: { writeText },
    configurable: true
  });
  renderSidebar();
  fireEvent.click(screen.getByRole("button", { name: "alpha 工作区操作" }));
  fireEvent.click(screen.getByText("复制路径"));
  expect(writeText).toHaveBeenCalledWith("D:\\ws\\alpha");
  expect(screen.getByText("已复制")).toBeTruthy();
});

it("closes the menu on Escape", () => {
  renderSidebar();
  fireEvent.click(screen.getByRole("button", { name: "alpha 工作区操作" }));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByText("在资源管理器中打开")).toBeNull();
});

it("hides the actions menu for sessions without a workspace", () => {
  renderSidebar();
  expect(screen.queryByRole("button", { name: "未选择工作区 工作区操作" })).toBeNull();
});
```

- [ ] **Step 2: 运行测试确认失败**

Run: `npx vitest run src/renderer/src/components/__tests__/Sidebar.test.tsx`
Expected: FAIL —— 找不到「⋯」按钮。

- [ ] **Step 3: 实现菜单**

`Sidebar.tsx`：

1. Props 加 `onRevealWorkspace: (workspace: string) => void`；状态 `menuKey: string | null`、`copiedKey: string | null`；`useRef<HTMLDivElement>(null)` 指向菜单容器。
2. 组头 `div` 里、`group.key` 非空时加「⋯」按钮：`aria-label={`${group.label} 工作区操作`}`，同一套 hover/focus 显隐 class，`onClick={() => setMenuKey(menuKey === group.key ? null : group.key)}`。组头 div 加 `relative`。
3. 菜单：`menuKey === group.key` 时渲染 `div ref={menuRef} className="absolute right-2 top-full z-10 mt-1 w-40 rounded-lg border border-[var(--border)] bg-[var(--panel)] p-1 shadow-lg text-xs"`，内含两个按钮：
   - `在资源管理器中打开`：`onRevealWorkspace(group.key); setMenuKey(null);`
   - `copiedKey === group.key ? "已复制" : "复制路径"`：`void navigator.clipboard?.writeText(group.key).catch(() => {}); setCopiedKey(group.key); setTimeout(() => { setMenuKey(null); setCopiedKey(null); }, 800);`（组件卸载时清理定时器可选，不必为此加代码）。
4. `useEffect`（依赖 `menuKey`）：`menuKey` 非空时给 `document` 加 `mousedown` 与 `keydown` 监听——`mousedown` 目标不在 `menuRef` 内则 `setMenuKey(null)`；`keydown` 为 Escape 则关闭；返回清理函数。
5. `App.tsx` 的 `<Sidebar />` 加：

```tsx
onRevealWorkspace={(workspace) => {
  void (window as unknown as { api?: DesktopApi }).api?.revealWorkspace(workspace);
}}
```

- [ ] **Step 4: 运行测试确认通过**

Run: `npx vitest run src/renderer/src/components/__tests__/Sidebar.test.tsx`
Expected: PASS。

---

### Task 5: 会话行相对时间与悬停删除

**Files:**
- Modify: `src/renderer/src/components/Sidebar.tsx`
- Test: `src/renderer/src/components/__tests__/Sidebar.test.tsx`

**Interfaces:**
- Consumes: `formatSessionTime`（Task 1）。

- [ ] **Step 1: 写失败的测试**

新增：

```tsx
it("shows a relative time on each session row", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-07T15:30:00"));
  try {
    renderSidebar({
      sessions: [
        { id: "t1", title: "时间会话", workspace: "D:\\ws\\alpha", created_at: "2026-12-07T09:05:00", updated_at: "2026-12-07T09:05:00" }
      ]
    });
    expect(screen.getByText("今天 09:05")).toBeTruthy();
    expect(screen.getByLabelText("删除会话")).toBeTruthy();
  } finally {
    vi.useRealTimers();
  }
});
```

- [ ] **Step 2: 运行测试确认失败**

Run: `npx vitest run src/renderer/src/components/__tests__/Sidebar.test.tsx`
Expected: FAIL —— 找不到文本「今天 09:05」。

- [ ] **Step 3: 实现行内时间**

会话行内、删除按钮之前加入：

```tsx
<span className="ml-1 shrink-0 text-xs text-[var(--muted)] group-hover:hidden">
  {formatSessionTime(session.updated_at)}
</span>
```

删除按钮的 class 由 `opacity-0 ... group-hover:opacity-100` 改为 `hidden ... group-hover:block`（保留原有 `aria-label="删除会话"` 与点击逻辑）。

- [ ] **Step 4: 运行测试确认通过**

Run: `npx vitest run src/renderer/src/components/__tests__/Sidebar.test.tsx`
Expected: PASS。

- [ ] **Step 5: 全量验证**

Run: `npm test`
Expected: PASS（全部测试文件）。

Run: `npm run typecheck`
Expected: PASS（node 与 web）。

---

## Self-Review

- Spec coverage：折叠/展开与持久化（Task 3）、「＋」新建（Task 3）、「⋯」打开/复制（Task 2 + Task 4）、相对时间（Task 1 + Task 5）、空工作区隐藏操作（Task 3/4 测试）、同名文件夹 title 与独立分组（Task 3 测试）、localStorage 容错（Task 3 测试）。
- 类型一致性：`onNewInWorkspace`、`onRevealWorkspace`、`formatSessionTime`、`DesktopApi.revealWorkspace`、localStorage key `sidebar.collapsedWorkspaces` 在各任务中名称一致。
- 无测试覆盖项：main 进程 `workspace:reveal` handler 为单行接线，按现有 main 测试风格（只测 `navigation.ts`、`settings.ts` 等纯函数）不做单测，用 `typecheck` 兜底。
