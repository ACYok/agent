# Mini Agent 骨架设计（学习用 demo）

日期：2026-11-25
状态：待确认

## 1. 背景与目的

用户在学习 agent 原理，想要一个"生产级项目架构"的演示：模块划分像真实项目、部件边界清楚，但不需要日志、追踪、部署等运维层。目标是做一个**能真实运行的最小 agent**，通过它理解 agent 由哪些部件组成、部件之间怎么协作。

## 2. 目标

- **可运行**：接 DeepSeek（OpenAI 兼容接口），真实调用工具完成任务
- **架构清晰**：每个部件独立成文件/目录，读完目录就理解 agent 的组成
- **机制可见**：手写 tool-use 循环，不套任何 agent 框架
- **可替换**：模型客户端换平台只改一个文件；工具可增删
- **可离线测试**：核心循环和工具能用假模型测试，不依赖网络

## 3. 非目标

- 不做日志/追踪系统、监控、部署、多环境配置
- 不做流式输出、多 agent、RAG、长期记忆、会话持久化
- 不做权限审批 / 沙箱
- 不写业务逻辑（只放两个演示工具）
- 不做异步（同步实现，便于逐行读懂）

## 4. 约束

- Python 3.10+
- 模型：DeepSeek，OpenAI 兼容接口；`base_url` / `api_key` / `model` 全部通过环境变量配置，代码里不写死
- 运行时依赖只有 `openai` 和 `python-dotenv`；测试用 `pytest`
- 单 agent，命令行交互

## 5. 方案选择

- **方案一（采用）：按 harness 职责分层。** 每个组成部件占一个目录，换模型只动 `llm/`，加工具只动 `tools/`，改人格只动 `prompts.py`。循环保持一眼可读。
- 方案二：单文件教学版。学机制最快，但不展示"项目架构与组成"，与本次目的不符，弃。
- 方案三：事件驱动 / 插件式。扩展性强，但间接层会把"循环怎么转"藏起来，与学习目的相反，弃。

## 6. 架构

### 6.1 目录结构

```
agent/
├── main.py                  # CLI 入口：读输入 → 跑 agent → 打印回答
├── config.py                # 配置：从环境变量读取 base_url / api_key / model / max_steps
├── prompts.py               # 系统指令（agent 的身份、边界、输出规范）
├── llm/
│   ├── __init__.py
│   └── client.py            # LLMClient 接口 + OpenAICompatClient 实现（唯一碰 openai SDK 的地方）
├── core/
│   ├── __init__.py
│   ├── agent.py             # 主循环：调模型 → 执行工具 → 回填 → 再决策
│   └── types.py             # Message / ToolCall / LLMResponse / AgentResult 等内部数据结构
├── tools/
│   ├── __init__.py
│   ├── registry.py          # 工具注册表：schema 生成 + 执行分发 + 异常兜底
│   └── builtin.py           # 演示工具：calculator、get_current_time
├── context/
│   ├── __init__.py
│   └── conversation.py      # 对话历史管理：追加 user / assistant / tool 消息
├── tests/
│   ├── test_tools.py        # 工具与注册表测试（离线）
│   └── test_agent_loop.py   # 用 FakeLLM 测循环：终止、工具回填、最大步数
├── requirements.txt
├── .env.example
├── .gitignore               # 排除 .env、__pycache__ 等
└── README.md                # 运行说明 + "目录 ↔ 组成部件"对照表
```

### 6.2 内部数据模型（core/types.py）

内部格式与任何厂商无关，由 `llm/client.py` 负责翻译：

- `Message(role, content, tool_calls=None, tool_call_id=None)` — role ∈ {user, assistant, tool}
- `ToolCall(id, name, arguments: dict)`
- `LLMResponse(text: str | None, tool_calls: list[ToolCall])`
- `AgentResult(text, steps, stop_reason)` — stop_reason ∈ {completed, max_steps}

### 6.3 模型客户端（llm/client.py）

- 定义 `LLMClient` 接口（Protocol）：`complete(messages, tools) -> LLMResponse`
- `OpenAICompatClient` 实现：内部创建 `openai.OpenAI(api_key=..., base_url=...)`，负责
  - 内部 `Message` ↔ OpenAI wire 格式的双向转换（assistant 的 tool_calls、role="tool" 的结果消息）
  - 工具定义转成 `{"type": "function", "function": {...}}` 形式
- 文件头注释附一段等价的**裸 HTTP 请求/响应 JSON** 示例，教学用，不实际执行
- 换平台 = 新写一个实现类，其他文件不动

### 6.4 工具（tools/）

- `registry.py`：
  - `Tool(name, description, parameters: dict, func)`，`parameters` 是 JSON Schema
  - `ToolRegistry.register(tool)` / `specs() -> list` / `execute(name, arguments) -> str`
  - `execute` 统一捕获异常，返回 `"工具执行出错: ..."` 字符串回填给模型，不让进程崩
- `builtin.py`：
  - `calculator`：用 `ast` 白名单解析四则运算表达式（不用 `eval`）
  - `get_current_time`：返回当前本地时间字符串
  - 两个工具都无副作用，适合反复演示

### 6.5 主循环（core/agent.py）

```
Agent(llm, tools, system_prompt, max_steps=8, on_event=None).run(user_input, conversation) -> AgentResult

on_event 是可选回调（默认 None），core 不直接 print，由 main.py 传入打印函数

conversation.add_user(user_input)
for step in 1..max_steps:
    response = llm.complete(conversation.messages, tools.specs())
    if not response.tool_calls:
        conversation.add_assistant(response.text)
        return AgentResult(response.text, step, "completed")
    conversation.add_assistant(response.text, tool_calls=response.tool_calls)
    for call in response.tool_calls:
        on_event(f"调用工具 {call.name}({call.arguments})")
        result = tools.execute(call.name, call.arguments)
        on_event(f"工具结果: {result}")
        conversation.add_tool_result(call.id, result)
return AgentResult("已达到最大步数限制，任务未完成", max_steps, "max_steps")
```

### 6.6 上下文（context/conversation.py）

- 持有 `messages: list[Message]`
- 提供 `add_user` / `add_assistant` / `add_tool_result`
- 不做裁剪压缩（非目标），留一个明确的注释说明"生产环境在这里做上下文管理"

### 6.7 配置与入口

- `config.py`：`Settings`，从环境变量读取
  - `DEEPSEEK_API_KEY`（必填）
  - `DEEPSEEK_BASE_URL`（默认 `https://api.deepseek.com/v1`）
  - `DEEPSEEK_MODEL`（默认 `deepseek-chat`）
  - `MAX_STEPS`（默认 8）
  - 支持读取 `.env`（python-dotenv），`.env.example` 给出模板，`.gitignore` 排除 `.env`
- `main.py`：加载配置 → 组装 Agent 与工具 → 交互循环；每轮把工具调用与结果用简单 `print` 展示（这是交互输出，不是日志系统）
- `README.md`：安装、运行、目录 ↔ 组成部件对照表

## 7. 关键行为

- 模型不再请求工具 → 本轮结束，返回文本
- 工具抛异常 → 错误文本回填给模型，模型可自行修正或解释
- 模型接口本身失败（网络 / 鉴权 / 超时）→ `main.py` 捕获异常，打印友好提示后回到交互循环，不退出进程；`AgentResult` 不为此新增状态
- 达到 `max_steps` → 返回截断提示，stop_reason 标记
- 多轮对话：历史保留在同一进程内，支持"再乘 2"这类指代

## 8. 验收标准

1. `pip install -r requirements.txt` 后，配置好 key，`python main.py` 可交互
2. 问"现在几点"→ 模型调用 `get_current_time` → 回答含正确时间
3. 问"123*456"→ 模型调用 `calculator` → 回答 56088
4. 多轮上下文有效（基于上一轮结果继续问）
5. `pytest` 离线通过（FakeLLM，不联网）
6. 超过最大步数时能安全停止并提示

## 9. 留给 builder 的自由

- 系统提示词的具体措辞
- calculator 的具体实现细节（只要不用 eval）
- 变量与文件内的命名微调
- README 的具体文案

## 10. 构建前澄清（审查后，作者裁决）

- **工具调用的展示通道**：core 不直接 `print`，也不引入事件总线；`Agent` 接受可选的 `on_event` 回调，由 `main.py` 传入打印函数。理由：保持 core 无 I/O、机制仍然直白。
- **模型接口失败**：不在 `AgentResult` 增加 `error` 状态，`main.py` 在调用 `run()` 处捕获异常并继续 REPL。理由：错误边界收在入口层，core 保持简单。
- **验证方式**：环境中已有可用的 DeepSeek key，验收项 1~6 全部真实联调执行。
