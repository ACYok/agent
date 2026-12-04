from mcp.server.mcpserver import MCPServer

mcp = MCPServer("demo")


@mcp.tool()
def echo(text: str) -> str:
    """原样返回输入文本。"""
    return text


@mcp.tool()
def add(a: int, b: int) -> int:
    """返回两个整数之和。"""
    return a + b


if __name__ == "__main__":
    mcp.run()
