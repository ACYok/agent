# MCP 重连与健康检查 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让每个 MCP server 由 supervisor 管理，断开后自动退避重连，并用 ping 做主动健康检查。

**Architecture:** 每个 server 线程运行 `_serve_forever` 循环：`_connect_once` 建连并安装工具，然后在 `_monitor` 中定期 ping；调用失败或 ping 失败通过 `wake` 事件唤醒 supervisor，标记断开并按指数退避重连。

**Tech Stack:** Python 3.11+、asyncio、MCP SDK（`ClientSession.send_ping`）、pytest。

**Spec:** `docs/superpowers/specs/2026-12-03-mcp-reconnect-design.md`

## Global Constraints

- 不改 MCP 传输（仍只有 stdio）、桌面端 UI 与 wire 协议。
- 断线时清空 session 与工具列表，并释放命名空间；重连后复用原 `server__tool` 名字。
- 停止仍在 `STOP_BUDGET = 2.0` 秒内完成。
- 重连与健康参数可由构造函数覆盖，测试使用毫秒级间隔。
- 测试数量不减少（当前 Python 145、桌面端 57）。
- 提交信息用中文。

## Review Focus

- **初次启动失败后自动重连**：第一次连接崩溃、第二次正常服务时，最终应 ready；由 Task 1 的 `test_reconnects_after_initial_start_failure` 钉住。
- **已连接 server 调用失败后恢复**：调用失败后应重连并恢复 ready；由 Task 1 的 `test_call_failure_recovers_and_keeps_names` 钉住。
- **重连后工具名稳定**：不得出现 `demo__echo_2`；由 Task 1 的同一测试断言精确名字集合。
- **ping 失败视为断开**：无响应或抛错的会话必须让监控退出并进入重连；由 Task 2 的 `test_monitor_raises_on_ping_failure` 与 `test_monitor_times_out_on_unresponsive_session` 钉住。
- **停止预算不变**：静默 server 下 `stop()` 仍在 3 秒内返回；由现有 `test_stop_is_bounded_with_silent_server` 钉住。

---

### Task 1: Supervisor 与自动重连

**Files:**
- Modify: `src/mini_agent/tools/mcp.py`
- Test: `tests/tools/test_mcp.py`

**Interfaces:**
- Produces: `McpManager.__init__(on_status, *, connect_timeout=15.0, call_timeout=60.0, reconnect_initial=1.0, reconnect_max=30.0)`。
- Produces: `_ServerState.wake: asyncio.Event | None`。
- Produces: `_serve_forever(state)`、`_connect_once(state)`、`_mark_disconnected(state, reason)`、`_sleep_or_stop(state, delay)`、`_wake(state)`。

- [ ] **Step 1: 写失败测试**

在 `tests/tools/test_mcp.py` 顶部补充 `import time`，并追加：

```python
def _wait_until(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _flaky_server(tmp_path):
    script = tmp_path / "flaky_server.py"
    script.write_text(
        "import runpy, sys\n"
        "from pathlib import Path\n"
        "marker = Path(sys.argv[1])\n"
        "if not marker.exists():\n"
        "    marker.write_text('1')\n"
        "    sys.exit(1)\n"
        "runpy.run_path(sys.argv[2], run_name='__main__')\n",
        encoding="utf-8",
    )
    return script


def test_reconnects_after_initial_start_failure(tmp_path):
    marker = tmp_path / "started"
    script = _flaky_server(tmp_path)
    manager = McpManager(
        lambda servers: None,
        reconnect_initial=0.05,
        reconnect_max=0.2,
    )
    manager.reload(
        {"flaky": _config(sys.executable, [str(script), str(marker), DEMO_SERVER])}
    )
    try:
        assert _wait_until(
            lambda: manager.status()
            and manager.status()[0]["status"] == "ready"
            and {i.namespaced for i in manager.tools()}
            == {"flaky__echo", "flaky__add"}
        )
        assert marker.exists()
    finally:
        manager.stop()


def test_call_failure_recovers_and_keeps_names(tmp_path):
    script = tmp_path / "crash_server.py"
    script.write_text(
        "from mcp.server.fastmcp import FastMCP\n"
        "import os\n"
        "mcp = FastMCP('crash')\n"
        "@mcp.tool()\n"
        "def die() -> str:\n"
        "    os._exit(1)\n"
        "mcp.run()\n",
        encoding="utf-8",
    )
    manager = McpManager(
        lambda servers: None,
        reconnect_initial=0.05,
        reconnect_max=0.2,
    )
    manager.reload({"crash": _config(sys.executable, [str(script)])})
    try:
        manager.wait_ready(timeout=30)
        with pytest.raises(McpError):
            manager.call("crash__die", {})
        assert _wait_until(
            lambda: manager.status()[0]["status"] == "ready"
            and {i.namespaced for i in manager.tools()} == {"crash__die"}
        )
    finally:
        manager.stop()
```

把现有 `test_call_failure_marks_server_error` 改为记录状态快照并断言曾经出现过 error：

```python
def test_call_failure_marks_server_error(tmp_path):
    import pytest

    from mini_agent.tools.mcp import McpError

    statuses = []
    manager = McpManager(
        lambda servers: statuses.append(servers),
        reconnect_initial=0.05,
        reconnect_max=0.2,
    )
    ...  # 原脚本与 reload 不变
    with pytest.raises(McpError):
        manager.call("crash__die", {})
    assert any(
        entry["status"] == "error" for snapshot in statuses for entry in snapshot
    )
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/tools/test_mcp.py -q`
Expected: FAIL，`TypeError: __init__() got an unexpected keyword argument 'reconnect_initial'`。

- [ ] **Step 3: 增加构造参数与常量**

在 `mcp.py` 增加 `RECONNECT_INITIAL = 1.0`、`RECONNECT_MAX = 30.0`；构造函数改为接收 `connect_timeout`、`call_timeout`、`reconnect_initial`、`reconnect_max` 并保存；`call()` 使用 `self._call_timeout`。

`_ServerState` 增加 `wake: asyncio.Event | None = None`，删除 `stop_event`。

- [ ] **Step 4: 重写生命周期**

用以下方法替换 `_run_server` 与 `_serve`：

- `_run_server(state)`：建 loop、赋 `state.loop`、`run_until_complete(self._serve_forever(state))`，异常时若未 stop 则 `_mark_disconnected`。
- `_serve_forever(state)`：按 spec 的 supervisor 循环；`_connect_once` 正常返回表示连接曾 ready 后断开，重置 delay；异常表示连接失败，保留翻倍后的 delay。
- `_connect_once(state)`：新建 `asyncio.Event` 存入 `state.wake`（检查 stop_requested）；建 stdio 连接、initialize、list_tools；安装 session/工具并置 ready；然后 `await state.wake.wait()`。
- `_mark_disconnected(state, reason)`：在锁内释放旧工具名、清空 `tools` 与 `session`、置 `status="error"`、写 error、`ready.set()`，再 `_emit_status()`。
- `_sleep_or_stop(state, delay)`：以 0.2 秒为步长睡眠并检查 `stop_requested`。
- `_wake(state)`：若 `state.wake` 存在则 `set()`。

`call()` 失败分支在置 error 后，通过 `loop.call_soon_threadsafe(self._wake, state)` 唤醒 supervisor。

`stop()` 不再直接操作 `stop_event`：设置 `stop_requested` 后通过 `loop.call_soon_threadsafe(self._wake, state)` 唤醒，再按原预算 join。

- [ ] **Step 5: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS，新增加的重连用例通过。

- [ ] **Step 6: 提交**

```bash
git add src/mini_agent/tools/mcp.py tests/tools/test_mcp.py \
  docs/superpowers/specs/2026-12-03-mcp-reconnect-design.md \
  docs/superpowers/plans/2026-12-03-mcp-reconnect.md
git commit -m "feat: MCP server 断开后自动重连"
```

---

### Task 2: Ping 健康检查

**Files:**
- Modify: `src/mini_agent/tools/mcp.py`
- Test: `tests/tools/test_mcp.py`

**Interfaces:**
- Consumes: Task 1 的 `_connect_once`、`_mark_disconnected`、`state.wake`。
- Produces: `McpManager.__init__(..., health_interval=30.0, health_timeout=10.0)`；`_monitor(state, session)`。

- [ ] **Step 1: 写失败测试**

在 `tests/tools/test_mcp.py` 顶部补充 `import asyncio`，并追加：

```python
def test_monitor_raises_on_ping_failure():
    from mini_agent.tools.mcp import _ServerState

    manager = McpManager(
        lambda servers: None, health_interval=0.05, health_timeout=0.05
    )
    state = _ServerState(name="x", config={})
    state.wake = asyncio.Event()

    class BadSession:
        async def send_ping(self):
            raise RuntimeError("dead")

    with pytest.raises(RuntimeError, match="健康检查失败"):
        asyncio.run(manager._monitor(state, BadSession()))


def test_monitor_times_out_on_unresponsive_session():
    from mini_agent.tools.mcp import _ServerState

    manager = McpManager(
        lambda servers: None, health_interval=0.05, health_timeout=0.05
    )
    state = _ServerState(name="x", config={})
    state.wake = asyncio.Event()

    class SlowSession:
        async def send_ping(self):
            await asyncio.sleep(1)

    with pytest.raises(RuntimeError, match="健康检查失败"):
        asyncio.run(manager._monitor(state, SlowSession()))
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/tools/test_mcp.py -q`
Expected: FAIL，`AttributeError: 'McpManager' object has no attribute '_monitor'`。

- [ ] **Step 3: 实现 ping 监控**

增加 `HEALTH_INTERVAL = 30.0`、`HEALTH_TIMEOUT = 10.0`，并加入构造参数。

`_monitor(state, session)`：

```python
async def _monitor(self, state, session):
    while not state.stop_requested.is_set():
        try:
            await asyncio.wait_for(session.send_ping(), timeout=self._health_timeout)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise RuntimeError(f"健康检查失败: {exc}") from exc
        try:
            await asyncio.wait_for(state.wake.wait(), timeout=self._health_interval)
        except asyncio.TimeoutError:
            continue
        return
```

把 `_connect_once` 末尾的 `await state.wake.wait()` 替换为 `await self._monitor(state, session)`。

- [ ] **Step 4: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 5: 跑桌面端测试**

Run: `cd desktop && npm test`
Expected: 57 个测试全部 PASS。

- [ ] **Step 6: 提交**

```bash
git add src/mini_agent/tools/mcp.py tests/tools/test_mcp.py
git commit -m "feat: MCP ping 健康检查"
```

---

## 自审记录

- **Spec 覆盖**：supervisor（Task 1）、退避（Task 1）、重连与命名复用（Task 1）、ping（Task 2）、停止预算（既有测试）均覆盖。
- **类型一致性**：`reconnect_*` / `health_*` 参数、`_ServerState.wake`、`_monitor` 在 Task 1/2 中定义与消费一致。
- **Review Focus 对应**：前三条由 Task 1 测试，第四条由 Task 2 测试，第五条由现有停止测试覆盖。
- **比例**：计划长度与改动规模相当，核心算法以精确伪代码给出。
