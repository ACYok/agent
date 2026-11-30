import { describe, expect, it } from "vitest";
import { mergeSettings } from "../settings";

const base = {
  apiKey: "",
  baseUrl: "https://api.deepseek.com/v1",
  model: "deepseek-chat",
  lastWorkspace: ""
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
});
