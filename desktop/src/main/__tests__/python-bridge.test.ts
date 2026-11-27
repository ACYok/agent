import { describe, expect, it, vi } from "vitest";
import { PythonBridge } from "../python-bridge";

function makeBridge(onError: (message: string) => void): PythonBridge {
  return new PythonBridge({
    pythonBin: "python",
    repoRoot: ".",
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
