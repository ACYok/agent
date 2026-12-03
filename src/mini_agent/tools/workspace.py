import os
from functools import partial
from pathlib import Path

from mini_agent.tools.registry import Tool

READ_LIMIT = 100_000
LIST_LIMIT = 500
WRITE_LIMIT = 2_000_000
TRUNCATED = "\n…（已截断）"


def resolve_workspace_path(root: str, path: str) -> Path:
    root_path = Path(root).resolve()
    candidate = (root_path / path).resolve(strict=False)
    try:
        common = Path(os.path.commonpath([str(root_path), str(candidate)]))
    except ValueError:
        raise ValueError(f"路径超出工作区: {path}") from None
    if common != root_path:
        raise ValueError(f"路径超出工作区: {path}")
    return candidate


def list_dir(root: str, path: str = ".") -> str:
    target = resolve_workspace_path(root, path)
    if not target.is_dir():
        raise ValueError(f"不是目录: {path}")
    entries = sorted(target.iterdir(), key=lambda entry: entry.name.lower())
    lines: list[str] = []
    for entry in entries[:LIST_LIMIT]:
        kind = "目录" if entry.is_dir() else "文件"
        size = "" if entry.is_dir() else str(entry.stat().st_size)
        lines.append(f"{entry.name}\t{kind}\t{size}")
    if len(entries) > LIST_LIMIT:
        lines.append("…（已截断）")
    return "\n".join(lines)


def read_file(root: str, path: str) -> str:
    target = resolve_workspace_path(root, path)
    if not target.is_file():
        raise ValueError(f"文件不存在: {path}")
    data = target.read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("不是文本文件") from exc
    if len(text) > READ_LIMIT:
        text = text[:READ_LIMIT] + TRUNCATED
    return text


def write_file(root: str, path: str, content: str) -> str:
    if len(content) > WRITE_LIMIT:
        raise ValueError("内容超过 2 MB 限制")
    target = resolve_workspace_path(root, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"已写入 {path}"


def edit_file(root: str, path: str, old_string: str, new_string: str) -> str:
    if not old_string:
        raise ValueError("old_string 不能为空")
    target = resolve_workspace_path(root, path)
    if not target.is_file():
        raise ValueError(f"文件不存在: {path}")
    text = target.read_text(encoding="utf-8")
    count = text.count(old_string)
    if count == 0:
        raise ValueError("未找到要替换的文本")
    if count > 1:
        raise ValueError(f"要替换的文本出现 {count} 次，不唯一")
    target.write_text(text.replace(old_string, new_string, 1), encoding="utf-8")
    return f"已修改 {path}"


def create_workspace_tools(root: str) -> list[Tool]:
    return [
        Tool(
            name="list_dir",
            description="列出工作区内的目录内容",
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "相对工作区的路径，默认 .",
                    }
                },
                "required": [],
            },
            func=partial(list_dir, root),
            read_only=True,
        ),
        Tool(
            name="read_file",
            description="读取工作区内的文本文件",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区的文件路径"}
                },
                "required": ["path"],
            },
            func=partial(read_file, root),
            read_only=True,
        ),
        Tool(
            name="write_file",
            description="创建或覆盖工作区内的文件",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区的文件路径"},
                    "content": {"type": "string", "description": "完整文件内容"},
                },
                "required": ["path", "content"],
            },
            func=partial(write_file, root),
        ),
        Tool(
            name="edit_file",
            description="把文件中的一段唯一文本替换为新文本",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区的文件路径"},
                    "old_string": {
                        "type": "string",
                        "description": "要被替换的原文，必须在文件中唯一出现",
                    },
                    "new_string": {"type": "string", "description": "替换后的新文本"},
                },
                "required": ["path", "old_string", "new_string"],
            },
            func=partial(edit_file, root),
        ),
    ]
