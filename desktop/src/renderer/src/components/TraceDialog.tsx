import type { TraceEventRecord, TraceFile } from "../../../shared/protocol";

interface Props {
  open: boolean;
  sessionId: string | null;
  traces: TraceFile[];
  events: TraceEventRecord[];
  selectedName: string | null;
  loading: boolean;
  onClose: () => void;
  onRefresh: () => void;
  onSelect: (name: string) => void;
}

function formatClock(value: string | number): string {
  const date =
    typeof value === "number" ? new Date(value * 1000) : new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleTimeString();
}

function summarize(event: TraceEventRecord): string {
  const data =
    event.data && typeof event.data === "object" ? event.data : {};
  switch (event.type) {
    case "turn_start":
      return `输入：${String(data.input ?? "")}`;
    case "llm_request":
      return `step ${String(data.step ?? "")} · ${String(
        data.messages ?? ""
      )} 条消息 · ${String(data.tools ?? "")} 个工具`;
    case "llm_response": {
      const usage = data.usage ? ` · ${JSON.stringify(data.usage)}` : "";
      return `step ${String(data.step ?? "")} · ${String(
        data.text ?? ""
      )}${usage}`;
    }
    case "tool_call":
      return `${String(data.name ?? "")}(${JSON.stringify(
        data.arguments ?? {}
      )})`;
    case "tool_result":
      return `${String(data.name ?? "")} · ${String(data.status ?? "")}`;
    case "tool_denied":
      return `${String(data.name ?? "")} · 已拒绝`;
    case "turn_end":
      return `${String(data.stop_reason ?? "")} · ${String(
        data.steps ?? ""
      )} 步`;
    default:
      return JSON.stringify(data);
  }
}

export function TraceDialog({
  open,
  sessionId,
  traces,
  events,
  selectedName,
  loading,
  onClose,
  onRefresh,
  onSelect
}: Props) {
  if (!open) {
    return null;
  }
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30">
      <div className="flex h-[80vh] w-[900px] max-w-[95vw] flex-col rounded-2xl bg-[var(--panel)] p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold text-[var(--text)]">
              执行轨迹
            </h2>
            <p className="text-xs text-[var(--muted)]">会话 {sessionId ?? ""}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-sm text-[var(--muted)]"
          >
            关闭
          </button>
        </div>
        <div className="flex min-h-0 flex-1 gap-4">
          <aside className="flex w-64 flex-col gap-2 overflow-y-auto border-r border-[var(--border)] pr-4">
            <button
              type="button"
              onClick={onRefresh}
              className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-sm text-[var(--muted)]"
            >
              刷新
            </button>
            {traces.length === 0 ? (
              <p className="text-xs text-[var(--muted)]">还没有轨迹</p>
            ) : (
              traces.map((trace) => (
                <button
                  key={trace.name}
                  type="button"
                  onClick={() => onSelect(trace.name)}
                  className={`rounded-lg px-3 py-2 text-left text-xs ${
                    trace.name === selectedName
                      ? "bg-[var(--accent)]/10 text-[var(--accent)]"
                      : "text-[var(--muted)]"
                  }`}
                >
                  <span className="block truncate">{trace.name}</span>
                  <span className="block">
                    {formatClock(trace.modified_at)} · {trace.size} B
                  </span>
                </button>
              ))
            )}
          </aside>
          <section className="min-w-0 flex-1 overflow-y-auto">
            {loading ? (
              <p className="text-sm text-[var(--muted)]">加载中…</p>
            ) : events.length === 0 ? (
              <p className="text-sm text-[var(--muted)]">选择一份轨迹查看</p>
            ) : (
              <ol className="space-y-2">
                {events.map((event, index) => (
                  <li
                    key={`${event.ts}-${index}`}
                    className="rounded-lg border border-[var(--border)] px-3 py-2 text-xs"
                  >
                    <div className="flex items-center gap-2 text-[var(--muted)]">
                      <span>{formatClock(event.ts)}</span>
                      <span className="font-medium text-[var(--text)]">
                        {event.type}
                      </span>
                    </div>
                    <p className="mt-1 break-words text-[var(--text)]">
                      {summarize(event)}
                    </p>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
