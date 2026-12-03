import os
import threading
from dataclasses import dataclass
from typing import Callable

from apps.bridge.approvals import ApprovalGate
from apps.bridge.sessions import SessionStore
from apps.bridge.tracing import JsonlTracer
from mini_agent.context.conversation import Conversation
from mini_agent.core.agent import Agent
from mini_agent.core.trace import TraceEvent
from mini_agent.core.types import Message
from mini_agent.llm.client import LLMClient
from mini_agent.tools.builtin import create_builtin_tools
from mini_agent.tools.mcp import McpManager
from mini_agent.tools.registry import ToolRegistry
from mini_agent.tools.shell import create_shell_tools
from mini_agent.tools.source import McpToolSource, ToolListSource
from mini_agent.tools.workspace import create_workspace_tools


@dataclass
class TurnDeps:
    store: SessionStore
    llm: LLMClient
    mcp_manager: McpManager
    system_prompt: str
    max_steps: int
    emit: Callable[[dict], None]
    approvals: ApprovalGate
    trace_dir: str | None = None


def run_turn(
    deps: TurnDeps,
    session_id: str,
    text: str,
    request_id: str | None,
    cancel_event: threading.Event | None,
) -> None:
    steps = 0
    tracer = None
    if deps.trace_dir:
        try:
            tracer = JsonlTracer(deps.trace_dir, session_id)
        except Exception:
            tracer = None
    completed = False
    try:
        session, history = deps.store.load(session_id)
        workspace = session.workspace
        if not workspace or not os.path.isdir(workspace):
            deps.emit(
                {
                    "type": "error",
                    "id": request_id,
                    "message": "该会话没有工作区，请新建会话",
                }
            )
            deps.emit(
                {
                    "type": "turn.done",
                    "session_id": session_id,
                    "stop_reason": "error",
                    "steps": 0,
                }
            )
            if tracer is not None:
                tracer.record(
                    TraceEvent(
                        "turn_end",
                        {"stop_reason": "error", "steps": 0, "text": ""},
                    )
                )
            return
        conversation = Conversation()
        conversation.messages = list(history)
        deps.store.append(session_id, Message(role="user", content=text))
        registry = ToolRegistry.from_sources(
            ToolListSource(create_builtin_tools),
            ToolListSource(
                lambda: create_workspace_tools(workspace)
                + create_shell_tools(workspace)
            ),
            McpToolSource(deps.mcp_manager),
        )
        agent = Agent(
            llm=deps.llm,
            tools=registry,
            system_prompt=deps.system_prompt,
            max_steps=deps.max_steps,
            tracer=tracer,
        )
        result = agent.run(
            text,
            conversation,
            on_delta=lambda delta: deps.emit(
                {"type": "assistant.delta", "session_id": session_id, "text": delta}
            ),
            should_cancel=cancel_event.is_set if cancel_event is not None else None,
            approval=lambda call: deps.approvals.request(
                session_id, call, cancel_event, registry.get(call.name)
            ),
            on_tool_start=lambda call: deps.emit(
                {
                    "type": "tool.started",
                    "session_id": session_id,
                    "call_id": call.id,
                    "name": call.name,
                    "arguments": call.arguments,
                }
            ),
            on_tool_result=lambda call, output, status: deps.emit(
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
        completed = True
        steps = result.steps
        interrupted = result.stop_reason == "cancelled"
        for message in conversation.messages[len(history) + 1 :]:
            deps.store.append(session_id, message)
        deps.emit(
            {
                "type": "assistant.done",
                "session_id": session_id,
                "text": result.text,
                "interrupted": interrupted,
            }
        )
        deps.emit(
            {
                "type": "turn.done",
                "session_id": session_id,
                "stop_reason": result.stop_reason,
                "steps": result.steps,
            }
        )
    except Exception as exc:
        if tracer is not None and not completed:
            tracer.record(
                TraceEvent(
                    "turn_end",
                    {"stop_reason": "error", "steps": steps, "text": ""},
                )
            )
        deps.emit({"type": "error", "id": request_id, "message": str(exc)})
        deps.emit(
            {
                "type": "turn.done",
                "session_id": session_id,
                "stop_reason": "error",
                "steps": steps,
            }
        )
