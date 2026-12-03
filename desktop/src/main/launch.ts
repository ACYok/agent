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
    const appDir = join(input.resourcesPath, "app");
    const srcDir = join(appDir, "src");
    // embeddable Python 的 ._pth 会替换 sys.path（隔离模式），-m 找不到源码，需显式加入
    const bootstrap =
      `import sys, runpy; ` +
      `sys.path.insert(0, ${JSON.stringify(appDir)}); ` +
      `sys.path.insert(0, ${JSON.stringify(srcDir)}); ` +
      `runpy.run_module("apps.bridge.main", run_name="__main__")`;
    return {
      command: join(pythonDir, "python.exe"),
      args: ["-c", bootstrap],
      cwd: appDir,
      pathPrefix: pythonDir
    };
  }
  return {
    command: input.envPython ?? "python",
    args: ["-m", "apps.bridge.main"],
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
