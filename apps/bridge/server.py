import os
import threading
from dataclasses import asdict
from typing import Callable

from apps.bridge.approvals import ApprovalGate
from apps.bridge.sessions import Session, SessionStore
from apps.bridge.tracing import list_traces, load_trace
from apps.bridge.turn import TurnDeps, run_turn
from mini_agent.core.types import Message
from mini_agent.llm.client import LLMClient
from mini_agent.tools.mcp import McpManager


def session_to_dict(session: Session) -> dict:
    return asdict(session)


def message_to_dict(message: Message) -> dict:
    return {
        "role": message.role,
        "content": message.content,
        "tool_calls": [
            {"id": call.id, "name": call.name, "arguments": call.arguments}
            for call in message.tool_calls
        ],
        "tool_call_id": message.tool_call_id,
        "interrupted": message.interrupted,
    }


class BridgeServer:
    def __init__(
        self,
        store: SessionStore,
        llm: LLMClient,
        emit: Callable[[dict], None],
        system_prompt: str,
        mcp_manager: McpManager,
        max_steps: int = 8,
        trace_dir: str | None = None,
    ) -> None:
        self.store = store
        self.llm = llm
        self.emit = emit
        self.system_prompt = system_prompt
        self.max_steps = max_steps
        self.trace_dir = trace_dir
        self.mcp_manager = mcp_manager
        self._lock = threading.Lock()
        self._active: threading.Event | None = None
        self._active_session: str | None = None
        self._thread: threading.Thread | None = None
        self._mcp_configs: dict = {}
        self._mcp_reload_pending = False
        self.approvals = ApprovalGate(emit, self._session_workspace)
        self._deps = TurnDeps(
            store=store,
            llm=llm,
            mcp_manager=mcp_manager,
            system_prompt=system_prompt,
            max_steps=max_steps,
            emit=emit,
            approvals=self.approvals,
            trace_dir=trace_dir,
        )

    def _session_workspace(self, session_id: str) -> str:
        return self.store.load(session_id)[0].workspace

    def handle(self, request: dict) -> None:
        if not isinstance(request, dict):
            self.emit({"type": "error", "message": "请求格式无效：必须是 JSON 对象"})
            return
        try:
            self._handle(request)
        except Exception as exc:
            self.emit(
                {
                    "type": "error",
                    "id": request.get("id"),
                    "message": f"请求处理失败: {exc}",
                }
            )

    def _handle(self, request: dict) -> None:
        kind = request.get("type")
        if kind == "session.create":
            workspace = request.get("workspace", "")
            if not workspace or not os.path.isdir(workspace):
                self.emit(
                    {
                        "type": "error",
                        "id": request.get("id"),
                        "message": "工作区不存在或不是目录",
                    }
                )
                return
            session = self.store.create(workspace)
            self.emit({"type": "session.created", "session": session_to_dict(session)})
        elif kind == "session.list":
            self.emit(
                {
                    "type": "session.list.result",
                    "sessions": [session_to_dict(s) for s in self.store.list()],
                }
            )
        elif kind == "session.load":
            session_id = request.get("session_id")
            try:
                session, messages = self.store.load(session_id)
            except KeyError:
                self.emit(
                    {
                        "type": "error",
                        "id": request.get("id"),
                        "message": f"会话不存在: {session_id}",
                    }
                )
                return
            self.emit(
                {
                    "type": "session.load.result",
                    "session": session_to_dict(session),
                    "messages": [message_to_dict(m) for m in messages],
                }
            )
        elif kind == "session.delete":
            self.store.delete(request["session_id"])
            self.emit(
                {"type": "session.deleted", "session_id": request["session_id"]}
            )
        elif kind == "settings.update":
            if "model" in request:
                self.llm.model = request["model"]
            if "max_steps" in request:
                self.max_steps = int(request["max_steps"])
                self._deps.max_steps = self.max_steps
            if "mcp_servers" in request:
                configs = request.get("mcp_servers") or {}
                if configs != self._mcp_configs:
                    self._mcp_configs = configs
                    self._schedule_mcp_reload()
        elif kind == "mcp.authorize":
            name = str(request.get("server", ""))
            try:
                self.mcp_manager.authorize(name)
            except Exception as exc:
                self.emit(
                    {
                        "type": "error",
                        "id": request.get("id"),
                        "message": str(exc),
                    }
                )
        elif kind == "trace.list":
            session_id = str(request.get("session_id", ""))
            self.emit(
                {
                    "type": "trace.list.result",
                    "session_id": session_id,
                    "traces": list_traces(self.trace_dir, session_id),
                }
            )
        elif kind == "trace.load":
            session_id = str(request.get("session_id", ""))
            name = str(request.get("name", ""))
            try:
                events = load_trace(self.trace_dir, session_id, name)
            except (OSError, ValueError) as exc:
                self.emit(
                    {
                        "type": "error",
                        "id": request.get("id"),
                        "message": f"读取轨迹失败: {exc}",
                    }
                )
            else:
                self.emit(
                    {
                        "type": "trace.load.result",
                        "session_id": session_id,
                        "name": name,
                        "events": events,
                    }
                )
        else:
            self.emit(
                {
                    "type": "error",
                    "id": request.get("id"),
                    "message": f"未知请求类型: {kind}",
                }
            )

    def reload_mcp(self) -> None:
        self._schedule_mcp_reload()

    def _schedule_mcp_reload(self) -> None:
        with self._lock:
            if self._active is not None:
                self._mcp_reload_pending = True
                return
        self.mcp_manager.reload(self._mcp_configs)

    def start_turn(self, request: dict) -> None:
        if not isinstance(request, dict) or not request.get("session_id"):
            self.emit(
                {
                    "type": "error",
                    "id": request.get("id") if isinstance(request, dict) else None,
                    "message": "turn.start 缺少 session_id",
                }
            )
            return
        with self._lock:
            if self._active is not None:
                self.emit(
                    {
                        "type": "error",
                        "id": request.get("id"),
                        "message": "已有对话在进行中，请等待完成或先停止",
                    }
                )
                self.emit(
                    {
                        "type": "turn.done",
                        "session_id": request["session_id"],
                        "stop_reason": "rejected",
                        "steps": 0,
                    }
                )
                return
            self._active = threading.Event()
            self._active_session = request["session_id"]
            self._thread = threading.Thread(
                target=self._run_turn, args=(request,), daemon=True
            )
            self._thread.start()

    def cancel(self, session_id: str) -> None:
        with self._lock:
            if self._active is not None and self._active_session == session_id:
                self._active.set()

    def wait_idle(self, timeout: float = 2.0) -> None:
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout=timeout)

    def respond_approval(self, request: dict) -> None:
        self.approvals.respond(request.get("id"), request.get("decision"))

    def _run_turn(self, request: dict) -> None:
        try:
            run_turn(
                self._deps,
                request["session_id"],
                request["text"],
                request.get("id"),
                self._active,
            )
        finally:
            with self._lock:
                self._active = None
                self._active_session = None
                self._thread = None
                pending = self._mcp_reload_pending
                self._mcp_reload_pending = False
            if pending:
                self.mcp_manager.reload(self._mcp_configs)
