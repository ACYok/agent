import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApprovalDialog } from "../ApprovalDialog";

const pending = {
  id: "a1",
  callId: "c1",
  tool: "write_file",
  arguments: { path: "a.txt", content: "x" },
  preview: "a.txt（1 字符）"
};

describe("ApprovalDialog", () => {
  it("returns allow_once", () => {
    const onDecide = vi.fn();
    render(<ApprovalDialog pending={pending} onDecide={onDecide} />);
    fireEvent.click(screen.getByText("允许一次"));
    expect(onDecide).toHaveBeenCalledWith("allow_once");
  });

  it("returns allow_session", () => {
    const onDecide = vi.fn();
    render(<ApprovalDialog pending={pending} onDecide={onDecide} />);
    fireEvent.click(screen.getByText("本会话允许"));
    expect(onDecide).toHaveBeenCalledWith("allow_session");
  });

  it("returns deny on Escape", () => {
    const onDecide = vi.fn();
    render(<ApprovalDialog pending={pending} onDecide={onDecide} />);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onDecide).toHaveBeenCalledWith("deny");
  });

  it("renders diff lines with colors", () => {
    render(
      <ApprovalDialog
        pending={{ ...pending, diff: "+added\n-removed" }}
        onDecide={vi.fn()}
      />
    );
    expect(screen.getByText("+added").className).toContain("text-green-600");
    expect(screen.getByText("-removed").className).toContain("text-red-600");
  });

  it("shows an error message", () => {
    render(
      <ApprovalDialog
        pending={pending}
        onDecide={vi.fn()}
        error="无效的审批响应"
      />
    );
    expect(screen.getByText("无效的审批响应")).toBeTruthy();
  });
});
