import { describe, expect, it } from "vitest";
import { delimiter, join, resolve } from "path";
import {
  resolveBridgeLaunch,
  resolveUserDataPath,
  withPathPrefix
} from "../launch";

describe("resolveBridgeLaunch", () => {
  it("uses system python and repo root in development", () => {
    const appPath = "C:\\repo\\desktop";
    expect(
      resolveBridgeLaunch({
        isPackaged: false,
        resourcesPath: "C:\\electron\\resources",
        appPath
      })
    ).toEqual({
      command: "python",
      args: ["-m", "apps.bridge.main"],
      cwd: resolve(appPath, ".."),
      pathPrefix: ""
    });
  });

  it("honors AGENT_PYTHON in development", () => {
    const launch = resolveBridgeLaunch({
      isPackaged: false,
      resourcesPath: "C:\\electron\\resources",
      appPath: "C:\\repo\\desktop",
      envPython: "C:\\Python\\python.exe"
    });
    expect(launch.command).toBe("C:\\Python\\python.exe");
  });

  it("uses the bundled runtime in packaged builds and ignores AGENT_PYTHON", () => {
    const resourcesPath = "C:\\Program Files\\Mini Agent\\resources";
    const appDir = join(resourcesPath, "app");
    expect(
      resolveBridgeLaunch({
        isPackaged: true,
        resourcesPath,
        appPath: join(resourcesPath, "app.asar"),
        envPython: "C:\\other\\python.exe"
      })
    ).toEqual({
      command: join(resourcesPath, "python", "python.exe"),
      args: [
        "-c",
        `import sys, runpy; sys.path.insert(0, ${JSON.stringify(appDir)}); sys.path.insert(0, ${JSON.stringify(join(appDir, "src"))}); runpy.run_module("apps.bridge.main", run_name="__main__")`
      ],
      cwd: appDir,
      pathPrefix: join(resourcesPath, "python")
    });
  });

  it("keeps spaces and non-ASCII in paths", () => {
    const resourcesPath = "C:\\Users\\张三\\AppData\\Local\\Mini Agent\\resources";
    const launch = resolveBridgeLaunch({
      isPackaged: true,
      resourcesPath,
      appPath: join(resourcesPath, "app.asar")
    });
    expect(launch.command).toBe(join(resourcesPath, "python", "python.exe"));
    expect(launch.cwd).toBe(join(resourcesPath, "app"));
  });
});

describe("withPathPrefix", () => {
  it("returns the existing PATH when there is no prefix", () => {
    expect(withPathPrefix("", "C:\\Windows")).toBe("C:\\Windows");
  });

  it("prepends the prefix to PATH", () => {
    expect(withPathPrefix("C:\\py", "C:\\Windows")).toBe(
      `C:\\py${delimiter}C:\\Windows`
    );
  });

  it("returns the prefix when PATH is missing", () => {
    expect(withPathPrefix("C:\\py", undefined)).toBe("C:\\py");
  });
});

describe("resolveUserDataPath", () => {
  it("pins userData to the existing desktop folder", () => {
    expect(resolveUserDataPath("C:\\Users\\me\\AppData\\Roaming")).toBe(
      join("C:\\Users\\me\\AppData\\Roaming", "desktop")
    );
  });
});
