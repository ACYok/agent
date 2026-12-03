import json
import sys
import threading
import time
import uuid
from pathlib import Path

from mini_agent.core.trace import TraceEvent


class JsonlTracer:
    def __init__(self, directory: str, session_id: str) -> None:
        self._directory = Path(directory)
        self._directory.mkdir(parents=True, exist_ok=True)
        name = f"{session_id}-{int(time.time())}-{uuid.uuid4().hex[:8]}.jsonl"
        self._path = self._directory / name
        self._lock = threading.Lock()

    @property
    def path(self) -> str:
        return str(self._path)

    def record(self, event: TraceEvent) -> None:
        try:
            payload = {"ts": time.time(), "type": event.type, "data": event.data}
            line = json.dumps(payload, ensure_ascii=False)
            with self._lock:
                with self._path.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
        except Exception as exc:
            print(f"[trace] 写入失败: {exc}", file=sys.stderr)
