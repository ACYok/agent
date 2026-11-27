export interface SessionMeta {
  id: string;
  title: string;
  workspace: string;
  created_at: string;
  updated_at: string;
}

export interface Settings {
  apiKey: string;
  baseUrl: string;
  model: string;
}

export interface StoredMessage {
  role: string;
  content: string | null;
  tool_calls?: Array<{ id: string; name: string; arguments: Record<string, unknown> }>;
  tool_call_id?: string | null;
  interrupted?: boolean;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  interrupted?: boolean;
}

export type AgentRequest =
  | { id: string; type: "session.create"; workspace: string }
  | { id: string; type: "session.list" }
  | { id: string; type: "session.load"; session_id: string }
  | { id: string; type: "session.delete"; session_id: string }
  | { id: string; type: "turn.start"; session_id: string; text: string }
  | { id: string; type: "turn.cancel"; session_id: string }
  | { id: string; type: "settings.update"; model?: string; max_steps?: number };

export type AgentEvent =
  | { type: "ready" }
  | { type: "session.created"; session: SessionMeta }
  | { type: "session.list.result"; sessions: SessionMeta[] }
  | { type: "session.load.result"; session: SessionMeta; messages: StoredMessage[] }
  | { type: "session.deleted"; session_id: string }
  | { type: "assistant.delta"; session_id: string; text: string }
  | { type: "assistant.done"; session_id: string; text: string; interrupted: boolean }
  | { type: "turn.done"; session_id: string; stop_reason: string; steps: number }
  | { type: "error"; id?: string; message: string };

export interface DesktopApi {
  send(request: AgentRequest): void;
  onEvent(callback: (event: AgentEvent) => void): () => void;
  notifyReady(): void;
  getSettings(): Promise<Settings>;
  saveSettings(settings: Settings): Promise<void>;
}
