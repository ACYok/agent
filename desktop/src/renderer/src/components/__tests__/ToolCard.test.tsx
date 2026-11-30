import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ToolCard } from "../ToolCard";
import type { ChatMessage } from "../../../../shared/protocol";

function toolMessage(overrides: Partial<ChatMessage>): ChatMessage {
  return {
    id: "c1",
    role: "tool",
    content: "",
    callId: "c1",
    name: "write_file",
    arguments: { path: "a.txt" },
    status: "running",
    ...overrides
  };
}

describe("ToolCard", () => {
  it("shows the denied status label", () => {
    render(<ToolCard message={toolMessage({ status: "denied" })} />);
    expect(screen.getByText("已拒绝")).toBeTruthy();
  });

  it("expands to show output", () => {
    render(
      <ToolCard
        message={toolMessage({ status: "ok", output: "已写入 a.txt" })}
      />
    );
    expect(screen.queryByText("已写入 a.txt")).toBeNull();
    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByText("已写入 a.txt")).toBeTruthy();
  });
});
