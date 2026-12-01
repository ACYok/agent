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
    if (typeof entry.command !== "string" || !entry.command) {
      continue;
    }
    const args = Array.isArray(entry.args)
      ? entry.args.filter(
          (arg): arg is string => typeof arg === "string" && arg.length > 0
        )
      : [];
    const env: Record<string, string> = {};
    if (entry.env && typeof entry.env === "object" && !Array.isArray(entry.env)) {
      for (const [key, val] of Object.entries(entry.env as Record<string, unknown>)) {
        if (typeof val === "string") {
          env[key] = val;
        }
      }
    }
    result[name] = {
      command: entry.command,
      args,
      env,
      enabled: entry.enabled !== false
    };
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
