import { useEffect, useRef, useState } from "react";
import { useAgentStore } from "./store/agentStore";
import { Sidebar } from "./components/Sidebar";
import { Welcome } from "./components/Welcome";
import { MessageList } from "./components/MessageList";
import { Composer } from "./components/Composer";
import { SettingsDialog } from "./components/SettingsDialog";
import type { DesktopApi, Settings } from "../../shared/protocol";

const EMPTY_SETTINGS: Settings = {
  apiKey: "",
  baseUrl: "https://api.deepseek.com/v1",
  model: "deepseek-chat",
  lastWorkspace: ""
};

export default function App() {
  const sessions = useAgentStore((state) => state.sessions);
  const activeSessionId = useAgentStore((state) => state.activeSessionId);
  const messages = useAgentStore((state) => state.messages);
  const streamingText = useAgentStore((state) => state.streamingText);
  const isStreaming = useAgentStore((state) => state.isStreaming);
  const settings = useAgentStore((state) => state.settings);
  const error = useAgentStore((state) => state.error);
  const [settingsOpen, setSettingsOpen] = useState(false);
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
    if (activeSessionId && pendingRef.current) {
      const text = pendingRef.current;
      pendingRef.current = null;
      useAgentStore.getState().sendTurn(text);
    }
  }, [activeSessionId]);

  const handleSend = (text: string): void => {
    if (!activeSessionId) {
      pendingRef.current = text;
      useAgentStore.getState().newSession(settings?.lastWorkspace ?? "");
      return;
    }
    useAgentStore.getState().sendTurn(text);
  };

  const activeSession = sessions.find(
    (session) => session.id === activeSessionId
  );
  const showWelcome = messages.length === 0 && !streamingText;

  return (
    <div className="flex h-screen bg-[#f9fafb] text-gray-900">
      <Sidebar
        sessions={sessions}
        activeId={activeSessionId}
        onSelect={(id) => useAgentStore.getState().loadSession(id)}
        onNew={() => {
          useAgentStore.setState({
            activeSessionId: null,
            messages: [],
            streamingText: ""
          });
          useAgentStore
            .getState()
            .newSession(settings?.lastWorkspace ?? "");
        }}
        onOpenSettings={() => setSettingsOpen(true)}
        onDelete={(id) => useAgentStore.getState().deleteSession(id)}
      />
      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between border-b border-gray-200 bg-white px-6">
          <span className="truncate text-sm text-gray-500">
            {activeSession?.title ?? "新对话"}
          </span>
          <span className="text-xs text-gray-400">
            {settings?.model ?? EMPTY_SETTINGS.model}
          </span>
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
            <Welcome onSuggestion={handleSend} />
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
      <SettingsDialog
        open={settingsOpen}
        settings={settings ?? EMPTY_SETTINGS}
        onClose={() => setSettingsOpen(false)}
        onSave={(next) => {
          useAgentStore
            .getState()
            .saveSettings(next)
            .then(() => setSettingsOpen(false))
            .catch(() => undefined);
        }}
      />
    </div>
  );
}
