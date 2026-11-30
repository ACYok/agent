import { useEffect, useState } from "react";
import type { Settings } from "../../../shared/protocol";

interface Props {
  open: boolean;
  settings: Settings;
  onClose: () => void;
  onSave: (settings: Settings) => void;
}

export function SettingsDialog({ open, settings, onClose, onSave }: Props) {
  const [apiKey, setApiKey] = useState(settings.apiKey);
  const [baseUrl, setBaseUrl] = useState(settings.baseUrl);
  const [model, setModel] = useState(settings.model);

  useEffect(() => {
    if (open) {
      setApiKey(settings.apiKey);
      setBaseUrl(settings.baseUrl);
      setModel(settings.model);
    }
  }, [open, settings]);

  if (!open) {
    return null;
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30">
      <div className="w-[440px] space-y-4 rounded-2xl bg-white p-6 shadow-xl">
        <h2 className="text-lg font-semibold text-gray-900">设置</h2>
        <label className="block space-y-1">
          <span className="text-sm text-gray-600">API Key</span>
          <input
            type="password"
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            placeholder="sk-..."
            className="w-full rounded-lg border border-gray-200 px-3 py-2 text-sm outline-none focus:border-[#4d6bfe]"
          />
        </label>
        <label className="block space-y-1">
          <span className="text-sm text-gray-600">接口地址</span>
          <input
            type="text"
            value={baseUrl}
            onChange={(event) => setBaseUrl(event.target.value)}
            className="w-full rounded-lg border border-gray-200 px-3 py-2 text-sm outline-none focus:border-[#4d6bfe]"
          />
        </label>
        <label className="block space-y-1">
          <span className="text-sm text-gray-600">模型</span>
          <input
            type="text"
            value={model}
            onChange={(event) => setModel(event.target.value)}
            className="w-full rounded-lg border border-gray-200 px-3 py-2 text-sm outline-none focus:border-[#4d6bfe]"
          />
        </label>
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-gray-200 px-4 py-2 text-sm text-gray-600"
          >
            取消
          </button>
          <button
            type="button"
            onClick={() => onSave({ ...settings, apiKey, baseUrl, model })}
            className="rounded-lg bg-[#4d6bfe] px-4 py-2 text-sm text-white"
          >
            保存
          </button>
        </div>
      </div>
    </div>
  );
}
