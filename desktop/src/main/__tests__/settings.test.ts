import { describe, expect, it } from "vitest";
import {
  mergeSettings,
  normalizeMcpServers,
  normalizeTheme
} from "../settings";

const base = {
  apiKey: "",
  baseUrl: "https://api.deepseek.com/v1",
  model: "deepseek-chat",
  lastWorkspace: "",
  mcpServers: {},
  theme: "system" as const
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

  it("normalizes invalid theme to system", () => {
    expect(normalizeTheme("dark")).toBe("dark");
    expect(normalizeTheme("bogus")).toBe("system");
    expect(normalizeTheme(undefined)).toBe("system");
  });

  it("normalizes malformed mcp servers", () => {
    const result = normalizeMcpServers({
      good: {
        command: "python",
        args: ["a", 1, ""],
        env: { A: "1", B: 2 },
        enabled: false
      },
      missingCommand: { args: [] },
      notObject: "x"
    });
    expect(result).toEqual({
      good: { command: "python", args: ["a"], env: { A: "1" }, enabled: false }
    });
  });

  it("preserves previous theme when not provided", () => {
    const saved = {
      apiKey: "",
      baseUrl: base.baseUrl,
      model: base.model,
      lastWorkspace: ""
    } as never;
    expect(mergeSettings({ ...base, theme: "dark" }, saved).theme).toBe("dark");
  });
});

describe("normalizeMcpServers http", () => {
  it("normalizes http mcp servers and keeps reserved fields", () => {
    expect(
      normalizeMcpServers({
        remote: {
          transport: "http",
          url: "https://example.com/mcp",
          headers: { A: "1", B: 2 },
          enabled: true
        }
      })
    ).toEqual({
      remote: {
        transport: "http",
        command: "",
        args: [],
        env: {},
        url: "https://example.com/mcp",
        headers: { A: "1" },
        enabled: true,
        trusted: false
      }
    });
  });
});

describe("normalizeMcpServers trusted", () => {
  it("preserves explicit trusted flag", () => {
    expect(
      normalizeMcpServers({ demo: { command: "python", trusted: false } })
    ).toEqual({
      demo: {
        command: "python",
        args: [],
        env: {},
        enabled: true,
        trusted: false
      }
    });
  });
});

describe("normalizeMcpServers malformed trusted", () => {
  it("fails closed for non-boolean trusted values", () => {
    expect(
      normalizeMcpServers({ demo: { command: "python", trusted: "false" } })
    ).toEqual({
      demo: {
        command: "python",
        args: [],
        env: {},
        enabled: true,
        trusted: false
      }
    });
  });
});

describe("normalizeMcpServers oauth fields", () => {
  it("keeps oauth fields for http servers", () => {
    const result = normalizeMcpServers({
      gh: {
        transport: "http",
        url: "https://api.githubcopilot.com/mcp/",
        auth: "oauth",
        oauth_client_id: "Iv1.x",
        oauth_client_secret: "s",
        oauth_redirect_port: 9000,
        headers: {},
        enabled: true
      }
    });
    expect(result.gh.auth).toBe("oauth");
    expect(result.gh.oauth_client_id).toBe("Iv1.x");
    expect(result.gh.oauth_client_secret).toBe("s");
    expect(result.gh.oauth_redirect_port).toBe(9000);
  });

  it("drops oauth fields for stdio servers", () => {
    const result = normalizeMcpServers({
      demo: {
        command: "python",
        args: [],
        env: {},
        auth: "oauth",
        oauth_client_id: "x",
        enabled: true
      }
    });
    expect(result.demo.auth).toBeUndefined();
    expect(result.demo.oauth_client_id).toBeUndefined();
  });
});
