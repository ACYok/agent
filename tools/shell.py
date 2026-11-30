import subprocess
from functools import partial

from tools.registry import Tool

TIMEOUT_SECONDS = 120.0
OUTPUT_LIMIT = 64_000
TRUNCATED = "\n…（已截断）"


def _decode(data: bytes) -> str:
    for encoding in ("utf-8", "gbk"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def run_command(root: str, command: str, timeout: float = TIMEOUT_SECONDS) -> str:
    try:
        completed = subprocess.run(
            command,
            shell=True,
            cwd=root,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return f"命令超时（{timeout:g} 秒）"
    output = _decode(completed.stdout) + _decode(completed.stderr)
    if len(output) > OUTPUT_LIMIT:
        output = output[:OUTPUT_LIMIT] + TRUNCATED
    return f"退出码: {completed.returncode}\n{output}"


def create_shell_tools(root: str) -> list[Tool]:
    return [
        Tool(
            name="run_command",
            description="在工作区目录下执行一条 shell 命令并返回输出",
            parameters={
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "要执行的完整命令",
                    }
                },
                "required": ["command"],
            },
            func=partial(run_command, root),
        )
    ]
