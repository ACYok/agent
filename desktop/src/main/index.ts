import { app, shell, BrowserWindow, ipcMain } from "electron";
import { join, resolve } from "path";
import { randomUUID } from "crypto";
import { electronApp, optimizer, is } from "@electron-toolkit/utils";
import icon from "../../resources/icon.png?asset";
import { PythonBridge } from "./python-bridge";
import { readSettings, writeSettings } from "./settings";
import { PendingEvents } from "../shared/pending-events";
import { isAllowedNavigation, isExternalHttpUrl } from "./navigation";
import type { AgentEvent, AgentRequest, Settings } from "../shared/protocol";

let mainWindow: BrowserWindow | null = null;
let bridge: PythonBridge | null = null;
const pendingEvents = new PendingEvents<AgentEvent>();

function deliverEvent(event: AgentEvent): void {
  if (pendingEvents.isReady) {
    mainWindow?.webContents.send("agent:event", event);
  } else {
    pendingEvents.push(event);
  }
}

function createWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 800,
    minWidth: 900,
    minHeight: 600,
    show: false,
    autoHideMenuBar: true,
    ...(process.platform === "linux" ? { icon } : {}),
    webPreferences: {
      preload: join(__dirname, "../preload/index.js"),
      sandbox: false
    }
  });

  mainWindow.on("ready-to-show", () => {
    mainWindow?.show();
  });

  mainWindow.webContents.setWindowOpenHandler((details) => {
    if (isExternalHttpUrl(details.url)) {
      shell.openExternal(details.url);
    }
    return { action: "deny" };
  });

  mainWindow.webContents.on("will-navigate", (event, url) => {
    const devUrl = is.dev ? process.env["ELECTRON_RENDERER_URL"] : undefined;
    if (!isAllowedNavigation(url, devUrl)) {
      event.preventDefault();
      if (isExternalHttpUrl(url)) {
        shell.openExternal(url);
      }
    }
  });

  if (is.dev && process.env["ELECTRON_RENDERER_URL"]) {
    mainWindow.loadURL(process.env["ELECTRON_RENDERER_URL"]);
  } else {
    mainWindow.loadFile(join(__dirname, "../renderer/index.html"));
  }
}

function startBridge(): void {
  const settings = readSettings();
  bridge = new PythonBridge({
    pythonBin: process.env.AGENT_PYTHON ?? "python",
    repoRoot: resolve(app.getAppPath(), ".."),
    dbPath: join(app.getPath("userData"), "sessions.db"),
    apiKey: settings.apiKey,
    baseUrl: settings.baseUrl,
    model: settings.model,
    onEvent: (event: AgentEvent) => {
      if (event.type === "ready") {
        bridge?.send({
          id: randomUUID(),
          type: "settings.update",
          model: readSettings().model,
          max_steps: 8
        });
      }
      deliverEvent(event);
    },
    onError: (message: string) => {
      deliverEvent({ type: "error", message });
    }
  });
  bridge.start();
}

function stopBridge(): void {
  bridge?.stop();
  bridge = null;
}

app.whenReady().then(() => {
  electronApp.setAppUserModelId("com.studyspace.agent");

  app.on("browser-window-created", (_, window) => {
    optimizer.watchWindowShortcuts(window);
  });

  ipcMain.on("agent:send", (_event, request: AgentRequest) => {
    bridge?.send(request);
  });

  ipcMain.on("renderer:ready", () => {
    for (const event of pendingEvents.markReady()) {
      mainWindow?.webContents.send("agent:event", event);
    }
  });

  ipcMain.handle("settings:get", () => readSettings());

  ipcMain.handle("settings:set", (_event, settings: Settings) => {
    const previous = readSettings();
    writeSettings(settings);
    const needsRestart =
      previous.apiKey !== settings.apiKey || previous.baseUrl !== settings.baseUrl;
    if (needsRestart) {
      stopBridge();
      startBridge();
    } else {
      bridge?.send({
        id: randomUUID(),
        type: "settings.update",
        model: settings.model,
        max_steps: 8
      });
    }
  });

  createWindow();
  startBridge();

  app.on("activate", function () {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.on("before-quit", () => {
  stopBridge();
});
