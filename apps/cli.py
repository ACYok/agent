from apps._bootstrap import fail_missing_dependency

try:
    from dotenv import load_dotenv

    from mini_agent.config.settings import load_settings
    from mini_agent.context.conversation import Conversation
    from mini_agent.core.agent import Agent
    from mini_agent.llm.client import OpenAICompatClient
    from mini_agent.prompts.loader import load_prompt
    from mini_agent.tools.builtin import create_builtin_tools
    from mini_agent.tools.registry import ToolRegistry
    from mini_agent.tools.source import ToolListSource
except ModuleNotFoundError as exc:
    fail_missing_dependency(exc)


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
        tools=ToolRegistry.from_sources(ToolListSource(create_builtin_tools)),
        system_prompt=load_prompt("system"),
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
