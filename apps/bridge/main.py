import os
import sys
import threading
from typing import Iterable, Iterator, TextIO

from apps._bootstrap import fail_missing_dependency

try:
    from dotenv import load_dotenv

    from apps.bridge.protocol import decode_line, encode_line
    from apps.bridge.server import BridgeServer
    from apps.bridge.sessions import SessionStore
    from mini_agent.config.settings import load_settings
    from mini_agent.llm.client import OpenAICompatClient
    from mini_agent.prompts.loader import load_prompt
    from mini_agent.tools.mcp import McpManager
except ModuleNotFoundError as exc:
    fail_missing_dependency(exc)


class JsonLineWriter:
    def __init__(self, stream: TextIO) -> None:
        self._stream = stream
        self._lock = threading.Lock()

    def send(self, obj: dict) -> None:
        with self._lock:
            self._stream.write(encode_line(obj))
            self._stream.flush()


def iter_lines(stream: Iterable[str]) -> Iterator[str]:
    for line in stream:
        if line.strip():
            yield line


def main() -> None:
    print(f"[bridge] python={sys.executable}", file=sys.stderr, flush=True)
    load_dotenv()
    writer = JsonLineWriter(sys.stdout)
    try:
        settings = load_settings()
    except ValueError as exc:
        writer.send({"type": "error", "message": str(exc)})
        sys.exit(1)
    store = SessionStore(os.environ.get("AGENT_DB_PATH", "sessions.db"))
    llm = OpenAICompatClient(
        api_key=settings.api_key,
        base_url=settings.base_url,
        model=settings.model,
    )
    mcp_manager = McpManager(
        on_status=lambda servers: writer.send(
            {"type": "mcp.servers", "servers": servers}
        )
    )
    service = BridgeServer(
        store=store,
        llm=llm,
        emit=writer.send,
        system_prompt=os.environ.get("AGENT_SYSTEM_PROMPT") or load_prompt("system"),
        mcp_manager=mcp_manager,
        max_steps=settings.max_steps,
        trace_dir=os.environ.get("AGENT_TRACE_DIR"),
    )
    writer.send({"type": "ready"})
    for line in iter_lines(sys.stdin):
        try:
            request = decode_line(line)
        except ValueError as exc:
            writer.send({"type": "error", "message": f"无法解析的请求: {exc}"})
            continue
        if not isinstance(request, dict):
            writer.send(
                {"type": "error", "message": "无法解析的请求：必须是 JSON 对象"}
            )
            continue
        try:
            kind = request.get("type")
            if kind == "turn.start":
                service.start_turn(request)
            elif kind == "turn.cancel":
                service.cancel(request.get("session_id", ""))
            elif kind == "approval.response":
                service.respond_approval(request)
            elif kind == "mcp.reload":
                service.reload_mcp()
            else:
                service.handle(request)
        except Exception as exc:
            writer.send({"type": "error", "message": f"请求处理失败: {exc}"})


if __name__ == "__main__":
    main()
