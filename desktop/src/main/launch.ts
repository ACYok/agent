import { delimiter, join, resolve } from "path";

export interface BridgeLaunchInput {
  isPackaged: boolean;
  resourcesPath: string;
  appPath: string;
  envPython?: string;
}

export interface BridgeLaunch {
  command: string;
  args: string[];
  cwd: string;
  pathPrefix: string;
}

export function resolveBridgeLaunch(input: BridgeLaunchInput): BridgeLaunch {
  if (input.isPackaged) {
    const pythonDir = join(input.resourcesPath, "python");
    return {
      command: join(pythonDir, "python.exe"),
      args: ["-m", "bridge.main"],
      cwd: join(input.resourcesPath, "app"),
      pathPrefix: pythonDir
    };
  }
  return {
    command: input.envPython ?? "python",
    args: ["-m", "bridge.main"],
    cwd: resolve(input.appPath, ".."),
    pathPrefix: ""
  };
}

export function withPathPrefix(
  pathPrefix: string,
  envPath: string | undefined
): string {
  if (!pathPrefix) {
    return envPath ?? "";
  }
  return envPath ? `${pathPrefix}${delimiter}${envPath}` : pathPrefix;
}

export function resolveUserDataPath(appData: string): string {
  return join(appData, "desktop");
}
