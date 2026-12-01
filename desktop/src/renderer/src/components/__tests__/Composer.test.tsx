import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Composer } from "../Composer";

describe("Composer", () => {
  it("sends on Enter and ignores empty input", () => {
    const onSend = vi.fn();
    render(<Composer onSend={onSend} onStop={vi.fn()} isStreaming={false} />);
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: "   " } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(onSend).not.toHaveBeenCalled();
    fireEvent.change(box, { target: { value: "你好" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(onSend).toHaveBeenCalledWith("你好");
  });

  it("inserts newline on Shift+Enter without sending", () => {
    const onSend = vi.fn();
    render(<Composer onSend={onSend} onStop={vi.fn()} isStreaming={false} />);
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: "第一行" } });
    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(onSend).not.toHaveBeenCalled();
  });

  it("keeps input when sending is cancelled", async () => {
    const onSend = vi.fn().mockResolvedValue(false);
    render(<Composer onSend={onSend} onStop={vi.fn()} isStreaming={false} />);
    const box = screen.getByRole("textbox") as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: "你好" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await Promise.resolve();
    await Promise.resolve();
    expect(box.value).toBe("你好");
  });
});
