import asyncio
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mini_agent.tools.mcp_tools import (
    filtered_env,
    flatten_content,
    make_namespaced_name,
    mcp_schema_to_parameters,
    tool_annotations,
)

CONNECT_TIMEOUT = 15.0
CALL_TIMEOUT = 60.0
STOP_BUDGET = 2.0


class McpError(RuntimeError):
    pass


@dataclass
class McpToolInfo:
    namespaced: str
    server: str
    name: str
    description: str
    parameters: dict
    read_only: bool = False
    destructive: bool = False


@dataclass
class _ServerState:
    name: str
    config: dict
    thread: threading.Thread | None = None
    loop: asyncio.AbstractEventLoop | None = None
    session: ClientSession | None = None
    stop_event: asyncio.Event | None = None
    tools: list[McpToolInfo] = field(default_factory=list)
    ready: threading.Event = field(default_factory=threading.Event)
    stop_requested: threading.Event = field(default_factory=threading.Event)
    status: str = "connecting"
    error: str | None = None


class McpManager:
    def __init__(self, on_status: Callable[[list[dict]], None]) -> None:
        self._on_status = on_status
        self._lock = threading.Lock()
        self._reload_lock = threading.RLock()
        self._states: dict[str, _ServerState] = {}
        self._used_names: set[str] = set()

    def reload(self, configs: dict[str, dict]) -> None:
        with self._reload_lock:
            self.stop()
            with self._lock:
                self._used_names = set()
                self._states = {
                    name: _ServerState(name=name, config=dict(config))
                    for name, config in configs.items()
                }
                states = list(self._states.values())
            for state in states:
                if not state.config.get("enabled", True):
                    state.status = "disabled"
                    state.ready.set()
                    continue
                state.thread = threading.Thread(
                    target=self._run_server, args=(state,), daemon=True
                )
                state.thread.start()
            self._emit_status()

    def wait_ready(self, timeout: float = 20.0) -> None:
        with self._lock:
            states = list(self._states.values())
        end = time.monotonic() + timeout
        for state in states:
            remaining = max(0.0, end - time.monotonic())
            state.ready.wait(timeout=remaining)

    def tools(self) -> list[McpToolInfo]:
        with self._lock:
            states = list(self._states.values())
        return [
            info
            for state in states
            if state.status == "ready"
            for info in state.tools
        ]

    def status(self) -> list[dict]:
        with self._lock:
            states = list(self._states.values())
        result = []
        for state in states:
            entry = {
                "name": state.name,
                "status": state.status,
                "tools": len(state.tools),
            }
            if state.error:
                entry["error"] = state.error
            result.append(entry)
        return result

    def call(self, namespaced: str, arguments: dict) -> str:
        with self._lock:
            states = list(self._states.values())
        for state in states:
            for info in state.tools:
                if info.namespaced != namespaced:
                    continue
                if (
                    state.status != "ready"
                    or state.session is None
                    or state.loop is None
                ):
                    raise McpError(f"MCP 工具不可用: {namespaced}")
                future = asyncio.run_coroutine_threadsafe(
                    state.session.call_tool(info.name, arguments), state.loop
                )
                try:
                    result = future.result(timeout=CALL_TIMEOUT)
                except Exception as exc:
                    state.status = "error"
                    state.error = str(exc) or exc.__class__.__name__
                    self._emit_status()
                    raise McpError(f"MCP 调用失败: {exc}") from exc
                return flatten_content(result.content)
        raise McpError(f"MCP 工具不存在: {namespaced}")

    def stop(self) -> None:
        with self._reload_lock:
            with self._lock:
                states = list(self._states.values())
                self._states = {}
            deadline = time.monotonic() + STOP_BUDGET
            for state in states:
                state.stop_requested.set()
                loop = state.loop
                stop_event = state.stop_event
                if (
                    loop is not None
                    and stop_event is not None
                    and not loop.is_closed()
                ):
                    try:
                        loop.call_soon_threadsafe(stop_event.set)
                    except RuntimeError:
                        pass
                if state.thread is not None and state.thread.is_alive():
                    remaining = max(0.05, deadline - time.monotonic())
                    state.thread.join(timeout=remaining)

    def _emit_status(self) -> None:
        try:
            self._on_status(self.status())
        except Exception:
            pass

    def _build_tools(self, server: str, raw_tools: list) -> list[McpToolInfo]:
        infos: list[McpToolInfo] = []
        with self._lock:
            for raw in raw_tools:
                namespaced = make_namespaced_name(
                    server, getattr(raw, "name", ""), self._used_names
                )
                read_only, destructive = tool_annotations(raw)
                infos.append(
                    McpToolInfo(
                        namespaced=namespaced,
                        server=server,
                        name=getattr(raw, "name", ""),
                        description=getattr(raw, "description", "") or "",
                        parameters=mcp_schema_to_parameters(
                            getattr(raw, "inputSchema", None)
                        ),
                        read_only=read_only,
                        destructive=destructive,
                    )
                )
        return infos

    def _run_server(self, state: _ServerState) -> None:
        loop = asyncio.new_event_loop()
        state.loop = loop
        try:
            loop.run_until_complete(self._serve(state))
        except (Exception, asyncio.CancelledError) as exc:
            if state.stop_requested.is_set():
                return
            if state.status != "ready":
                state.status = "error"
                state.error = str(exc) or exc.__class__.__name__
                state.ready.set()
                self._emit_status()
        finally:
            try:
                loop.close()
            except Exception:
                pass

    async def _serve(self, state: _ServerState) -> None:
        state.stop_event = asyncio.Event()
        if state.stop_requested.is_set():
            return
        env = filtered_env(os.environ, state.config.get("env") or {})
        params = StdioServerParameters(
            command=str(state.config.get("command", "")),
            args=[str(arg) for arg in state.config.get("args") or []],
            env=env,
            cwd=os.getcwd(),
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await asyncio.wait_for(session.initialize(), timeout=CONNECT_TIMEOUT)
                listed = await asyncio.wait_for(
                    session.list_tools(), timeout=CONNECT_TIMEOUT
                )
                if state.stop_requested.is_set():
                    return
                state.session = session
                state.tools = self._build_tools(state.name, list(listed.tools))
                state.status = "ready"
                state.ready.set()
                self._emit_status()
                await state.stop_event.wait()
