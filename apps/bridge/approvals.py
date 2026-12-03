import threading
import uuid
from typing import Callable

from apps.bridge.diffing import snippet_diff, unified_diff_text
from mini_agent.core.types import ToolCall
from mini_agent.tools.registry import Tool
from mini_agent.tools.workspace import resolve_workspace_path



class _PendingApproval:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.decision: str | None = None
        self.payload: dict | None = None


class ApprovalGate:
    def __init__(
        self,
        emit: Callable[[dict], None],
        session_workspace: Callable[[str], str],
    ) -> None:
        self._emit = emit
        self._session_workspace = session_workspace
        self._lock = threading.Lock()
        self._approval_allowed: set[tuple[str, str]] = set()
        self._allowed_commands: set[tuple[str, str]] = set()
        self._pending: dict[str, _PendingApproval] = {}

    def respond(self, request_id: str | None, decision: str | None) -> None:
        if decision not in {"allow_once", "allow_session", "deny"}:
            with self._lock:
                pending = self._pending.get(request_id)
            self._emit(
                {
                    "type": "error",
                    "id": request_id,
                    "message": "无效的审批响应，请重新选择",
                }
            )
            if pending is not None and pending.payload is not None:
                self._emit(pending.payload)
            return
        with self._lock:
            pending = self._pending.get(request_id)
        if pending is None:
            return
        pending.decision = decision
        pending.event.set()

    def preview(self, name: str, arguments: dict) -> str:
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
            workspace = self._session_workspace(session_id)
            if not workspace:
                return None
            path = str(arguments.get("path", ""))
            target = resolve_workspace_path(workspace, path)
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

    def request(
        self,
        session_id: str,
        call: ToolCall,
        cancel_event: threading.Event | None,
        tool: Tool | None = None,
    ) -> bool:
        name = call.name
        arguments = call.arguments
        if (
            tool is not None
            and tool.trusted
            and tool.read_only
            and not tool.destructive
        ):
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
            "preview": self.preview(name, arguments),
        }
        diff = self._build_diff(session_id, name, arguments)
        if diff:
            payload["diff"] = diff
        pending.payload = payload
        with self._lock:
            self._pending[request_id] = pending
        self._emit(payload)
        while not pending.event.wait(0.1):
            if cancel_event is not None and cancel_event.is_set():
                with self._lock:
                    self._pending.pop(request_id, None)
                return False
        with self._lock:
            self._pending.pop(request_id, None)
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
