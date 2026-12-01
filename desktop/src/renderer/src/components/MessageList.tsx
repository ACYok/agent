import type { ChatMessage } from "../../../shared/protocol";
import { Markdown } from "./Markdown";
import { ToolCard } from "./ToolCard";

interface Props {
  messages: ChatMessage[];
  streamingText: string;
}

export function MessageList({ messages, streamingText }: Props) {
  return (
    <div className="mx-auto max-w-3xl space-y-6 px-6 py-8">
      {messages.map((message) => {
        if (message.role === "tool") {
          return <ToolCard key={message.id} message={message} />;
        }
        if (message.role === "user") {
          return (
            <div key={message.id} className="flex justify-end">
              <div className="max-w-[80%] whitespace-pre-wrap rounded-xl bg-[var(--bubble)] px-4 py-2.5 text-[15px] leading-7 text-[var(--text)]">
                {message.content}
              </div>
            </div>
          );
        }
        return (
          <div key={message.id}>
            <Markdown content={message.content} />
            {message.interrupted && (
              <p className="mt-1 text-xs text-[var(--muted)]">（已停止）</p>
            )}
          </div>
        );
      })}
      {streamingText && (
        <div>
          <Markdown content={streamingText} />
          <span className="inline-block h-4 w-2 animate-pulse bg-[var(--accent)]" />
        </div>
      )}
    </div>
  );
}
