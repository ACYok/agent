import { useRef, useState, type ChangeEvent, type KeyboardEvent } from "react";

interface Props {
  onSend: (text: string) => void;
  onStop: () => void;
  isStreaming: boolean;
}

export function Composer({ onSend, onStop, isStreaming }: Props) {
  const [value, setValue] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const submit = (): void => {
    const text = value.trim();
    if (!text) {
      return;
    }
    onSend(text);
    setValue("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  };

  const handleChange = (event: ChangeEvent<HTMLTextAreaElement>): void => {
    setValue(event.target.value);
    const element = event.target;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 200)}px`;
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>): void => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <div className="px-6 pb-6">
      <div className="mx-auto max-w-3xl rounded-2xl border border-gray-200 bg-white p-3 shadow-sm">
        <textarea
          ref={textareaRef}
          value={value}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          rows={1}
          placeholder="给工作助手发消息…（Enter 发送，Shift+Enter 换行）"
          className="max-h-[200px] w-full resize-none bg-transparent text-[15px] leading-7 text-gray-800 outline-none"
        />
        <div className="mt-2 flex items-center justify-end">
          {isStreaming ? (
            <button
              type="button"
              onClick={onStop}
              className="rounded-full bg-gray-200 px-4 py-1.5 text-sm text-gray-700 transition hover:bg-gray-300"
            >
              停止
            </button>
          ) : (
            <button
              type="button"
              onClick={submit}
              disabled={!value.trim()}
              className="rounded-full bg-[#4d6bfe] px-4 py-1.5 text-sm text-white transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40"
            >
              发送
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
