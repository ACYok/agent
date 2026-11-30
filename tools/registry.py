from dataclasses import dataclass
from typing import Callable


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    func: Callable[..., object]


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def specs(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in self._tools.values()
        ]

    def execute_result(self, name: str, arguments: dict) -> tuple[str, bool]:
        tool = self._tools.get(name)
        if tool is None:
            return f"工具不存在: {name}", False
        try:
            return str(tool.func(**arguments)), True
        except Exception as exc:
            return f"工具执行出错: {exc}", False

    def execute(self, name: str, arguments: dict) -> str:
        return self.execute_result(name, arguments)[0]
