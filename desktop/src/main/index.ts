import { app, shell, BrowserWindow, ipcMain, dialog } from "electron";
import { join } from "path";
import { randomUUID } from "crypto";
import { electronApp, optimizer, is } from "@electron-toolkit/utils";
import icon from "../../resources/icon.png?asset";
import { PythonBridge } from "./python-bridge";
import { readSettings, writeSettings, mergeSettings } from "./settings";
import { PendingEvents } from "../shared/pending-events";
import { isAllowedNavigation, isExternalHttpUrl } from "./navigation";
import { resolveBridgeLaunch, resolveUserDataPath } from "./launch";
import type { AgentEvent, AgentRequest, Settings } from "../shared/protocol";

// productName 从 desktop 变为 Mini Agent 会改变默认 userData 位置，固定以保留现有设置与会话
app.setPath("userData", resolveUserDataPath(app.getPath("appData")));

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
  const launch = resolveBridgeLaunch({
    isPackaged: app.isPackaged,
    resourcesPath: process.resourcesPath,
    appPath: app.getAppPath(),
    envPython: process.env.AGENT_PYTHON
  });
  bridge = new PythonBridge({
    pythonBin: launch.command,
    args: launch.args,
    cwd: launch.cwd,
    pathPrefix: launch.pathPrefix,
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
          max_steps: 8,
          mcp_servers: readSettings().mcpServers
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
    const merged = mergeSettings(previous, settings);
    writeSettings(merged);
    const needsRestart =
      previous.apiKey !== merged.apiKey || previous.baseUrl !== merged.baseUrl;
    if (needsRestart) {
      stopBridge();
      startBridge();
    } else {
      bridge?.send({
        id: randomUUID(),
        type: "settings.update",
        model: merged.model,
        max_steps: 8,
        mcp_servers: merged.mcpServers
      });
    }
  });

  ipcMain.handle("workspace:pick", async () => {
    const previous = readSettings();
    const options = {
      title: "选择工作区目录",
      properties: ["openDirectory"] as Array<"openDirectory">,
      defaultPath: previous.lastWorkspace || undefined
    };
    const result = mainWindow
      ? await dialog.showOpenDialog(mainWindow, options)
      : await dialog.showOpenDialog(options);
    if (result.canceled || result.filePaths.length === 0) {
      return null;
    }
    const workspace = result.filePaths[0];
    writeSettings({ ...previous, lastWorkspace: workspace });
    return workspace;
  });

  ipcMain.handle("workspace:reveal", (_event, path: string) =>
    shell.openPath(path)
  );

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
