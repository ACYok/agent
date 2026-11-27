import threading
from dataclasses import asdict
from typing import Callable

from bridge.sessions import Session, SessionStore
from context.conversation import Conversation
from core.agent import Agent
from core.types import Message
from tools.registry import ToolRegistry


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
            session = self.store.create(request.get("workspace", ""))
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
        else:
            self.emit(
                {
                    "type": "error",
                    "id": request.get("id"),
                    "message": f"未知请求类型: {kind}",
                }
            )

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

    def _run_turn(self, request: dict) -> None:
        session_id = request["session_id"]
        steps = 0
        try:
            cancel_event = self._active
            _, history = self.store.load(session_id)
            conversation = Conversation()
            conversation.messages = list(history)
            self.store.append(
                session_id, Message(role="user", content=request["text"])
            )
            agent = Agent(
                llm=self.llm,
                tools=self.tools,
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
            )
            steps = result.steps
            interrupted = result.stop_reason == "cancelled"
            self.store.append(
                session_id,
                Message(role="assistant", content=result.text, interrupted=interrupted),
            )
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
