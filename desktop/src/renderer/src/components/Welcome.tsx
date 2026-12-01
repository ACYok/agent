interface Props {
  onSuggestion: (text: string) => void;
}

const SUGGESTIONS = [
  "用一句话解释什么是 AI Agent",
  "帮我起草一段项目介绍",
  "给我一个今天的学习计划"
];

export function Welcome({ onSuggestion }: Props) {
  return (
    <div className="flex h-full flex-col items-center justify-center px-6 text-center">
      <h1 className="text-2xl font-semibold text-[var(--text)]">我是你的工作助手</h1>
      <p className="mt-2 text-sm text-[var(--muted)]">
        可以聊天、写代码、整理思路。工作区接入将在下一阶段开放。
      </p>
      <div className="mt-8 flex flex-wrap justify-center gap-3">
        {SUGGESTIONS.map((suggestion) => (
          <button
            key={suggestion}
            type="button"
            onClick={() => onSuggestion(suggestion)}
            className="rounded-full border border-[var(--border)] bg-[var(--panel)] px-4 py-2 text-sm text-[var(--muted)] transition hover:border-[var(--accent)] hover:text-[var(--accent)]"
          >
            {suggestion}
          </button>
        ))}
      </div>
    </div>
  );
}
