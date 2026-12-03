import { beforeEach, describe, expect, it } from "vitest";
import { useAgentStore } from "../agentStore";

function reset() {
  useAgentStore.setState({
    sessions: [],
    activeSessionId: null,
    messages: [],
    streamingText: "",
    isStreaming: false,
    settings: null,
    error: null,
    pendingTurn: null,
    pendingApproval: null,
    mcpServers: [],
    traceFiles: [],
    traceEvents: [],
    traceName: null,
    traceLoading: false,
    traceSessionId: null,
  });
}

describe("agentStore.applyEvent", () => {
  beforeEach(reset);

  it("routes deltas only to the active session", () => {
    useAgentStore.setState({ activeSessionId: "s1", isStreaming: true });
    useAgentStore.getState().applyEvent({
      type: "assistant.delta", session_id: "s1", text: "你",
    } as never);
    useAgentStore.getState().applyEvent({
      type: "assistant.delta", session_id: "s2", text: "别的",
    } as never);
    expect(useAgentStore.getState().streamingText).toBe("你");
  });

  it("finalizes assistant message on assistant.done", () => {
    useAgentStore.setState({ activeSessionId: "s1", isStreaming: true, streamingText: "你好" });
    useAgentStore.getState().applyEvent({
      type: "assistant.done", session_id: "s1", text: "你好", interrupted: false,
    } as never);
    const state = useAgentStore.getState();
    expect(state.messages.at(-1)).toMatchObject({ role: "assistant", content: "你好" });
    expect(state.streamingText).toBe("");
  });

  it("marks interrupted assistant message", () => {
    useAgentStore.setState({ activeSessionId: "s1", isStreaming: true, streamingText: "部分" });
    useAgentStore.getState().applyEvent({
      type: "assistant.done", session_id: "s1", text: "部分", interrupted: true,
    } as never);
    expect(useAgentStore.getState().messages.at(-1)).toMatchObject({
      content: "部分", interrupted: true,
    });
  });

  it("surfaces error events", () => {
    useAgentStore.getState().applyEvent({ type: "error", message: "Python 进程已退出" } as never);
    expect(useAgentStore.getState().error).toBe("Python 进程已退出");
  });

  it("loads session list and messages", () => {
    useAgentStore.getState().applyEvent({
      type: "session.list.result",
      sessions: [{ id: "s1", title: "t", workspace: "", created_at: "x", updated_at: "y" }],
    } as never);
    useAgentStore.getState().applyEvent({
      type: "session.load.result",
      session: { id: "s1", title: "t", workspace: "", created_at: "x", updated_at: "y" },
      messages: [{ role: "user", content: "嗨", interrupted: false }],
    } as never);
    const state = useAgentStore.getState();
    expect(state.sessions).toHaveLength(1);
    expect(state.activeSessionId).toBe("s1");
    expect(state.messages[0]).toMatchObject({ role: "user", content: "嗨" });
  });

  it("recovers from a rejected turn and removes the optimistic message", () => {
    useAgentStore.setState({ activeSessionId: "s1", isStreaming: false, messages: [] });
    useAgentStore.getState().sendTurn("你好");
    const pending = useAgentStore.getState().pendingTurn;
    expect(pending).not.toBeNull();
    expect(useAgentStore.getState().messages).toHaveLength(1);
    useAgentStore.getState().applyEvent({
      type: "error", id: pending!.requestId, message: "已有对话在进行中",
    } as never);
    const state = useAgentStore.getState();
    expect(state.isStreaming).toBe(false);
    expect(state.messages).toHaveLength(0);
    expect(state.pendingTurn).toBeNull();
  });

  it("tracks tool cards through approval lifecycle", () => {
    useAgentStore.setState({ activeSessionId: "s1", messages: [] });
    useAgentStore.getState().applyEvent({
      type: "tool.started", session_id: "s1", call_id: "c1",
      name: "write_file", arguments: { path: "a.txt", content: "x" },
    } as never);
    useAgentStore.getState().applyEvent({
      type: "approval.request", id: "a1", session_id: "s1", call_id: "c1",
      tool: "write_file", arguments: { path: "a.txt", content: "x" }, preview: "写 a.txt",
    } as never);
    let card = useAgentStore.getState().messages.at(-1) as never as {
      status: string;
      output?: string;
    };
    expect(card.status).toBe("awaiting_approval");
    expect(useAgentStore.getState().pendingApproval?.id).toBe("a1");

    useAgentStore.getState().applyEvent({
      type: "tool.result", session_id: "s1", call_id: "c1",
      name: "write_file", status: "ok", output: "已写入 a.txt",
    } as never);
    card = useAgentStore.getState().messages.at(-1) as never as { status: string; output: string };
    expect(card.status).toBe("ok");
    expect(card.output).toBe("已写入 a.txt");
    expect(useAgentStore.getState().pendingApproval).toBeNull();
  });

  it("filters tool events from other sessions", () => {
    useAgentStore.setState({ activeSessionId: "s1", messages: [] });
    useAgentStore.getState().applyEvent({
      type: "tool.started", session_id: "s2", call_id: "c1",
      name: "read_file", arguments: { path: "a.txt" },
    } as never);
    expect(useAgentStore.getState().messages).toHaveLength(0);
  });

  it("keeps the specific error when turn.done reports error", () => {
    useAgentStore.setState({ activeSessionId: "s1", error: null });
    useAgentStore.getState().applyEvent({
      type: "error", message: "该会话没有工作区，请新建会话",
    } as never);
    useAgentStore.getState().applyEvent({
      type: "turn.done", session_id: "s1", stop_reason: "error", steps: 0,
    } as never);
    expect(useAgentStore.getState().error).toBe("该会话没有工作区，请新建会话");
  });

  it("gives each tool call its own card even when call ids repeat", () => {
    useAgentStore.setState({ activeSessionId: "s1", messages: [], pendingApproval: null });
    const events = useAgentStore.getState();
    events.applyEvent({
      type: "tool.started", session_id: "s1", call_id: "c1",
      name: "read_file", arguments: { path: "a" },
    } as never);
    events.applyEvent({
      type: "tool.result", session_id: "s1", call_id: "c1",
      name: "read_file", status: "ok", output: "one",
    } as never);
    events.applyEvent({
      type: "tool.started", session_id: "s1", call_id: "c1",
      name: "read_file", arguments: { path: "b" },
    } as never);
    events.applyEvent({
      type: "tool.result", session_id: "s1", call_id: "c1",
      name: "read_file", status: "error", output: "two",
    } as never);
    const tools = useAgentStore.getState().messages.filter((m) => m.role === "tool");
    expect(tools).toHaveLength(2);
    expect(tools[0].status).toBe("ok");
    expect(tools[1].status).toBe("error");
  });

  it("stores mcp server statuses", () => {
    useAgentStore.getState().applyEvent({
      type: "mcp.servers",
      servers: [{ name: "demo", status: "ready", tools: 2 }],
    } as never);
    expect(useAgentStore.getState().mcpServers).toEqual([
      { name: "demo", status: "ready", tools: 2 },
    ]);
  });

  it("marks the card running after an approval decision", () => {
    useAgentStore.setState({
      activeSessionId: "s1",
      messages: [
        {
          id: "m1",
          role: "tool",
          content: "",
          callId: "c1",
          name: "write_file",
          arguments: {},
          status: "awaiting_approval",
        },
      ],
      pendingApproval: {
        id: "a1",
        callId: "c1",
        tool: "write_file",
        arguments: {},
        preview: "",
      },
    });
    useAgentStore.getState().respondApproval("allow_once");
    const state = useAgentStore.getState();
    expect(state.messages[0].status).toBe("running");
    expect(state.pendingApproval).toBeNull();
  });

  it("stores diff from approval request", () => {
    useAgentStore.setState({ activeSessionId: "s1", messages: [] });
    useAgentStore.getState().applyEvent({
      type: "approval.request", id: "a1", session_id: "s1", call_id: "c1",
      tool: "write_file", arguments: {}, preview: "p", diff: "+hello",
    } as never);
    expect(useAgentStore.getState().pendingApproval?.diff).toBe("+hello");
  });
});

describe("agentStore traces", () => {
  beforeEach(reset);

  it("stores trace list and events", () => {
    useAgentStore.setState({ traceSessionId: "s1" });
    useAgentStore.getState().applyEvent({
      type: "trace.list.result",
      session_id: "s1",
      traces: [
        { name: "s1-1-a.jsonl", size: 10, modified_at: "2026-01-01T00:00:00" }
      ]
    } as never);
    expect(useAgentStore.getState().traceFiles).toHaveLength(1);

    useAgentStore.getState().applyEvent({
      type: "trace.load.result",
      session_id: "s1",
      name: "s1-1-a.jsonl",
      events: [{ ts: 1, type: "turn_start", data: {} }]
    } as never);
    expect(useAgentStore.getState().traceEvents).toHaveLength(1);
  });
});

describe("agentStore trace session guard", () => {
  beforeEach(reset);

  it("ignores trace results for another session", () => {
    useAgentStore.setState({
      traceSessionId: "s2",
      traceName: "s1-1-a.jsonl"
    });
    useAgentStore.getState().applyEvent({
      type: "trace.list.result",
      session_id: "s1",
      traces: [
        { name: "s1-1-a.jsonl", size: 1, modified_at: "x" }
      ]
    } as never);
    expect(useAgentStore.getState().traceFiles).toHaveLength(0);

    useAgentStore.getState().applyEvent({
      type: "trace.load.result",
      session_id: "s1",
      name: "s1-1-a.jsonl",
      events: [{ ts: 1, type: "turn_start", data: {} }]
    } as never);
    expect(useAgentStore.getState().traceEvents).toHaveLength(0);
  });
});
