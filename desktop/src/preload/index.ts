import { contextBridge, ipcRenderer } from "electron";
import { electronAPI } from "@electron-toolkit/preload";
import type { AgentEvent, AgentRequest, Settings } from "../shared/protocol";

const api = {
  send: (request: AgentRequest): void => {
    ipcRenderer.send("agent:send", request);
  },
  onEvent: (callback: (event: AgentEvent) => void): (() => void) => {
    const listener = (_event: unknown, event: AgentEvent): void => {
      callback(event);
    };
    ipcRenderer.on("agent:event", listener);
    return () => ipcRenderer.removeListener("agent:event", listener);
  },
  getSettings: (): Promise<Settings> => ipcRenderer.invoke("settings:get"),
  saveSettings: (settings: Settings): Promise<void> =>
    ipcRenderer.invoke("settings:set", settings),
  pickWorkspace: (): Promise<string | null> =>
    ipcRenderer.invoke("workspace:pick"),
  revealWorkspace: (path: string): Promise<void> =>
    ipcRenderer.invoke("workspace:reveal", path),
  notifyReady: (): void => {
    ipcRenderer.send("renderer:ready");
  }
};

if (process.contextIsolated) {
  try {
    contextBridge.exposeInMainWorld("electron", electronAPI);
    contextBridge.exposeInMainWorld("api", api);
  } catch (error) {
    console.error(error);
  }
} else {
  // @ts-ignore (define in dts)
  window.electron = electronAPI;
  // @ts-ignore (define in dts)
  window.api = api;
}
