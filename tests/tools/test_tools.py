import re

import pytest

from mini_agent.tools.builtin import calculator, create_builtin_registry, get_current_time
from mini_agent.tools.registry import Tool, ToolRegistry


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


def test_builtin_tools_are_read_only():
    registry = create_builtin_registry()
    assert registry.get("calculator").read_only is True
    assert registry.get("get_current_time").read_only is True
    assert registry.get("calculator").destructive is False
