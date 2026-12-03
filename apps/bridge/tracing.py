import json
import sys
import threading
import time
import uuid
from datetime import datetime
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


def _valid_session_id(session_id: str) -> bool:
    if not session_id or Path(session_id).name != session_id:
        return False
    return not any(char in session_id for char in "*?[]:\\/")


def list_traces(directory: str | None, session_id: str) -> list[dict]:
    if not directory or not _valid_session_id(session_id):
        return []
    root = Path(directory)
    if not root.is_dir():
        return []
    files = [
        path
        for path in root.glob(f"{session_id}-*.jsonl")
        if path.is_file()
    ]
    files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    result = []
    for path in files:
        stat = path.stat()
        result.append(
            {
                "name": path.name,
                "size": stat.st_size,
                "modified_at": datetime.fromtimestamp(
                    stat.st_mtime
                ).isoformat(timespec="seconds"),
            }
        )
    return result


def load_trace(
    directory: str | None, session_id: str, name: str
) -> list[dict]:
    if not directory:
        raise FileNotFoundError("轨迹未启用")
    if not _valid_session_id(session_id):
        raise ValueError("非法的会话 ID")
    if (
        Path(name).name != name
        or not name.startswith(f"{session_id}-")
        or not name.endswith(".jsonl")
    ):
        raise ValueError("非法的轨迹文件名")
    path = Path(directory) / name
    if not path.is_file():
        raise FileNotFoundError(name)
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events
