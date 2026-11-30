import { useEffect } from "react";

interface PendingApproval {
  id: string;
  callId: string;
  tool: string;
  arguments: Record<string, unknown>;
  preview: string;
}

interface Props {
  pending: PendingApproval | null;
  onDecide: (decision: "allow_once" | "allow_session" | "deny") => void;
}

export function ApprovalDialog({ pending, onDecide }: Props) {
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
      <div className="w-[520px] space-y-4 rounded-2xl bg-white p-6 shadow-xl">
        <h2 className="text-lg font-semibold text-gray-900">需要你的确认</h2>
        <p className="text-sm text-gray-500">
          工具：<span className="font-mono text-gray-700">{pending.tool}</span>
        </p>
        <pre className="max-h-60 overflow-auto whitespace-pre-wrap rounded-lg bg-gray-50 p-3 text-xs text-gray-700">
          {pending.preview}
        </pre>
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={() => onDecide("deny")}
            className="rounded-lg border border-gray-200 px-4 py-2 text-sm text-gray-600"
          >
            拒绝
          </button>
          <button
            type="button"
            onClick={() => onDecide("allow_once")}
            className="rounded-lg border border-[#4d6bfe] px-4 py-2 text-sm text-[#4d6bfe]"
          >
            允许一次
          </button>
          <button
            type="button"
            onClick={() => onDecide("allow_session")}
            className="rounded-lg bg-[#4d6bfe] px-4 py-2 text-sm text-white"
          >
            本会话允许
          </button>
        </div>
      </div>
    </div>
  );
}
