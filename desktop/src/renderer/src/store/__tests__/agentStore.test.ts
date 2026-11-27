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
});
