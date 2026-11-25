# Mini Agent 骨架实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 `D:\studyspace\agent` 搭建一个可运行、按 harness 部件分层的 mini agent 骨架（DeepSeek / OpenAI 兼容接口），用于学习 agent 组成原理。

**Architecture:** 手写 tool-use 循环（`core/agent.py`），内部消息格式与厂商格式分离（`llm/client.py` 负责翻译），工具经注册表统一暴露给模型（`tools/`），上下文由 `context/conversation.py` 管理，入口与展示在 `main.py`。不引入任何 agent 框架。

**Tech Stack:** Python 3.10+、`openai`（指向 DeepSeek 的 OpenAI 兼容端点）、`python-dotenv`、`pytest`。

**Spec:** `docs/superpowers/specs/2026-11-25-mini-agent-skeleton-design.md`

## Global Constraints

- Python 3.10+；同步实现、不做流式、不使用异步。
- 运行时依赖仅 `openai`、`python-dotenv`；开发依赖仅 `pytest`。
- 模型配置全部来自环境变量：`DEEPSEEK_API_KEY`（必填）、`DEEPSEEK_BASE_URL`（默认 `https://api.deepseek.com/v1`）、`DEEPSEEK_MODEL`（默认 `deepseek-chat`）、`MAX_STEPS`（默认 `8`）。
- 手写循环，不引入 agent 框架。
- 工具只有两个且无副作用：`calculator`（ast 白名单求值，禁止 `eval`）、`get_current_time`。
- `core/` 不做 I/O；工具调用展示通过 `on_event` 回调交给 `main.py`。
- 除 Task 6 的真实联调外，所有测试必须离线通过。
- 工作目录 `D:\studyspace\agent`（Windows / Git Bash）；测试命令统一用 `python -m pytest`（保证项目根在 `sys.path`）。

## Review Focus

以下是规格隐含、但最容易让使用者踩坑的输入/场景，各自的对应用例放在拥有该代码的任务里：

1. 模型在同一条回复里返回多个 `tool_calls` —— 应按顺序全部执行并全部回填（Task 5）。
2. 模型返回的 `tool_call.arguments` 是非法 JSON 或空串 —— 应视为空参数 `{}`，不让解析崩掉（Task 4）。
3. 工具函数返回非字符串（如数字）—— 应统一转成字符串回填给模型（Task 3）。
4. 模型返回无文本且无工具调用 —— `AgentResult.text` 应为空字符串而非 `None`（Task 5）。
5. REPL 中用户输入空行或 `exit`/`quit` —— 空行跳过、退出命令结束进程（Task 6 验证步骤）。

---

## 文件结构

| 文件 | 职责 |
|---|---|
| `config.py` | `Settings` 数据类；从环境变量读取配置 |
| `prompts.py` | `SYSTEM_PROMPT` 系统指令 |
| `core/types.py` | `Message` / `ToolCall` / `LLMResponse` / `AgentResult` |
| `core/agent.py` | `Agent` 主循环 |
| `llm/client.py` | `LLMClient` 接口、`to_wire_messages`、`parse_message`、`OpenAICompatClient` |
| `tools/registry.py` | `Tool` 数据类、`ToolRegistry`（注册 / schema 生成 / 执行） |
| `tools/builtin.py` | `calculator`、`get_current_time`、`create_builtin_registry` |
| `context/conversation.py` | `Conversation` 对话历史 |
| `main.py` | CLI 入口与交互循环 |
| `tests/test_config.py` | 配置测试 |
| `tests/test_conversation.py` | 上下文测试 |
| `tests/test_tools.py` | 工具与注册表测试 |
| `tests/test_client_mapping.py` | 内部格式 ↔ OpenAI wire 格式测试 |
| `tests/test_agent_loop.py` | FakeLLM 驱动的循环测试 |
| `requirements.txt` / `.env.example` / `.gitignore` / `README.md` | 工程配套 |

---

### Task 1: 项目骨架与配置

**Files:**
- Create: `.gitignore`、`requirements.txt`、`.env.example`、`config.py`、`tests/test_config.py`
- Create（空标记文件）: `core/__init__.py`、`llm/__init__.py`、`tools/__init__.py`、`context/__init__.py`

**Interfaces:**
- Produces: `Settings(api_key: str, base_url: str, model: str, max_steps: int)`（frozen dataclass）；`load_settings() -> Settings`（只读 `os.environ`，不加载 `.env`——`.env` 由 `main.py` 负责加载）

- [ ] **Step 1: 初始化工程**

```bash
git init
```

写入以下文件：

`.gitignore`
```
.env
__pycache__/
*.pyc
.pytest_cache/
.venv/
```

`requirements.txt`
```
openai>=1.40
python-dotenv>=1.0
pytest>=8.0
```

`.env.example`
```
DEEPSEEK_API_KEY=your-key-here
DEEPSEEK_BASE_URL=https://api.deepseek.com/v1
DEEPSEEK_MODEL=deepseek-chat
MAX_STEPS=8
```

并创建四个空的包标记文件：`core/__init__.py`、`llm/__init__.py`、`tools/__init__.py`、`context/__init__.py`。

安装依赖（后续任务测试需要 `pytest` 与 `openai`）：

```bash
pip install -r requirements.txt
```

- [ ] **Step 2: 写失败的配置测试**

`tests/test_config.py`
```python
import pytest

from config import Settings, load_settings


def test_defaults(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.delenv("DEEPSEEK_BASE_URL", raising=False)
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)
    monkeypatch.delenv("MAX_STEPS", raising=False)
    assert load_settings() == Settings(
        api_key="test-key",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-chat",
        max_steps=8,
    )


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("DEEPSEEK_MODEL", "local-model")
    monkeypatch.setenv("MAX_STEPS", "3")
    assert load_settings() == Settings(
        api_key="k",
        base_url="http://localhost:11434/v1",
        model="local-model",
        max_steps=3,
    )


def test_missing_api_key_raises(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ValueError):
        load_settings()
```

- [ ] **Step 3: 运行测试确认失败**

Run: `python -m pytest tests/test_config.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'config'`）

- [ ] **Step 4: 实现 `config.py`**

```python
import os
from dataclasses import dataclass

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"
DEFAULT_MAX_STEPS = 8


@dataclass(frozen=True)
class Settings:
    api_key: str
    base_url: str
    model: str
    max_steps: int


def load_settings() -> Settings:
    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        raise ValueError("缺少环境变量 DEEPSEEK_API_KEY，请在 .env 中配置")
    return Settings(
        api_key=api_key,
        base_url=os.environ.get("DEEPSEEK_BASE_URL", DEFAULT_BASE_URL),
        model=os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL),
        max_steps=int(os.environ.get("MAX_STEPS", DEFAULT_MAX_STEPS)),
    )
```

- [ ] **Step 5: 运行测试确认通过**

Run: `python -m pytest tests/test_config.py -v`
Expected: 3 passed

- [ ] **Step 6: 提交**

```bash
git add .gitignore requirements.txt .env.example config.py tests/test_config.py core/__init__.py llm/__init__.py tools/__init__.py context/__init__.py docs/
git commit -m "chore: scaffold project and add env-based config"
```

---

### Task 2: 内部数据模型与对话上下文

**Files:**
- Create: `core/types.py`
- Create: `context/conversation.py`
- Test: `tests/test_conversation.py`

**Interfaces:**
- Produces:
  - `ToolCall(id: str, name: str, arguments: dict)`
  - `Message(role: Literal["system","user","assistant","tool"], content: str | None = None, tool_calls: list[ToolCall] = [], tool_call_id: str | None = None)`
  - `LLMResponse(text: str | None, tool_calls: list[ToolCall] = [])`
  - `AgentResult(text: str, steps: int, stop_reason: Literal["completed","max_steps"])`
  - `Conversation`：属性 `messages: list[Message]`；方法 `add_user(text: str) -> None`、`add_assistant(text: str | None, tool_calls: list[ToolCall] | None = None) -> None`、`add_tool_result(tool_call_id: str, content: str) -> None`

- [ ] **Step 1: 写失败的上下文测试**

`tests/test_conversation.py`
```python
from context.conversation import Conversation
from core.types import Message, ToolCall


def test_add_user():
    conversation = Conversation()
    conversation.add_user("你好")
    assert conversation.messages == [Message(role="user", content="你好")]


def test_add_assistant_with_tool_calls():
    conversation = Conversation()
    call = ToolCall(id="call_1", name="calculator", arguments={"expression": "1+1"})
    conversation.add_assistant(None, tool_calls=[call])
    assert conversation.messages == [
        Message(role="assistant", content=None, tool_calls=[call])
    ]


def test_add_assistant_plain_text():
    conversation = Conversation()
    conversation.add_assistant("好的")
    assert conversation.messages == [Message(role="assistant", content="好的")]


def test_add_tool_result():
    conversation = Conversation()
    conversation.add_tool_result("call_1", "2")
    assert conversation.messages == [
        Message(role="tool", content="2", tool_call_id="call_1")
    ]


def test_messages_preserve_order():
    conversation = Conversation()
    conversation.add_user("q")
    conversation.add_assistant(None, tool_calls=[ToolCall(id="c1", name="t", arguments={})])
    conversation.add_tool_result("c1", "r")
    conversation.add_assistant("a")
    assert [m.role for m in conversation.messages] == ["user", "assistant", "tool", "assistant"]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_conversation.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'core.types'`）

- [ ] **Step 3: 实现 `core/types.py` 与 `context/conversation.py`**

`core/types.py`：按 Interfaces 定义四个 dataclass；`list` 字段用 `field(default_factory=list)`，`Message.content` 保持 `str | None`。

`context/conversation.py`：

```python
from core.types import Message, ToolCall


class Conversation:
    def __init__(self) -> None:
        self.messages: list[Message] = []

    def add_user(self, text: str) -> None:
        self.messages.append(Message(role="user", content=text))

    def add_assistant(self, text: str | None, tool_calls: list[ToolCall] | None = None) -> None:
        self.messages.append(
            Message(role="assistant", content=text, tool_calls=list(tool_calls or []))
        )

    def add_tool_result(self, tool_call_id: str, content: str) -> None:
        self.messages.append(
            Message(role="tool", content=content, tool_call_id=tool_call_id)
        )
```

在 `Conversation` 类内留一行注释：生产环境的上下文裁剪/压缩应加在这里。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_conversation.py -v`
Expected: 5 passed

- [ ] **Step 5: 提交**

```bash
git add core/types.py context/conversation.py tests/test_conversation.py
git commit -m "feat: add internal message types and conversation history"
```

---

### Task 3: 工具注册表与内置工具

**Files:**
- Create: `tools/registry.py`
- Create: `tools/builtin.py`
- Test: `tests/test_tools.py`

**Interfaces:**
- Produces:
  - `Tool(name: str, description: str, parameters: dict, func: Callable[..., object])`
  - `ToolRegistry.register(tool: Tool) -> None`；`ToolRegistry.specs() -> list[dict]`；`ToolRegistry.execute(name: str, arguments: dict) -> str`
  - `calculator(expression: str) -> str`；`get_current_time() -> str`；`create_builtin_registry() -> ToolRegistry`
- 行为约定：
  - `specs()` 每项形状：`{"type": "function", "function": {"name", "description", "parameters"}}`
  - `execute` 遇未知工具返回 `f"工具不存在: {name}"`
  - `execute` 捕获任何 `Exception`，返回 `f"工具执行出错: {exc}"`
  - `func` 的返回值一律 `str(...)` 后回填

- [ ] **Step 1: 写失败的工具测试**

`tests/test_tools.py`
```python
import re

import pytest

from tools.builtin import calculator, create_builtin_registry, get_current_time
from tools.registry import Tool, ToolRegistry


def _echo_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        Tool(
            name="echo",
            description="回显文本",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            func=lambda text: text,
        )
    )
    return registry


def test_specs_shape():
    registry = ToolRegistry()
    registry.register(
        Tool(
            name="echo",
            description="回显文本",
            parameters={"type": "object", "properties": {}, "required": []},
            func=lambda: "",
        )
    )
    assert registry.specs() == [
        {
            "type": "function",
            "function": {
                "name": "echo",
                "description": "回显文本",
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        }
    ]


def test_execute_dispatches_with_arguments():
    assert _echo_registry().execute("echo", {"text": "嗨"}) == "嗨"


def test_execute_unknown_tool():
    assert "工具不存在" in ToolRegistry().execute("nope", {})


def test_execute_catches_exceptions():
    registry = ToolRegistry()
    registry.register(
        Tool(name="boom", description="", parameters={}, func=lambda: 1 / 0)
    )
    assert "工具执行出错" in registry.execute("boom", {})


def test_execute_stringifies_result():
    registry = ToolRegistry()
    registry.register(Tool(name="num", description="", parameters={}, func=lambda: 3.5))
    assert registry.execute("num", {}) == "3.5"


def test_calculator_arithmetic():
    assert calculator("123*456") == "56088"
    assert calculator("(2+3)*4") == "20"
    assert calculator("7/2") == "3.5"
    assert calculator("-2 ** 3") == "-8"


def test_calculator_rejects_unsafe_input():
    with pytest.raises(ValueError):
        calculator("__import__('os').system('dir')")
    with pytest.raises(ValueError):
        calculator("1+")


def test_get_current_time_format():
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", get_current_time())


def test_create_builtin_registry():
    names = {spec["function"]["name"] for spec in create_builtin_registry().specs()}
    assert names == {"calculator", "get_current_time"}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_tools.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'tools.registry'`）

- [ ] **Step 3: 实现 `tools/registry.py` 与 `tools/builtin.py`**

`tools/registry.py` 要点：
- `Tool` 用 dataclass；`ToolRegistry` 内部用 `dict[str, Tool]` 存储，重名注册直接覆盖。
- `specs()` 按 Interfaces 的形状生成列表，`parameters` 原样透传。
- `execute()` 找不到名字 → 返回错误字符串；调用 `tool.func(**arguments)` → `str(result)`；`try/except Exception` 包住调用。

`tools/builtin.py` 要点：
- `calculator(expression)`：`ast.parse(expression, mode="eval")`；递归遍历，**只允许** `Expression`、`BinOp`、`UnaryOp`（仅一元 `-`/`+`）、`Constant`（int/float）、运算符 `Add/Sub/Mult/Div/FloorDiv/Mod/Pow`；其余节点或运算符一律 `raise ValueError("不支持的表达式")`；`ast.parse` 抛出的 `SyntaxError` 转成 `ValueError`。返回 `str(result)`。
- `get_current_time()`：`datetime.now().strftime("%Y-%m-%d %H:%M:%S")`。
- `create_builtin_registry()`：注册两个 `Tool`，`parameters` 分别为
  - calculator：`{"type": "object", "properties": {"expression": {"type": "string", "description": "四则运算表达式，如 (2+3)*4"}}, "required": ["expression"]}`
  - get_current_time：`{"type": "object", "properties": {}, "required": []}`

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_tools.py -v`
Expected: 9 passed

- [ ] **Step 5: 提交**

```bash
git add tools/registry.py tools/builtin.py tests/test_tools.py
git commit -m "feat: add tool registry and builtin demo tools"
```

---

### Task 4: 模型客户端与格式转换

**Files:**
- Create: `llm/client.py`
- Test: `tests/test_client_mapping.py`

**Interfaces:**
- Produces:
  - `LLMClient` Protocol：`complete(messages: list[Message], tools: list[dict]) -> LLMResponse`
  - `to_wire_messages(messages: list[Message]) -> list[dict]`
  - `parse_message(text: str | None, raw_tool_calls: list | None) -> LLMResponse`
  - `OpenAICompatClient(api_key: str, base_url: str, model: str)`，方法 `complete(...)`
- Wire 映射约定：
  - `system`/`user` → `{"role": ..., "content": ...}`
  - `assistant` 无工具调用 → `{"role": "assistant", "content": ...}`
  - `assistant` 有工具调用 → `content` 原样（可为 `None`）+ `tool_calls: [{"id", "type": "function", "function": {"name", "arguments": json.dumps(args, ensure_ascii=False)}}]`
  - `tool` → `{"role": "tool", "tool_call_id": ..., "content": ...}`
- `parse_message` 约定：`arguments` 为空串或非法 JSON 时，取 `{}`，不得抛异常。

- [ ] **Step 1: 写失败的格式转换测试**

`tests/test_client_mapping.py`
```python
import json
from types import SimpleNamespace

from core.types import Message, ToolCall
from llm.client import parse_message, to_wire_messages


def _raw_call(call_id: str, name: str, arguments: str):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def test_to_wire_messages_basic_roles():
    messages = [
        Message(role="system", content="你是助手"),
        Message(role="user", content="现在几点"),
        Message(role="assistant", content="我查一下"),
        Message(role="tool", content="15:30", tool_call_id="call_1"),
    ]
    assert to_wire_messages(messages) == [
        {"role": "system", "content": "你是助手"},
        {"role": "user", "content": "现在几点"},
        {"role": "assistant", "content": "我查一下"},
        {"role": "tool", "tool_call_id": "call_1", "content": "15:30"},
    ]


def test_to_wire_messages_assistant_tool_calls():
    call = ToolCall(id="call_1", name="calculator", arguments={"expression": "1+1"})
    wire = to_wire_messages([Message(role="assistant", content=None, tool_calls=[call])])
    assert wire == [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "calculator",
                        "arguments": json.dumps({"expression": "1+1"}, ensure_ascii=False),
                    },
                }
            ],
        }
    ]


def test_parse_message_plain_text():
    assert parse_message("你好", None).text == "你好"
    assert parse_message("你好", None).tool_calls == []


def test_parse_message_with_tool_calls():
    response = parse_message(
        None,
        [_raw_call("call_1", "calculator", '{"expression": "1+2"}')],
    )
    assert response.text is None
    assert response.tool_calls == [
        ToolCall(id="call_1", name="calculator", arguments={"expression": "1+2"})
    ]


def test_parse_message_invalid_arguments_becomes_empty_dict():
    response = parse_message(None, [_raw_call("call_1", "calculator", "{oops")])
    assert response.tool_calls[0].arguments == {}

    response = parse_message(None, [_raw_call("call_2", "calculator", "")])
    assert response.tool_calls[0].arguments == {}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_client_mapping.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'llm.client'`）

- [ ] **Step 3: 实现 `llm/client.py`**

要点：
- 顶部 `from openai import OpenAI`；文件头注释里放一段等价的裸 HTTP 请求/响应 JSON 示例（教学用，不执行）。
- `LLMClient` 用 `typing.Protocol` 定义。
- `to_wire_messages`、`parse_message` 按上面的映射约定实现；`parse_message` 对 `raw.function.arguments` 做 `json.loads(arguments or "{}")`，捕获 `json.JSONDecodeError` 后取 `{}`。
- `OpenAICompatClient.__init__` 保存 `model`，创建 `OpenAI(api_key=api_key, base_url=base_url)`；`complete()` 调 `self._client.chat.completions.create(model=self.model, messages=to_wire_messages(messages), tools=tools or None)`，取 `completion.choices[0].message`，交给 `parse_message(message.content, message.tool_calls)`。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_client_mapping.py -v`
Expected: 5 passed

- [ ] **Step 5: 提交**

```bash
git add llm/client.py tests/test_client_mapping.py
git commit -m "feat: add LLM client with internal-to-wire message mapping"
```

---

### Task 5: 主循环 Agent

**Files:**
- Create: `core/agent.py`
- Test: `tests/test_agent_loop.py`

**Interfaces:**
- Consumes: `LLMClient`（Task 4）、`ToolRegistry`（Task 3）、`Conversation` / `Message` / `ToolCall` / `LLMResponse` / `AgentResult`（Task 2）
- Produces: `Agent(llm: LLMClient, tools: ToolRegistry, system_prompt: str, max_steps: int = 8, on_event: Callable[[str], None] | None = None)`；`Agent.run(user_input: str, conversation: Conversation) -> AgentResult`
- 行为约定：
  - 每次调用模型时，实际传入的消息是 `[Message(role="system", content=self.system_prompt)] + conversation.messages`
  - 事件字符串精确为：`f"调用工具 {call.name}({call.arguments})"` 和 `f"工具结果: {result}"`
  - 模型无工具调用时，`AgentResult.text = response.text or ""`
  - 达到步数上限返回 `AgentResult("已达到最大步数限制，任务未完成", max_steps, "max_steps")`

- [ ] **Step 1: 写失败的循环测试**

`tests/test_agent_loop.py`
```python
from context.conversation import Conversation
from core.agent import Agent
from core.types import LLMResponse, ToolCall
from tools.builtin import create_builtin_registry
from tools.registry import Tool, ToolRegistry


class FakeLLM:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def complete(self, messages, tools):
        self.calls.append(list(messages))
        return self._responses.pop(0)


def _agent(responses, max_steps=8, on_event=None):
    return Agent(
        llm=FakeLLM(responses),
        tools=create_builtin_registry(),
        system_prompt="系统提示",
        max_steps=max_steps,
        on_event=on_event,
    )


def test_returns_text_when_no_tool_calls():
    agent = _agent([LLMResponse("你好", [])])
    conversation = Conversation()
    result = agent.run("嗨", conversation)
    assert result.text == "你好"
    assert result.steps == 1
    assert result.stop_reason == "completed"


def test_empty_text_becomes_empty_string():
    agent = _agent([LLMResponse(None, [])])
    result = agent.run("嗨", Conversation())
    assert result.text == ""
    assert result.stop_reason == "completed"


def test_executes_tool_and_feeds_result_back():
    agent = _agent(
        [
            LLMResponse(None, [ToolCall(id="c1", name="calculator", arguments={"expression": "123*456"})]),
            LLMResponse("答案是 56088", []),
        ]
    )
    conversation = Conversation()
    result = agent.run("帮我算 123*456", conversation)
    assert result.text == "答案是 56088"
    assert result.steps == 2
    assert [m.role for m in conversation.messages] == ["user", "assistant", "tool", "assistant"]
    assert conversation.messages[2].content == "56088"
    assert conversation.messages[2].tool_call_id == "c1"


def test_multiple_tool_calls_in_one_response():
    agent = _agent(
        [
            LLMResponse(
                None,
                [
                    ToolCall(id="c1", name="calculator", arguments={"expression": "1+1"}),
                    ToolCall(id="c2", name="calculator", arguments={"expression": "2+2"}),
                ],
            ),
            LLMResponse("结果分别是 2 和 4", []),
        ]
    )
    conversation = Conversation()
    agent.run("算两个", conversation)
    tool_messages = [m for m in conversation.messages if m.role == "tool"]
    assert [m.content for m in tool_messages] == ["2", "4"]
    assert [m.tool_call_id for m in tool_messages] == ["c1", "c2"]


def test_system_prompt_is_first_message_sent_to_llm():
    llm = FakeLLM([LLMResponse("ok", [])])
    agent = Agent(llm=llm, tools=create_builtin_registry(), system_prompt="系统提示")
    agent.run("嗨", Conversation())
    sent = llm.calls[0]
    assert sent[0].role == "system"
    assert sent[0].content == "系统提示"
    assert sent[1].role == "user"


def test_max_steps_stops_safely():
    responses = [
        LLMResponse(None, [ToolCall(id=f"c{i}", name="get_current_time", arguments={})])
        for i in range(3)
    ]
    agent = _agent(responses, max_steps=2)
    result = agent.run("一直查时间", Conversation())
    assert result.stop_reason == "max_steps"
    assert result.steps == 2


def test_on_event_reports_tool_call_and_result():
    events = []
    agent = _agent(
        [
            LLMResponse(None, [ToolCall(id="c1", name="calculator", arguments={"expression": "1+1"})]),
            LLMResponse("2", []),
        ],
        on_event=events.append,
    )
    agent.run("1+1", Conversation())
    assert events == ["调用工具 calculator({'expression': '1+1'})", "工具结果: 2"]


def test_tool_error_does_not_crash_loop():
    registry = ToolRegistry()
    registry.register(Tool(name="boom", description="", parameters={}, func=lambda: 1 / 0))
    agent = Agent(
        llm=FakeLLM(
            [
                LLMResponse(None, [ToolCall(id="c1", name="boom", arguments={})]),
                LLMResponse("工具失败了", []),
            ]
        ),
        tools=registry,
        system_prompt="系统提示",
    )
    conversation = Conversation()
    result = agent.run("试试", conversation)
    assert result.text == "工具失败了"
    assert "工具执行出错" in conversation.messages[2].content
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_agent_loop.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'core.agent'`）

- [ ] **Step 3: 实现 `core/agent.py`**

按 Interfaces 与规格 6.5 的伪代码实现 `Agent.run`；`on_event` 为 `None` 时跳过事件；其余逻辑照伪代码。注意：调用 `llm.complete` 时传入的是"系统消息 + 对话历史"的新列表，不修改 `conversation` 本身。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_agent_loop.py -v`
Expected: 8 passed

- [ ] **Step 5: 提交**

```bash
git add core/agent.py tests/test_agent_loop.py
git commit -m "feat: add agent loop with tool execution and event callback"
```

---

### Task 6: 入口、系统提示与真实联调

**Files:**
- Create: `prompts.py`
- Create: `main.py`
- Create: `README.md`

**Interfaces:**
- Consumes: `load_settings`（Task 1）、`OpenAICompatClient`（Task 4）、`Agent`（Task 5）、`Conversation`（Task 2）、`create_builtin_registry`（Task 3）
- Produces: 可运行的 CLI：`python main.py`

- [ ] **Step 1: 写 `prompts.py`**

```python
SYSTEM_PROMPT = (
    "你是一个简洁、可靠的助手。"
    "当用户询问当前时间或需要精确计算时，必须调用对应的工具，不要凭空猜测。"
    "拿到工具结果后，用中文直接回答用户。不要编造工具没有返回的信息。"
)
```

- [ ] **Step 2: 写 `main.py`**

```python
from dotenv import load_dotenv

from config import load_settings
from context.conversation import Conversation
from core.agent import Agent
from llm.client import OpenAICompatClient
from prompts import SYSTEM_PROMPT
from tools.builtin import create_builtin_registry


def main() -> None:
    load_dotenv()
    settings = load_settings()
    client = OpenAICompatClient(
        api_key=settings.api_key,
        base_url=settings.base_url,
        model=settings.model,
    )
    agent = Agent(
        llm=client,
        tools=create_builtin_registry(),
        system_prompt=SYSTEM_PROMPT,
        max_steps=settings.max_steps,
        on_event=print,
    )
    conversation = Conversation()

    print("Mini Agent 已启动。输入 exit 退出。")
    while True:
        try:
            user_input = input("你> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if user_input in {"exit", "quit"}:
            break
        if not user_input:
            continue
        try:
            result = agent.run(user_input, conversation)
            print(f"助手> {result.text}")
        except Exception as exc:
            print(f"出错了: {exc}（本轮已中断，可以继续输入）")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: 写 `README.md`**

至少包含：安装依赖、复制 `.env.example` 为 `.env` 并填 key、运行方式、测试命令，以及"目录 ↔ 组成部件"对照表（`main.py` 入口 / `config.py` 配置 / `prompts.py` 指令 / `core/types.py` 数据模型 / `core/agent.py` 循环 / `llm/client.py` 模型客户端与适配 / `tools/registry.py` 工具注册与执行 / `tools/builtin.py` 演示工具 / `context/conversation.py` 状态与上下文）。

- [ ] **Step 4: 安装依赖并跑全量离线测试**

Run: `pip install -r requirements.txt`
Run: `python -m pytest -q`
Expected: 全部通过（约 30 个用例）

- [ ] **Step 5: 真实联调（需要 DeepSeek key）**

```bash
cp .env.example .env
```

在 `.env` 中填入真实 `DEEPSEEK_API_KEY`，然后运行 `python main.py`，依次验证：

1. 输入"现在几点了？" → 应打印 `调用工具 get_current_time({})` 与工具结果，回答含时间。
2. 输入"帮我算 123*456" → 应打印 `调用工具 calculator(...)`，回答包含 `56088`。
3. 输入"再乘 2" → 回答应基于上一轮结果继续计算（多轮上下文生效）。
4. 直接回车（空行）→ 不报错、继续等待输入。
5. 输入 `exit` → 进程正常退出。

- [ ] **Step 6: 提交**

```bash
git add prompts.py main.py README.md
git commit -m "feat: add CLI entry, system prompt and README"
```

---

## 完成标准

- `python -m pytest -q` 全部通过（离线）。
- `python main.py` 完成 Task 6 Step 5 的 5 项真实联调。
- 目录结构与设计文档 6.1 一致；换模型只需替换 `llm/client.py` 中的实现类。
