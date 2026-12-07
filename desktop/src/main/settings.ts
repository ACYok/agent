import { app, safeStorage } from "electron";
import { existsSync, readFileSync, writeFileSync } from "fs";
import { join } from "path";
import type { McpServerConfig, Settings, Theme } from "../shared/protocol";

const DEFAULTS = {
  baseUrl: "https://api.deepseek.com/v1",
  model: "deepseek-chat",
  lastWorkspace: "",
  mcpServers: {} as Record<string, never>,
  theme: "system" as Theme
};

interface StoredSettings {
  apiKeyEnc: string;
  baseUrl: string;
  model: string;
  lastWorkspace?: string;
  mcpServers?: unknown;
  theme?: unknown;
}

export function normalizeTheme(value: unknown): Theme {
  return value === "light" || value === "dark" || value === "system"
    ? value
    : "system";
}

function stringMap(value: unknown): Record<string, string> {
  const result: Record<string, string> = {};
  if (value && typeof value === "object" && !Array.isArray(value)) {
    for (const [key, val] of Object.entries(value as Record<string, unknown>)) {
      if (typeof val === "string") {
        result[key] = val;
      }
    }
  }
  return result;
}

export function normalizeMcpServers(
  value: unknown
): Record<string, McpServerConfig> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return {};
  }
  const result: Record<string, McpServerConfig> = {};
  for (const [name, raw] of Object.entries(value as Record<string, unknown>)) {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
      continue;
    }
    const entry = raw as Record<string, unknown>;
    const transport = entry.transport === "http" ? "http" : "stdio";
    const args = Array.isArray(entry.args)
      ? entry.args.filter(
          (arg): arg is string => typeof arg === "string" && arg.length > 0
        )
      : [];
    const enabled = entry.enabled !== false;
    if (transport === "http") {
      if (typeof entry.url !== "string" || !entry.url) {
        continue;
      }
      const config: McpServerConfig = {
        transport: "http",
        command: "",
        args: [],
        env: {},
        url: entry.url,
        headers: stringMap(entry.headers),
        enabled,
        trusted: entry.trusted === true
      };
      if (entry.auth === "oauth") {
        config.auth = "oauth";
        if (typeof entry.oauth_client_id === "string") {
          config.oauth_client_id = entry.oauth_client_id;
        }
        if (typeof entry.oauth_client_secret === "string") {
          config.oauth_client_secret = entry.oauth_client_secret;
        }
        if (typeof entry.oauth_redirect_port === "number") {
          config.oauth_redirect_port = entry.oauth_redirect_port;
        }
      }
      result[name] = config;
      continue;
    }
    if (typeof entry.command !== "string" || !entry.command) {
      continue;
    }
    const config: McpServerConfig = {
      command: entry.command,
      args,
      env: stringMap(entry.env),
      enabled
    };
    if (entry.transport === "stdio") {
      config.transport = "stdio";
    }
    if ("trusted" in entry) {
      config.trusted = entry.trusted === true;
    }
    result[name] = config;
  }
  return result;
}

function settingsPath(): string {
  return join(app.getPath("userData"), "settings.json");
}

export function readSettings(): Settings {
  const file = settingsPath();
  if (!existsSync(file)) {
    return { apiKey: "", ...DEFAULTS };
  }
  try {
    const stored = JSON.parse(readFileSync(file, "utf8")) as StoredSettings;
    let apiKey = "";
    if (stored.apiKeyEnc) {
      apiKey = safeStorage.decryptString(Buffer.from(stored.apiKeyEnc, "base64"));
    }
    return {
      apiKey,
      baseUrl: stored.baseUrl || DEFAULTS.baseUrl,
      model: stored.model || DEFAULTS.model,
      lastWorkspace: stored.lastWorkspace || "",
      mcpServers: normalizeMcpServers(stored.mcpServers),
      theme: normalizeTheme(stored.theme)
    };
  } catch (error) {
    console.error("读取设置失败", error);
    return { apiKey: "", ...DEFAULTS };
  }
}

export function mergeSettings(previous: Settings, saved: Settings): Settings {
  return {
    ...saved,
    lastWorkspace: saved.lastWorkspace || previous.lastWorkspace,
    mcpServers: saved.mcpServers ?? previous.mcpServers,
    theme: saved.theme ?? previous.theme
  };
}

export function writeSettings(settings: Settings): void {
  const apiKeyEnc =
    settings.apiKey && safeStorage.isEncryptionAvailable()
      ? safeStorage.encryptString(settings.apiKey).toString("base64")
      : "";
  writeFileSync(
    settingsPath(),
    JSON.stringify(
      {
        apiKeyEnc,
        baseUrl: settings.baseUrl,
        model: settings.model,
        lastWorkspace: settings.lastWorkspace,
        mcpServers: settings.mcpServers,
        theme: settings.theme
      },
      null,
      2
    )
  );
}
