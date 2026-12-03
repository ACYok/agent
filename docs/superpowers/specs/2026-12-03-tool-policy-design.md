# 工具策略与 MCP 注解驱动审批（短设计）

- 日期：2026-12-03
- 状态：方案已确认，待实施

## 意图

把“哪些工具可以自动放行”从审批模块里的硬编码名字表，改为工具自身携带的策略；MCP 工具的策略来自服务器声明的注解。新增工具时只需声明策略，不必修改审批代码。

## 目标

- `Tool` 增加 `read_only`、`destructive` 两个字段（默认 `False`）。
- 内置工具显式声明：计算器、查时间、列目录、读文件为只读；写文件、编辑、执行命令保持需要审批。
- `McpToolInfo` 增加同样两个字段；`McpManager` 从 `annotations.readOnlyHint` / `destructiveHint` 映射。
- `ApprovalGate` 改为依据工具策略判断：`read_only and not destructive` 自动放行，其余弹审批。
- 删除 `AUTO_APPROVED` 名字表。

## 非目标

- 不引入服务器信任级别。
- 不改桌面端 UI（审批弹窗不新增展示）。
- 不改 MCP 传输、重连、能力范围。
- 不改会话放行（`allow_session`）与命令放行语义。
- 不改 wire 协议字段。

## 设计

```python
@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    func: Callable[..., object]
    read_only: bool = False
    destructive: bool = False
```

审批判断：

```python
if tool is not None and tool.read_only and not tool.destructive:
    return True
```

`turn.py` 在构造 approval 回调时把当前工具传进去：

```python
approval=lambda call: deps.approvals.request(
    session_id, call, cancel_event, registry.get(call.name)
)
```

MCP 注解映射放在 `tools/mcp_tools.py` 的纯函数里，便于单测：

```python
def tool_annotations(raw: object) -> tuple[bool, bool]:
    # 返回 (read_only, destructive)；缺失注解返回 (False, False)
```

## 安全说明

MCP 注解由服务器自报，恶意服务器可以谎称只读。当前仅支持用户本机配置的 stdio 服务器，与用户自己安装的命令同等信任，风险可接受。接入远程 MCP 前必须增加“服务器信任级别”，不能直接相信注解。

## 文件改动

- `src/mini_agent/tools/registry.py`：`Tool` 字段、`get(name)`
- `src/mini_agent/tools/builtin.py`：只读声明
- `src/mini_agent/tools/workspace.py`：`list_dir` / `read_file` 只读声明
- `src/mini_agent/tools/mcp_tools.py`：`tool_annotations`
- `src/mini_agent/tools/mcp.py`：`McpToolInfo` 字段与映射
- `src/mini_agent/tools/source.py`：`McpToolSource` 传递策略
- `apps/bridge/approvals.py`：按策略审批，删除 `AUTO_APPROVED`
- `apps/bridge/turn.py`：传入当前工具
- 测试：`tests/tools/test_mcp_tools.py`、`tests/tools/test_source.py`、`tests/apps/bridge/fakes.py`、`tests/apps/bridge/test_mcp_service.py`

## 验收

- 只读且非破坏性的工具自动放行；破坏性或未知工具弹审批。
- MCP 无注解的工具仍弹审批；`destructiveHint=True` 覆盖 `readOnlyHint=True`。
- 内置读取类工具行为不变，写入/执行仍需审批。
- Python 与桌面端全量测试通过，数量不减少。
