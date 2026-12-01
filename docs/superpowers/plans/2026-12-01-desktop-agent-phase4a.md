# 桌面端工作助手 Phase 4A 实现计划（diff 视图、深色模式、交互修复）

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为桌面 agent 增加审批 diff 视图与三档深色模式，并修复 5 个选定的交互/容错问题。

**Architecture:** diff 在 Python 后端用 `difflib` 生成并随 `approval.request` 下发，前端只负责着色渲染；主题用语义 CSS 变量（`:root`/`.dark`）+ `html.dark` 类切换，三档设置存入 Electron 设置；交互修复分布在前端 store、Composer、SettingsDialog 与后端审批响应处理。

**Tech Stack:** Python `difflib`、Electron + React + TypeScript + Tailwind CSS + Zustand、pytest / Vitest。

**Spec:** `docs/superpowers/specs/2026-12-01-desktop-agent-phase4a-design.md`

## Global Constraints

- 本阶段只做 diff、深色模式与交互项 1/2/3/4/6；打包不在内。
- diff 截断统一按**字符数**，`limit = 20_000`，超出追加 `…（已截断）`。
- 设置主题枚举：`"light" | "dark" | "system"`，默认 `"system"`。
- diff 只能读取会话工作区内的文件；读取失败不得影响审批流程。
- 非法审批响应：发出 `error`（含「无效的审批响应」）并重发同 id 的 `approval.request`。
- 测试命令：`python -m pytest -q`；`cd desktop && npm test`；`npm run build`。提交信息用中文。

## Review Focus

1. 新建对话时取消目录选择，输入框内容必须保留 → Task 6 测试。
2. 点击审批后工具卡片立即从「等待审批」变为「运行中」 → Task 5 测试。
3. 非法审批响应要有可见错误且弹窗能重试 → Task 2（后端重发）+ Task 5（弹窗内错误）测试。
4. diff 生成不得读取工作区外文件，超长 diff 有截断标注 → Task 1、Task 2 测试。
5. 畸形 `mcpServers`/`theme` 配置不能让应用崩溃 → Task 3 归一化测试。

---

## 文件结构

| 文件 | 职责 |
|---|---|
| `bridge/diffing.py`（新） | 统一 diff 与片段 diff 的纯函数 |
| `bridge/service.py`（改） | 审批 diff 注入、非法审批响应重发 |
| `bridge/tests/test_diffing.py`（新） | diff 纯函数测试 |
| `bridge/tests/test_approval_diff.py`（新） | 审批 diff 与非法 decision 测试 |
| `desktop/src/shared/protocol.ts`（改） | `Theme`、`Settings.theme`、`approval.request.diff?` |
| `desktop/src/shared/theme.ts`（新） | `resolveTheme` |
| `desktop/src/main/settings.ts`（改） | theme 默认/读写/合并、`normalizeMcpServers`、`normalizeTheme` |
| `desktop/src/renderer/src/assets/main.css`（改） | CSS 变量、深色覆盖、代码高亮暗色 |
| `desktop/src/renderer/src/components/*`（改） | 颜色改用变量；ApprovalDialog diff/error；Composer 返回值；SettingsDialog 主题与异步保存 |
| `desktop/src/renderer/src/store/agentStore.ts`（改） | pending diff、审批后卡片 running |
| `desktop/src/renderer/src/App.tsx`（改） | 主题应用、异步 handleSend、错误接线 |
| 测试 | 对应 `__tests__` |

---

### Task 1: Diff 纯函数

**Files:**
- Create: `bridge/diffing.py`
- Create: `bridge/tests/test_diffing.py`

**Interfaces:**
- Produces:
  - `unified_diff_text(old: str, new: str, path: str, limit: int = 20_000) -> str`
  - `snippet_diff(old_string: str, new_string: str, limit: int = 20_000) -> str`
- 截断：超过 `limit` 字符时截断并追加 `\n…（已截断）`

- [ ] **Step 1: 写失败的 diff 测试**

`bridge/tests/test_diffing.py`
```python
from bridge.diffing import snippet_diff, unified_diff_text


def test_unified_diff_shows_changes():
    diff = unified_diff_text("a\nb\n", "a\nc\n", "file.txt")
    assert "-b" in diff
    assert "+c" in diff


def test_unified_diff_new_file_all_plus():
    diff = unified_diff_text("", "hello\n", "new.txt")
    assert "+hello" in diff


def test_unified_diff_truncates():
    diff = unified_diff_text("", "x" * 50_000, "big.txt", limit=100)
    assert "已截断" in diff
    assert len(diff) <= 100 + 20


def test_snippet_diff_marks_lines():
    assert snippet_diff("old line", "new line") == "- old line\n+ new line"


def test_snippet_diff_multiline():
    assert snippet_diff("a\nb", "a\nc") == "- a\n- b\n+ a\n+ c"


def test_snippet_diff_truncates():
    diff = snippet_diff("o" * 50_000, "n" * 50_000, limit=100)
    assert "已截断" in diff
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest bridge/tests/test_diffing.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'bridge.diffing'`）

- [ ] **Step 3: 实现 `bridge/diffing.py`**

要点：`difflib.unified_diff` 用 `splitlines()` 与 `lineterm=""`；`snippet_diff` 对旧/新文本逐行加 `- ` / `+ ` 前缀；截断在拼接后按字符处理。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest bridge/tests/test_diffing.py -v`
Expected: 6 passed

- [ ] **Step 5: 提交**

```bash
git add bridge/diffing.py bridge/tests/test_diffing.py
git commit -m "feat: 新增统一 diff 与片段 diff 工具"
```

---

### Task 2: 审批 diff 注入与非法响应重发

**Files:**
- Modify: `bridge/service.py`
- Test: `bridge/tests/test_approval_diff.py`

**Interfaces:**
- Consumes: Task 1 的 `unified_diff_text`、`snippet_diff`；`tools.workspace.resolve_workspace_path`
- Produces:
  - `approval.request` 载荷增加可选 `diff`（`write_file`：工作区内旧内容→新内容；`edit_file`：片段）
  - `_PendingApproval` 保存原始请求载荷
  - `respond_approval` 对非法 decision：发 `error`（含「无效的审批响应」）并重发同一载荷（同 id），保持等待

- [ ] **Step 1: 写失败的审批 diff 测试**

`bridge/tests/test_approval_diff.py`
```python
import threading

from bridge.sessions import SessionStore
from bridge.service import BridgeService
from core.types import LLMResponse, ToolCall
from llm.client import StreamDone


class ToolLLM:
    model = "deepseek-chat"

    def __init__(self, call):
        self.call = call
        self.step = 0

    def complete_stream(self, messages, tools):
        if self.step == 0:
            self.step += 1
            yield StreamDone(LLMResponse(None, [self.call]))
        else:
            yield StreamDone(LLMResponse("done", []))


def _service(tmp_path, workspace, call):
    events = []
    service = BridgeService(
        store=SessionStore(str(tmp_path / "s.db")),
        llm=ToolLLM(call),
        emit=events.append,
        system_prompt="系统提示",
    )
    session = service.store.create(str(workspace))
    return service, events, session


def _wait_requests(events, count):
    for _ in range(50):
        requests = [e for e in events if e["type"] == "approval.request"]
        if len(requests) >= count:
            return requests
        threading.Event().wait(0.05)
    return [e for e in events if e["type"] == "approval.request"]


def test_write_new_file_diff(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call = ToolCall(id="c1", name="write_file", arguments={"path": "a.txt", "content": "hello"})
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = _wait_requests(events, 1)[0]
    assert "+hello" in request["diff"]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)


def test_write_overwrite_diff(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("old\n", encoding="utf-8")
    call = ToolCall(id="c1", name="write_file", arguments={"path": "a.txt", "content": "new\n"})
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = _wait_requests(events, 1)[0]
    assert "-old" in request["diff"]
    assert "+new" in request["diff"]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)


def test_edit_snippet_diff(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "a.txt").write_text("timeout = 60\n", encoding="utf-8")
    call = ToolCall(
        id="c1",
        name="edit_file",
        arguments={"path": "a.txt", "old_string": "timeout = 60", "new_string": "timeout = 90"},
    )
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "改"})
    request = _wait_requests(events, 1)[0]
    assert "- timeout = 60" in request["diff"]
    assert "+ timeout = 90" in request["diff"]
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)


def test_outside_path_has_no_diff(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call = ToolCall(id="c1", name="write_file", arguments={"path": "../x.txt", "content": "x"})
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    request = _wait_requests(events, 1)[0]
    assert "diff" not in request
    service.respond_approval({"id": request["id"], "decision": "deny"})
    service.wait_idle(timeout=5)


def test_invalid_decision_errors_and_reemits(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    call = ToolCall(id="c1", name="write_file", arguments={"path": "a.txt", "content": "x"})
    service, events, session = _service(tmp_path, workspace, call)
    service.start_turn({"id": "r1", "type": "turn.start", "session_id": session.id, "text": "写"})
    first = _wait_requests(events, 1)[0]
    service.respond_approval({"id": first["id"], "decision": "bogus"})
    requests = _wait_requests(events, 2)
    assert len(requests) == 2
    assert requests[1]["id"] == first["id"]
    assert any("无效的审批响应" in e.get("message", "") for e in events if e["type"] == "error")
    service.respond_approval({"id": first["id"], "decision": "deny"})
    service.wait_idle(timeout=5)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest bridge/tests/test_approval_diff.py -v`
Expected: FAIL（缺少 diff/非法 decision 处理）

- [ ] **Step 3: 实现**

- `_PendingApproval` 增加 `payload: dict | None = None`
- 新增 `_build_diff(session_id, name, arguments) -> str | None`：`edit_file` 用 `snippet_diff`；`write_file` 读取会话工作区内旧文件（`resolve_workspace_path`，存在则读前 100 KB）与 `content` 生成统一 diff；任何异常返回 `None`
- `_request_approval`：构造请求字典，有 diff 时加入；存入 `pending.payload` 后 emit
- `respond_approval`：decision 非法时 `emit` 错误（含「无效的审批响应」），若 `pending.payload` 存在则重新 emit 该载荷并返回（不唤醒等待）

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest bridge/tests/test_approval_diff.py -v`
Expected: 5 passed
Run: `python -m pytest -q`
Expected: 全部通过

- [ ] **Step 5: 提交**

```bash
git add bridge/service.py bridge/tests/test_approval_diff.py
git commit -m "feat: 审批请求附带 diff 并支持无效响应重试"
```

---

### Task 3: 主题与配置归一化

**Files:**
- Modify: `desktop/src/shared/protocol.ts`
- Modify: `desktop/src/main/settings.ts`
- Modify: `desktop/src/main/__tests__/settings.test.ts`

**Interfaces:**
- `Theme = "light" | "dark" | "system"`；`Settings.theme: Theme`
- `normalizeTheme(value: unknown) -> Theme`（非法值 → `"system"`）
- `normalizeMcpServers(value: unknown) -> Record<string, McpServerConfig>`：丢非对象；`command` 必须为非空字符串；`args` 过滤非空字符串；`env` 过滤字符串键值；`enabled` 缺省 `true`
- `mergeSettings` 保留 `saved.theme ?? previous.theme`

- [ ] **Step 1: 写失败的设置测试**

在 `settings.test.ts` 的 `base` 增加 `theme: "system"`，并追加：
```ts
it("normalizes invalid theme to system", () => {
  expect(normalizeTheme("dark")).toBe("dark");
  expect(normalizeTheme("bogus")).toBe("system");
  expect(normalizeTheme(undefined)).toBe("system");
});

it("normalizes malformed mcp servers", () => {
  const result = normalizeMcpServers({
    good: { command: "python", args: ["a", 1, ""], env: { A: "1", B: 2 }, enabled: false },
    missingCommand: { args: [] },
    notObject: "x"
  });
  expect(result).toEqual({
    good: { command: "python", args: ["a"], env: { A: "1" }, enabled: false }
  });
});

it("preserves previous theme when not provided", () => {
  const saved = { apiKey: "", baseUrl: base.baseUrl, model: base.model, lastWorkspace: "" } as never;
  expect(mergeSettings({ ...base, theme: "dark" }, saved).theme).toBe("dark");
});
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- settings`
Expected: FAIL（`normalizeTheme`/`normalizeMcpServers` 不存在）

- [ ] **Step 3: 实现**

- `protocol.ts`：新增 `Theme` 类型与 `Settings.theme`
- `settings.ts`：`DEFAULTS.theme = "system"`；导出 `normalizeTheme`、`normalizeMcpServers`；`readSettings` 对 `theme` 与 `mcpServers` 使用归一化；`writeSettings` 写入 theme；`mergeSettings` 增加 theme 保留规则

- [ ] **Step 4: 运行测试与构建**

Run: `cd desktop && npm test -- settings`
Expected: 7 passed
Run: `npm run build`
Expected: 构建成功（若 App 的 EMPTY_SETTINGS 缺 theme，需补 `theme: "system"`）

- [ ] **Step 5: 提交**

```bash
git add desktop/src/shared/protocol.ts desktop/src/main/settings.ts desktop/src/main/__tests__/settings.test.ts desktop/src/renderer/src/App.tsx
git commit -m "feat: 主题设置与配置归一化"
```

---

### Task 4: 深色模式应用

**Files:**
- Create: `desktop/src/shared/theme.ts`
- Create: `desktop/src/shared/__tests__/theme.test.ts`
- Modify: `desktop/src/renderer/src/assets/main.css`
- Modify: `desktop/src/renderer/src/App.tsx`
- Modify: `desktop/src/renderer/src/components/Sidebar.tsx`
- Modify: `desktop/src/renderer/src/components/MessageList.tsx`
- Modify: `desktop/src/renderer/src/components/Composer.tsx`
- Modify: `desktop/src/renderer/src/components/Markdown.tsx`
- Modify: `desktop/src/renderer/src/components/ToolCard.tsx`
- Modify: `desktop/src/renderer/src/components/SettingsDialog.tsx`
- Modify: `desktop/src/renderer/src/components/ApprovalDialog.tsx`
- Modify: `desktop/src/renderer/src/components/__tests__/SettingsDialog.test.tsx`

**Interfaces:**
- `resolveTheme(theme: Theme, systemPrefersDark: boolean) -> "light" | "dark"`
- 设置弹窗增加「主题」下拉（值 `light`/`dark`/`system`），保存时随设置提交

- [ ] **Step 1: 写失败的主题测试**

`shared/__tests__/theme.test.ts`
```ts
import { describe, expect, it } from "vitest";
import { resolveTheme } from "../theme";

describe("resolveTheme", () => {
  it("honors explicit themes", () => {
    expect(resolveTheme("light", true)).toBe("light");
    expect(resolveTheme("dark", false)).toBe("dark");
  });
  it("follows system preference", () => {
    expect(resolveTheme("system", true)).toBe("dark");
    expect(resolveTheme("system", false)).toBe("light");
  });
});
```
`SettingsDialog.test.tsx` 追加：选择「深色」主题后保存，`onSave` 载荷 `theme === "dark"`（用 `getByLabelText("主题")` + `fireEvent.change`）；同时给该文件的 `settings` 夹具补 `theme: "system"`。

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- theme SettingsDialog`
Expected: FAIL（`resolveTheme` 不存在 / 无主题字段）

- [ ] **Step 3: 实现**

- `shared/theme.ts`：`resolveTheme` 纯函数
- `main.css`：定义语义变量两套值（背景 `--bg`、面板 `--panel`、边框 `--border`、正文 `--text`、次要 `--muted`、用户气泡 `--bubble`、代码底 `--code`、主色 `--accent`）；`html.dark` 覆盖；`body` 使用变量；`.dark .hljs` 与常见 token 的暗色覆盖
- 组件颜色替换：页面 `bg-[var(--bg)]`、面板 `bg-[var(--panel)]`、边框 `border-[var(--border)]`、正文 `text-[var(--text)]`、次要 `text-[var(--muted)]`、气泡 `bg-[var(--bubble)]`、代码底 `bg-[var(--code)]`、主色用 `--accent`；状态徽标保留现有色并补 `dark:` 变体
- `SettingsDialog`：主题下拉（`aria-label="主题"`），本地状态随 `open` 重置，保存时并入
- `App`：`useEffect` 根据 `resolveTheme(settings?.theme ?? "system", media.matches)` 切换 `document.documentElement.classList` 的 `dark`，并监听 `matchMedia` 变化

- [ ] **Step 4: 运行测试与构建**

Run: `cd desktop && npm test`
Expected: 全部通过
Run: `npm run build`
Expected: 成功

- [ ] **Step 5: 提交**

```bash
git add desktop/src/shared/theme.ts desktop/src/shared/__tests__/theme.test.ts desktop/src/renderer/src
git commit -m "feat: 三档主题与深色模式"
```

---

### Task 5: 审批交互（卡片复位、diff 与错误展示）

**Files:**
- Modify: `desktop/src/shared/protocol.ts`（`approval.request.diff?`）
- Modify: `desktop/src/renderer/src/store/agentStore.ts`
- Modify: `desktop/src/renderer/src/store/__tests__/agentStore.test.ts`
- Modify: `desktop/src/renderer/src/components/ApprovalDialog.tsx`
- Modify: `desktop/src/renderer/src/components/__tests__/ApprovalDialog.test.tsx`
- Modify: `desktop/src/renderer/src/App.tsx`

**Interfaces:**
- store `pendingApproval` 增加 `diff?: string`
- `respondApproval(decision)`：发送后把对应卡片置为 `running`，再清空 `pendingApproval`
- `ApprovalDialog` props 增加 `error?: string | null`；`pending.diff` 存在时渲染着色 diff 行

- [ ] **Step 1: 写失败的状态/组件测试**

`agentStore.test.ts` 追加：
```ts
it("marks the card running after an approval decision", () => {
  useAgentStore.setState({
    activeSessionId: "s1",
    messages: [{ id: "m1", role: "tool", content: "", callId: "c1", name: "write_file",
                 arguments: {}, status: "awaiting_approval" }],
    pendingApproval: { id: "a1", callId: "c1", tool: "write_file", arguments: {}, preview: "" }
  });
  useAgentStore.getState().respondApproval("allow_once");
  const state = useAgentStore.getState();
  expect(state.messages[0].status).toBe("running");
  expect(state.pendingApproval).toBeNull();
});

it("stores diff from approval request", () => {
  useAgentStore.setState({ activeSessionId: "s1", messages: [] });
  useAgentStore.getState().applyEvent({
    type: "approval.request", id: "a1", session_id: "s1", call_id: "c1",
    tool: "write_file", arguments: {}, preview: "p", diff: "+hello",
  } as never);
  expect(useAgentStore.getState().pendingApproval?.diff).toBe("+hello");
});
```
`ApprovalDialog.test.tsx` 追加：渲染带 `diff: "+added\n-removed"` 的 pending，断言两行文本存在且 class 分别含 `text-green-600`、`text-red-600`；渲染 `error` prop 时显示错误文本。

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- agentStore ApprovalDialog`
Expected: FAIL（无 diff、卡片不变、错误未显示）

- [ ] **Step 3: 实现**

- `protocol.ts`：`approval.request` 增加 `diff?: string`
- store：`PendingApproval` 增加 `diff?`；`approval.request` 存入；`respondApproval` 先 `updateLastToolCard(..., { status: "running" })` 再清空
- `ApprovalDialog`：`pending.diff` 按行渲染（`+` 绿、`-` 红、其余灰），无 diff 展示 preview；`error` 在预览下方红色显示
- `App`：向 `ApprovalDialog` 传 `error={error}`

- [ ] **Step 4: 运行测试确认通过**

Run: `cd desktop && npm test -- agentStore ApprovalDialog`
Expected: 全部通过
Run: `npm test`
Expected: 全部通过

- [ ] **Step 5: 提交**

```bash
git add desktop/src/shared/protocol.ts desktop/src/renderer/src/store desktop/src/renderer/src/components/ApprovalDialog.tsx desktop/src/renderer/src/components/__tests__/ApprovalDialog.test.tsx desktop/src/renderer/src/App.tsx
git commit -m "feat: 审批 diff、错误提示与卡片复位"
```

---

### Task 6: 输入保留与设置保存错误

**Files:**
- Modify: `desktop/src/renderer/src/components/Composer.tsx`
- Modify: `desktop/src/renderer/src/components/__tests__/Composer.test.tsx`
- Modify: `desktop/src/renderer/src/components/SettingsDialog.tsx`
- Modify: `desktop/src/renderer/src/components/__tests__/SettingsDialog.test.tsx`
- Modify: `desktop/src/renderer/src/App.tsx`

**Interfaces:**
- `Composer` 的 `onSend: (text: string) => boolean | Promise<boolean>`；仅在结果不为 `false` 时清空输入
- `SettingsDialog` 的 `onSave: (settings: Settings) => Promise<void>`；失败时在弹窗内显示红色错误并保持打开
- `App.handleSend(text): Promise<boolean>`：无会话时先选目录，取消返回 `false`，成功排队返回 `true`

- [ ] **Step 1: 写失败的测试**

`Composer.test.tsx` 追加：
```ts
it("keeps input when sending is cancelled", async () => {
  const onSend = vi.fn().mockResolvedValue(false);
  render(<Composer onSend={onSend} onStop={vi.fn()} isStreaming={false} />);
  const box = screen.getByRole("textbox") as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "你好" } });
  fireEvent.keyDown(box, { key: "Enter" });
  await Promise.resolve();
  expect(box.value).toBe("你好");
});
```
`SettingsDialog.test.tsx` 追加：
```ts
it("shows a save error and keeps the dialog open", async () => {
  const onClose = vi.fn();
  const onSave = vi.fn().mockRejectedValue(new Error("boom"));
  render(<SettingsDialog open settings={settings} serverStatuses={[]} onClose={onClose} onSave={onSave} onReloadMcp={vi.fn()} />);
  fireEvent.click(screen.getByText("保存"));
  expect(await screen.findByText(/保存失败/)).toBeTruthy();
  expect(onClose).not.toHaveBeenCalled();
});
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd desktop && npm test -- Composer SettingsDialog`
Expected: FAIL

- [ ] **Step 3: 实现**

- `Composer`：`submit` 改为 `async`，`const accepted = await onSend(text); if (accepted === false) return;` 再清空；`onKeyDown` 用 `void submit()`
- `SettingsDialog`：`onSave` 类型改为 Promise；新增 `saving`/`saveError`；保存按钮调用 `handleSave`（成功后 `onClose`，失败设置 `saveError`），内部渲染 `saveError`
- `App`：`handleSend` 改为 async 返回 boolean；`startNewChat` 复用；Composer 传入 `handleSend`；Welcome 回调用 `(text) => { void handleSend(text); }`；`SettingsDialog.onSave` 改为直接返回 `saveSettings(next)`（关闭由弹窗完成）

- [ ] **Step 4: 运行测试与构建**

Run: `cd desktop && npm test`
Expected: 全部通过
Run: `npm run build`
Expected: 成功

- [ ] **Step 5: 提交**

```bash
git add desktop/src/renderer/src/components desktop/src/renderer/src/App.tsx
git commit -m "feat: 输入保留与设置保存错误提示"
```

---

### Task 7: 端到端验收与文档

**Files:**
- Modify: `README.md`
- Modify: `desktop/README.md`

- [ ] **Step 1: 双端全量测试**

Run: `python -m pytest -q`
Run: `cd desktop && npm test && npm run build`
Expected: 全部通过

- [ ] **Step 2: 用户手动验收（由用户执行，结果记入报告）**

```bash
cd desktop && npm run dev
```

1. 深色模式三档：亮色 / 深色 / 跟随系统均生效；重启保留；系统切换时「跟随系统」自动变化
2. 写新文件 → 审批弹窗显示全 `+` diff
3. 覆盖已有文件 → 审批弹窗显示 `+/-` 改动
4. 编辑文件 → 审批弹窗显示旧/新片段
5. 点击审批后卡片立即「运行中」，最终成功/失败
6. 新建对话时取消目录选择 → 输入框内容仍在
7. 模拟设置保存失败 → 弹窗内红色错误，弹窗不关闭
8. 非法审批响应 → 提示「无效的审批响应」，弹窗重新出现
9. 手工把 settings.json 的 mcpServers 改成畸形内容 → 应用启动不崩溃
10. 浅色模式无明显回归

- [ ] **Step 3: 更新 README**

- 根 README：桌面能力加入 diff 视图与深色模式
- `desktop/README.md`：主题三档说明、审批 diff 说明

- [ ] **Step 4: 提交**

```bash
git add README.md desktop/README.md
git commit -m "docs: 更新 Phase 4A diff 与主题说明"
```

---

## 完成标准

- Python 测试全部通过（Phase 3 的 98 个 + diff 用例）。
- 桌面端测试全部通过；`npm run build` 成功。
- Task 7 的 10 项手动验收由用户执行并通过。
