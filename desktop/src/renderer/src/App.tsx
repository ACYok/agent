import { useEffect, useRef, useState } from "react";
import { useAgentStore } from "./store/agentStore";
import { Sidebar } from "./components/Sidebar";
import { Welcome } from "./components/Welcome";
import { MessageList } from "./components/MessageList";
import { Composer } from "./components/Composer";
import { SettingsDialog } from "./components/SettingsDialog";
import { ApprovalDialog } from "./components/ApprovalDialog";
import { TraceDialog } from "./components/TraceDialog";
import { resolveTheme } from "../../shared/theme";
import type { DesktopApi, Settings } from "../../shared/protocol";

const EMPTY_SETTINGS: Settings = {
  apiKey: "",
  baseUrl: "https://api.deepseek.com/v1",
  model: "deepseek-chat",
  lastWorkspace: "",
  mcpServers: {},
  theme: "system"
};

export default function App() {
  const sessions = useAgentStore((state) => state.sessions);
  const activeSessionId = useAgentStore((state) => state.activeSessionId);
  const messages = useAgentStore((state) => state.messages);
  const streamingText = useAgentStore((state) => state.streamingText);
  const isStreaming = useAgentStore((state) => state.isStreaming);
  const settings = useAgentStore((state) => state.settings);
  const error = useAgentStore((state) => state.error);
  const pendingApproval = useAgentStore((state) => state.pendingApproval);
  const mcpServers = useAgentStore((state) => state.mcpServers);
  const traceFiles = useAgentStore((state) => state.traceFiles);
  const traceEvents = useAgentStore((state) => state.traceEvents);
  const traceName = useAgentStore((state) => state.traceName);
  const traceLoading = useAgentStore((state) => state.traceLoading);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [traceOpen, setTraceOpen] = useState(false);
  const pendingRef = useRef<string | null>(null);

  useEffect(() => {
    const api = (window as unknown as { api?: DesktopApi }).api;
    const unsubscribe = api?.onEvent((event) =>
      useAgentStore.getState().applyEvent(event)
    );
    api?.notifyReady();
    void useAgentStore.getState().loadSettings();
    useAgentStore.getState().refreshSessions();
    return () => unsubscribe?.();
  }, []);

  useEffect(() => {
    if (settings && !settings.apiKey) {
      setSettingsOpen(true);
    }
  }, [settings]);

  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = (): void => {
      const resolved = resolveTheme(settings?.theme ?? "system", media.matches);
      document.documentElement.classList.toggle("dark", resolved === "dark");
    };
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [settings?.theme]);

  useEffect(() => {
    if (activeSessionId && pendingRef.current) {
      const text = pendingRef.current;
      pendingRef.current = null;
      useAgentStore.getState().sendTurn(text);
    }
  }, [activeSessionId]);

  useEffect(() => {
    setTraceOpen(false);
  }, [activeSessionId]);

  const startNewChat = async (pendingText?: string): Promise<void> => {
    const api = (window as unknown as { api?: DesktopApi }).api;
    const workspace = await api?.pickWorkspace();
    if (!workspace) {
      return;
    }
    if (pendingText) {
      pendingRef.current = pendingText;
    }
    useAgentStore.getState().newSession(workspace);
  };

  const handleSend = async (text: string): Promise<boolean> => {
    if (!activeSessionId) {
      const api = (window as unknown as { api?: DesktopApi }).api;
      const workspace = await api?.pickWorkspace();
      if (!workspace) {
        return false;
      }
      pendingRef.current = text;
      useAgentStore.getState().newSession(workspace);
      return true;
    }
    useAgentStore.getState().sendTurn(text);
    return true;
  };

  const activeSession = sessions.find(
    (session) => session.id === activeSessionId
  );
  const workspaceName = activeSession?.workspace
    ? activeSession.workspace.split(/[\\/]/).filter(Boolean).pop()
    : "";
  const showWelcome = messages.length === 0 && !streamingText;

  return (
    <div className="flex h-screen bg-[var(--bg)] text-[var(--text)]">
      <Sidebar
        sessions={sessions}
        activeId={activeSessionId}
        onSelect={(id) => useAgentStore.getState().loadSession(id)}
        onNew={() => {
          void startNewChat();
        }}
        onNewInWorkspace={(workspace) =>
          useAgentStore.getState().newSession(workspace)
        }
        onRevealWorkspace={(workspace) => {
          void (window as unknown as { api?: DesktopApi }).api?.revealWorkspace(
            workspace
          );
        }}
        onOpenSettings={() => setSettingsOpen(true)}
        onDelete={(id) => useAgentStore.getState().deleteSession(id)}
      />
      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between border-b border-[var(--border)] bg-[var(--panel)] px-6">
          <span className="truncate text-sm text-[var(--muted)]">
            {activeSession?.title ?? "新对话"}
          </span>
          <div className="flex items-center gap-4 text-xs text-[var(--muted)]">
            <span className="max-w-[360px] truncate" title={activeSession?.workspace ?? ""}>
              工作区：{workspaceName || "未选择"}
            </span>
            <span>{settings?.model ?? EMPTY_SETTINGS.model}</span>
            {activeSessionId && (
              <button
                type="button"
                onClick={() => {
                  setTraceOpen(true);
                  useAgentStore.getState().openTraces(activeSessionId);
                }}
                className="text-[var(--accent)]"
              >
                轨迹
              </button>
            )}
          </div>
        </header>
        {error && (
          <div className="flex items-center justify-between border-b border-red-100 bg-red-50 px-6 py-2 text-sm text-red-600">
            <span>{error}</span>
            <button
              type="button"
              onClick={() => useAgentStore.setState({ error: null })}
            >
              ×
            </button>
          </div>
        )}
        <div className="flex-1 overflow-y-auto">
          {showWelcome ? (
            <Welcome
              onSuggestion={(text) => {
                void handleSend(text);
              }}
            />
          ) : (
            <MessageList messages={messages} streamingText={streamingText} />
          )}
        </div>
        <Composer
          onSend={handleSend}
          onStop={() => useAgentStore.getState().cancelTurn()}
          isStreaming={isStreaming}
        />
      </main>
      <ApprovalDialog
        pending={pendingApproval}
        error={error}
        onDecide={(decision) =>
          useAgentStore.getState().respondApproval(decision)
        }
      />
      <SettingsDialog
        open={settingsOpen}
        settings={settings ?? EMPTY_SETTINGS}
        serverStatuses={mcpServers}
        onClose={() => setSettingsOpen(false)}
        onSave={(next) => useAgentStore.getState().saveSettings(next)}
        onReloadMcp={() => useAgentStore.getState().reloadMcp()}
        onAuthorize={(name) => useAgentStore.getState().authorizeMcp(name)}
      />
      <TraceDialog
        open={traceOpen}
        sessionId={activeSessionId}
        traces={traceFiles}
        events={traceEvents}
        selectedName={traceName}
        loading={traceLoading}
        onClose={() => setTraceOpen(false)}
        onRefresh={() => {
          if (activeSessionId) {
            useAgentStore.getState().openTraces(activeSessionId);
          }
        }}
        onSelect={(name) => {
          if (activeSessionId) {
            useAgentStore.getState().loadTraceFile(activeSessionId, name);
          }
        }}
      />
    </div>
  );
}
