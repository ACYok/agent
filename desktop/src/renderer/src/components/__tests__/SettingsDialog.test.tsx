import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SettingsDialog } from "../SettingsDialog";
import type { Settings } from "../../../../shared/protocol";

const settings: Settings = {
  apiKey: "k",
  baseUrl: "https://api.deepseek.com/v1",
  model: "deepseek-chat",
  lastWorkspace: "",
  mcpServers: {
    demo: { command: "python", args: [], env: {}, enabled: true }
  },
  theme: "system"
};

function renderDialog(
  onSave = vi.fn(),
  onReloadMcp = vi.fn(),
  onAuthorize = vi.fn()
) {
  render(
    <SettingsDialog
      open
      settings={settings}
      serverStatuses={[{ name: "demo", status: "ready", tools: 2 }]}
      onClose={vi.fn()}
      onSave={onSave}
      onReloadMcp={onReloadMcp}
      onAuthorize={onAuthorize}
    />
  );
  return { onSave, onReloadMcp, onAuthorize };
}

describe("SettingsDialog MCP section", () => {
  it("toggles server enabled and saves", () => {
    const { onSave } = renderDialog();
    fireEvent.click(screen.getByLabelText("启用 demo"));
    fireEvent.click(screen.getByText("保存"));
    const saved = onSave.mock.calls[0][0] as Settings;
    expect(saved.mcpServers.demo.enabled).toBe(false);
  });

  it("calls reload when refreshing tools", () => {
    const { onReloadMcp } = renderDialog();
    fireEvent.click(screen.getByText("刷新工具"));
    expect(onReloadMcp).toHaveBeenCalled();
  });

  it("adds a server and saves it", () => {
    const { onSave } = renderDialog();
    fireEvent.click(screen.getByText("添加服务器"));
    fireEvent.change(screen.getByPlaceholderText("名称"), {
      target: { value: "extra" }
    });
    fireEvent.change(screen.getByPlaceholderText("命令"), {
      target: { value: "node" }
    });
    fireEvent.click(screen.getByText("保存服务器"));
    fireEvent.click(screen.getByText("保存"));
    const saved = onSave.mock.calls[0][0] as Settings;
    expect(saved.mcpServers.extra.command).toBe("node");
  });

  it("saves the selected theme", () => {
    const { onSave } = renderDialog();
    fireEvent.change(screen.getByLabelText("主题"), {
      target: { value: "dark" }
    });
    fireEvent.click(screen.getByText("保存"));
    const saved = onSave.mock.calls[0][0] as Settings;
    expect(saved.theme).toBe("dark");
  });

  it("shows a save error and keeps the dialog open", async () => {
    const onClose = vi.fn();
    const onSave = vi.fn().mockRejectedValue(new Error("boom"));
    render(
      <SettingsDialog
        open
        settings={settings}
        serverStatuses={[]}
        onClose={onClose}
        onSave={onSave}
        onReloadMcp={vi.fn()}
        onAuthorize={vi.fn()}
      />
    );
    fireEvent.click(screen.getByText("保存"));
    expect(await screen.findByText(/保存失败/)).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("SettingsDialog http servers", () => {
  const remote = {
    transport: "http" as const,
    command: "",
    args: [],
    env: {},
    url: "https://example.com/mcp",
    headers: { A: "1" },
    enabled: true,
    trusted: false
  };

  it("edits http servers without losing fields", () => {
    const onSave = vi.fn();
    render(
      <SettingsDialog
        open
        settings={{ ...settings, mcpServers: { remote } }}
        serverStatuses={[]}
        onClose={vi.fn()}
        onSave={onSave}
        onReloadMcp={vi.fn()}
        onAuthorize={vi.fn()}
      />
    );
    fireEvent.click(screen.getByText("编辑"));
    fireEvent.change(screen.getByLabelText("URL"), {
      target: { value: "https://example.com/mcp2" }
    });
    fireEvent.click(screen.getByText("保存服务器"));
    fireEvent.click(screen.getByText("保存"));
    const saved = onSave.mock.calls[0][0] as Settings;
    expect(saved.mcpServers.remote).toEqual({
      ...remote,
      url: "https://example.com/mcp2"
    });
  });

  it("creates http servers untrusted by default", () => {
    const { onSave } = renderDialog();
    fireEvent.click(screen.getByText("添加服务器"));
    fireEvent.change(screen.getByPlaceholderText("名称"), {
      target: { value: "remote" }
    });
    fireEvent.change(screen.getByLabelText("传输方式"), {
      target: { value: "http" }
    });
    fireEvent.change(screen.getByLabelText("URL"), {
      target: { value: "https://example.com/mcp" }
    });
    fireEvent.click(screen.getByText("保存服务器"));
    fireEvent.click(screen.getByText("保存"));
    const saved = onSave.mock.calls[0][0] as Settings;
    expect(saved.mcpServers.remote.transport).toBe("http");
    expect(saved.mcpServers.remote.url).toBe("https://example.com/mcp");
    expect(saved.mcpServers.remote.trusted).toBe(false);
  });
});

describe("SettingsDialog trust", () => {
  it("saves the trusted flag", () => {
    const { onSave } = renderDialog();
    fireEvent.click(screen.getByText("编辑"));
    fireEvent.click(screen.getByLabelText("信任此服务器"));
    fireEvent.click(screen.getByText("保存服务器"));
    fireEvent.click(screen.getByText("保存"));
    const saved = onSave.mock.calls[0][0] as Settings;
    expect(saved.mcpServers.demo.trusted).toBe(false);
  });
});

describe("SettingsDialog oauth", () => {
  it("saves oauth fields for an http server", () => {
    const { onSave } = renderDialog();
    fireEvent.click(screen.getByText("添加服务器"));
    fireEvent.change(screen.getByPlaceholderText("名称"), {
      target: { value: "gh" }
    });
    fireEvent.change(screen.getByLabelText("传输方式"), {
      target: { value: "http" }
    });
    fireEvent.change(
      screen.getByPlaceholderText("URL（例如 https://host/mcp）"),
      { target: { value: "https://api.githubcopilot.com/mcp/" } }
    );
    fireEvent.click(screen.getByLabelText("使用 OAuth 授权"));
    fireEvent.change(screen.getByLabelText("OAuth Client ID"), {
      target: { value: "Iv1.x" }
    });
    fireEvent.change(screen.getByLabelText("OAuth Client Secret"), {
      target: { value: "s" }
    });
    fireEvent.change(screen.getByLabelText("OAuth 回调端口"), {
      target: { value: "9000" }
    });
    fireEvent.click(screen.getByText("保存服务器"));
    fireEvent.click(screen.getByText("保存"));
    const saved = onSave.mock.calls[0][0] as Settings;
    expect(saved.mcpServers.gh.auth).toBe("oauth");
    expect(saved.mcpServers.gh.oauth_client_id).toBe("Iv1.x");
    expect(saved.mcpServers.gh.oauth_client_secret).toBe("s");
    expect(saved.mcpServers.gh.oauth_redirect_port).toBe(9000);
  });

  it("blocks oauth with an Authorization header", () => {
    const { onSave } = renderDialog();
    fireEvent.click(screen.getByText("编辑"));
    fireEvent.change(screen.getByLabelText("传输方式"), {
      target: { value: "http" }
    });
    fireEvent.change(
      screen.getByPlaceholderText("URL（例如 https://host/mcp）"),
      { target: { value: "https://x/mcp" } }
    );
    fireEvent.click(screen.getByLabelText("使用 OAuth 授权"));
    fireEvent.change(screen.getByLabelText("请求头"), {
      target: { value: "Authorization=Bearer t" }
    });
    fireEvent.click(screen.getByText("保存服务器"));
    expect(
      screen.getByText(/OAuth 模式不能同时设置 Authorization/)
    ).toBeTruthy();
    fireEvent.click(screen.getByText("保存"));
    const saved = onSave.mock.calls[0][0] as Settings;
    expect(saved.mcpServers.demo.auth).toBeUndefined();
  });
});

describe("SettingsDialog oauth status", () => {
  it("shows an authorize button when auth is required", () => {
    const onAuthorize = vi.fn();
    render(
      <SettingsDialog
        open
        settings={{
          ...settings,
          mcpServers: {
            gh: {
              transport: "http",
              command: "",
              args: [],
              env: {},
              url: "https://api.githubcopilot.com/mcp/",
              headers: {},
              enabled: true,
              auth: "oauth"
            }
          }
        }}
        serverStatuses={[{ name: "gh", status: "auth_required", tools: 0 }]}
        onClose={vi.fn()}
        onSave={vi.fn()}
        onReloadMcp={vi.fn()}
        onAuthorize={onAuthorize}
      />
    );
    fireEvent.click(screen.getByText("授权"));
    expect(onAuthorize).toHaveBeenCalledWith("gh");
  });

  it("shows the auth error message", () => {
    render(
      <SettingsDialog
        open
        settings={{
          ...settings,
          mcpServers: {
            gh: {
              transport: "http",
              command: "",
              args: [],
              env: {},
              url: "https://api.githubcopilot.com/mcp/",
              headers: {},
              enabled: true,
              auth: "oauth"
            }
          }
        }}
        serverStatuses={[
          {
            name: "gh",
            status: "auth_required",
            tools: 0,
            error: "无法打开浏览器，请手动访问: https://example.com/auth"
          }
        ]}
        onClose={vi.fn()}
        onSave={vi.fn()}
        onReloadMcp={vi.fn()}
        onAuthorize={vi.fn()}
      />
    );
    expect(screen.getByText(/无法打开浏览器/)).toBeTruthy();
  });
});
