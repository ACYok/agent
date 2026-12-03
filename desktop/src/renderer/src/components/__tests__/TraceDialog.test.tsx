import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TraceDialog } from "../TraceDialog";

const traces = [
  { name: "s1-1-a.jsonl", size: 10, modified_at: "2026-01-01T00:00:00" }
];
const events = [
  { ts: 1, type: "turn_start", data: { input: "hi" } },
  { ts: 2, type: "turn_end", data: { stop_reason: "completed", steps: 1 } }
];

describe("TraceDialog", () => {
  it("renders events and handles actions", () => {
    const onRefresh = vi.fn();
    const onSelect = vi.fn();
    render(
      <TraceDialog
        open
        sessionId="s1"
        traces={traces}
        events={events}
        selectedName="s1-1-a.jsonl"
        loading={false}
        onClose={vi.fn()}
        onRefresh={onRefresh}
        onSelect={onSelect}
      />
    );
    expect(screen.getByText(/turn_start/)).toBeTruthy();
    expect(screen.getByText(/输入：hi/)).toBeTruthy();
    fireEvent.click(screen.getByText("刷新"));
    expect(onRefresh).toHaveBeenCalled();
    fireEvent.click(screen.getByText("s1-1-a.jsonl"));
    expect(onSelect).toHaveBeenCalledWith("s1-1-a.jsonl");
  });

  it("shows an empty state", () => {
    render(
      <TraceDialog
        open
        sessionId="s1"
        traces={[]}
        events={[]}
        selectedName={null}
        loading={false}
        onClose={vi.fn()}
        onRefresh={vi.fn()}
        onSelect={vi.fn()}
      />
    );
    expect(screen.getByText("还没有轨迹")).toBeTruthy();
  });
});

describe("TraceDialog malformed events", () => {
  it("renders events with missing data safely", () => {
    render(
      <TraceDialog
        open
        sessionId="s1"
        traces={traces}
        events={[{ ts: 1, type: "turn_start" } as never]}
        selectedName="s1-1-a.jsonl"
        loading={false}
        onClose={vi.fn()}
        onRefresh={vi.fn()}
        onSelect={vi.fn()}
      />
    );
    expect(screen.getByText(/turn_start/)).toBeTruthy();
  });
});
