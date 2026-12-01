import { useMemo } from "react";
import type { SessionMeta } from "../../../shared/protocol";

interface Props {
  sessions: SessionMeta[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onOpenSettings: () => void;
  onDelete: (id: string) => void;
}

function dayLabel(iso: string): string {
  const date = new Date(iso);
  const today = new Date();
  if (date.toDateString() === today.toDateString()) {
    return "今天";
  }
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) {
    return "昨天";
  }
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(
    date.getDate()
  ).padStart(2, "0")}`;
}

export function Sidebar({
  sessions,
  activeId,
  onSelect,
  onNew,
  onOpenSettings,
  onDelete
}: Props) {
  const groups = useMemo(() => {
    const result: Array<{ label: string; items: SessionMeta[] }> = [];
    for (const session of sessions) {
      const label = dayLabel(session.updated_at);
      const group = result.find((item) => item.label === label);
      if (group) {
        group.items.push(session);
      } else {
        result.push({ label, items: [session] });
      }
    }
    return result;
  }, [sessions]);

  return (
    <aside className="flex w-64 shrink-0 flex-col border-r border-[var(--border)] bg-[var(--panel)]">
      <div className="p-3">
        <button
          type="button"
          onClick={onNew}
          className="w-full rounded-xl bg-[var(--accent)] py-2 text-sm text-white transition hover:brightness-110"
        >
          ＋ 新对话
        </button>
      </div>
      <nav className="flex-1 space-y-4 overflow-y-auto px-2 pb-4">
        {groups.map((group) => (
          <div key={group.label}>
            <p className="px-2 pb-1 text-xs text-[var(--muted)]">{group.label}</p>
            {group.items.map((session) => (
              <div
                key={session.id}
                onClick={() => onSelect(session.id)}
                className={`group flex cursor-pointer items-center rounded-lg px-3 py-2 text-sm ${
                  activeId === session.id
                    ? "bg-[var(--bubble)] text-[var(--accent)]"
                    : "text-[var(--text)] hover:bg-[var(--code)]"
                }`}
              >
                <span className="flex-1 truncate">{session.title}</span>
                <button
                  type="button"
                  aria-label="删除会话"
                  onClick={(event) => {
                    event.stopPropagation();
                    onDelete(session.id);
                  }}
                  className="ml-1 text-[var(--muted)] opacity-0 transition group-hover:opacity-100 hover:text-red-500"
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        ))}
      </nav>
      <div className="border-t border-[var(--border)] p-3">
        <button
          type="button"
          onClick={onOpenSettings}
          className="w-full rounded-lg py-2 text-sm text-[var(--muted)] transition hover:bg-[var(--code)]"
        >
          设置
        </button>
      </div>
    </aside>
  );
}
