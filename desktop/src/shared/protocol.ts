export interface SessionMeta {
  id: string;
  title: string;
  workspace: string;
  created_at: string;
  updated_at: string;
}

export type McpTransport = "stdio" | "http";

export interface McpServerConfig {
  transport?: McpTransport;
  command: string;
  args: string[];
  env: Record<string, string>;
  url?: string;
  headers?: Record<string, string>;
  enabled: boolean;
  trusted?: boolean;
  auth?: "oauth";
  oauth_client_id?: string;
  oauth_client_secret?: string;
  oauth_redirect_port?: number;
}

export type McpServerStatusValue =
  | "ready"
  | "error"
  | "disabled"
  | "connecting"
  | "auth_required"
  | "authorizing";

export interface McpServerStatus {
  name: string;
  status: McpServerStatusValue;
  tools: number;
  protocol?: string;
  error?: string;
}

export type Theme = "light" | "dark" | "system";

export interface Settings {
  apiKey: string;
  baseUrl: string;
  model: string;
  lastWorkspace: string;
  mcpServers: Record<string, McpServerConfig>;
  theme: Theme;
}

export interface StoredMessage {
  role: string;
  content: string | null;
  tool_calls?: Array<{ id: string; name: string; arguments: Record<string, unknown> }>;
  tool_call_id?: string | null;
  interrupted?: boolean;
}

export type ToolRunStatus =
  | "running"
  | "awaiting_approval"
  | "ok"
  | "error"
  | "denied"
  | "cancelled";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "tool";
  content: string;
  interrupted?: boolean;
  callId?: string;
  name?: string;
  arguments?: Record<string, unknown>;
  status?: ToolRunStatus;
  output?: string;
}

export interface TraceFile {
  name: string;
  size: number;
  modified_at: string;
}

export interface TraceEventRecord {
  ts: number;
  type: string;
  data: Record<string, unknown>;
}

export type AgentRequest =
  | { id: string; type: "session.create"; workspace: string }
  | { id: string; type: "session.list" }
  | { id: string; type: "session.load"; session_id: string }
  | { id: string; type: "session.delete"; session_id: string }
  | { id: string; type: "turn.start"; session_id: string; text: string }
  | { id: string; type: "turn.cancel"; session_id: string }
  | { id: string; type: "approval.response"; decision: string }
  | { id: string; type: "mcp.reload" }
  | { id: string; type: "mcp.authorize"; server: string }
  | { id: string; type: "trace.list"; session_id: string }
  | { id: string; type: "trace.load"; session_id: string; name: string }
  | {
      id: string;
      type: "settings.update";
      model?: string;
      max_steps?: number;
      mcp_servers?: Record<string, McpServerConfig>;
    };

export type AgentEvent =
  | { type: "ready" }
  | { type: "session.created"; session: SessionMeta }
  | { type: "session.list.result"; sessions: SessionMeta[] }
  | { type: "session.load.result"; session: SessionMeta; messages: StoredMessage[] }
  | { type: "session.deleted"; session_id: string }
  | { type: "assistant.delta"; session_id: string; text: string }
  | { type: "assistant.done"; session_id: string; text: string; interrupted: boolean }
  | { type: "turn.done"; session_id: string; stop_reason: string; steps: number }
  | {
      type: "tool.started";
      session_id: string;
      call_id: string;
      name: string;
      arguments: Record<string, unknown>;
    }
  | {
      type: "tool.result";
      session_id: string;
      call_id: string;
      name: string;
      status: string;
      output: string;
    }
  | {
      type: "approval.request";
      id: string;
      session_id: string;
      call_id: string;
      tool: string;
      arguments: Record<string, unknown>;
      preview: string;
      diff?: string;
    }
  | { type: "mcp.servers"; servers: McpServerStatus[] }
  | {
      type: "trace.list.result";
      session_id: string;
      traces: TraceFile[];
    }
  | {
      type: "trace.load.result";
      session_id: string;
      name: string;
      events: TraceEventRecord[];
    }
  | { type: "error"; id?: string; message: string };

export interface DesktopApi {
  send(request: AgentRequest): void;
  onEvent(callback: (event: AgentEvent) => void): () => void;
  notifyReady(): void;
  pickWorkspace(): Promise<string | null>;
  getSettings(): Promise<Settings>;
  saveSettings(settings: Settings): Promise<void>;
  revealWorkspace(path: string): Promise<void>;
}
