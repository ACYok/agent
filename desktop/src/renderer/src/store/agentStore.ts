import { create } from "zustand";
import type {
  AgentEvent,
  AgentRequest,
  ChatMessage,
  DesktopApi,
  McpServerStatus,
  SessionMeta,
  Settings,
  ToolRunStatus,
  TraceEventRecord,
  TraceFile
} from "../../../shared/protocol";

interface PendingTurn {
  requestId: string;
  sessionId: string;
  messageId: string;
}

interface PendingApproval {
  id: string;
  callId: string;
  tool: string;
  arguments: Record<string, unknown>;
  preview: string;
  diff?: string;
}

interface AgentState {
  sessions: SessionMeta[];
  activeSessionId: string | null;
  messages: ChatMessage[];
  streamingText: string;
  isStreaming: boolean;
  settings: Settings | null;
  error: string | null;
  pendingTurn: PendingTurn | null;
  pendingApproval: PendingApproval | null;
  mcpServers: McpServerStatus[];
  traceFiles: TraceFile[];
  traceEvents: TraceEventRecord[];
  traceName: string | null;
  traceLoading: boolean;
  traceSessionId: string | null;
  applyEvent: (event: AgentEvent) => void;
  sendTurn: (text: string) => void;
  cancelTurn: () => void;
  respondApproval: (decision: "allow_once" | "allow_session" | "deny") => void;
  reloadMcp: () => void;
  authorizeMcp: (server: string) => void;
  openTraces: (sessionId: string) => void;
  loadTraceFile: (sessionId: string, name: string) => void;
  newSession: (workspace: string) => void;
  loadSession: (id: string) => void;
  deleteSession: (id: string) => void;
  refreshSessions: () => void;
  loadSettings: () => Promise<void>;
  saveSettings: (settings: Settings) => Promise<void>;
}

function newId(): string {
  const cryptoApi = globalThis.crypto;
  if (cryptoApi?.randomUUID) {
    return cryptoApi.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function desktopApi(): DesktopApi | undefined {
  return (globalThis as unknown as { api?: DesktopApi }).api;
}

function send(request: AgentRequest): void {
  desktopApi()?.send(request);
}

function updateLastToolCard(
  messages: ChatMessage[],
  callId: string,
  patch: Partial<ChatMessage>
): ChatMessage[] {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index];
    if (message.role === "tool" && message.callId === callId) {
      const next = [...messages];
      next[index] = { ...message, ...patch };
      return next;
    }
  }
  return messages;
}

export const useAgentStore = create<AgentState>((set, get) => ({
  sessions: [],
  activeSessionId: null,
  messages: [],
  streamingText: "",
  isStreaming: false,
  settings: null,
  error: null,
  pendingTurn: null,
  pendingApproval: null,
  mcpServers: [],
  traceFiles: [],
  traceEvents: [],
  traceName: null,
  traceLoading: false,
  traceSessionId: null,

  applyEvent: (event) => {
    const state = get();
    switch (event.type) {
      case "ready":
        break;
      case "session.created":
        set({
          sessions: [
            event.session,
            ...state.sessions.filter((session) => session.id !== event.session.id)
          ],
          activeSessionId: event.session.id,
          messages: [],
          streamingText: "",
          isStreaming: false
        });
        break;
      case "session.list.result":
        set({ sessions: event.sessions });
        break;
      case "session.load.result": {
        const messages: ChatMessage[] = [];
        const toolCardIndex = new Map<string, number>();
        for (const stored of event.messages) {
          if (stored.role === "assistant") {
            messages.push({
              id: newId(),
              role: "assistant",
              content: stored.content ?? "",
              interrupted: stored.interrupted ?? false
            });
            for (const call of stored.tool_calls ?? []) {
              toolCardIndex.set(call.id, messages.length);
              messages.push({
                id: newId(),
                role: "tool",
                content: "",
                callId: call.id,
                name: call.name,
                arguments: call.arguments,
                status: "ok"
              });
            }
          } else if (stored.role === "tool") {
            const content = stored.content ?? "";
            const status: ToolRunStatus = content.startsWith("用户拒绝")
              ? "denied"
              : content.startsWith("本轮已取消")
                ? "cancelled"
                : content.startsWith("工具执行出错")
                  ? "error"
                  : "ok";
            const index = stored.tool_call_id
              ? toolCardIndex.get(stored.tool_call_id)
              : undefined;
            if (index !== undefined) {
              messages[index] = {
                ...messages[index],
                status,
                output: content
              };
            } else {
              messages.push({
                id: newId(),
                role: "tool",
                content: "",
                callId: stored.tool_call_id ?? newId(),
                name: "tool",
                arguments: {},
                status,
                output: content
              });
            }
          } else if (stored.role === "user") {
            messages.push({
              id: newId(),
              role: "user",
              content: stored.content ?? ""
            });
          }
        }
        set({
          activeSessionId: event.session.id,
          messages,
          streamingText: "",
          isStreaming: false,
          pendingTurn: null
        });
        break;
      }
      case "session.deleted":
        set({
          sessions: state.sessions.filter((session) => session.id !== event.session_id),
          ...(state.activeSessionId === event.session_id
            ? { activeSessionId: null, messages: [] }
            : {})
        });
        break;
      case "assistant.delta":
        if (event.session_id === state.activeSessionId) {
          set({ streamingText: state.streamingText + event.text });
        }
        break;
      case "assistant.done":
        if (event.session_id === state.activeSessionId) {
          set({
            messages: [
              ...state.messages,
              {
                id: newId(),
                role: "assistant",
                content: event.text,
                interrupted: event.interrupted
              }
            ],
            streamingText: "",
            ...(state.pendingTurn?.sessionId === event.session_id
              ? { pendingTurn: null }
              : {})
          });
          get().refreshSessions();
        }
        break;
      case "tool.started":
        if (event.session_id === state.activeSessionId) {
          set({
            messages: [
              ...state.messages,
              {
                id: newId(),
                role: "tool",
                content: "",
                callId: event.call_id,
                name: event.name,
                arguments: event.arguments,
                status: "running"
              }
            ]
          });
        }
        break;
      case "approval.request":
        if (event.session_id === state.activeSessionId) {
          set({
            messages: updateLastToolCard(state.messages, event.call_id, {
              status: "awaiting_approval"
            }),
            pendingApproval: {
              id: event.id,
              callId: event.call_id,
              tool: event.tool,
              arguments: event.arguments,
              preview: event.preview,
              diff: event.diff
            }
          });
        }
        break;
      case "tool.result":
        if (event.session_id === state.activeSessionId) {
          set({
            messages: updateLastToolCard(state.messages, event.call_id, {
              status: event.status as ToolRunStatus,
              output: event.output
            }),
            ...(state.pendingApproval?.callId === event.call_id
              ? { pendingApproval: null }
              : {})
          });
        }
        break;
      case "turn.done":
        if (event.session_id === state.activeSessionId) {
          set({
            isStreaming: false,
            pendingApproval: null,
            ...(state.pendingTurn?.sessionId === event.session_id
              ? { pendingTurn: null }
              : {}),
            ...(event.stop_reason === "error" && !state.error
              ? { error: "对话失败，请检查设置或重试" }
              : {})
          });
        }
        break;
      case "mcp.servers":
        set({ mcpServers: event.servers });
        break;
      case "trace.list.result": {
        if (event.session_id !== state.traceSessionId) {
          break;
        }
        const files = event.traces;
        set({ traceFiles: files, traceLoading: false });
        const first = files[0];
        if (first) {
          set({ traceName: first.name, traceEvents: [], traceLoading: true });
          send({
            id: newId(),
            type: "trace.load",
            session_id: event.session_id,
            name: first.name
          });
        } else {
          set({ traceName: null, traceEvents: [] });
        }
        break;
      }
      case "trace.load.result":
        if (
          event.session_id !== state.traceSessionId ||
          event.name !== state.traceName
        ) {
          break;
        }
        set({
          traceName: event.name,
          traceEvents: event.events,
          traceLoading: false
        });
        break;
      case "error": {
        const pending = state.pendingTurn;
        if (pending && event.id === pending.requestId) {
          set({
            messages: state.messages.filter(
              (message) => message.id !== pending.messageId
            ),
            isStreaming: false,
            pendingTurn: null,
            pendingApproval: null,
            error: event.message,
            traceLoading: false
          });
        } else {
          set({
            error: event.message,
            pendingApproval: null,
            traceLoading: false
          });
        }
        break;
      }
    }
  },

  sendTurn: (text) => {
    const trimmed = text.trim();
    const state = get();
    if (!trimmed || !state.activeSessionId || state.isStreaming) {
      return;
    }
    const messageId = newId();
    const requestId = newId();
    set({
      messages: [
        ...state.messages,
        { id: messageId, role: "user", content: trimmed }
      ],
      streamingText: "",
      isStreaming: true,
      error: null,
      pendingTurn: {
        requestId,
        sessionId: state.activeSessionId,
        messageId
      }
    });
    send({
      id: requestId,
      type: "turn.start",
      session_id: state.activeSessionId,
      text: trimmed
    });
  },

  cancelTurn: () => {
    const sessionId = get().activeSessionId;
    if (sessionId) {
      send({ id: newId(), type: "turn.cancel", session_id: sessionId });
    }
  },

  respondApproval: (decision) => {
    const pending = get().pendingApproval;
    if (!pending) {
      return;
    }
    send({ id: pending.id, type: "approval.response", decision });
    set({
      messages: updateLastToolCard(get().messages, pending.callId, {
        status: "running"
      }),
      pendingApproval: null
    });
  },

  reloadMcp: () => {
    send({ id: newId(), type: "mcp.reload" });
  },

  authorizeMcp: (server) => {
    send({ id: newId(), type: "mcp.authorize", server });
  },

  openTraces: (sessionId) => {
    set({
      traceFiles: [],
      traceEvents: [],
      traceName: null,
      traceSessionId: sessionId,
      traceLoading: true
    });
    send({ id: newId(), type: "trace.list", session_id: sessionId });
  },

  loadTraceFile: (sessionId, name) => {
    set({ traceName: name, traceEvents: [], traceLoading: true });
    send({ id: newId(), type: "trace.load", session_id: sessionId, name });
  },

  newSession: (workspace) => {
    send({ id: newId(), type: "session.create", workspace });
  },

  loadSession: (id) => {
    send({ id: newId(), type: "session.load", session_id: id });
  },

  deleteSession: (id) => {
    send({ id: newId(), type: "session.delete", session_id: id });
  },

  refreshSessions: () => {
    send({ id: newId(), type: "session.list" });
  },

  loadSettings: async () => {
    try {
      const settings = await desktopApi()?.getSettings();
      if (settings) {
        set({ settings });
      }
    } catch (error) {
      set({ error: `读取设置失败: ${String(error)}` });
    }
  },

  saveSettings: async (settings) => {
    await desktopApi()?.saveSettings(settings);
    set({ settings });
  }
}));
