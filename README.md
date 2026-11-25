# Mini Agent

一个用 Python 手写的最小 agent 骨架，用于学习 agent 的组成原理。接 DeepSeek（OpenAI 兼容接口），不依赖任何 agent 框架。

## 目录 ↔ 组成部件

| 文件 | 对应部件 | 作用 |
|---|---|---|
| `main.py` | 入口 | 命令行交互：读输入 → 跑 agent → 打印回答 |
| `config.py` | 配置 | 从环境变量读取 base_url / api_key / model / max_steps |
| `prompts.py` | 指令 | 系统提示词：agent 的身份与边界 |
| `core/types.py` | 数据模型 | `Message` / `ToolCall` / `LLMResponse` / `AgentResult` |
| `core/agent.py` | 循环 | 调模型 → 执行工具 → 回填结果 → 再决策 |
| `llm/client.py` | 模型客户端 | 内部消息格式 ↔ OpenAI 兼容 wire 格式的翻译层 |
| `tools/registry.py` | 工具注册表 | 工具 schema 生成与执行分发 |
| `tools/builtin.py` | 演示工具 | `calculator`、`get_current_time` |
| `context/conversation.py` | 状态 / 上下文 | 对话历史管理 |

## 快速开始

```bash
pip install -r requirements.txt
cp .env.example .env
```

在 `.env` 中填入真实的 `DEEPSEEK_API_KEY`，然后运行：

```bash
python main.py
```

## 配置项

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | （必填） | 平台 API key |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 兼容接口地址 |
| `DEEPSEEK_MODEL` | `deepseek-chat` | 模型名 |
| `MAX_STEPS` | `8` | 单轮最多 tool-use 步数 |

## 测试

```bash
python -m pytest -q
```

全部用例离线运行（用假模型驱动循环），不需要网络或 key。

## 换模型 / 换平台

`llm/client.py` 是唯一接触厂商接口的文件。接其他 OpenAI 兼容平台只需改环境变量；接非兼容协议时，新增一个实现 `LLMClient` 的类即可，其他文件不动。
