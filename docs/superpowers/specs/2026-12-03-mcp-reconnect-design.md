# MCP 重连与健康检查（短设计）

- 日期：2026-12-03
- 状态：方案已确认，待实施

## 意图

修复 MCP server 断开后状态不更新、只能手动 reload 的问题；让每个 server 具备自动重连与主动健康检查能力。

## 现状问题

- `_run_server` 只在 `status != "ready"` 时标记 error。已经 ready 的 server 断开后异常被吞掉，状态仍显示 ready，工具列表仍是旧的。
- 工具调用失败只标 error，不会恢复。
- 没有主动健康检查，无法发现“进程活着但不响应”。

## 目标

- 每个 server 由 supervisor 循环管理：连接 → ready → 监控 → 断开 → 指数退避重连。
- 退避：初始 1 秒，每次翻倍，上限 30 秒；连接成功后重置。
- 连接期间每 30 秒 `send_ping` 一次，超时或失败视为断开。
- 调用失败主动唤醒 supervisor，触发重连。
- 断开时清空 session 与工具列表，并释放命名空间；重连后重建工具，复用原 `server__tool` 名字。
- 连接超时、调用超时、健康间隔、退避参数都可由构造函数覆盖，便于测试使用毫秒级间隔。

## 非目标

- 不改 MCP 传输（仍只有 stdio）。
- 不改桌面端 UI 与 wire 协议。
- 不引入服务器信任级别。
- 不新增 resources/prompts 能力。

## 设计

每个 server 线程运行一个 supervisor：

```
while not stop_requested:
    try:
        connect_once()          # 连接、初始化、list_tools、安装工具
        delay = reconnect_initial
    except Exception:
        mark_disconnected(exc)
    sleep_or_stop(delay)
    delay = min(delay * 2, reconnect_max)
```

`connect_once` 在安装工具后进入监控：

```
while not stop_requested:
    send_ping() with health_timeout
    wait(wake_event) with timeout=health_interval
```

- `wake_event` 由调用失败或 `stop()` 触发。
- `send_ping` 失败抛出，supervisor 标记断开并重连。
- `mark_disconnected` 清空 `session`、`tools`，把工具名从全局命名空间移除，状态置 `error` 并发出状态事件。
- 重连成功后在锁内安装新 session 与工具，状态置 `ready`，清除 error。

## 文件改动

- `src/mini_agent/tools/mcp.py`：生命周期重写、构造参数、健康检查
- `tests/tools/test_mcp.py`：重连、调用失败恢复、命名稳定、ping 失败

## 验收

- server 首次启动失败后能自动重连成功。
- 调用失败后能自动恢复，工具名不出现 `_2` 后缀。
- ping 失败被视为断开。
- 停止仍在 2 秒预算内完成。
- 现有 MCP 用例与全量测试通过，数量不减少。
