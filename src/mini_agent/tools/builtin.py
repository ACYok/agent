import ast
import operator
from datetime import datetime

from mini_agent.tools.registry import Tool, ToolRegistry

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.USub: operator.neg, ast.UAdd: operator.pos}


def _evaluate(node: ast.AST) -> int | float:
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)
    ):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_evaluate(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_evaluate(node.left), _evaluate(node.right))
    raise ValueError("不支持的表达式")


def calculator(expression: str) -> str:
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError("表达式无效") from exc
    return str(_evaluate(tree))


def get_current_time() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def create_builtin_tools() -> list[Tool]:
    return [
        Tool(
            name="calculator",
            description="计算四则运算表达式并返回结果",
            parameters={
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "四则运算表达式，如 (2+3)*4",
                    }
                },
                "required": ["expression"],
            },
            func=calculator,
            read_only=True,
        ),
        Tool(
            name="get_current_time",
            description="获取当前本地时间",
            parameters={"type": "object", "properties": {}, "required": []},
            func=get_current_time,
            read_only=True,
        ),
    ]


def create_builtin_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for tool in create_builtin_tools():
        registry.register(tool)
    return registry
