import { create } from "zustand";
import type {
  AgentEvent,
  AgentRequest,
  ChatMessage,
  DesktopApi,
  SessionMeta,
  Settings
} from "../../../shared/protocol";

interface PendingTurn {
  requestId: string;
  sessionId: string;
  messageId: string;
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
  applyEvent: (event: AgentEvent) => void;
  sendTurn: (text: string) => void;
  cancelTurn: () => void;
  newSession: () => void;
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

export const useAgentStore = create<AgentState>((set, get) => ({
  sessions: [],
  activeSessionId: null,
  messages: [],
  streamingText: "",
  isStreaming: false,
  settings: null,
  error: null,
  pendingTurn: null,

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
        const messages: ChatMessage[] = event.messages
          .filter((message) => message.role === "user" || message.role === "assistant")
          .map((message) => ({
            id: newId(),
            role: message.role as "user" | "assistant",
            content: message.content ?? "",
            interrupted: message.interrupted ?? false
          }));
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
      case "turn.done":
        if (event.session_id === state.activeSessionId) {
          set({
            isStreaming: false,
            ...(state.pendingTurn?.sessionId === event.session_id
              ? { pendingTurn: null }
              : {}),
            ...(event.stop_reason === "error"
              ? { error: "对话失败，请检查设置或重试" }
              : {})
          });
        }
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
            error: event.message
          });
        } else {
          set({ error: event.message });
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

  newSession: () => {
    send({ id: newId(), type: "session.create", workspace: "" });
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
