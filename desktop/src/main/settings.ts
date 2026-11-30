import { app, safeStorage } from "electron";
import { existsSync, readFileSync, writeFileSync } from "fs";
import { join } from "path";
import type { Settings } from "../shared/protocol";

const DEFAULTS = {
  baseUrl: "https://api.deepseek.com/v1",
  model: "deepseek-chat",
  lastWorkspace: ""
};

interface StoredSettings {
  apiKeyEnc: string;
  baseUrl: string;
  model: string;
  lastWorkspace?: string;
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
      lastWorkspace: stored.lastWorkspace || ""
    };
  } catch (error) {
    console.error("读取设置失败", error);
    return { apiKey: "", ...DEFAULTS };
  }
}

export function mergeSettings(previous: Settings, saved: Settings): Settings {
  return {
    ...saved,
    lastWorkspace: saved.lastWorkspace || previous.lastWorkspace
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
        lastWorkspace: settings.lastWorkspace
      },
      null,
      2
    )
  );
}
