import { describe, expect, it } from "vitest";
import { mergeSettings } from "../settings";

const base = {
  apiKey: "",
  baseUrl: "https://api.deepseek.com/v1",
  model: "deepseek-chat",
  lastWorkspace: "",
  mcpServers: {}
};

describe("mergeSettings", () => {
  it("preserves the previous workspace when saving from the dialog", () => {
    expect(mergeSettings({ ...base, lastWorkspace: "D:/work" }, base).lastWorkspace).toBe(
      "D:/work"
    );
  });

  it("keeps explicitly provided workspace", () => {
    expect(
      mergeSettings(base, { ...base, lastWorkspace: "D:/new" }).lastWorkspace
    ).toBe("D:/new");
  });

  it("preserves previous mcp servers when not provided", () => {
    const previous = {
      ...base,
      mcpServers: {
        demo: { command: "python", args: [], env: {}, enabled: true }
      }
    };
    const saved = {
      apiKey: "",
      baseUrl: base.baseUrl,
      model: base.model,
      lastWorkspace: ""
    } as never;
    expect(mergeSettings(previous, saved).mcpServers).toEqual(
      previous.mcpServers
    );
  });

  it("keeps provided mcp servers", () => {
    const next = {
      ...base,
      mcpServers: {
        x: { command: "x", args: [], env: {}, enabled: false }
      }
    };
    expect(mergeSettings(base, next).mcpServers).toEqual(next.mcpServers);
  });
});
