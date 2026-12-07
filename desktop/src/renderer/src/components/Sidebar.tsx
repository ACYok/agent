import { useEffect, useMemo, useRef, useState } from "react";
import type { SessionMeta } from "../../../shared/protocol";

interface Props {
  sessions: SessionMeta[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onNewInWorkspace: (workspace: string) => void;
  onRevealWorkspace: (workspace: string) => void;
  onOpenSettings: () => void;
  onDelete: (id: string) => void;
}

interface WorkspaceGroup {
  key: string;
  label: string;
  items: SessionMeta[];
}

function workspaceLabel(workspace: string): string {
  return workspace.split(/[\\/]/).filter(Boolean).pop() ?? "未选择工作区";
}

export function formatSessionTime(iso: string, now: Date = new Date()): string {
  const date = new Date(iso);
  if (date.toDateString() === now.toDateString()) {
    const hours = String(date.getHours()).padStart(2, "0");
    const minutes = String(date.getMinutes()).padStart(2, "0");
    return `今天 ${hours}:${minutes}`;
  }
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) {
    return "昨天";
  }
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

const COLLAPSED_KEY = "sidebar.collapsedWorkspaces";

function loadCollapsedWorkspaces(): Set<string> {
  try {
    const raw = localStorage.getItem(COLLAPSED_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(parsed)) {
      return new Set();
    }
    return new Set(
      parsed.filter((value): value is string => typeof value === "string")
    );
  } catch {
    return new Set();
  }
}

function saveCollapsedWorkspaces(collapsed: Set<string>): void {
  localStorage.setItem(COLLAPSED_KEY, JSON.stringify([...collapsed]));
}

function byUpdatedDesc(a: SessionMeta, b: SessionMeta): number {
  return Date.parse(b.updated_at) - Date.parse(a.updated_at);
}

export function Sidebar({
  sessions,
  activeId,
  onSelect,
  onNew,
  onNewInWorkspace,
  onRevealWorkspace,
  onOpenSettings,
  onDelete
}: Props) {
  const [collapsed, setCollapsed] = useState<Set<string>>(
    loadCollapsedWorkspaces
  );
  const [menuKey, setMenuKey] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (menuKey === null) {
      return;
    }
    const handleMouseDown = (event: MouseEvent): void => {
      const target = event.target;
      if (!(target instanceof Element)) {
        return;
      }
      if (target.closest("[data-menu-trigger]")) {
        return;
      }
      if (!menuRef.current?.contains(target)) {
        setMenuKey(null);
      }
    };
    const handleKeyDown = (event: KeyboardEvent): void => {
      if (event.key === "Escape") {
        setMenuKey(null);
      }
    };
    document.addEventListener("mousedown", handleMouseDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleMouseDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [menuKey]);

  const toggleGroup = (key: string): void => {
    const next = new Set(collapsed);
    if (next.has(key)) {
      next.delete(key);
    } else {
      next.add(key);
    }
    setCollapsed(next);
    saveCollapsedWorkspaces(next);
  };

  const groups = useMemo<WorkspaceGroup[]>(() => {
    const byWorkspace = new Map<string, WorkspaceGroup>();
    for (const session of sessions) {
      let group = byWorkspace.get(session.workspace);
      if (!group) {
        group = {
          key: session.workspace,
          label: workspaceLabel(session.workspace),
          items: []
        };
        byWorkspace.set(session.workspace, group);
      }
      group.items.push(session);
    }
    const result = [...byWorkspace.values()];
    for (const group of result) {
      group.items.sort(byUpdatedDesc);
    }
    result.sort((a, b) => byUpdatedDesc(a.items[0], b.items[0]));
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
        {groups.map((group) => {
          const isCollapsed = collapsed.has(group.key);
          return (
            <div key={group.key} data-workspace={group.key}>
              <div className="group/header relative flex items-center">
                <button
                  type="button"
                  aria-expanded={!isCollapsed}
                  aria-label={`${group.label} 会话分组`}
                  title={group.key || undefined}
                  onClick={() => toggleGroup(group.key)}
                  className="flex h-9 min-w-0 flex-1 items-center gap-1 rounded-md px-3 text-xs text-[var(--muted)] hover:bg-[var(--code)]"
                >
                  <span aria-hidden>{isCollapsed ? "▸" : "▾"}</span>
                  <span className="min-w-0 flex-1 truncate text-left">
                    {group.label}
                  </span>
                </button>
                {group.key && (
                  <button
                    type="button"
                    aria-label={`在 ${group.label} 新建对话`}
                    onClick={() => onNewInWorkspace(group.key)}
                    className="rounded-md px-1 text-[var(--muted)] opacity-0 transition group-hover/header:opacity-100 focus:opacity-100 hover:text-[var(--accent)]"
                  >
                    ＋
                  </button>
                )}
                {group.key && (
                  <button
                    type="button"
                    aria-label={`${group.label} 工作区操作`}
                    aria-haspopup="menu"
                    aria-expanded={menuKey === group.key}
                    data-menu-trigger
                    onClick={() =>
                      setMenuKey(menuKey === group.key ? null : group.key)
                    }
                    className="rounded-md px-1 text-[var(--muted)] opacity-0 transition group-hover/header:opacity-100 focus:opacity-100 hover:text-[var(--accent)]"
                  >
                    ⋯
                  </button>
                )}
                {menuKey === group.key && (
                  <div
                    ref={menuRef}
                    className="absolute right-2 top-full z-10 mt-1 w-40 rounded-lg border border-[var(--border)] bg-[var(--panel)] p-1 text-xs shadow-lg"
                  >
                    <button
                      type="button"
                      onClick={() => {
                        onRevealWorkspace(group.key);
                        setMenuKey(null);
                      }}
                      className="w-full rounded-md px-2 py-1 text-left hover:bg-[var(--code)]"
                    >
                      在资源管理器中打开
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        void navigator.clipboard?.writeText(group.key).catch(
                          () => {}
                        );
                        setCopiedKey(group.key);
                        setTimeout(() => {
                          setMenuKey(null);
                          setCopiedKey(null);
                        }, 800);
                      }}
                      className="w-full rounded-md px-2 py-1 text-left hover:bg-[var(--code)]"
                    >
                      {copiedKey === group.key ? "已复制" : "复制路径"}
                    </button>
                  </div>
                )}
              </div>
              {!isCollapsed &&
                group.items.map((session) => (
                  <div
                    key={session.id}
                    role="button"
                    tabIndex={0}
                    aria-label={session.title}
                    onClick={() => onSelect(session.id)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        onSelect(session.id);
                      }
                    }}
                    className={`group flex cursor-pointer items-center rounded-lg px-3 py-2 text-sm ${
                      activeId === session.id
                        ? "bg-[var(--bubble)] text-[var(--accent)]"
                        : "text-[var(--text)] hover:bg-[var(--code)] focus-visible:bg-[var(--code)]"
                    }`}
                  >
                    <span className="flex-1 truncate">{session.title}</span>
                    <span className="ml-1 shrink-0 text-xs text-[var(--muted)] group-hover:hidden group-focus-within:hidden">
                      {formatSessionTime(session.updated_at)}
                    </span>
                    <button
                      type="button"
                      aria-label="删除会话"
                      onClick={(event) => {
                        event.stopPropagation();
                        onDelete(session.id);
                      }}
                      className="ml-1 hidden text-[var(--muted)] group-hover:block group-focus-within:block hover:text-red-500"
                    >
                      ×
                    </button>
                  </div>
                ))}
            </div>
          );
        })}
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
