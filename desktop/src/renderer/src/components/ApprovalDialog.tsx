import { useEffect } from "react";

interface PendingApproval {
  id: string;
  callId: string;
  tool: string;
  arguments: Record<string, unknown>;
  preview: string;
  diff?: string;
}

interface Props {
  pending: PendingApproval | null;
  onDecide: (decision: "allow_once" | "allow_session" | "deny") => void;
  error?: string | null;
}

export function ApprovalDialog({ pending, onDecide, error }: Props) {
  useEffect(() => {
    if (!pending) {
      return;
    }
    const listener = (event: KeyboardEvent): void => {
      if (event.key === "Escape") {
        onDecide("deny");
      }
    };
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, [pending, onDecide]);

  if (!pending) {
    return null;
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30">
      <div className="w-[520px] space-y-4 rounded-2xl bg-[var(--panel)] p-6 shadow-xl">
        <h2 className="text-lg font-semibold text-[var(--text)]">需要你的确认</h2>
        <p className="text-sm text-[var(--muted)]">
          工具：<span className="font-mono text-[var(--text)]">{pending.tool}</span>
        </p>
        {pending.diff ? (
          <div className="max-h-60 overflow-auto whitespace-pre-wrap rounded-lg bg-[var(--code)] p-3 font-mono text-xs">
            {pending.diff.split("\n").map((line, index) => (
              <div
                key={index}
                className={
                  line.startsWith("+")
                    ? "text-green-600"
                    : line.startsWith("-")
                      ? "text-red-600"
                      : "text-[var(--muted)]"
                }
              >
                {line || " "}
              </div>
            ))}
          </div>
        ) : (
          <pre className="max-h-60 overflow-auto whitespace-pre-wrap rounded-lg bg-[var(--code)] p-3 text-xs text-[var(--text)]">
            {pending.preview}
          </pre>
        )}
        {error && <p className="text-sm text-red-600">{error}</p>}
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={() => onDecide("deny")}
            className="rounded-lg border border-[var(--border)] px-4 py-2 text-sm text-[var(--muted)]"
          >
            拒绝
          </button>
          <button
            type="button"
            onClick={() => onDecide("allow_once")}
            className="rounded-lg border border-[var(--accent)] px-4 py-2 text-sm text-[var(--accent)]"
          >
            允许一次
          </button>
          <button
            type="button"
            onClick={() => onDecide("allow_session")}
            className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm text-white"
          >
            本会话允许
          </button>
        </div>
      </div>
    </div>
  );
}
