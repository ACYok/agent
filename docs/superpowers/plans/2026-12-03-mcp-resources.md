# MCP Resources 只读工具 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 MCP resources 映射成只读工具，让 Agent 能通过现有工具循环读取资源内容。

**Architecture:** `McpManager` 连接后额外调用 `list_resources`，为每个资源构建一个 `McpToolInfo`（`kind="resource"`）；`call` 按 kind 分支执行 `read_resource` 并扁平化内容。复用现有信任与审批策略。

**Tech Stack:** Python 3.11+、MCP SDK（`list_resources`/`read_resource`）、pytest。

**Spec:** `docs/superpowers/specs/2026-12-03-mcp-resources-design.md`

## Global Constraints

- 不支持 resource templates、subscriptions、分页游标。
- 不改桌面 UI、wire 协议、状态事件形状与审批语义。
- 二进制资源只标记为 `[binary resource]`，不解析内容。
- 测试数量不减少（当前 Python 176、桌面端 63）。
- 提交信息用中文。

## Review Focus

- **资源工具可发现且可读取**：由 `test_resource_discovered_as_read_only_tool` 钉住。
- **无资源的 server 行为不变**：现有 demo server 用例仍断言 2 个工具。
- **二进制资源不崩溃**：由 `test_flatten_resource_contents_handles_text_and_blob` 钉住。
- **资源命名与工具不冲突**：使用 `_used_names` 与 `res_` 前缀；由集成测试断言精确名字。
- **信任策略一致**：资源工具 `read_only=True` 且 `trusted` 来自 server 配置；由集成测试断言。

---

### Task 1: 资源发现、读取与扁平化

**Files:**
- Modify: `src/mini_agent/tools/mcp_tools.py`
- Modify: `src/mini_agent/tools/mcp.py`
- Test: `tests/tools/test_mcp_tools.py`、`tests/tools/test_mcp.py`

**Interfaces:**
- Produces: `flatten_resource_contents(contents: list) -> str`。
- Produces: `McpToolInfo.kind: str = "tool"`、`McpToolInfo.uri: str = ""`。
- Produces: `_build_resources(server, raw_resources, trusted) -> list[McpToolInfo]`。

- [ ] **Step 1: 写失败测试**

`tests/tools/test_mcp_tools.py` 追加（`SimpleNamespace` 已在该文件导入）：

```python
def test_flatten_resource_contents_handles_text_and_blob():
    from mini_agent.tools.mcp_tools import flatten_resource_contents

    contents = [
        SimpleNamespace(text="hello"),
        SimpleNamespace(blob="QUJD"),
        SimpleNamespace(),
    ]
    assert (
        flatten_resource_contents(contents)
        == "hello\n[binary resource]\n[resource]"
    )
```

`tests/tools/test_mcp.py` 追加：

```python
def test_resource_discovered_as_read_only_tool(tmp_path):
    script = tmp_path / "resource_server.py"
    script.write_text(
        "from mcp.server.fastmcp import FastMCP\n"
        "mcp = FastMCP('demo')\n"
        "@mcp.tool()\n"
        "def echo(text: str) -> str:\n"
        "    return text\n"
        "@mcp.resource('demo://greeting')\n"
        "def greeting() -> str:\n"
        "    return 'hello'\n"
        "mcp.run()\n",
        encoding="utf-8",
    )
    manager = McpManager(lambda servers: None)
    manager.reload({"demo": _config(sys.executable, [str(script)])})
    try:
        manager.wait_ready(timeout=30)
        infos = {info.namespaced: info for info in manager.tools()}
        assert "demo__echo" in infos
        resource = infos["demo__res_greeting"]
        assert resource.read_only is True
        assert resource.trusted is True
        assert manager.call("demo__res_greeting", {}) == "hello"
    finally:
        manager.stop()
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/tools/test_mcp_tools.py::test_flatten_resource_contents_handles_text_and_blob tests/tools/test_mcp.py::test_resource_discovered_as_read_only_tool -q`
Expected: FAIL，`flatten_resource_contents` 不存在或资源工具未发现。

- [ ] **Step 3: 实现扁平化**

`mcp_tools.py` 增加：

```python
def flatten_resource_contents(contents: list) -> str:
    parts: list[str] = []
    for item in contents:
        text = getattr(item, "text", None)
        if isinstance(text, str):
            parts.append(text)
        elif getattr(item, "blob", None) is not None:
            parts.append("[binary resource]")
        else:
            parts.append("[resource]")
    result = "\n".join(parts)
    if len(result) > CONTENT_LIMIT:
        result = result[:CONTENT_LIMIT] + TRUNCATED
    return result
```

- [ ] **Step 4: 资源发现与调用**

- `McpToolInfo` 增加 `kind: str = "tool"`、`uri: str = ""`。
- 增加 `_build_resources(self, server, raw_resources, trusted) -> list[McpToolInfo]`：名字 `res_<name>`（name 为空用 uri），无参 schema，`read_only=True`、`trusted=trusted`，描述含名称与 URI。
- `_serve_session` 在 `list_tools` 后尝试 `list_resources`，异常时资源为空；工具信息与资源信息合并安装。
- `call()` 按 `info.kind` 分支：resource 调用 `session.read_resource(info.uri)` 并用 `flatten_resource_contents(result.contents)`；tool 保持原逻辑。

- [ ] **Step 5: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: 跑桌面端测试**

Run: `cd desktop && npm test`
Expected: 63 个测试全部 PASS。

- [ ] **Step 7: 提交**

```bash
git add src/mini_agent/tools/mcp_tools.py src/mini_agent/tools/mcp.py \
  tests/tools/test_mcp_tools.py tests/tools/test_mcp.py \
  docs/superpowers/specs/2026-12-03-mcp-resources-design.md \
  docs/superpowers/plans/2026-12-03-mcp-resources.md
git commit -m "feat: MCP resources 作为只读工具"
```

---

## 自审记录

- **Spec 覆盖**：发现、命名、调用、扁平化、信任与生命周期均在一个任务内覆盖。
- **类型一致性**：`kind` 与 `uri` 默认值兼容既有构造。
- **Review Focus 对应**：五项各有测试或现有用例。
- **比例**：单任务与变更规模相当。
