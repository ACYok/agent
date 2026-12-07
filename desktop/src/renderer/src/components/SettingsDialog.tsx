import { useEffect, useState } from "react";
import type {
  McpServerConfig,
  McpServerStatus,
  Settings,
  Theme
} from "../../../shared/protocol";

interface Props {
  open: boolean;
  settings: Settings;
  serverStatuses: McpServerStatus[];
  onClose: () => void;
  onSave: (settings: Settings) => Promise<void>;
  onReloadMcp: () => void;
  onAuthorize: (name: string) => void;
}

const STATUS_LABEL: Record<string, string> = {
  ready: "运行中",
  error: "启动失败",
  disabled: "已停用",
  connecting: "连接中",
  auth_required: "需要授权",
  authorizing: "授权中"
};

const STATUS_STYLE: Record<string, string> = {
  ready: "bg-green-50 text-green-600",
  error: "bg-red-50 text-red-600",
  disabled: "bg-gray-100 text-gray-500 dark:bg-gray-800 dark:text-gray-400",
  connecting: "bg-amber-50 text-amber-600",
  auth_required: "bg-amber-50 text-amber-600",
  authorizing: "bg-blue-50 text-blue-600"
};

function parseLines(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function parseEnv(text: string): Record<string, string> {
  const env: Record<string, string> = {};
  for (const line of parseLines(text)) {
    const index = line.indexOf("=");
    if (index > 0) {
      env[line.slice(0, index).trim()] = line.slice(index + 1).trim();
    }
  }
  return env;
}

export function SettingsDialog({
  open,
  settings,
  serverStatuses,
  onClose,
  onSave,
  onReloadMcp,
  onAuthorize
}: Props) {
  const [apiKey, setApiKey] = useState(settings.apiKey);
  const [baseUrl, setBaseUrl] = useState(settings.baseUrl);
  const [model, setModel] = useState(settings.model);
  const [theme, setTheme] = useState<Theme>(settings.theme);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [mcpServers, setMcpServers] = useState<Record<string, McpServerConfig>>(
    settings.mcpServers
  );
  const [editing, setEditing] = useState(false);
  const [editOriginal, setEditOriginal] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [command, setCommand] = useState("");
  const [argsText, setArgsText] = useState("");
  const [envText, setEnvText] = useState("");
  const [trusted, setTrusted] = useState(true);
  const [transport, setTransport] = useState<"stdio" | "http">("stdio");
  const [url, setUrl] = useState("");
  const [headersText, setHeadersText] = useState("");
  const [oauthEnabled, setOauthEnabled] = useState(false);
  const [oauthClientId, setOauthClientId] = useState("");
  const [oauthClientSecret, setOauthClientSecret] = useState("");
  const [oauthPort, setOauthPort] = useState("8765");
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setApiKey(settings.apiKey);
      setBaseUrl(settings.baseUrl);
      setModel(settings.model);
      setTheme(settings.theme);
      setSaving(false);
      setSaveError(null);
      setMcpServers(settings.mcpServers);
      setEditing(false);
    }
  }, [open, settings]);

  if (!open) {
    return null;
  }

  const beginAdd = (): void => {
    setEditing(true);
    setEditOriginal(null);
    setEditName("");
    setCommand("");
    setArgsText("");
    setEnvText("");
    setTrusted(true);
    setTransport("stdio");
    setUrl("");
    setHeadersText("");
    setOauthEnabled(false);
    setOauthClientId("");
    setOauthClientSecret("");
    setOauthPort("8765");
    setFormError(null);
  };

  const beginEdit = (name: string): void => {
    const config = mcpServers[name];
    setEditing(true);
    setEditOriginal(name);
    setEditName(name);
    setCommand(config.command);
    setArgsText(config.args.join("\n"));
    setEnvText(
      Object.entries(config.env)
        .map(([key, value]) => `${key}=${value}`)
        .join("\n")
    );
    setTrusted(config.trusted !== false);
    setTransport(config.transport ?? "stdio");
    setUrl(config.url ?? "");
    setHeadersText(
      Object.entries(config.headers ?? {})
        .map(([key, value]) => `${key}=${value}`)
        .join("\n")
    );
    setOauthEnabled(config.auth === "oauth");
    setOauthClientId(config.oauth_client_id ?? "");
    setOauthClientSecret(config.oauth_client_secret ?? "");
    setOauthPort(String(config.oauth_redirect_port ?? 8765));
    setFormError(null);
  };

  const saveServer = (): void => {
    const name = editName.trim();
    if (!name) {
      return;
    }
    if (transport === "stdio" && !command.trim()) {
      return;
    }
    if (transport === "http" && !url.trim()) {
      return;
    }
    const headers = parseEnv(headersText);
    if (transport === "http" && oauthEnabled) {
      const hasAuthorization = Object.keys(headers).some(
        (key) => key.toLowerCase() === "authorization"
      );
      if (hasAuthorization) {
        setFormError("OAuth 模式不能同时设置 Authorization 请求头");
        return;
      }
      const port = Number(oauthPort || "8765");
      if (!Number.isInteger(port) || port < 1024 || port > 65535) {
        setFormError("OAuth 回调端口必须在 1024-65535");
        return;
      }
    }
    setFormError(null);
    setMcpServers((previous) => {
      const next = { ...previous };
      const existing = next[editOriginal ?? name];
      if (transport === "http") {
        const config: McpServerConfig = {
          transport: "http",
          command: "",
          args: [],
          env: {},
          url: url.trim(),
          headers,
          enabled: existing?.enabled ?? true,
          trusted
        };
        if (oauthEnabled) {
          config.auth = "oauth";
          if (oauthClientId.trim()) {
            config.oauth_client_id = oauthClientId.trim();
          }
          if (oauthClientSecret.trim()) {
            config.oauth_client_secret = oauthClientSecret.trim();
          }
          config.oauth_redirect_port = Number(oauthPort || "8765");
        }
        next[name] = config;
      } else {
        next[name] = {
          command: command.trim(),
          args: parseLines(argsText),
          env: parseEnv(envText),
          enabled: existing?.enabled ?? true,
          trusted
        };
      }
      if (editOriginal && editOriginal !== name) {
        delete next[editOriginal];
      }
      return next;
    });
    setEditing(false);
  };

  const toggleServer = (name: string): void => {
    setMcpServers((previous) => ({
      ...previous,
      [name]: { ...previous[name], enabled: !previous[name].enabled }
    }));
  };

  const removeServer = (name: string): void => {
    setMcpServers((previous) => {
      const next = { ...previous };
      delete next[name];
      return next;
    });
  };

  const handleSave = async (): Promise<void> => {
    setSaving(true);
    setSaveError(null);
    try {
      await onSave({ ...settings, apiKey, baseUrl, model, theme, mcpServers });
      onClose();
    } catch (error) {
      setSaveError(`保存失败: ${String(error)}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30">
      <div className="max-h-[90vh] w-[560px] space-y-4 overflow-y-auto rounded-2xl bg-[var(--panel)] p-6 shadow-xl">
        <h2 className="text-lg font-semibold text-[var(--text)]">设置</h2>
        <label className="block space-y-1">
          <span className="text-sm text-[var(--muted)]">API Key</span>
          <input
            type="password"
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            placeholder="sk-..."
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
          />
        </label>
        <label className="block space-y-1">
          <span className="text-sm text-[var(--muted)]">接口地址</span>
          <input
            type="text"
            value={baseUrl}
            onChange={(event) => setBaseUrl(event.target.value)}
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
          />
        </label>
        <label className="block space-y-1">
          <span className="text-sm text-[var(--muted)]">模型</span>
          <input
            type="text"
            value={model}
            onChange={(event) => setModel(event.target.value)}
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
          />
        </label>

        <label className="block space-y-1">
          <span className="text-sm text-[var(--muted)]">主题</span>
          <select
            aria-label="主题"
            value={theme}
            onChange={(event) => setTheme(event.target.value as Theme)}
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
          >
            <option value="light">亮色</option>
            <option value="dark">深色</option>
            <option value="system">跟随系统</option>
          </select>
        </label>

        <div className="space-y-2 border-t border-[var(--border)] pt-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-[var(--text)]">MCP 服务器</h3>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={onReloadMcp}
                className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs text-[var(--muted)]"
              >
                刷新工具
              </button>
              <button
                type="button"
                onClick={beginAdd}
                className="rounded-lg border border-[var(--accent)] px-3 py-1.5 text-xs text-[var(--accent)]"
              >
                添加服务器
              </button>
            </div>
          </div>

          {Object.keys(mcpServers).length === 0 && (
            <p className="text-xs text-[var(--muted)]">还没有配置服务器</p>
          )}

          {Object.entries(mcpServers).map(([name, config]) => {
            const status = serverStatuses.find((item) => item.name === name);
            const statusValue = config.enabled
              ? (status?.status ?? "connecting")
              : "disabled";
            return (
              <div key={name} className="space-y-1">
                <div className="flex items-center gap-2 rounded-lg border border-[var(--border)] px-3 py-2 text-sm">
                  <input
                    type="checkbox"
                    aria-label={`启用 ${name}`}
                    checked={config.enabled}
                    onChange={() => toggleServer(name)}
                  />
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-[var(--text)]">
                      {name}
                    </p>
                    <p className="truncate text-xs text-[var(--muted)]">
                      {config.transport === "http"
                        ? config.url ?? ""
                        : `${config.command} ${config.args.join(" ")}`}
                    </p>
                  </div>
                  <span
                    className={`rounded-full px-2 py-0.5 text-xs ${STATUS_STYLE[statusValue]}`}
                  >
                    {STATUS_LABEL[statusValue]}
                  </span>
                  {statusValue === "auth_required" && (
                    <button
                      type="button"
                      onClick={() => onAuthorize(name)}
                      className="text-xs text-[var(--accent)]"
                    >
                      授权
                    </button>
                  )}
                  <span className="text-xs text-[var(--muted)]">
                    {config.enabled ? (status?.tools ?? 0) : 0} 个工具
                  </span>
                  <button
                    type="button"
                    onClick={() => beginEdit(name)}
                    className="text-xs text-[var(--muted)]"
                  >
                    编辑
                  </button>
                  <button
                    type="button"
                    onClick={() => removeServer(name)}
                    className="text-xs text-red-500"
                  >
                    删除
                  </button>
                </div>
                {status?.error &&
                  (statusValue === "auth_required" ||
                    statusValue === "error") && (
                    <p className="px-3 text-xs break-words text-red-500">
                      {status.error}
                    </p>
                  )}
              </div>
            );
          })}

          {editing && (
            <div className="space-y-2 rounded-lg border border-[var(--border)] p-3">
              <input
                placeholder="名称"
                value={editName}
                onChange={(event) => setEditName(event.target.value)}
                className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
              />
              <select
                aria-label="传输方式"
                value={transport}
                onChange={(event) => {
                  const next = event.target.value as "stdio" | "http";
                  setTransport(next);
                  if (!editOriginal) {
                    setTrusted(next === "stdio");
                  }
                }}
                className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
              >
                <option value="stdio">stdio（本地命令）</option>
                <option value="http">HTTP（远程 URL）</option>
              </select>
              {transport === "http" ? (
                <>
                  <input
                    aria-label="URL"
                    placeholder="URL（例如 https://host/mcp）"
                    value={url}
                    onChange={(event) => setUrl(event.target.value)}
                    className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
                  />
                  <textarea
                    aria-label="请求头"
                    placeholder="请求头（每行 KEY=VALUE）"
                    value={headersText}
                    onChange={(event) => setHeadersText(event.target.value)}
                    rows={2}
                    className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
                  />
                  <label className="flex items-center gap-2 text-sm text-[var(--muted)]">
                    <input
                      type="checkbox"
                      aria-label="使用 OAuth 授权"
                      checked={oauthEnabled}
                      onChange={(event) =>
                        setOauthEnabled(event.target.checked)
                      }
                    />
                    使用 OAuth 授权
                  </label>
                  {oauthEnabled && (
                    <>
                      <input
                        aria-label="OAuth Client ID"
                        placeholder="Client ID（可留空，自动注册）"
                        value={oauthClientId}
                        onChange={(event) =>
                          setOauthClientId(event.target.value)
                        }
                        className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
                      />
                      <input
                        aria-label="OAuth Client Secret"
                        placeholder="Client Secret（公开客户端可留空）"
                        value={oauthClientSecret}
                        onChange={(event) =>
                          setOauthClientSecret(event.target.value)
                        }
                        className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
                      />
                      <input
                        aria-label="OAuth 回调端口"
                        placeholder="回调端口，缺省 8765"
                        value={oauthPort}
                        onChange={(event) => setOauthPort(event.target.value)}
                        className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
                      />
                      <p className="text-xs text-[var(--muted)]">
                        支持动态注册的服务器可留空 Client ID；需要预注册的服务器
                        （如 GitHub）请填 Client ID / Secret，并把回调地址
                        http://127.0.0.1:端口/callback 填到服务商后台。
                      </p>
                    </>
                  )}
                </>
              ) : (
                <>
                  <input
                    placeholder="命令"
                    value={command}
                    onChange={(event) => setCommand(event.target.value)}
                    className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
                  />
                  <textarea
                    placeholder="参数（每行一个）"
                    value={argsText}
                    onChange={(event) => setArgsText(event.target.value)}
                    rows={2}
                    className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
                  />
                  <textarea
                    placeholder="环境变量（每行 KEY=VALUE）"
                    value={envText}
                    onChange={(event) => setEnvText(event.target.value)}
                    rows={2}
                    className="w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 text-sm text-[var(--text)] outline-none focus:border-[var(--accent)]"
                  />
                </>
              )}
              <label className="flex items-center gap-2 text-sm text-[var(--muted)]">
                <input
                  type="checkbox"
                  aria-label="信任此服务器"
                  checked={trusted}
                  onChange={(event) => setTrusted(event.target.checked)}
                />
                信任此服务器（只读工具自动放行）
              </label>
              {formError && (
                <p className="text-xs text-red-500">{formError}</p>
              )}
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setEditing(false)}
                  className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-sm text-[var(--muted)]"
                >
                  取消
                </button>
                <button
                  type="button"
                  onClick={saveServer}
                  className="rounded-lg bg-[var(--accent)] px-3 py-1.5 text-sm text-white"
                >
                  保存服务器
                </button>
              </div>
            </div>
          )}
        </div>

        {saveError && (
          <p className="text-sm text-red-600">{saveError}</p>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-[var(--border)] px-4 py-2 text-sm text-[var(--muted)]"
          >
            取消
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => {
              void handleSave();
            }}
            className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm text-white disabled:opacity-50"
          >
            {saving ? "保存中…" : "保存"}
          </button>
        </div>
      </div>
    </div>
  );
}
