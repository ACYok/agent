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
  running: "bg-blue-50 text-blue-600",
  awaiting_approval: "bg-amber-50 text-amber-600",
  ok: "bg-green-50 text-green-600",
  error: "bg-red-50 text-red-600",
  denied: "bg-gray-100 text-gray-500",
  cancelled: "bg-gray-100 text-gray-500"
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
    <div className="my-3 rounded-xl border border-gray-200 bg-white p-3 text-sm">
      <button
        type="button"
        onClick={() => setExpanded((value) => !value)}
        className="flex w-full items-center justify-between gap-2 text-left"
      >
        <span className="font-mono text-xs text-gray-500">{message.name}</span>
        <span
          className={`rounded-full px-2 py-0.5 text-xs ${STATUS_STYLE[status]}`}
        >
          {STATUS_LABEL[status]}
        </span>
      </button>
      <p className="mt-2 break-all font-mono text-xs text-gray-600">{summary}</p>
      {expanded &&
        (message.output ? (
          <pre className="mt-2 max-h-60 overflow-auto whitespace-pre-wrap rounded-lg bg-gray-50 p-3 text-xs">
            {message.output}
          </pre>
        ) : (
          <p className="mt-2 text-xs text-gray-400">暂无输出</p>
        ))}
    </div>
  );
}
