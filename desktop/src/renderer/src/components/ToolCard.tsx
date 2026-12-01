import { useState } from "react";
import type { ChatMessage, ToolRunStatus } from "../../../shared/protocol";

const STATUS_LABEL: Record<ToolRunStatus, string> = {
  running: "运行中",
  awaiting_approval: "等待审批",
  ok: "成功",
  error: "失败",
  denied: "已拒绝",
  cancelled: "已取消"
};

const STATUS_STYLE: Record<ToolRunStatus, string> = {
  running: "bg-blue-50 text-blue-600 dark:bg-blue-900/40 dark:text-blue-300",
  awaiting_approval:
    "bg-amber-50 text-amber-600 dark:bg-amber-900/40 dark:text-amber-300",
  ok: "bg-green-50 text-green-600 dark:bg-green-900/40 dark:text-green-300",
  error: "bg-red-50 text-red-600 dark:bg-red-900/40 dark:text-red-300",
  denied: "bg-gray-100 text-gray-500 dark:bg-gray-800 dark:text-gray-400",
  cancelled: "bg-gray-100 text-gray-500 dark:bg-gray-800 dark:text-gray-400"
};

export function ToolCard({ message }: { message: ChatMessage }) {
  const [expanded, setExpanded] = useState(false);
  const status = (message.status ?? "running") as ToolRunStatus;
  const args = message.arguments ?? {};
  const summary =
    typeof args.command === "string"
      ? args.command
      : typeof args.path === "string"
        ? String(args.path)
        : JSON.stringify(args);

  return (
    <div className="my-3 rounded-xl border border-[var(--border)] bg-[var(--panel)] p-3 text-sm">
      <button
        type="button"
        onClick={() => setExpanded((value) => !value)}
        className="flex w-full items-center justify-between gap-2 text-left"
      >
        <span className="font-mono text-xs text-[var(--muted)]">{message.name}</span>
        <span
          className={`rounded-full px-2 py-0.5 text-xs ${STATUS_STYLE[status]}`}
        >
          {STATUS_LABEL[status]}
        </span>
      </button>
      <p className="mt-2 break-all font-mono text-xs text-[var(--muted)]">{summary}</p>
      {expanded &&
        (message.output ? (
          <pre className="mt-2 max-h-60 overflow-auto whitespace-pre-wrap rounded-lg bg-[var(--code)] p-3 text-xs">
            {message.output}
          </pre>
        ) : (
          <p className="mt-2 text-xs text-[var(--muted)]">暂无输出</p>
        ))}
    </div>
  );
}
