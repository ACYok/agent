import type { ComponentProps } from "react";
import { render, screen, fireEvent, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Sidebar, formatSessionTime } from "../Sidebar";

const sessions = [
  {
    id: "a1",
    title: "旧会话",
    workspace: "D:\\ws\\alpha",
    created_at: "2026-11-27T08:00:00",
    updated_at: "2026-11-27T08:00:00"
  },
  {
    id: "b1",
    title: "Beta 会话",
    workspace: "D:\\ws\\beta",
    created_at: "2026-11-28T09:00:00",
    updated_at: "2026-11-28T09:00:00"
  },
  {
    id: "a2",
    title: "新会话",
    workspace: "D:\\ws\\alpha",
    created_at: "2026-11-27T12:00:00",
    updated_at: "2026-11-27T12:00:00"
  },
  {
    id: "n1",
    title: "无工作区",
    workspace: "",
    created_at: "2026-11-26T10:00:00",
    updated_at: "2026-11-26T10:00:00"
  }
];

describe("Sidebar", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  function renderSidebar(
    overrides: Partial<ComponentProps<typeof Sidebar>> = {}
  ) {
    return render(
      <Sidebar
        sessions={sessions}
        activeId={null}
        onSelect={vi.fn()}
        onNew={vi.fn()}
        onNewInWorkspace={vi.fn()}
        onRevealWorkspace={vi.fn()}
        onOpenSettings={vi.fn()}
        onDelete={vi.fn()}
        {...overrides}
      />
    );
  }

  it("renders sessions and fires select", () => {
    const onSelect = vi.fn();
    renderSidebar({ onSelect });
    fireEvent.click(screen.getByText("旧会话"));
    expect(onSelect).toHaveBeenCalledWith("a1");
  });

  it("groups by workspace ordered by latest activity", () => {
    renderSidebar();
    const labels = screen
      .getAllByRole("button", { name: /会话分组$/ })
      .map((element) => element.getAttribute("aria-label"));
    expect(labels).toEqual([
      "beta 会话分组",
      "alpha 会话分组",
      "未选择工作区 会话分组"
    ]);
  });

  it("does not show a session count on the group header", () => {
    renderSidebar();
    const toggle = screen.getByRole("button", { name: "alpha 会话分组" });
    expect(toggle.textContent).not.toContain("2");
  });

  it("orders sessions inside a workspace by updated time", () => {
    renderSidebar();
    const alphaGroup = screen
      .getByText("alpha")
      .closest("[data-workspace]") as HTMLElement;
    const titles = within(alphaGroup)
      .getAllByText(/会话$/)
      .map((element) => element.textContent);
    expect(titles).toEqual(["新会话", "旧会话"]);
  });

  it("collapses a workspace and persists it in localStorage", () => {
    const first = renderSidebar();
    expect(screen.queryByText("新会话")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "alpha 会话分组" }));
    expect(screen.queryByText("新会话")).toBeNull();
    expect(
      JSON.parse(localStorage.getItem("sidebar.collapsedWorkspaces") ?? "[]")
    ).toContain("D:\\ws\\alpha");
    first.unmount();
    renderSidebar();
    expect(screen.queryByText("新会话")).toBeNull();
  });

  it("creates a new conversation in that workspace via the plus button", () => {
    const onNewInWorkspace = vi.fn();
    renderSidebar({ onNewInWorkspace });
    fireEvent.click(screen.getByRole("button", { name: "在 alpha 新建对话" }));
    expect(onNewInWorkspace).toHaveBeenCalledWith("D:\\ws\\alpha");
  });

  it("hides plus button for sessions without a workspace", () => {
    renderSidebar();
    expect(
      screen.queryByRole("button", { name: "在 未选择工作区 新建对话" })
    ).toBeNull();
  });

  it("survives corrupted localStorage", () => {
    localStorage.setItem("sidebar.collapsedWorkspaces", "{not json");
    renderSidebar();
    expect(screen.queryByText("新会话")).toBeTruthy();
  });

  it("treats same-named workspaces at different paths as separate groups", () => {
    const sameName = [
      {
        id: "x1",
        title: "A会话",
        workspace: "D:\\ws\\a\\alpha",
        created_at: "2026-11-27T10:00:00",
        updated_at: "2026-11-27T10:00:00"
      },
      {
        id: "x2",
        title: "B会话",
        workspace: "D:\\ws\\b\\alpha",
        created_at: "2026-11-27T11:00:00",
        updated_at: "2026-11-27T11:00:00"
      }
    ];
    renderSidebar({ sessions: sameName });
    const headers = screen.getAllByRole("button", { name: "alpha 会话分组" });
    expect(headers).toHaveLength(2);
    fireEvent.click(headers[0]);
    const hiddenCount = [screen.queryByText("A会话"), screen.queryByText("B会话")]
      .filter(Boolean).length;
    expect(hiddenCount).toBe(1);
  });

  it("opens the workspace actions menu and reveals the folder", () => {
    const onRevealWorkspace = vi.fn();
    renderSidebar({ onRevealWorkspace });
    fireEvent.click(screen.getByRole("button", { name: "alpha 工作区操作" }));
    fireEvent.click(screen.getByText("在资源管理器中打开"));
    expect(onRevealWorkspace).toHaveBeenCalledWith("D:\\ws\\alpha");
    expect(screen.queryByText("在资源管理器中打开")).toBeNull();
  });

  it("copies the workspace path", () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true
    });
    renderSidebar();
    fireEvent.click(screen.getByRole("button", { name: "alpha 工作区操作" }));
    fireEvent.click(screen.getByText("复制路径"));
    expect(writeText).toHaveBeenCalledWith("D:\\ws\\alpha");
    expect(screen.getByText("已复制")).toBeTruthy();
  });

  it("closes the menu on Escape", () => {
    renderSidebar();
    fireEvent.click(screen.getByRole("button", { name: "alpha 工作区操作" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByText("在资源管理器中打开")).toBeNull();
  });

  it("closes the menu when its trigger is clicked again", () => {
    renderSidebar();
    const trigger = screen.getByRole("button", { name: "alpha 工作区操作" });
    fireEvent.mouseDown(trigger);
    fireEvent.click(trigger);
    expect(screen.queryByText("在资源管理器中打开")).toBeTruthy();
    fireEvent.mouseDown(trigger);
    fireEvent.click(trigger);
    expect(screen.queryByText("在资源管理器中打开")).toBeNull();
  });

  it("closes the menu when clicking outside", () => {
    renderSidebar();
    fireEvent.click(screen.getByRole("button", { name: "alpha 工作区操作" }));
    fireEvent.mouseDown(document.body);
    expect(screen.queryByText("在资源管理器中打开")).toBeNull();
  });

  it("supports keyboard selection on a session row", () => {
    const onSelect = vi.fn();
    renderSidebar({ onSelect });
    const row = screen.getByRole("button", { name: "旧会话" });
    expect(row.tabIndex).toBe(0);
    fireEvent.keyDown(row, { key: "Enter" });
    expect(onSelect).toHaveBeenCalledWith("a1");
  });

  it("hides the actions menu for sessions without a workspace", () => {
    renderSidebar();
    expect(
      screen.queryByRole("button", { name: "未选择工作区 工作区操作" })
    ).toBeNull();
  });

  it("shows a relative time on each session row", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-07T15:30:00"));
    try {
      renderSidebar({
        sessions: [
          {
            id: "t1",
            title: "时间会话",
            workspace: "D:\\ws\\alpha",
            created_at: "2026-12-07T09:05:00",
            updated_at: "2026-12-07T09:05:00"
          }
        ]
      });
      expect(screen.getByText("今天 09:05")).toBeTruthy();
      expect(screen.getByLabelText("删除会话")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("formatSessionTime", () => {
  const now = new Date("2026-12-07T15:30:00");

  it("formats today with HH:mm", () => {
    expect(formatSessionTime("2026-12-07T09:05:00", now)).toBe("今天 09:05");
  });

  it("formats yesterday", () => {
    expect(formatSessionTime("2026-12-06T23:59:00", now)).toBe("昨天");
  });

  it("formats older dates as YYYY-MM-DD", () => {
    expect(formatSessionTime("2026-11-28T09:00:00", now)).toBe("2026-11-28");
  });

  it("treats a session from just after midnight as today", () => {
    const justAfterMidnight = new Date("2026-12-08T00:01:00");
    expect(formatSessionTime("2026-12-07T23:59:00", justAfterMidnight)).toBe(
      "昨天"
    );
  });
});
