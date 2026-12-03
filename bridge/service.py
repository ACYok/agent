import os
import threading
import uuid
from dataclasses import asdict
from typing import Callable

from bridge.diffing import snippet_diff, unified_diff_text
from bridge.mcp_manager import McpManager
from bridge.sessions import Session, SessionStore
from mini_agent.context.conversation import Conversation
from mini_agent.core.agent import Agent
from mini_agent.core.types import Message, ToolCall
from mini_agent.tools.builtin import create_builtin_registry
from mini_agent.tools.registry import Tool, ToolRegistry
from mini_agent.tools.shell import create_shell_tools
from mini_agent.tools.workspace import create_workspace_tools, resolve_workspace_path

AUTO_APPROVED = {"list_dir", "read_file", "calculator", "get_current_time"}


class _PendingApproval:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.decision: str | None = None
        self.payload: dict | None = None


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


class BridgeService:
    def __init__(
        self,
        store: SessionStore,
        llm,
        emit: Callable[[dict], None],
        system_prompt: str,
        max_steps: int = 8,
        mcp_manager: McpManager | None = None,
    ) -> None:
        self.store = store
        self.llm = llm
        self.emit = emit
        self.system_prompt = system_prompt
        self.max_steps = max_steps
        self.tools = ToolRegistry()
        self._lock = threading.Lock()
        self._active: threading.Event | None = None
        self._active_session: str | None = None
        self._thread: threading.Thread | None = None
        self._approval_allowed: set[tuple[str, str]] = set()
        self._allowed_commands: set[tuple[str, str]] = set()
        self._pending_approvals: dict[str, _PendingApproval] = {}
        self.mcp_manager = mcp_manager or McpManager(self.emit)
        self._mcp_configs: dict = {}
        self._mcp_reload_pending = False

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
            if "mcp_servers" in request:
                configs = request.get("mcp_servers") or {}
                if configs != self._mcp_configs:
                    self._mcp_configs = configs
                    self._schedule_mcp_reload()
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
        request_id = request.get("id")
        decision = request.get("decision")
        if decision not in {"allow_once", "allow_session", "deny"}:
            with self._lock:
                pending = self._pending_approvals.get(request_id)
            self.emit(
                {
                    "type": "error",
                    "id": request_id,
                    "message": "无效的审批响应，请重新选择",
                }
            )
            if pending is not None and pending.payload is not None:
                self.emit(pending.payload)
            return
        with self._lock:
            pending = self._pending_approvals.get(request_id)
        if pending is None:
            return
        pending.decision = decision
        pending.event.set()

    def _preview(self, name: str, arguments: dict) -> str:
        if name == "run_command":
            return str(arguments.get("command", ""))
        if name == "write_file":
            content = str(arguments.get("content", ""))
            snippet = content[:2000]
            suffix = "…" if len(content) > 2000 else ""
            return (
                f"{arguments.get('path', '')}（{len(content)} 字符）\n"
                f"{snippet}{suffix}"
            )
        if name == "edit_file":
            old = str(arguments.get("old_string", ""))[:500]
            new = str(arguments.get("new_string", ""))[:500]
            return f"{arguments.get('path', '')}\n- {old}\n+ {new}"
        return str(arguments)

    def _build_diff(
        self, session_id: str, name: str, arguments: dict
    ) -> str | None:
        try:
            if name == "edit_file":
                return snippet_diff(
                    str(arguments.get("old_string", "")),
                    str(arguments.get("new_string", "")),
                )
            if name != "write_file":
                return None
            session, _ = self.store.load(session_id)
            if not session.workspace:
                return None
            path = str(arguments.get("path", ""))
            target = resolve_workspace_path(session.workspace, path)
            old = ""
            truncated = False
            if target.is_file():
                text = target.read_text(encoding="utf-8", errors="replace")
                if len(text) > 100_000:
                    text = text[:100_000]
                    truncated = True
                old = text
            diff = unified_diff_text(old, str(arguments.get("content", "")), path)
            if truncated:
                diff += "\n（旧文件超过 100 KB，仅比较前 100 KB）"
            return diff
        except Exception:
            return None

    def _request_approval(
        self, session_id: str, call: ToolCall, cancel_event: threading.Event | None
    ) -> bool:
        name = call.name
        arguments = call.arguments
        if name in AUTO_APPROVED:
            return True
        if (session_id, name) in self._approval_allowed:
            return True
        if (
            name == "run_command"
            and (session_id, str(arguments.get("command", "")))
            in self._allowed_commands
        ):
            return True
        request_id = uuid.uuid4().hex
        pending = _PendingApproval()
        payload = {
            "type": "approval.request",
            "id": request_id,
            "session_id": session_id,
            "call_id": call.id,
            "tool": name,
            "arguments": arguments,
            "preview": self._preview(name, arguments),
        }
        diff = self._build_diff(session_id, name, arguments)
        if diff:
            payload["diff"] = diff
        pending.payload = payload
        with self._lock:
            self._pending_approvals[request_id] = pending
        self.emit(payload)
        while not pending.event.wait(0.1):
            if cancel_event is not None and cancel_event.is_set():
                with self._lock:
                    self._pending_approvals.pop(request_id, None)
                return False
        with self._lock:
            self._pending_approvals.pop(request_id, None)
        decision = pending.decision or "deny"
        if decision == "allow_session":
            if name == "run_command":
                self._allowed_commands.add(
                    (session_id, str(arguments.get("command", "")))
                )
            else:
                self._approval_allowed.add((session_id, name))
            return True
        return decision == "allow_once"

    def _run_turn(self, request: dict) -> None:
        session_id = request["session_id"]
        steps = 0
        try:
            cancel_event = self._active
            session, history = self.store.load(session_id)
            workspace = session.workspace
            if not workspace or not os.path.isdir(workspace):
                self.emit(
                    {
                        "type": "error",
                        "id": request.get("id"),
                        "message": "该会话没有工作区，请新建会话",
                    }
                )
                self.emit(
                    {
                        "type": "turn.done",
                        "session_id": session_id,
                        "stop_reason": "error",
                        "steps": 0,
                    }
                )
                return
            conversation = Conversation()
            conversation.messages = list(history)
            self.store.append(
                session_id, Message(role="user", content=request["text"])
            )
            registry = create_builtin_registry()
            for tool in create_workspace_tools(workspace) + create_shell_tools(
                workspace
            ):
                registry.register(tool)
            for info in self.mcp_manager.tools():
                registry.register(
                    Tool(
                        name=info.namespaced,
                        description=info.description,
                        parameters=info.parameters,
                        func=(
                            lambda namespaced: lambda **kwargs: self.mcp_manager.call(
                                namespaced, kwargs
                            )
                        )(info.namespaced),
                    )
                )
            agent = Agent(
                llm=self.llm,
                tools=registry,
                system_prompt=self.system_prompt,
                max_steps=self.max_steps,
            )
            result = agent.run(
                request["text"],
                conversation,
                on_delta=lambda text: self.emit(
                    {"type": "assistant.delta", "session_id": session_id, "text": text}
                ),
                should_cancel=cancel_event.is_set if cancel_event is not None else None,
                approval=lambda call: self._request_approval(
                    session_id, call, cancel_event
                ),
                on_tool_start=lambda call: self.emit(
                    {
                        "type": "tool.started",
                        "session_id": session_id,
                        "call_id": call.id,
                        "name": call.name,
                        "arguments": call.arguments,
                    }
                ),
                on_tool_result=lambda call, output, status: self.emit(
                    {
                        "type": "tool.result",
                        "session_id": session_id,
                        "call_id": call.id,
                        "name": call.name,
                        "status": status,
                        "output": output,
                    }
                ),
            )
            steps = result.steps
            interrupted = result.stop_reason == "cancelled"
            for message in conversation.messages[len(history) + 1 :]:
                self.store.append(session_id, message)
            self.emit(
                {
                    "type": "assistant.done",
                    "session_id": session_id,
                    "text": result.text,
                    "interrupted": interrupted,
                }
            )
            self.emit(
                {
                    "type": "turn.done",
                    "session_id": session_id,
                    "stop_reason": result.stop_reason,
                    "steps": result.steps,
                }
            )
        except Exception as exc:
            self.emit(
                {"type": "error", "id": request.get("id"), "message": str(exc)}
            )
            self.emit(
                {
                    "type": "turn.done",
                    "session_id": session_id,
                    "stop_reason": "error",
                    "steps": steps,
                }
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
