from typing import Callable, Protocol

from mini_agent.tools.mcp import McpManager
from mini_agent.tools.registry import Tool


class ToolSource(Protocol):
    def tools(self) -> list[Tool]: ...


class ToolListSource:
    def __init__(self, provider: Callable[[], list[Tool]]) -> None:
        self._provider = provider

    def tools(self) -> list[Tool]:
        return self._provider()


class McpToolSource:
    def __init__(self, manager: McpManager) -> None:
        self._manager = manager

    def tools(self) -> list[Tool]:
        return [
            Tool(
                name=info.namespaced,
                description=info.description,
                parameters=info.parameters,
                func=(
                    lambda namespaced: lambda **kwargs: self._manager.call(
                        namespaced, kwargs
                    )
                )(info.namespaced),
                read_only=info.read_only,
                destructive=info.destructive,
                trusted=info.trusted,
            )
            for info in self._manager.tools()
        ]
