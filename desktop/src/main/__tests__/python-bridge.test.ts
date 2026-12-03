import { describe, expect, it, vi } from "vitest";
import { delimiter, dirname, join } from "path";
import { PythonBridge, buildBridgeEnv } from "../python-bridge";

function makeBridge(onError: (message: string) => void): PythonBridge {
  return new PythonBridge({
    pythonBin: "python",
    args: ["-m", "bridge.main"],
    cwd: ".",
    pathPrefix: "",
    dbPath: ":memory:",
    apiKey: "k",
    baseUrl: "https://api.deepseek.com/v1",
    model: "deepseek-chat",
    onEvent: vi.fn(),
    onError
  });
}

describe("PythonBridge.send", () => {
  it("reports an error when there is no child process", () => {
    const onError = vi.fn();
    makeBridge(onError).send({ id: "1", type: "session.list" });
    expect(onError).toHaveBeenCalled();
  });

  it("reports an error when writing to stdin throws", () => {
    const onError = vi.fn();
    const bridge = makeBridge(onError);
    (bridge as unknown as { child: unknown }).child = {
      killed: false,
      stdin: {
        write: () => {
          throw new Error("EPIPE");
        }
      }
    };
    bridge.send({ id: "1", type: "session.list" });
    expect(onError).toHaveBeenCalled();
  });
});

describe("buildBridgeEnv", () => {
  const options = {
    apiKey: "k",
    baseUrl: "https://api.deepseek.com/v1",
    model: "deepseek-chat",
    dbPath: ":memory:",
    pathPrefix: "C:\\py"
  };

  it("prefixes PATH with the bundled runtime", () => {
    const env = buildBridgeEnv(options, { PATH: "C:\\Windows" });
    expect(env.PATH).toBe(`C:\\py${delimiter}C:\\Windows`);
    expect(env.DEEPSEEK_API_KEY).toBe("k");
    expect(env.AGENT_DB_PATH).toBe(":memory:");
    expect(env.AGENT_TRACE_DIR).toBe(join(dirname(":memory:"), "traces"));
    expect(env.PYTHONIOENCODING).toBe("utf-8");
  });

  it("leaves PATH untouched when there is no prefix", () => {
    const env = buildBridgeEnv(
      { ...options, pathPrefix: "" },
      { PATH: "C:\\Windows" }
    );
    expect(env.PATH).toBe("C:\\Windows");
  });

  it("sets PATH to the prefix when the base env has none", () => {
    const env = buildBridgeEnv(options, {});
    expect(env.PATH).toBe("C:\\py");
  });
});

