import asyncio
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import httpx2
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import (
    create_mcp_http_client,
    streamable_http_client,
)

from mini_agent.tools.mcp_config import (
    McpConfigError,
    McpServerConfig,
    parse_server_config,
)
from mini_agent.tools.mcp_tools import (
    filtered_env,
    flatten_content,
    flatten_resource_contents,
    make_namespaced_name,
    mcp_schema_to_parameters,
    tool_annotations,
)

CONNECT_TIMEOUT = 15.0
CALL_TIMEOUT = 60.0
STOP_BUDGET = 2.0
RECONNECT_INITIAL = 1.0
RECONNECT_MAX = 30.0
HEALTH_INTERVAL = 30.0
HEALTH_TIMEOUT = 10.0
RESOURCE_LIST_TIMEOUT = 5.0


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
    trusted: bool = True
    kind: str = "tool"
    uri: str = ""


@dataclass
class _ServerState:
    name: str
    config: McpServerConfig | None
    thread: threading.Thread | None = None
    loop: asyncio.AbstractEventLoop | None = None
    client: Client | None = None
    protocol: str | None = None
    wake: asyncio.Event | None = None
    tools: list[McpToolInfo] = field(default_factory=list)
    ready: threading.Event = field(default_factory=threading.Event)
    stop_requested: threading.Event = field(default_factory=threading.Event)
    status: str = "connecting"
    error: str | None = None


class McpManager:
    def __init__(
        self,
        on_status: Callable[[list[dict]], None],
        *,
        connect_timeout: float = CONNECT_TIMEOUT,
        call_timeout: float = CALL_TIMEOUT,
        reconnect_initial: float = RECONNECT_INITIAL,
        reconnect_max: float = RECONNECT_MAX,
        health_interval: float = HEALTH_INTERVAL,
        health_timeout: float = HEALTH_TIMEOUT,
        resource_list_timeout: float = RESOURCE_LIST_TIMEOUT,
    ) -> None:
        self._on_status = on_status
        self._connect_timeout = connect_timeout
        self._call_timeout = call_timeout
        self._reconnect_initial = reconnect_initial
        self._reconnect_max = reconnect_max
        self._health_interval = health_interval
        self._health_timeout = health_timeout
        self._resource_list_timeout = resource_list_timeout
        self._lock = threading.Lock()
        self._reload_lock = threading.RLock()
        self._states: dict[str, _ServerState] = {}
        self._used_names: set[str] = set()

    def reload(self, configs: dict[str, object]) -> None:
        with self._reload_lock:
            self.stop()
            states: dict[str, _ServerState] = {}
            for name, raw in configs.items():
                try:
                    config = parse_server_config(name, raw)
                except McpConfigError as exc:
                    state = _ServerState(
                        name=name, config=None, status="error", error=str(exc)
                    )
                    state.ready.set()
                    states[name] = state
                    continue
                state = _ServerState(name=name, config=config)
                if not config.enabled:
                    state.status = "disabled"
                    state.ready.set()
                states[name] = state
            with self._lock:
                self._used_names = set()
                self._states = states
            for state in states.values():
                if state.config is None or not state.config.enabled:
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
            if state.protocol:
                entry["protocol"] = state.protocol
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
                    or state.client is None
                    or state.loop is None
                ):
                    raise McpError(f"MCP 工具不可用: {namespaced}")
                client = state.client
                if info.kind == "resource":
                    future = asyncio.run_coroutine_threadsafe(
                        client.read_resource(info.uri), state.loop
                    )
                else:
                    future = asyncio.run_coroutine_threadsafe(
                        client.call_tool(info.name, arguments), state.loop
                    )
                try:
                    result = future.result(timeout=self._call_timeout)
                except Exception as exc:
                    future.cancel()
                    self._mark_call_failure(state, client, exc)
                    raise McpError(f"MCP 调用失败: {exc}") from exc
                if info.kind == "resource":
                    return flatten_resource_contents(result.contents)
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
                self._wake_loop(state)
                if state.thread is not None and state.thread.is_alive():
                    remaining = max(0.05, deadline - time.monotonic())
                    state.thread.join(timeout=remaining)

    def _emit_status(self) -> None:
        try:
            self._on_status(self.status())
        except Exception:
            pass

    def _build_tools(
        self, server: str, raw_tools: list, trusted: bool
    ) -> list[McpToolInfo]:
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
                        trusted=trusted,
                    )
                )
        return infos

    def _build_resources(
        self, server: str, raw_resources: list, trusted: bool
    ) -> list[McpToolInfo]:
        infos: list[McpToolInfo] = []
        with self._lock:
            used = set(self._used_names)
            for raw in raw_resources:
                uri = getattr(raw, "uri", "")
                name = getattr(raw, "name", "") or str(uri)
                namespaced = make_namespaced_name(
                    server, f"res_{name}", used
                )
                description = getattr(raw, "description", "") or ""
                infos.append(
                    McpToolInfo(
                        namespaced=namespaced,
                        server=server,
                        name=str(name),
                        description=(
                            f"读取 MCP 资源 {name}（{uri}）{description}"
                        ).strip(),
                        parameters={"type": "object", "properties": {}},
                        read_only=True,
                        trusted=trusted,
                        kind="resource",
                        uri=str(uri),
                    )
                )
            self._used_names = used
        return infos

    def _mark_call_failure(
        self, state: _ServerState, client, exc: Exception
    ) -> bool:
        with self._lock:
            if state.client is not client:
                return False
            state.status = "error"
            state.error = str(exc) or exc.__class__.__name__
        self._emit_status()
        self._wake_loop(state)
        return True

    def _wake_loop(self, state: _ServerState) -> None:
        loop = state.loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(self._wake, state)
            except RuntimeError:
                pass

    def _run_server(self, state: _ServerState) -> None:
        loop = asyncio.new_event_loop()
        state.loop = loop
        try:
            loop.run_until_complete(self._serve_forever(state))
        except (Exception, asyncio.CancelledError) as exc:
            if not state.stop_requested.is_set():
                self._mark_disconnected(state, exc)
        finally:
            try:
                loop.close()
            except Exception:
                pass

    async def _serve_forever(self, state: _ServerState) -> None:
        delay = self._reconnect_initial
        while not state.stop_requested.is_set():
            failed = False
            try:
                await self._connect_once(state)
            except (Exception, asyncio.CancelledError) as exc:
                if state.stop_requested.is_set():
                    return
                failed = True
                self._mark_disconnected(state, exc)
            else:
                if state.stop_requested.is_set():
                    return
                delay = self._reconnect_initial
                self._mark_disconnected(state, "连接已断开，正在重连")
            await self._sleep_or_stop(state, delay)
            if failed:
                delay = min(delay * 2, self._reconnect_max)

    def _http_timeout(self) -> httpx2.Timeout:
        return httpx2.Timeout(
            connect=self._connect_timeout,
            read=self._call_timeout,
            write=self._connect_timeout,
            pool=self._connect_timeout,
        )

    async def _connect_once(self, state: _ServerState) -> None:
        if state.stop_requested.is_set():
            return
        config = state.config
        if config is None:
            return
        wake = asyncio.Event()
        with self._lock:
            state.wake = wake
        if config.transport == "stdio":
            env = filtered_env(os.environ, config.env)
            params = StdioServerParameters(
                command=config.command,
                args=list(config.args),
                env=env,
                cwd=os.getcwd(),
            )
            await self._run_client(state, config, stdio_client(params))
        else:
            async with create_mcp_http_client(
                headers=config.headers or None,
                timeout=self._http_timeout(),
            ) as http_client:
                await self._run_client(
                    state,
                    config,
                    streamable_http_client(config.url, http_client=http_client),
                )

    async def _run_client(
        self, state: _ServerState, config: McpServerConfig, transport
    ) -> None:
        client = Client(transport, mode="auto", cache=None)
        try:
            async with asyncio.timeout(self._connect_timeout):
                await client.__aenter__()
            await self._serve_session(state, config, client)
        finally:
            await client.__aexit__(None, None, None)

    async def _list_resources(self, client) -> list:
        try:
            result = await asyncio.wait_for(
                client.list_resources(),
                timeout=min(self._connect_timeout, self._resource_list_timeout),
            )
            return list(result.resources)
        except Exception:
            return []

    async def _serve_session(
        self, state: _ServerState, config: McpServerConfig, client: Client
    ) -> None:
        listed = await asyncio.wait_for(
            client.list_tools(), timeout=self._connect_timeout
        )
        if state.stop_requested.is_set():
            return
        tool_infos = self._build_tools(
            state.name, list(listed.tools), config.trusted
        )
        raw_resources = await self._list_resources(client)
        resource_infos = self._build_resources(
            state.name, raw_resources, config.trusted
        )
        infos = tool_infos + resource_infos
        with self._lock:
            state.client = client
            state.protocol = client.protocol_version
            state.tools = infos
            state.status = "ready"
            state.error = None
            state.ready.set()
        self._emit_status()
        await self._monitor(state, client)

    async def _monitor(self, state: _ServerState, client) -> None:
        while not state.stop_requested.is_set():
            try:
                await asyncio.wait_for(
                    client.list_tools(), timeout=self._health_timeout
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                raise RuntimeError(f"健康检查失败: {exc}") from exc
            try:
                await asyncio.wait_for(
                    state.wake.wait(), timeout=self._health_interval
                )
            except asyncio.TimeoutError:
                continue
            return

    def _mark_disconnected(self, state: _ServerState, reason) -> None:
        message = str(reason) or reason.__class__.__name__
        with self._lock:
            for info in state.tools:
                self._used_names.discard(info.namespaced)
            state.tools = []
            state.client = None
            state.protocol = None
            state.status = "error"
            state.error = message
            state.ready.set()
        self._emit_status()

    async def _sleep_or_stop(self, state: _ServerState, delay: float) -> None:
        end = time.monotonic() + delay
        while not state.stop_requested.is_set():
            remaining = end - time.monotonic()
            if remaining <= 0:
                return
            await asyncio.sleep(min(remaining, 0.2))

    def _wake(self, state: _ServerState) -> None:
        if state.wake is not None:
            state.wake.set()
