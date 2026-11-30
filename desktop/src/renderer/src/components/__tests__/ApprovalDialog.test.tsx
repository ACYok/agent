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
});
