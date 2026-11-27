import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Sidebar } from "../Sidebar";

const sessions = [
  { id: "s1", title: "会话一", workspace: "", created_at: "2026-11-27T10:00:00", updated_at: "2026-11-27T10:00:00" },
];

describe("Sidebar", () => {
  it("renders sessions and fires select", () => {
    const onSelect = vi.fn();
    render(
      <Sidebar
        sessions={sessions}
        activeId={null}
        onSelect={onSelect}
        onNew={vi.fn()}
        onOpenSettings={vi.fn()}
        onDelete={vi.fn()}
      />
    );
    fireEvent.click(screen.getByText("会话一"));
    expect(onSelect).toHaveBeenCalledWith("s1");
  });
});
