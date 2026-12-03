import os
import signal
import subprocess
from functools import partial

from mini_agent.tools.registry import Tool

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


def _kill_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def run_command(root: str, command: str, timeout: float = TIMEOUT_SECONDS) -> str:
    options: dict = {}
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    process = subprocess.Popen(
        command,
        shell=True,
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **options,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(process)
        try:
            process.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        return f"命令超时（{timeout:g} 秒）"
    output = _decode(stdout) + _decode(stderr)
    if len(output) > OUTPUT_LIMIT:
        output = output[:OUTPUT_LIMIT] + TRUNCATED
    return f"退出码: {process.returncode}\n{output}"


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
